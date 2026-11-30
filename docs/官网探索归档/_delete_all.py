# -*- coding: utf-8 -*-
"""_delete_all.py —— 删除 30G971558AB 数据表下的全部物料（所有 L2 节点），只留根。

用法: python _delete_all.py --yes    # 真删（删完保存 + Portal added_flag 清空）
      python _delete_all.py          # 干跑：只列出待删清单，不动任何东西

菜单语义（2026-11-30 用户明确）：
  仅删除此节点 = 删当前节点、子节点上移；整个子树 = 连子节点一起删。
  delete_node 已按「有无子节点」强制选菜单项，有子节点时绝不退 SELF。
校验口径：L2 计数每轮 -1（总行数在折叠态不可靠）；每轮查 faces/error，掉进去停手。
删除完成后保存落库，并把 Portal 该模块全部 added_flag 清回 false（跟踪站才不会虚报）。
"""
import json
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

import run_guarded as G

CDP = "http://localhost:9222"
PORTAL = "https://imds.ksdch.cn"
API_KEY = "isk_96qF5eDI1velVW86hNG6zKOdf9zVVgHMPpprPHX5S9Y"
MOD = "30G971558AB"


def l2_rows(page):
    return [r for r in G.rows_ext(page) if r["level"] == 2]


def healthy(page):
    return "error" not in page.url


def portal_reset_flags():
    """该模块全部零件 added_flag 清回 false——树删空了，跟踪站不能虚报进度。"""
    req = urllib.request.Request(
        f"{PORTAL}/api/machine/modules/{MOD}/parts",
        headers={"X-API-Key": API_KEY})
    with urllib.request.urlopen(req, timeout=15) as r:
        items = json.loads(r.read().decode())["items"]
    n = 0
    for it in items:
        if it["added_flag"]:
            req = urllib.request.Request(
                f"{PORTAL}/api/machine/parts/{it['id']}",
                data=json.dumps({"added": False}).encode(), method="PATCH",
                headers={"X-API-Key": API_KEY, "Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=15)
            n += 1
    print(f"Portal：已清 {n} 件 added_flag", flush=True)


def main():
    real = "--yes" in sys.argv
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(CDP)
        page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
        G.install_watch(page)
        G.CUR["m"] = "DELALL"

        # 开场恢复：上轮中断残局（脏树）/错误页/不在编辑器 → 回查找页重开数据表，
        # 丢弃一切未保存状态。没有这一步，脏视图上点删除会被 ADF 甩进 faces/error。
        st = G.state(page)
        if "error" in page.url or st["dirty"] or not st["editor"]:
            print(f"开场恢复：url_ok={healthy(page)} dirty={st['dirty']} "
                  f"editor={st['editor']} → 重开数据表", flush=True)
            subprocess.run([sys.executable, "_recover.py"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=120)
            subprocess.run([sys.executable, "_open_ds.py", MOD], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=180)
            if not healthy(page):
                print("!! 恢复失败，仍在错误页，停手", flush=True)
                b.close()
                sys.exit(1)
            # 重开后的第一次提交最容易甩 faces/error（视图初始化/视图状态未就绪）——
            # 学人工：重开后先浏览几秒再做第一次提交，并用「仅展开组件」热身。
            time.sleep(2.5)
            G.settle(page, 0.5, 30)
        # 悬空确认框清理（2026-11-30 事故根因）：导航离开脏树时 ADF 弹「您想保存修改吗」，
        # 没点掉会层层堆叠（实测 7 个），既挡读数又让所有删除永不落库。
        for i in range(12):
            hit = page.evaluate("""() => {
                let best = null;
                for (const e of document.querySelectorAll('a,td,span,button')) {
                    const t = (e.innerText||'').trim();
                    const bb = e.getBoundingClientRect();
                    if (t === '否' && bb.width > 5 && bb.width < 120 && bb.height > 8)
                        best = {x: bb.x + bb.width/2, y: bb.y + bb.height/2};
                }
                return best; }""")
            if not hit:
                break
            page.mouse.click(hit["x"], hit["y"])
            time.sleep(1.0)
            print(f"清理悬空确认框 #{i+1} → 点「否」", flush=True)

        rs = l2_rows(page)
        if not rs:
            G.expand_tree(page, "仅展开组件")
            rs = l2_rows(page)
        print(f"待删 L2 物料 {len(rs)} 个：", flush=True)
        for r in rs:
            print(f"  {r['text'][:44]}", flush=True)
        # 2026-11-30 用户定案：删除整棵子树不需要展开——「整个子树」菜单项可用与否
        # 就是 ADF 对子树的表达；L2 行在基线（展开到组件）下全可见，折叠态直接删。
        if not real:
            print("\n(干跑未删；加 --yes 执行删除+保存+Portal 清标记)", flush=True)
            b.close()
            return

        done = []
        failures = 0
        while True:
            cur = l2_rows(page)
            if not cur:
                break
            t = cur[0]["text"]
            print(f"[{len(done)+1}] 删除 {t[:44]}（现存 L2 {len(cur)}）", flush=True)
            time.sleep(0.3)               # 最小间隔防提交失配；其余全靠 wait_until 监控
            try:
                G.delete_node(page, t, "DELALL", level=2, verify_rows=False)
            except G.Guard as e:
                print("!! 删除失败，停手：", e, flush=True)
                break
            if not healthy(page):
                print("!! 页面掉进 error，停手。URL =", page.url, flush=True)
                break
            # 唯一成功判据：目标从树里消失（行数在渲染中间态不可靠，不数数）
            gone = G.wait_until(
                lambda: t not in [x["text"] for x in G.rows_ext(page)], 20, 0.5)
            if not gone:
                failures += 1
                print("!! 目标删除后仍在树上，停手复核", flush=True)
                break
            failures = 0
            done.append(t)
            print(f"   ok  已消失（剩 L2 {len(l2_rows(page))}）", flush=True)

        st = G.state(page)
        print(f"\n已删 {len(done)} 个；当前 {st['rows']} 行 脏={st['dirty']} "
              f"URL_ok={healthy(page)}", flush=True)
        if st["rows"] > 1:
            print("!! 树里还有东西，不保存不清 Portal", flush=True)
            b.close()
            sys.exit(1)
        if not healthy(page):
            b.close()
            sys.exit(1)

        # 只剩根 → 保存落库
        G.safe_click(page, "pt1:pt_ctbToolBarSave::icon", "SAVE_ALL")
        G.settle(page, 0.6, 30)
        tab = G.wait_until(lambda: (lambda t: t if t and "*" not in t else None)(
            page.evaluate("""() => (document.querySelector('a[id*="sdi"].p_AFSelected')||{}).innerText||''""")),
            30, 0.35)
        st = G.state(page)
        print(f"保存后：页签={tab!r} 行={st['rows']} 脏={st['dirty']}", flush=True)
        b.close()

    if tab:
        portal_reset_flags()
        print("全部完成：树只剩根节点，已保存，Portal 已清零", flush=True)
    else:
        print("!! 保存未落地，Portal 未清——请人工确认", flush=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
