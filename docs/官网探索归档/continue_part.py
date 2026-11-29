# -*- coding: utf-8 -*-
"""从"已建好并命名好的节点"继续：引用 -> 计算 -> 回填 -> 保存，全程计时。"""
import re
import sys
import time
from playwright.sync_api import sync_playwright

IMDS = sys.argv[1] if len(sys.argv) > 1 else "561000510"
LEN = sys.argv[2] if len(sys.argv) > 2 else "2.175"
PART = sys.argv[3] if len(sys.argv) > 3 else "N0370951"
PFX = "pt1:dcSearc:sfMdsLU:dcSearP:"
T0 = time.time()
STEPS, _last = [], [T0]


def log(*a):
    print(f"[{time.time()-T0:6.1f}s]", *a, flush=True)


def mark(s, note=""):
    now = time.time()
    STEPS.append((s, round(now - _last[0], 2), str(note)[:50]))
    log(f"✓ {s}  {now-_last[0]:.2f}s  {note}")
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


def sel_text(page):
    return page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
        const s = t.querySelector('tr.p_AFSelected');
        return s ? (s.innerText||'').trim().replace(/\\s+/g,' ') : null; }""")


def click_row(page, kw, excl=None):
    r = page.evaluate("""(arg) => { const [kw,ex]=arg;
        const t=document.getElementById('pt1:dcIngr:trStruc'); let hit=null;
        t.querySelectorAll('tr[role="treeitem"]').forEach(tr=>{ const s=(tr.innerText||'').trim();
            if(!hit && s.includes(kw) && (!ex || !s.includes(ex))) hit=tr; });
        if(!hit) return null; const b=hit.getBoundingClientRect();
        return {x:b.x+130, y:b.y+b.height/2}; }""", [kw, excl])
    if not r:
        return False
    page.mouse.click(r["x"], r["y"])
    return True


def fill(page, eid, val):
    """填入并校验，失败则慢速重试（ADF 首字符会被吞）。"""
    el = page.locator(f'[id="{eid}"]').first
    for delay in (35, 140):
        el.click(force=True)
        page.keyboard.press("Control+a")
        page.keyboard.type(val, delay=delay)
        page.keyboard.press("Tab")
        ok, _ = wait_until(lambda: el.input_value().strip() == val, 5, 0.2)
        if ok:
            time.sleep(0.4)
            return el.input_value()
    return el.input_value()


def find_text(scope, text, wmin=15, wmax=95):
    best = None
    for h in scope.query_selector_all("a, td, button, span"):
        try:
            if (h.inner_text() or "").strip() != text:
                continue
            bx = h.bounding_box()
        except Exception:
            continue
        if not bx or not (wmin < bx["width"] < wmax) or not (6 < bx["height"] < 40):
            continue
        a = bx["width"] * bx["height"]
        if best is None or a < best[0]:
            best = (a, h)
    return best[1] if best else None


def popup_frame(page):
    """按可见 iframe 元素取 content_frame，比扫 page.frames 靠得住。"""
    for el in page.query_selector_all('iframe[src*="lookupDatasheet"]'):
        try:
            bx = el.bounding_box()
            if not bx or bx["width"] < 200:
                continue
            fr = el.content_frame()
            if fr:
                return fr
        except Exception:
            continue
    return None


with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://localhost:9222")
    page = [pg for pg in b.contexts[0].pages if "mdsystem" in pg.url][0]
    mark("0_接入", sel_text(page))

    # 3) 黄球 -> 下拉 -> 引用（弹窗已开则跳过）
    def menu_pos():
        return page.evaluate("""(text) => { const c=document.querySelector('.AFPopupMenuContent');
            if(!c || c.getBoundingClientRect().width < 20) return null;
            for (const e of c.querySelectorAll('td,a,div,span')) {
                if ((e.innerText||'').trim() !== text) continue;
                const b=e.getBoundingClientRect();
                if (b.width < 15 || b.height < 8 || b.height > 40) continue;
                return {x:b.x+b.width/2, y:b.y+b.height/2}; }
            return null; }""", "引用")

    fr = popup_frame(page)
    if fr:
        mark("3_引用弹窗已开", "跳过打开")
    else:
        if not menu_pos():  # 菜单没开才点下拉
            r = page.evaluate("""() => { const e=document.getElementById('pt1:dcIngr:ctbAddSemiComponent::popEl');
                const b=e.getBoundingClientRect(); return {x:b.x+b.width/2, y:b.y+b.height/2}; }""")
            page.mouse.click(r["x"], r["y"])
        pos, dt = wait_until(menu_pos, 12, 0.25)
        if not pos:
            log("!! 黄球下拉没出现"); page.screenshot(path="_fail_ball.png"); b.close(); sys.exit()
        page.mouse.click(pos["x"], pos["y"])
        mark("3a_点引用", f"菜单 {dt:.1f}s")
        fr, dt = wait_until(lambda: popup_frame(page), 60, 0.4)
        mark("3b_开引用弹窗", f"{dt:.1f}s")
        if not fr:
            log("!! 弹窗未出现"); page.screenshot(path="_fail_pop.png"); b.close(); sys.exit()

    # 4) 勾选 + 填号 + 查找
    for eid, lb in [("sbcAcceptedMDSs", "已接受"), ("sbcPublishedMDSs", "已发布")]:
        h = None
        for x in fr.query_selector_all(f'[id="{PFX}{eid}::content"]'):
            if x.bounding_box() and x.bounding_box()["width"] > 1:
                h = x
        if h and not h.is_checked():
            h.click(force=True)
            wait_until(lambda: h.is_checked(), 6, 0.2)
        log(f"  {lb}: {h.is_checked() if h else '未找到'}")
    hid = None
    for x in fr.query_selector_all(f'[id="{PFX}itModuleId::content"]'):
        if x.bounding_box() and x.bounding_box()["width"] > 1:
            hid = x
    hid.click(force=True)
    page.keyboard.press("Control+a")
    page.keyboard.type(IMDS, delay=40)
    page.keyboard.press("Tab")
    wait_until(lambda: hid.input_value().strip() == IMDS, 6, 0.2)
    mark("4a_勾选填号", hid.input_value())

    sb = find_text(fr, "查找")
    sb.click(force=True)
    row, dt = wait_until(lambda: next((h for h in fr.query_selector_all("tr")
                                       if IMDS in (h.inner_text() or "") and h.query_selector("td")), None), 35, 0.4)
    mark("4b_查找", f"{'命中' if row else '未命中'} {dt:.1f}s")
    if not row:
        log("!! 没查到"); page.screenshot(path="_fail_search.png"); b.close(); sys.exit()
    log("  行:", (row.inner_text() or "").replace("\n", " ")[:90])

    # 5) 选行 + 应用
    cells = row.query_selector_all("td")
    (cells[2] if len(cells) > 2 else cells[-1]).click(force=True)
    time.sleep(0.6)
    ab = find_text(fr, "应用")
    ab.click(force=True)
    gone, dt = wait_until(lambda: not popup_frame(page), 30, 0.3)
    mark("5_应用", f"关窗{gone} {dt:.1f}s")

    child, dt = wait_until(lambda: next((x for x in page.evaluate("""() => {
            const t=document.getElementById('pt1:dcIngr:trStruc');
            return [...t.querySelectorAll('tr[role="treeitem"]')].map(tr=>{
                const b=tr.getBoundingClientRect();
                return {text:(tr.innerText||'').trim().replace(/\\s+/g,' '), x:Math.round(b.x), y:Math.round(b.y), h:Math.round(b.height)};});}""")
        if "FLRY" in x["text"] and x["text"].startswith("0.0g")), None), 15, 0.3)
    mark("5b_子节点", child["text"][:35] if child else "无")
    if not child:
        b.close(); sys.exit()

    # 6) 计算器
    page.mouse.click(child["x"] + 130, child["y"] + child["h"] / 2)
    wait_until(lambda: "FLRY" in (sel_text(page) or ""), 8, 0.2)
    entry = find_text(page, "计算", 10, 160)
    entry.click(force=True)
    inlen, dt = wait_until(lambda: next((h for h in page.query_selector_all('[id="pt1:dcIngr:dc2:it5::content"]')
                                         if h.bounding_box() and h.bounding_box()["width"] > 1), None), 15, 0.25)
    mark("6a_计算弹窗", f"{dt:.1f}s")
    if not inlen:
        log("!! 计算弹窗没出"); page.screenshot(path="_fail_calc.png"); b.close(); sys.exit()
    inlen.click(force=True)
    page.keyboard.press("Control+a")
    page.keyboard.type(LEN, delay=45)
    page.keyboard.press("Tab")
    wait_until(lambda: inlen.input_value().strip() == LEN, 5, 0.2)
    page.evaluate("""() => { const s=document.getElementById('pt1:dcIngr:dc2:socDisplaySpecificUnit::content');
        const o=[...s.options].find(x=>x.text.trim()==='米'); s.value=o.value; s.dispatchEvent(new Event('change',{bubbles:true})); }""")
    time.sleep(0.4)
    dbtn = None
    for h in page.query_selector_all("a, td, span"):
        try:
            if (h.inner_text() or "").strip() != "计算":
                continue
            if not h.evaluate("(e)=>!!e.closest('[id*=\"dialog2\"]')"):
                continue
            if h.bounding_box() and h.bounding_box()["width"] > 10:
                dbtn = h
                break
        except Exception:
            continue
    dbtn.click(force=True)
    wait_until(lambda: not page.evaluate("""() => { const e=document.getElementById('pt1:dcIngr:dc2:it5::content');
        return !!(e && e.getBoundingClientRect().width > 0); }"""), 20, 0.3)
    exp = float(LEN) * 4.3
    def _w():
        m = (re.search(r"([\d.]+)g", sel_text(page) or "") or [None, None])[1]
        return m if m and abs(float(m) - exp) < 0.05 else None
    w, dt = wait_until(_w, 12, 0.3)
    mark("6b_计算", f"{dt:.1f}s -> {w}g")
    if not w:
        b.close(); sys.exit()

    # 7) 父节点回填
    click_row(page, PART, "FLRY")
    wait_until(lambda: PART in (sel_text(page) or "") and "FLRY" not in (sel_text(page) or ""), 8, 0.2)
    q = fill(page, "pt1:dcIngr:dcDtail:insQuantity::content", "1")
    wt = fill(page, "pt1:dcIngr:dcDtail:itWeight::content", w)
    page.evaluate("""() => { const s=document.getElementById('pt1:dcIngr:dcDtail:socPartsMarking::content');
        const o=[...s.options].find(x=>x.text.trim().startsWith('不适用'));
        s.value=o.value; s.dispatchEvent(new Event('change',{bubbles:true})); }""")
    time.sleep(0.8)
    st = page.evaluate("""() => { const g=id=>{const e=document.getElementById(id);return e?e.value:null;};
        const s=document.getElementById('pt1:dcIngr:dcDtail:socPartsMarking::content');
        return {qty:g('pt1:dcIngr:dcDtail:insQuantity::content'), weight:g('pt1:dcIngr:dcDtail:itWeight::content'),
                marking:(s.selectedOptions[0]||{}).text, node: (document.querySelector('#pt1\\\\:dcIngr\\\\:trStruc tr.p_AFSelected')||{}).innerText}; }""")
    mark("7_回填", f"qty={st['qty']} w={st['weight']} {st['marking']}")
    if st["qty"] != "1" or not st["weight"]:
        log("!! 校验不过，不保存"); b.close(); sys.exit()

    # 8) 保存
    page.locator('[id="pt1:pt_ctbToolBarSave::icon"]').first.click(force=True)
    tab, dt = wait_until(lambda: (lambda t: t if "*" not in t else None)(
        page.evaluate("() => (document.querySelector('a[id*=\"sdi\"].p_AFSelected')||{}).innerText||''")), 30, 0.4)
    mark("8_保存", f"{dt:.1f}s tab={tab!r}")

    print("\n=== 耗时表 ===")
    for s, d, n in STEPS:
        print(f"  {s:<14} {d:>6.2f}s  {n}")
    print(f"  总计 {time.time()-T0:.1f}s")
    page.screenshot(path="_done951.png")
    b.close()
