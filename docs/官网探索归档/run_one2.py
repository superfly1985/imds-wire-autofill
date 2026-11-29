# -*- coding: utf-8 -*-
"""按长度零件 —— 单件全流程 v2（优化版，一条连接，全程轮询无固定长 sleep）

相对 v1 的修正：
  1. 弹窗帧改用 iframe 元素 + content_frame()，不再扫 page.frames 取 innerWidth（省 45s 空等）
  2. 黄球必须先开下拉再点「引用」（v1 以为主按钮直开弹窗，白等 45s）
  3. 按文本找按钮：优先 A 标签、排除只读标签 .p_AFReadOnly（v1 点到了同名只读「计算」）
  4. 输入框填完必校验，失败慢速重试（ADF 会吞首字符，"N0370951"→"0370951"）
  5. 计算后要求重量 > 0 且与 密度×长度 吻合，不再把旧值 0.0 当结果
  6. 每步计时，结束时打印耗时表

用法: python run_one2.py --part N0370977 --imds 561151083 --len 6.7086 [--density 4.3]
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
    STEPS.append((s, round(now - _last[0], 2), str(note)[:48]))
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


# ---------- 主页面基本操作 ----------

def sel_text(page):
    return page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
        const s = t.querySelector('tr.p_AFSelected');
        return s ? (s.innerText||'').trim().replace(/\\s+/g,' ') : null; }""")


def rows(page):
    return page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
        if (!t) return [];
        return [...t.querySelectorAll('tr[role="treeitem"]')].map(tr => {
            const b = tr.getBoundingClientRect();
            return {text: (tr.innerText||'').trim().replace(/\\s+/g,' '),
                    x: Math.round(b.x), y: Math.round(b.y), h: Math.round(b.height)}; }); }""")


def node_count(page):
    return page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
        return t ? t.querySelectorAll('tr[role="treeitem"]').length : 0; }""")


def click_row(page, kw, excl=None):
    r = page.evaluate("""(arg) => { const [kw, ex] = arg;
        const t = document.getElementById('pt1:dcIngr:trStruc'); let hit = null;
        t.querySelectorAll('tr[role="treeitem"]').forEach(tr => { const s = (tr.innerText||'').trim();
            if (!hit && s.includes(kw) && (!ex || !s.includes(ex))) hit = tr; });
        if (!hit) return null; const b = hit.getBoundingClientRect();
        return {x: b.x + 130, y: b.y + b.height/2}; }""", [kw, excl])
    if not r:
        return False
    page.mouse.click(r["x"], r["y"])
    return True


def rect_of(page, eid):
    return page.evaluate("""(id) => { const e = document.getElementById(id); if (!e) return null;
        const b = e.getBoundingClientRect(); if (b.width < 1) return null;
        return {x: b.x + b.width/2, y: b.y + b.height/2}; }""", eid)


def fill(page, eid, val):
    """填入并校验；ADF 会吞首字符，失败用更慢的按键重试。"""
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


def menu_click(page, btn_id, text):
    """点工具栏下拉按钮 -> 等浮层 -> 点菜单项。返回是否成功。"""
    def pos():
        return page.evaluate("""(text) => { const c = document.querySelector('.AFPopupMenuContent');
            if (!c || c.getBoundingClientRect().width < 20) return null;
            for (const e of c.querySelectorAll('a,td,div,span')) {
                if ((e.innerText||'').trim() !== text) continue;
                const b = e.getBoundingClientRect();
                if (b.width < 15 || b.height < 8 || b.height > 40) continue;
                return {x: b.x + b.width/2, y: b.y + b.height/2}; }
            return null; }""", text)
    if not pos():
        r = rect_of(page, btn_id)
        if not r:
            return False
        page.mouse.click(r["x"], r["y"])
    p, _ = wait_until(pos, 10, 0.25)
    if not p:
        return False
    page.mouse.click(p["x"], p["y"])
    return True


