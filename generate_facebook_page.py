#!/usr/bin/env python3
"""
产生 facebook.html:只显示 Facebook 帖子的独立页面
----------------------------------------------------
直接借用你自己的 generate_dashboard.py 的版面,所以样子跟原本的页面一样。
先在临时文件夹做好、检查过,才放进 docs/;任何一步不对就停下,不会留下坏的页面。

Env: 跟 generate_dashboard.py 一样
"""

import os
import re
import sys
import tempfile

import generate_dashboard as gd

FB_LABEL = "Facebook"
BACK = '<a class="btn" href="index.html" target="_top" title="回 Instagram 页">Instagram</a>'

JS_HELPERS = r"""
const fbEmbed = (d, w) => {
  const vid = /\/(reel|videos)\//.test(d.url);
  return 'https://www.facebook.com/plugins/' + (vid ? 'video' : 'post') + '.php?href='
    + encodeURIComponent(d.url) + '&show_text=' + (vid ? 'false' : 'true') + '&width=' + w;
};
"""


def swap(html, old, new, what):
    if old not in html:
        sys.exit(f"[FB 页] 失败:你的 dashboard 版本不一样,找不到「{what}」。没有产生 facebook.html。")
    return html.replace(old, new)


def main():
    out = os.path.join(os.path.dirname(gd.OUT_PATH), "facebook.html")
    fetch = gd.fetch_posts

    def only_fb(key):
        # 换个标签:原页的程序会筛掉 tracker = 'FB',这里要留下来
        return [dict(r, tracker=FB_LABEL) for r in fetch(key) if r.get("tracker") == "FB"]

    def active_fb(key):
        rows = gd_get("competitors?select=username&tracker=eq.FB&active=is.true", key)
        return {(r.get("username") or "").strip().lstrip("@").lower() for r in rows} or None

    gd.fetch_posts = only_fb
    gd.fetch_active_handles = active_fb
    with tempfile.TemporaryDirectory() as tmp:
        gd.OUT_PATH = os.path.join(tmp, "index.html")  # main() 也会写 team.html,不能写进 docs/
        gd.main()
        with open(gd.OUT_PATH, encoding="utf-8") as f:
            html = f.read()

    html = swap(html, "const byRec = {};", JS_HELPERS + "const byRec = {};", "byRec")
    html = swap(html, "'https://www.instagram.com/p/' + pid + '/embed/'",
                "fbEmbed(byRec[pid], Math.max(200, Math.min(750, Math.round(el.clientWidth) || 350)))",
                "Instagram 嵌入")
    html = swap(html, "https://www.instagram.com/${d.competitor}/",
                "https://www.facebook.com/${d.competitor}/", "账号链接")
    html, n = re.subn(r'<a class="btn" href="facebook\.html"[^>]*>.*?</a>', lambda m: BACK, html)
    if not n:
        sys.exit("[FB 页] 失败:找不到顶部的 Facebook 链接,先跑 install_facebook.py。")
    html = re.sub(r"<title>(.*?)</title>", r"<title>\1 · Facebook</title>", html, count=1)
    html = html.replace("打开 Instagram 原帖", "打开 Facebook 原帖")
    html = html.replace("由 Instagram 官方 embed", "由 Facebook 官方 embed")

    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"[FB 页] 成功:{out}")


def gd_get(path, key):
    import json
    import urllib.request
    req = urllib.request.Request(f"{gd.SUPABASE_URL}/rest/v1/{path}", headers={"apikey": key})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read())


if __name__ == "__main__":
    main()
