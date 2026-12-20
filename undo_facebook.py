#!/usr/bin/env python3
"""还原工具:只删除 Supabase 里 tracker = 'FB' 的资料,不碰 Instagram 资料。

Env: SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY
"""

import os
import sys

import sync_content as sc

TABLES = {"posts": "post_id", "competitors": "id"}


def count(table, flt):
    total, page = 0, 1000
    while True:
        rows = sc.sb(f"{table}?select={TABLES[table]}&tracker={flt}"
                     f"&order={TABLES[table]}&limit={page}&offset={total}")
        total += len(rows)
        if len(rows) < page:
            return total


def main():
    if not sc.SUPABASE_URL or not os.environ.get("SUPABASE_SERVICE_ROLE_KEY"):
        sys.exit("ERROR: SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY required")
    ok = True
    for t in TABLES:
        fb, other = count(t, "eq.FB"), count(t, "neq.FB")
        sc.sb(f"{t}?tracker=eq.FB", method="DELETE", prefer="return=minimal")
        fb2, other2 = count(t, "eq.FB"), count(t, "neq.FB")
        print(f"[Undo] {t}: Facebook {fb} -> {fb2} 行 | 其他(Instagram)资料 {other} -> {other2} 行")
        ok = ok and fb2 == 0 and other2 == other
    if not ok:
        sys.exit("[Undo] 失败:数目不对,先不要再按,把这段讯息给梦姐姐。")
    print("[Undo] 成功:Facebook 资料已删除,Instagram 资料没有动。")


if __name__ == "__main__":
    main()