def btn_text(scope, text, need_a=True, wmin=15, wmax=95):
    """按文本找按钮：优先 A 标签，排除只读标签。"""
    best = None
    for h in scope.query_selector_all("a, button, td, span"):
        try:
            if (h.inner_text() or "").strip() != text:
                continue
            bx = h.bounding_box()
            cls = h.evaluate("(e) => e.className || ''")
        except Exception:
            continue
        if not bx or not (wmin < bx["width"] < wmax) or not (6 < bx["height"] < 40):
            continue
        if "p_AFReadOnly" in cls or "AFReadOnly" in cls:
            continue
        tag = h.evaluate("(e) => e.tagName")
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
    ap.add_argument("--expand", action="store_true", help="树太短时先展开组件")
    a = ap.parse_args()
    name = f"{a.part} Wire"

    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(CDP)
        page = [pg for pg in b.contexts[0].pages if "mdsystem" in pg.url][0]
        if "faces/login" in page.url:
            log("!! 登录页"); b.close(); return
        page.keyboard.press("Escape")
        n0 = node_count(page)
        mark("0_接入", f"{n0} 节点")
        if any(a.part in r["text"] for r in rows(page)):
            log(f"!! 树里已有 {a.part}"); b.close(); return

        # 0b) 树太短先展开（保存后页面会折叠）
        if n0 < 5 and a.expand:
            if menu_click(page, "pt1:dcIngr:ctbExpandAll::popEl", "仅展开组件"):
                wait_until(lambda: node_count(page) > n0, 15, 0.3)
                mark("0b_展开", f"{n0} -> {node_count(page)}")

        # 1) 选根 -> 红块 -> 节点
        first = rows(page)[0]
        page.mouse.click(first["x"] + 130, first["y"] + first["h"] / 2)
        wait_until(lambda: sel_text(page), 6, 0.2)
        if not menu_click(page, "pt1:dcIngr:ctbAddComponent::popEl", "节点"):
            log("!! 红块下拉失败"); page.screenshot(path="_f_menu.png"); b.close(); return
        got, dt = wait_until(lambda: node_count(page) > n0, 25, 0.25)
        mark("1_建节点", f"{n0} -> {node_count(page)} {dt:.1f}s")
        if not got:
            log("!! 节点没增加"); b.close(); return

        # 2) 命名 + 零件号
        v1 = fill(page, "pt1:dcIngr:dcDtail:itDescription::content", name)
        v2 = fill(page, "pt1:dcIngr:dcDtail:itPartItemNo::content", a.part)
        mark("2_命名零件号", f"{v1} / {v2}")
        if v2 != a.part:
            log("!! 零件号没填对，停止"); b.close(); return

        # 3) 黄球 -> 下拉 -> 引用
        if not click_row(page, a.part, "FLRY"):
            log("!! 找不到新节点"); b.close(); return
        wait_until(lambda: a.part in (sel_text(page) or "") and "FLRY" not in (sel_text(page) or ""), 6, 0.2)
        if not menu_click(page, "pt1:dcIngr:ctbAddSemiComponent::popEl", "引用"):
            log("!! 黄球下拉失败"); page.screenshot(path="_f_ball.png"); b.close(); return
        fr, dt = wait_until(lambda: popup_frame(page), 40, 0.3)
        mark("3_引用弹窗", f"{dt:.1f}s")
        if not fr:
            log("!! 弹窗没出现"); page.screenshot(path="_f_pop.png"); b.close(); return

        # 4) 勾选 + 填号 + 查找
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
        sb = btn_text(fr, "查找", wmin=15, wmax=80)
        sb.click(force=True)
        row, dt = wait_until(lambda: next((h for h in fr.query_selector_all("tr")
                                          if a.imds in (h.inner_text() or "") and h.query_selector("td")), None), 30, 0.35)
        mark("4_查找", f"{'命中' if row else '未命中'} {dt:.1f}s")
        if not row:
            page.screenshot(path="_f_search.png"); b.close(); return

        # 5) 选行 + 应用
        cells = row.query_selector_all("td")
        (cells[2] if len(cells) > 2 else cells[-1]).click(force=True)
        time.sleep(0.4)
        ab = btn_text(fr, "应用", wmin=15, wmax=80)
        ab.click(force=True)
        wait_until(lambda: not popup_frame(page), 30, 0.3)
        mark("5_应用")

        child, dt = wait_until(lambda: next((x for x in rows(page)
                                             if "FLRY" in x["text"] and x["text"].startswith("0.0g")), None), 12, 0.3)
        if not child:  # 树可能被折叠，展开再找
            log("  子节点未出现，尝试展开")
            menu_click(page, "pt1:dcIngr:ctbExpandAll::popEl", "仅展开组件")
            child, dt = wait_until(lambda: next((x for x in rows(page)
                                                 if "FLRY" in x["text"] and x["text"].startswith("0.0g")), None), 15, 0.3)
        mark("5b_子节点", child["text"][:34] if child else "无")
        if not child:
            b.close(); return

        # 6) 计算
        page.mouse.click(child["x"] + 130, child["y"] + child["h"] / 2)
        wait_until(lambda: "FLRY" in (sel_text(page) or ""), 6, 0.2)
        entry = btn_text(page, "计算", wmin=20, wmax=120)
        entry.click(force=True)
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
            log("!! 弹窗内没有计算按钮"); b.close(); return
        dbtn.click(force=True)
        wait_until(lambda: not page.evaluate("""() => { const e = document.getElementById('pt1:dcIngr:dc2:it5::content');
            return !!(e && e.getBoundingClientRect().width > 0); }"""), 15, 0.25)
        exp = float(a.length) * float(a.density)
        w, dt = wait_until(lambda: (lambda m: m if m and abs(float(m) - exp) < 0.05 else None)(
            (re.search(r"([\d.]+)g", sel_text(page) or "") or [None, None])[1]), 12, 0.3)
        mark("6b_计算", f"{w}g / 期望 {exp:.3f}g  {dt:.1f}s")
        if not w:
            log("!! 重量与期望不符:", sel_text(page)); page.screenshot(path="_f_weight.png"); b.close(); return

        # 7) 父节点回填
        click_row(page, a.part, "FLRY")
        wait_until(lambda: a.part in (sel_text(page) or "") and "FLRY" not in (sel_text(page) or ""), 6, 0.2)
        q = fill(page, "pt1:dcIngr:dcDtail:insQuantity::content", "1")
        wt = fill(page, "pt1:dcIngr:dcDtail:itWeight::content", w)
        page.evaluate("""() => { const s = document.getElementById('pt1:dcIngr:dcDtail:socPartsMarking::content');
            const o = [...s.options].find(x => x.text.trim().startsWith('不适用'));
            s.value = o.value; s.dispatchEvent(new Event('change', {bubbles:true})); }""")
        time.sleep(0.6)
        mk = page.evaluate("""() => (document.getElementById('pt1:dcIngr:dcDtail:socPartsMarking::content').selectedOptions[0]||{}).text""")
        mark("7_回填", f"qty={q} w={wt} {mk[:6]}")
        if q != "1" or wt != w:
            log("!! 回填校验不过，不保存"); b.close(); return

        # 8) 保存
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
