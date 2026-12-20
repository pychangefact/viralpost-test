#!/usr/bin/env python3
"""
Facebook 专页抓取 —— 搭配 sync_content.py 使用
------------------------------------------------
名单:同一个文件夹的 facebook_competitors.txt,一行一个专页名或链接(# 开头 = 备注)。
      每次运行会自动同步到 Supabase 的 competitors 表(tracker = 'FB'):
      新加的会开始抓,从名单拿掉的会停抓(旧帖子留着,只是不显示)。

省钱设计:不用 Apify 的日期筛选(那个每篇加价),抓回来后自己按 DAYS_BACK 过滤;
全部专页合起来抓约 TARGET_POSTS 篇(预设 30):1 个专页抓 30 篇,2 个各 15 篇,3 个以上各 10 篇。
最多抓 MAX_PAGES 个专页(预设 5)。哪些入库,用 sync_content.py 原本的爆款公式,跟 Instagram 一样。
只有设了 FB_KEEP_ALL=1 才会全部入库,不筛选。

Env(必填): APIFY_TOKEN, SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY
Env(可选): DAYS_BACK, FB_KEEP_ALL, TARGET_POSTS, RESULTS_LIMIT, MAX_PAGES, 以及 sync_content.py 的其他门槛
"""

import os
import re
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone

# 要在 import sync_content 之前设好,它一载入就会读这些值
os.environ["TRACKER"] = "FB"

import sync_content as sc  # noqa: E402

LIST_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "facebook_competitors.txt")
MAX_PAGES = int(os.environ.get("MAX_PAGES") or "5")
TARGET_POSTS = int(os.environ.get("TARGET_POSTS") or "30")


def _safe_print(*args, **kw):
    """sync_content 出错时会印出网址,里面带 Apify token;公开的 log 里要遮掉。"""
    print(*[re.sub(r"token=[^&\s]+", "token=***", str(a)) for a in args], **kw)


sc.print = _safe_print

# facebook.com/ 后面这些不是专页名
NOT_PAGES = {"share", "sharer", "sharer.php", "groups", "watch", "reel", "reels", "story.php",
             "permalink.php", "photo", "photo.php", "photos", "videos", "events",
             "marketplace", "login", "hashtag", "search", "profile.php", "home.php"}


def slug_of(value):
    """'facebook.com/Nike/'、'@Nike'、'Nike' 都变成 'nike';认不出专页就回传 ''。"""
    v = (value or "").strip()
    if re.search(r"(facebook|fb)\.com", v, re.I):
        parsed = urllib.parse.urlparse(v if "://" in v else "https://" + v)
        parts = [p for p in parsed.path.split("/") if p]
        if parts and parts[0].lower() == "profile.php":
            return (urllib.parse.parse_qs(parsed.query).get("id") or [""])[0]
        if parts and parts[0].lower() in ("people", "pages", "p"):
            # /people/店名/1000123/ 或 /p/店名-1000123/:真正的身份是最后那串数字
            m = re.search(r"(\d{6,})$", parts[-1])
            return m.group(1) if m else ""
        if parts and parts[0].lower() == "pg":
            parts = parts[1:]
        v = urllib.parse.unquote(parts[0]) if parts else ""
    v = v.strip().lstrip("@").lower()
    if v in NOT_PAGES or not re.fullmatch(r"[\w.\-]+", v):
        return ""
    return v


