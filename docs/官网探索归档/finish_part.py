# -*- coding: utf-8 -*-
"""给已建好的节点补命名并跑完剩余步骤（引用->计算->回填->保存），全程计时。

用法: python finish_part.py --part N0370905 --imds 560971358 --len 0.41
"""
import argparse
import re
import time
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"
PFX = "pt1:dcSearc:sfMdsLU:dcSearP:"
T0 = time.time()
STEPS, _last = [], [time.time()]


def log(*a):
    print(f"[{time.time()-T0:6.1f}s]", *a, flush=True)


def mark(s, note=""):
    now = time.time()
    STEPS.append((s, round(now - _last[0], 2), str(note)[:46]))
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


def state(page):
    return page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
        if (!t) return {n: -1, sel: null};
        const s = t.querySelector('tr.p_AFSelected');
        return {n: t.querySelectorAll('tr[role="treeitem"]').length,
                sel: s ? (s.innerText||'').trim().replace(/\\s+/g,' ') : null}; }""")


def find_row(page, kw, excl=None, tries=15):
    for _ in range(tries):
        r = page.evaluate("""(arg) => { const [kw, ex] = arg;
            const t = document.getElementById('pt1:dcIngr:trStruc'); if (!t) return null;
            const list = [...t.querySelectorAll('tr[role="treeitem"]')]; let hit = null;
            list.forEach(tr => { const s = (tr.innerText||'').trim();
                if (!hit && s.includes(kw) && (!ex || !s.includes(ex))) hit = tr; });
            if (!hit) return null; const b = hit.getBoundingClientRect();
            return {x: b.x + 130, y: b.y + b.height/2, text: (hit.innerText||'').trim()}; }""", [kw, excl])
        if r:
            return r
        time.sleep(0.45)
    return None


def fill(page, eid, val):
    el = page.locator(f'[id="{eid}"]').first
    for delay in (35, 130):
        el.click(force=True)
        page.keyboard.press("Control+a")
        page.keyboard.type(val, delay=delay)
        page.keyboard.press("Tab")
        ok, _ = wait_until(lambda: el.input_value().strip() == val, 5, 0.2)
        if ok:
            return el.input_value()
    return el.input_value()


def menu_pick(page, btn_id, text):
    """Esc 清陈旧菜单 -> 点下拉 -> 等浮层 -> 停 0.45s（ADF 才挂上事件）-> 点 TD。"""
    page.keyboard.press("Escape")
    time.sleep(0.35)
    r = page.evaluate("""(id) => { const e = document.getElementById(id); if (!e) return null;
        const b = e.getBoundingClientRect(); if (b.width < 1) return null;
        return {x: b.x + b.width/2, y: b.y + b.height/2}; }""", btn_id)
    if not r:
        return False
    page.mouse.click(r["x"], r["y"])

    def pos():
        return page.evaluate("""(text) => { const c = document.querySelector('.AFPopupMenuContent');
            if (!c || c.getBoundingClientRect().width < 20) return null;
            for (const e of c.querySelectorAll('td')) {
                if ((e.innerText||'').trim() !== text) continue;
                const b = e.getBoundingClientRect();
                if (b.width < 15 || b.height < 8 || b.height > 40) continue;
                return {x: b.x + b.width/2, y: b.y + b.height/2}; }
            return null; }""", text)

    p, _ = wait_until(pos, 10, 0.2)
    if not p:
        return False
    time.sleep(0.45)          # 关键：等 ADF 绑定菜单项事件
    page.mouse.click(p["x"], p["y"])
    return True


def btn_a(scope, text, wmin=15, wmax=130, only_a=False):
    best = None
    for h in scope.query_selector_all("a, button, td, span"):
        try:
            if (h.inner_text() or "").strip() != text:
                continue
            bx = h.bounding_box()
            cls = h.evaluate("(e) => e.className || ''")
            tag = h.evaluate("(e) => e.tagName")
        except Exception:
            continue
        if not bx or not (wmin < bx["width"] < wmax) or not (6 < bx["height"] < 40):
            continue
        if "ReadOnly" in cls:
            continue
        if only_a and tag != "A":
            continue
        score = (0 if tag == "A" else (1 if tag == "BUTTON" else 2), bx["width"] * bx["height"])
        if best is None or score < best[0]:
            best = (score, h)
    return best[1] if best else None


def popup_frame(page):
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


def visible(scope, sel):
    for h in scope.query_selector_all(sel):
        try:
            bx = h.bounding_box()
        except Exception:
            continue
        if bx and bx["width"] > 1:
            return h
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", required=True)
    ap.add_argument("--imds", required=True)
    ap.add_argument("--len", dest="length", required=True)
    ap.add_argument("--density", default="4.3")
    a = ap.parse_args()
    name = f"{a.part} Wire"

    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(CDP)
        page = [pg for pg in b.contexts[0].pages if "mdsystem" in pg.url][0]
        st = state(page)
        mark("0_接入", f"{st['n']} 节点 sel={st['sel']}")

        # 残留引用弹窗会挡住主页面输入，先取消
        fr0 = popup_frame(page)
        if fr0:
            for h in fr0.query_selector_all("a"):
                try:
                    if (h.inner_text() or "").strip() != "取消":
                        continue
                    bx = h.bounding_box()
                    if bx and bx["width"] > 40:
                        h.click(force=True)
                        break
                except Exception:
                    continue
            wait_until(lambda: not popup_frame(page), 15, 0.3)
            log("已取消残留引用弹窗")

        # 命名 + 零件号
        v1 = fill(page, "pt1:dcIngr:dcDtail:itDescription::content", name)
        v2 = fill(page, "pt1:dcIngr:dcDtail:itPartItemNo::content", a.part)
        mark("1_命名零件号", f"{v1} / {v2}")
        if v2 != a.part:
            log("!! 零件号不对"); b.close(); return

        # 黄球 -> 引用（弹窗已开且含 ID 框则复用）
        SEL_ID = f'[id="{PFX}itModuleId::content"]'

        def ready_frame():
            f = popup_frame(page)
            if not f:
                return None
            return f if visible(f, SEL_ID) else None

        fr = ready_frame()
        if fr:
            mark("2_引用弹窗", "已开，复用")
        else:
            r = find_row(page, a.part, "FLRY")
            if not r:
                log("!! 找不到节点"); b.close(); return
            page.mouse.click(r["x"], r["y"])
            wait_until(lambda: a.part in (state(page)["sel"] or ""), 6, 0.2)
            if not menu_pick(page, "pt1:dcIngr:ctbAddSemiComponent::popEl", "引用"):
                log("!! 黄球下拉失败"); page.screenshot(path="_f_ball.png"); b.close(); return
            fr, dt = wait_until(ready_frame, 40, 0.25)
            mark("2_引用弹窗", f"{dt:.1f}s")
            if not fr:
                page.screenshot(path="_f_pop.png"); b.close(); return

        # 勾选 + ID + 查找
        for eid in ("sbcAcceptedMDSs", "sbcPublishedMDSs"):
            h = visible(fr, f'[id="{PFX}{eid}::content"]')
            if h and not h.is_checked():
                h.click(force=True)
                wait_until(lambda: h.is_checked(), 5, 0.2)
        hid = visible(fr, f'[id="{PFX}itModuleId::content"]')
        hid.click(force=True)
        page.keyboard.press("Control+a")
        page.keyboard.type(a.imds, delay=35)
        page.keyboard.press("Tab")
        wait_until(lambda: hid.input_value().strip() == a.imds, 5, 0.2)
        btn_a(fr, "查找", 15, 80).click(force=True)
        row, dt = wait_until(lambda: next((h for h in fr.query_selector_all("tr")
                                          if a.imds in (h.inner_text() or "") and h.query_selector("td")), None), 30, 0.35)
        mark("3_查找", f"{'命中' if row else '未命中'} {dt:.1f}s")
        if not row:
            page.screenshot(path="_f_search.png"); b.close(); return

        cells = row.query_selector_all("td")
        (cells[2] if len(cells) > 2 else cells[-1]).click(force=True)
        time.sleep(0.35)
        btn_a(fr, "应用", 15, 80).click(force=True)
        wait_until(lambda: not popup_frame(page), 30, 0.3)
        mark("4_应用")

        def child_zero():
            for x in page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
                return [...t.querySelectorAll('tr[role="treeitem"]')].map(tr => { const b = tr.getBoundingClientRect();
                    return {text: (tr.innerText||'').trim().replace(/\\s+/g,' '), x: Math.round(b.x), y: Math.round(b.y), h: Math.round(b.height)}; }); }"""):
                if "FLRY" in x["text"] and x["text"].startswith("0.0g"):
                    return x
            return None
        child, dt = wait_until(child_zero, 20, 0.3)
        mark("5_子节点", child["text"][:32] if child else "无")
        if not child:
            b.close(); return

        # 计算
        page.mouse.click(child["x"] + 130, child["y"] + child["h"] / 2)
        wait_until(lambda: "FLRY" in (state(page)["sel"] or ""), 6, 0.2)
        btn_a(page, "计算", 20, 130).click(force=True)
        inlen, dt = wait_until(lambda: visible(page, '[id="pt1:dcIngr:dc2:it5::content"]'), 15, 0.25)
        mark("6a_计算弹窗", f"{dt:.1f}s")
        if not inlen:
            page.screenshot(path="_f_calc.png"); b.close(); return
        inlen.click(force=True)
        page.keyboard.press("Control+a")
        page.keyboard.type(a.length, delay=40)
        page.keyboard.press("Tab")
        wait_until(lambda: inlen.input_value().strip() == a.length, 5, 0.2)
        page.evaluate("""() => { const s = document.getElementById('pt1:dcIngr:dc2:socDisplaySpecificUnit::content');
            const o = [...s.options].find(x => x.text.trim() === '米');
            s.value = o.value; s.dispatchEvent(new Event('change', {bubbles:true})); }""")
        dbtn = None
        for h in page.query_selector_all('[id*="dialog2"] a'):
            try:
                if (h.inner_text() or "").strip() != "计算":
                    continue
                bx = h.bounding_box()
                if bx and bx["width"] > 40:
                    dbtn = h
                    break
            except Exception:
                continue
        if not dbtn:
            log("!! 没有计算按钮"); b.close(); return
        time.sleep(0.3)
        dbtn.click(force=True)
        wait_until(lambda: not page.evaluate("""() => { const e = document.getElementById('pt1:dcIngr:dc2:it5::content');
            return !!(e && e.getBoundingClientRect().width > 0); }"""), 15, 0.25)
        exp = round(float(a.length) * float(a.density), 4)

        def wok():
            m = (re.search(r"([\d.]+)g", state(page)["sel"] or "") or [None, None])[1]
            return m if m and abs(float(m) - exp) < 0.05 else None
        w, dt = wait_until(wok, 12, 0.3)
        mark("6b_计算", f"{w}g / 期望 {exp}g")
        if not w:
            log("!! 重量不符", state(page)["sel"]); b.close(); return

        # 回填
        pr = find_row(page, a.part, "FLRY")
        page.mouse.click(pr["x"], pr["y"])
        wait_until(lambda: a.part in (state(page)["sel"] or "") and "FLRY" not in (state(page)["sel"] or ""), 8, 0.2)
        q = fill(page, "pt1:dcIngr:dcDtail:insQuantity::content", "1")
        wt = fill(page, "pt1:dcIngr:dcDtail:itWeight::content", w)
        page.evaluate("""() => { const s = document.getElementById('pt1:dcIngr:dcDtail:socPartsMarking::content');
            const o = [...s.options].find(x => x.text.trim().startsWith('不适用'));
            s.value = o.value; s.dispatchEvent(new Event('change', {bubbles:true})); }""")
        time.sleep(0.5)
        mark("7_回填", f"qty={q} w={wt}")
        if q != "1" or wt != w:
            log("!! 回填不过"); b.close(); return

        page.locator('[id="pt1:pt_ctbToolBarSave::icon"]').first.click(force=True)
        tab, dt = wait_until(lambda: (lambda t: t if t and "*" not in t else None)(
            page.evaluate("""() => (document.querySelector('a[id*="sdi"].p_AFSelected')||{}).innerText||''""")), 25, 0.35)
        mark("8_保存", f"{dt:.1f}s tab={tab!r}")

        print("\n=== 耗时表 ===")
        for s, d, n in STEPS:
            print(f"  {s:<14}{d:>7.2f}s  {n}")
        print(f"  合计 {time.time()-T0:.1f}s")
        b.close()


if __name__ == "__main__":
    main()
