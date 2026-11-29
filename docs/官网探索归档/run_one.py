# -*- coding: utf-8 -*-
"""按长度零件 —— 单件全流程执行 + 逐步计时（一次 CDP 连接跑完）

用法: python run_one.py --part N0370951 --imds 561000510 --len 2.175
"""
import argparse
import json
import re
import time
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"
PFX = "pt1:dcSearc:sfMdsLU:dcSearP:"
T0 = time.time()
STEPS = []
_last = [T0]


def log(*a):
    print(f"[{time.time()-T0:6.1f}s]", *a, flush=True)


def mark(step, note=""):
    now = time.time()
    STEPS.append({"step": step, "dur": round(now - _last[0], 2), "note": str(note)[:60]})
    log(f"✓ {step}  {now-_last[0]:.2f}s  {note}")
    _last[0] = now


def wait_until(fn, timeout=30.0, interval=0.3):
    t = time.time()
    while time.time() - t < timeout:
        try:
            v = fn()
        except Exception:
            v = None
        if v:
            return v, time.time() - t
        time.sleep(interval)
    return None, time.time() - t


def find_text(scope, text, wmin=15, wmax=90, hmax=40):
    """按文本取面积最小的可见元素句柄。"""
    best = None
    for h in scope.query_selector_all("a, td, button, span"):
        try:
            if (h.inner_text() or "").strip() != text:
                continue
            bx = h.bounding_box()
        except Exception:
            continue
        if not bx or not (wmin < bx["width"] < wmax) or not (6 < bx["height"] < hmax):
            continue
        area = bx["width"] * bx["height"]
        if best is None or area < best[0]:
            best = (area, h)
    return best[1] if best else None


def vis(scope, sel):
    for h in scope.query_selector_all(sel):
        try:
            bx = h.bounding_box()
        except Exception:
            continue
        if bx and bx["width"] > 1:
            return h
    return None


def open_popup(page, btn_id, item_text, timeout=12):
    """点带下拉的工具栏按钮，等 .AFPopupMenuContent 出现，再点菜单项。返回 (ok, item矩形)。"""
    r = page.evaluate("""(id) => { const e = document.getElementById(id); if (!e) return null;
        const b = e.getBoundingClientRect(); if (b.width < 1) return null;
        return {x: b.x + b.width/2, y: b.y + b.height/2}; }""", btn_id)
    if not r:
        return False, None
    page.mouse.click(r["x"], r["y"])

    def menu_item():
        return page.evaluate("""(text) => {
            const c = document.querySelector('.AFPopupMenuContent');
            if (!c || c.getBoundingClientRect().width < 20) return null;
            for (const e of c.querySelectorAll('td,a,div,span')) {
                if ((e.innerText||'').trim() !== text) continue;
                const b = e.getBoundingClientRect();
                if (b.width < 15 || b.height < 8) continue;
                return {x: b.x + b.width/2, y: b.y + b.height/2};
            }
            return null; }""", item_text)

    pos, dt = wait_until(menu_item, timeout, 0.25)
    if not pos:
        return False, None
    return True, pos


def tree_rows(page):
    return page.evaluate("""() => {
        const t = document.getElementById('pt1:dcIngr:trStruc');
        if (!t) return [];
        return [...t.querySelectorAll('tr[role="treeitem"]')].map((tr, i) => {
            const r = tr.getBoundingClientRect();
            return {i, text: (tr.innerText||'').trim().replace(/\\s+/g,' '),
                    x: Math.round(r.x), y: Math.round(r.y), h: Math.round(r.height)}; }); }""")


def click_row(page, kw, exclude=None):
    r = page.evaluate("""(arg) => {
        const [kw, ex] = arg;
        const t = document.getElementById('pt1:dcIngr:trStruc');
        let hit = null;
        t.querySelectorAll('tr[role="treeitem"]').forEach(tr => {
            const s = (tr.innerText||'').trim();
            if (!hit && s.includes(kw) && (!ex || !s.includes(ex))) hit = tr; });
        if (!hit) return null;
        const b = hit.getBoundingClientRect();
        return {x: b.x + 130, y: b.y + b.height/2}; }""", [kw, exclude])
    if not r:
        return False
    page.mouse.click(r["x"], r["y"])
    return True