def read_list():
    """回传 (专页名清单, 有没有认不出的行);没有名单文件就回传 (None, False)。"""
    if not os.path.exists(LIST_PATH):
        return None, False
    names, bad = [], False
    with open(LIST_PATH, encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            s = slug_of(line)
            if not s:
                bad = True
                print(f"::warning::认不出这个 Facebook 专页,已跳过: {line}")
            elif s not in names:
                names.append(s)
    return names, bad


def sync_list(names, bad):
    """把名单同步到 competitors 表。只碰 tracker = 'FB' 的行。"""
    have = {}
    for r in sc.sb("competitors?select=id,username,active&tracker=eq.FB"):
        have.setdefault(slug_of(r.get("username")), []).append(r)
    new = [n for n in names if n not in have]
    if new:
        sc.sb("competitors", method="POST", prefer="return=minimal",
              data=[{"username": n, "tracker": "FB", "active": True} for n in new])
        print(f"[FB] 新增: {', '.join(new)}")
    for s, rows in have.items():
        want = s in names
        if not want and bad:
            continue  # 名单里有认不出的行,可能就是它,先不要停
        for r in rows:
            if bool(r.get("active")) != want:
                sc.sb(f"competitors?id=eq.{r['id']}&tracker=eq.FB", method="PATCH",
                      data={"active": want}, prefer="return=minimal")
                print(f"[FB] {'重新开始' if want else '停止'}: {s}")


def to_ig_shape(item):
    """把 Facebook 帖子改成 sync_content.to_rows 看得懂的格式。"""
    url = item.get("url") or item.get("topLevelUrl") or ""
    pid = str(item.get("postId") or "")
    if item.get("error") or not pid or not re.match(r"https://(www\.)?facebook\.com/", url):
        return None
    media = item.get("media") or []
    first = media[0] if media and isinstance(media[0], dict) else {}
    kinds = {str(m.get("__typename") or "") for m in media if isinstance(m, dict)}
    if "/reel/" in url:
        kind = "Reel"
    elif "Video" in kinds or "/videos/" in url or item.get("viewsCount"):
        kind = "Video"
    elif len(media) > 1:
        kind = "Sidecar"
    else:
        kind = "Image"
    text = item.get("text") or ""
    return {
        "shortCode": "fb_" + pid,
        "ownerUsername": slug_of(item.get("inputUrl") or item.get("facebookUrl")),
        "caption": text,
        "type": kind,
        "likesCount": item.get("likes") or 0,
        "commentsCount": item.get("comments") or 0,
        "timestamp": item.get("time") or item.get("timestamp"),
        "displayUrl": first.get("thumbnail"),
        "hashtags": re.findall(r"#(\w+)", text),
        "_url": url,
    }


def main():
    token = (os.environ.get("APIFY_TOKEN") or "").strip()
    if not token or not sc.SUPABASE_URL or not os.environ.get("SUPABASE_SERVICE_ROLE_KEY"):
        print("ERROR: APIFY_TOKEN / SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY required")
        sys.exit(1)

    names, bad = read_list()
    if names is not None:
        if bad and not names:
            sys.exit("[FB] 名单里没有一个认得出的专页,请检查 facebook_competitors.txt")
        if len(names) > MAX_PAGES:
            print(f"::warning::名单有 {len(names)} 个专页,为了不超过 Apify 免费额度,"
                  f"只抓前 {MAX_PAGES} 个。没抓: {', '.join(names[MAX_PAGES:])}")
            names = names[:MAX_PAGES]
        sync_list(names, bad)
    else:
        rows = sc.sb("competitors?select=username&tracker=eq.FB&active=is.true")
        names = sorted({s for s in (slug_of(r.get("username")) for r in rows) if s})[:MAX_PAGES]
    if not names:
        print("[FB] 名单是空的,跳过。")
        return
    print(f"[FB] {len(names)} 个专页: {', '.join(names)}")
    each = int(os.environ.get("RESULTS_LIMIT") or max(10, -(-TARGET_POSTS // len(names))))
    sc.RESULTS_LIMIT = each
    if os.environ.get("FB_KEEP_ALL") == "1":
        sc.TOP_N_PER_COMP = sc.MAX_PER_COMP = each
    print(f"[FB] 每个专页抓最新 {each} 篇")
    start = [{"url": f"https://www.facebook.com/{n}"} for n in names]

    pages = sc.run_actor(token, "apify~facebook-pages-scraper",
                         {"startUrls": start}, "FB 1 粉丝数")
    followers = {}
    for p in pages:
        count = p.get("followers") or p.get("likes") or 0
        try:
            count = int(count)
        except (TypeError, ValueError):
            continue
        for key in ("inputUrl", "facebookUrl", "pageUrl", "pageName"):
            s = slug_of(str(p.get(key) or ""))
            if s in names and count:
                followers[s] = count
    missing = [n for n in names if n not in followers]
    if missing:
        print(f"  WARNING: 拿不到粉丝数,这些专页不会入库: {', '.join(missing)}")

    items = sc.run_actor(token, "apify~facebook-posts-scraper",
                         {"startUrls": start, "resultsLimit": sc.RESULTS_LIMIT},
                         "FB 2 帖子")
    posts = {}
    for it in items:
        p = to_ig_shape(it)
        if p:
            posts[p["shortCode"]] = p
    cutoff = (datetime.now(timezone.utc) - timedelta(days=sc.DAYS_BACK)).date().isoformat()
    fresh = {k: p for k, p in posts.items()
             if (sc.parse_date(p["timestamp"]) or "") >= cutoff}
    print(f"  抓到 {len(items)} 篇,可用 {len(posts)} 篇,{sc.DAYS_BACK} 天内 {len(fresh)} 篇")

    out = sc.to_rows(list(fresh.values()), followers,
                     datetime.now(timezone.utc).date().isoformat())
    for r in out:
        r["post_url"] = fresh[r["post_id"]]["_url"]
    if not out:
        sys.exit("[FB] 失败:没有帖子入库,看上面的讯息。")
    sc.sb("posts?on_conflict=post_id", method="POST", data=out,
          prefer="resolution=merge-duplicates,return=minimal")
    print(f"[FB] 成功:写入 {len(out)} 篇。")


if __name__ == "__main__":
    main()
