# -*- coding: utf-8 -*-
"""mod_create.py —— 新建一个「组件」数据表（整模块），并把流程固化成三步：

  ① 前置检查：在组件查找页按零件号查一遍，**必须查不到**才继续（防重复建模块）。
     查询范围要点：勾「自己的 MDS」「自己的组件单元」，并**取消「有效的 MDS」**
     —— 草稿（0.01 工作副本）不算「有效」，勾着它永远查不到，会误判成「不存在」。
  ② 新建：在组件查找页按 Alt+Shift+1（MDS ▸ New ▸ Datasheet ▸ Component），
     系统立刻生成一个工作副本（版本 0.01），根节点名默认 Component_<id>。
  ③ 填名 + 零件号 → 保存 → 回查找页复核「现在能查到了」，输出 ID/版本。

用法：
  python mod_create.py --part 30G971558AB --name LTGS.TUERSTEUERGER
  python mod_create.py --part 30G971558AB --name LTGS.TUERSTEUERGER --dry   # 只做到新建前
  python mod_create.py --part 30G971558AB --check-only                      # 只查是否存在
"""
import argparse
import sys

from playwright.sync_api import sync_playwright

import run_guarded as G

CDP = "http://localhost:9222"
P = "pt1:dcSear:sfMdsLU:dcSearP:"
PART_EID = P + "itPartNum::content"
NAME_EID = P + "itNodeName::content"
NAME_F = "pt1:dcIngr:dcDtail:itDescription::content"
PART_F = "pt1:dcIngr:dcDtail:itPartItemNo::content"


def on_search_page(page):
    return page.evaluate("""() => { const e = document.getElementById('%s');
        return !!(e && e.getBoundingClientRect().width > 20); }""" % PART_EID)


def goto_search(page):
    """从任何页面回到『组件查找』（只走菜单，不 goto）。已在则不动。"""
    if on_search_page(page):
        return True
    it = G.open_func_menu(page, "MC_菜单", "组件查找")
    guard_msg = "菜单里没有『组件查找』"
    if not it:
        raise SystemExit(guard_msg)
    page.mouse.move(900, 600); G.slp(0.2)
    page.mouse.click(it["x"], it["y"])
    return bool(G.switch_wait(page, "进查找页", lambda: on_search_page(page), 45, 0.35, "MC"))


def set_scope_for_own(page):
    """把查询范围设成「能找到自己的草稿」：
    勾 自己的MDS / 自己的组件单元，取消 已发布 · 已接受 · 已创建 · 有效的MDS。
    最后一项是关键：草稿不是「有效 MDS」，勾着它连自己刚建的都查不到。"""
    want_on = ("sbcOwnMDSs", "sbcMod")
    want_off = ("sbcAcceptedMDSs", "sbcPublishedMDSs", "sbc1", "sbc2", "sbcValidMdss")
    for k in want_on:
        for _ in range(3):
            v = page.evaluate("""(id) => { const e = document.getElementById(id);
                if (!e) return 'missing'; if (e.checked) return true; e.click(); return 'clicked'; }""",
                             P + k + "::content")
            if v is True:
                break
            G.wait_ppr(page, 1.2, 0.22)
    for k in want_off:
        for _ in range(3):
            v = page.evaluate("""(id) => { const e = document.getElementById(id);
                if (!e) return 'missing'; if (!e.checked) return true; e.click(); return 'clicked'; }""",
                             P + k + "::content")
            if v is True:
                break
            G.wait_ppr(page, 1.2, 0.22)
    G.wait_ppr(page, 1.5, 0.25)
    G.settle(page, 0.25, 10)


def search_part(page, part):
    """按零件号查，返回命中的行文本列表（空列表 = 不存在）。"""
    for eid, val in ((NAME_EID, ""), (PART_EID, part)):
        cur = page.evaluate("(i) => { const e = document.getElementById(i); return e ? (e.value || '') : ''; }", eid)
        if cur.strip() != val:
            G.fill_page_field(page, eid, val, "MC_填")
    hit = []
    for i in range(3):
        G._click_text(page, "查找")
        G.settle(page, 0.5, 25)
        hit = page.evaluate("""(p) => [...document.querySelectorAll('tr')]
            .filter(t => t.querySelector('td') && (t.innerText || '').includes(p))
            .map(t => (t.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 120))""", part)
        if hit:
            break
    return hit


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", required=True, help="模块零件号，如 30G971558AB")
    ap.add_argument("--name", help="模块命名（根节点名），如 LTGS.TUERSTEUERGER")
    ap.add_argument("--dry", action="store_true", help="只查存在性并停手，不新建")
    ap.add_argument("--check-only", action="store_true", help="只做存在性检查")
    a = ap.parse_args()

    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(CDP)
        page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
        G.install_watch(page); G.CUR["m"] = "MC"

        # ---- ① 前置检查 ----
        if not goto_search(page):
            raise SystemExit("进不了组件查找页")
        set_scope_for_own(page)
        hit = search_part(page, a.part)
        if hit:
            print("已存在，停止新建：")
            for h in hit[:5]:
                print("   ", h)
            b.close()
            sys.exit(2)
        print(f"检查通过：{a.part} 在「自己的MDS/组件单元」范围内查不到")
        if a.dry or a.check_only:
            b.close()
            sys.exit(0)

        # ---- ② 新建工作副本（Alt+Shift+1） ----
        if not a.name:
            raise SystemExit("新建需要 --name")
        G.kill_glass(page, "MC_建")
        page.keyboard.press("Escape"); G.slp(0.3)
        page.keyboard.press("Alt+Shift+1")
        ok = G.switch_wait(page, "出现新组件编辑器",
                           lambda: page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
                               const e = document.getElementById('pt1:dcIngr:dcDtail:itDescription::content');
                               return !!(t && e && e.getBoundingClientRect().width > 40); }"""),
                           45, 0.35, "MC_建")
        if not ok:
            raise SystemExit("Alt+Shift+1 没开出新组件")
        st = G.state(page)
        print(f"已新建工作副本，初始名 {st['name']!r}")

        # ---- ③ 填名 + 零件号 → 保存 ----
        if not G.fill_committed(page, NAME_F, a.name, "MC_命名"):
            raise SystemExit("命名没填进去")
        if not G.fill_committed(page, PART_F, a.part, "MC_零件号"):
            raise SystemExit("零件号没填进去")
        st = G.state(page)
        if st["name"] != a.name or st["part"] != a.part:
            raise SystemExit(f"字段核对不符（{st['name']!r}/{st['part']!r}），不保存")
        G.safe_click(page, "pt1:pt_ctbToolBarSave::icon", "MC_保存")
        G.settle(page, 0.5, 25)
        G.switch_wait(page, "保存落地", lambda: (lambda t: t if t and "*" not in t else None)(
            page.evaluate("""() => (document.querySelector('a[id*="sdi"].p_AFSelected')||{}).innerText||''""")),
            30, 0.25, "MC_保存")

        # ---- ④ 复核：回查找页必须能查到 ----
        if not goto_search(page):
            raise SystemExit("复核时进不了查找页")
        set_scope_for_own(page)
        hit = search_part(page, a.part)
        if not hit:
            raise SystemExit("保存后仍查不到，需要人工确认")
        print("创建成功：")
        for h in hit[:3]:
            print("   ", h)
        b.close()


if __name__ == "__main__":
    main()