def sel_text(page):
    return page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
        const s = t.querySelector('tr.p_AFSelected');
        return s ? (s.innerText||'').trim().replace(/\\s+/g,' ') : null; }""")


def fill(page, eid, val, settle=0.6):
    el = page.locator(f'[id="{eid}"]').first
    el.click(force=True)
    page.keyboard.press("Control+a")
    page.keyboard.type(val, delay=35)
    page.keyboard.press("Tab")
    got, _ = wait_until(lambda: el.input_value() == val, 6, 0.2)
    time.sleep(settle)
    return el.input_value()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", required=True)
    ap.add_argument("--imds", required=True)
    ap.add_argument("--len", dest="length", required=True)
    a = ap.parse_args()
    name = f"{a.part} Wire"

    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(CDP)
        page = [pg for pg in b.contexts[0].pages if "mdsystem" in pg.url][0]
        if "faces/login" in page.url:
            log("!! 登录页"); b.close(); return
        rows = tree_rows(page)
        mark("0_接入", f"{len(rows)} 节点")
        page.keyboard.press("Escape")  # 收掉可能残留的下拉浮层
        if any(a.part in r["text"] for r in rows):
            log(f"!! 树里已有 {a.part}，停止"); b.close(); return

        # 1) 选根节点 -> 红块 -> 节点
        page.mouse.click(rows[0]["x"] + 130, rows[0]["y"] + rows[0]["h"] / 2)
        wait_until(lambda: "TUERSTEUERGER" in (sel_text(page) or ""), 8, 0.2)
        mark("1a_选根节点", sel_text(page))
        okmenu, pos = open_popup(page, "pt1:dcIngr:ctbAddComponent::popEl", "节点")
        if not okmenu:
            log("!! 红块下拉没出现"); page.screenshot(path="_fail_menu.png"); b.close(); return
        page.mouse.click(pos["x"], pos["y"])
        got, dt = wait_until(lambda: len(tree_rows(page)) > len(rows), 25, 0.25)
        mark("1b_建节点", f"{len(rows)} -> {len(tree_rows(page))}")
        if not got:
            log("!! 节点未增加"); b.close(); return

        # 2) 命名 + 零件号
        log("命名:", fill(page, "pt1:dcIngr:dcDtail:itDescription::content", name))
        log("零件号:", fill(page, "pt1:dcIngr:dcDtail:itPartItemNo::content", a.part))
        mark("2_填命名", name)

        # 3) 黄球 -> 引用弹窗（主按钮直接开弹窗）
        if not click_row(page, a.part, "FLRY"):
            log("!! 找不到新节点"); b.close(); return
        wait_until(lambda: a.part in (sel_text(page) or "") and "FLRY" not in (sel_text(page) or ""), 8, 0.2)
        vis(page, '[id="pt1:dcIngr:ctbAddSemiComponent::icon"]').click(force=True)

        def popup_frame():
            return next((f for f in page.frames
                         if "lookupDatasheet" in (f.url or "")
                         and "Rich-Message" not in (f.url or "")
                         and f.evaluate("() => window.innerWidth") > 200), None)

        fr, dt = wait_until(popup_frame, 12, 0.3)
        if not fr:  # 兜底：主按钮没开弹窗就走下拉菜单「引用」
            log("  主按钮未开弹窗，改走下拉「引用」")
            okmenu, pos = open_popup(page, "pt1:dcIngr:ctbAddSemiComponent::popEl", "引用")
            if okmenu:
                page.mouse.click(pos["x"], pos["y"])
                fr, dt = wait_until(popup_frame, 20, 0.3)
        mark("3_开引用弹窗", f"等待 {dt:.1f}s")
        if not fr:
            log("!! 弹窗未出现"); b.close(); return

        # 4) 勾选 + ID + 查找
        for eid, lb in [("sbcAcceptedMDSs", "已接受"), ("sbcPublishedMDSs", "已发布")]:
            h = vis(fr, f'[id="{PFX}{eid}::content"]')
            if h and not h.is_checked():
                h.click(force=True)
                wait_until(lambda: h.is_checked(), 6, 0.2)
        hid = vis(fr, f'[id="{PFX}itModuleId::content"]')
        hid.click(force=True)
        page.keyboard.press("Control+a")
        page.keyboard.type(a.imds, delay=35)
        page.keyboard.press("Tab")
        wait_until(lambda: hid.input_value().strip() == a.imds, 6, 0.2)
        mark("4a_勾选填号", hid.input_value())

        sb, _ = wait_until(lambda: find_text(fr, "查找"), 8, 0.25)
        if not sb:
            log("!! 弹窗内没有查找"); b.close(); return
        sb.click(force=True)
        hitrow, dt = wait_until(lambda: next((h for h in fr.query_selector_all("tr")
                                             if a.imds in (h.inner_text() or "") and h.query_selector("td")), None),
                                30, 0.4)
        mark("4b_查找", f"命中 {'是' if hitrow else '否'} / 等待 {dt:.1f}s")
        if not hitrow:
            log("!! 没查到", a.imds); b.close(); return

        # 5) 选行 -> 应用
        cells = hitrow.query_selector_all("td")
        (cells[2] if len(cells) > 2 else cells[-1]).click(force=True)
        time.sleep(0.8)
        ab, _ = wait_until(lambda: find_text(fr, "应用"), 8, 0.25)
        if not ab:
            log("!! 没有应用按钮"); b.close(); return
        ab.click(force=True)
        gone, dt = wait_until(lambda: not page.evaluate("""() => [...document.querySelectorAll('iframe')]
            .some(f => (f.src||'').includes('lookupDatasheet') && f.getBoundingClientRect().width > 200)"""), 30, 0.3)
        mark("5_应用", f"关窗 {'是' if gone else '否'} / {dt:.1f}s")

        child, dt = wait_until(lambda: next((r for r in tree_rows(page)
                                             if "FLRY" in r["text"] and r["text"].startswith("0.0g")), None), 15, 0.3)
        mark("5b_子节点出现", child["text"][:40] if child else "无")
        if not child:
            b.close(); return

        # 6) 计算器
        page.mouse.click(child["x"] + 130, child["y"] + child["h"] / 2)
        wait_until(lambda: "FLRY" in (sel_text(page) or ""), 8, 0.2)
        entry, _ = wait_until(lambda: find_text(page, "计算", 10, 160, 40), 10, 0.25)
        if not entry:
            log("!! 没有计算入口"); b.close(); return
        entry.click(force=True)
        inlen, dt = wait_until(lambda: vis(page, '[id="pt1:dcIngr:dc2:it5::content"]'), 15, 0.25)
        mark("6a_开计算弹窗", f"{dt:.1f}s")
        if not inlen:
            log("!! 计算弹窗没出现"); page.screenshot(path="_fail_calc.png"); b.close(); return
        inlen.click(force=True)
        page.keyboard.press("Control+a")
        page.keyboard.type(a.length, delay=45)
        page.keyboard.press("Tab")
        wait_until(lambda: inlen.input_value().strip() == a.length, 6, 0.2)
        page.evaluate("""() => { const s = document.getElementById('pt1:dcIngr:dc2:socDisplaySpecificUnit::content');
            const o = [...s.options].find(x => x.text.trim() === '米');
            s.value = o.value; s.dispatchEvent(new Event('change', {bubbles:true})); }""")
        time.sleep(0.5)
        dbtn = None
        for h in page.query_selector_all("a, td, span"):
            try:
                if (h.inner_text() or "").strip() != "计算":
                    continue
                if not h.evaluate("(e) => !!e.closest('[id*=\"dialog2\"]')"):
                    continue
                if h.bounding_box() and h.bounding_box()["width"] > 10:
                    dbtn = h
                    break
            except Exception:
                continue
        if not dbtn:
            log("!! 弹窗内没有计算"); b.close(); return
        dbtn.click(force=True)
        wait_until(lambda: not vis(page, '[id="pt1:dcIngr:dc2:it5::content"]'), 20, 0.3)
        wtxt, dt = wait_until(lambda: (re.search(r"([\d.]+)g", sel_text(page) or "") or [None, None])[1], 10, 0.3)
        mark("6b_计算完成", f"{dt:.1f}s -> {wtxt} g")
        if not wtxt:
            log("!! 没算出重量", sel_text(page)); b.close(); return

        # 7) 父节点回填 + 保存
        if not click_row(page, a.part, "FLRY"):
            log("!! 找不到父节点"); b.close(); return
        wait_until(lambda: a.part in (sel_text(page) or "") and "FLRY" not in (sel_text(page) or ""), 8, 0.2)
        fill(page, "pt1:dcIngr:dcDtail:insQuantity::content", "1")
        fill(page, "pt1:dcIngr:dcDtail:itWeight::content", wtxt)
        page.evaluate("""() => { const s = document.getElementById('pt1:dcIngr:dcDtail:socPartsMarking::content');
            const o = [...s.options].find(x => x.text.trim().startsWith('不适用'));
            s.value = o.value; s.dispatchEvent(new Event('change', {bubbles:true})); }""")
        time.sleep(0.8)
        st = page.evaluate("""() => { const g = id => { const e = document.getElementById(id); return e ? e.value : null; };
            const s = document.getElementById('pt1:dcIngr:dcDtail:socPartsMarking::content');
            return {qty: g('pt1:dcIngr:dcDtail:insQuantity::content'),
                    weight: g('pt1:dcIngr:dcDtail:itWeight::content'),
                    marking: (s.selectedOptions[0]||{}).text}; }""")
        mark("7_回填", json.dumps(st, ensure_ascii=False)[:60])
        if st["qty"] != "1" or not st["weight"]:
            log("!! 校验不过，不保存"); b.close(); return

        vis(page, '[id="pt1:pt_ctbToolBarSave::icon"]').click(force=True)
        tab, dt = wait_until(lambda: (lambda t: t if "*" not in t else None)(
            page.evaluate("() => (document.querySelector('a[id*=\"sdi\"].p_AFSelected')||{}).innerText||''")), 25, 0.4)
        mark("8_保存", f"{dt:.1f}s tab={tab!r}")

        print("\n=== 耗时表 ===")
        for s in STEPS:
            print(f"  {s['step']:<16} {s['dur']:>6.2f}s   {s['note']}")
        print(f"  总计: {time.time()-T0:.1f}s")
        b.close()


if __name__ == "__main__":
    main()
