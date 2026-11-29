# -*- coding: utf-8 -*-
"""引用弹窗操作（修正版）：用 frame 内的元素句柄点击，由 Playwright 自己换算坐标。

之前失败原因：iframe id 是动态的（j_id69 -> j_id187），脚本按 j_id69 取偏移量拿到 {0,0}，
再用弹窗内局部坐标点主页面，全部落在 iframe 本体上 —— 所以"命中 j_id187::f、0 请求"。

用法：
  python ref_fix.py search 566990131     # 勾选两框 + 填 ID + 查找，打印结果行
  python ref_fix.py apply 566990131      # 选中命中行 + 点应用
  python ref_fix.py probe                # 只看弹窗现状
"""
import json
import sys
import time
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"
PFX = "pt1:dcSearc:sfMdsLU:dcSearP:"
SEL_CHK = {"sbcAcceptedMDSs": "已接收", "sbcPublishedMDSs": "已发布"}
SEL_ID = PFX + "itModuleId::content"


def log(*a):
    print(f"[{time.strftime('%H:%M:%S')}]", *a, flush=True)


def get_frame(page):
    """只取真正可见的引用弹窗 iframe（宽 > 200），排除 Rich-Message 隐藏帧。"""
    best = None
    for f in page.frames:
        u = f.url or ""
        if "lookupDatasheet" not in u or "Rich-Message" in u:
            continue
        try:
            w = f.evaluate("() => window.innerWidth")
        except Exception:
            continue
        if w and w > 200:
            best = f
    return best


def visible_handle(fr, selector):
    """在同 id 的多个匹配里挑真正可见的一个，返回 ElementHandle。"""
    for h in fr.query_selector_all(selector):
        try:
            box = h.bounding_box()
        except Exception:
            continue
        if box and box["width"] > 1 and box["height"] > 1:
            return h
    return None


def text_handle(fr, text, max_h=45):
    """按文本找最小可见元素（按钮/链接/单元格）。"""
    cands = []
    for h in fr.query_selector_all("a, td, button, span"):
        try:
            if (h.inner_text() or "").strip() != text:
                continue
            box = h.bounding_box()
        except Exception:
            continue
        if not box or box["width"] < 15 or box["height"] < 8 or box["height"] > max_h:
            continue
        cands.append((box["width"] * box["height"], h, box))
    if not cands:
        return None, None
    cands.sort(key=lambda x: x[0])
    return cands[0][1], cands[0][2]


def unmask(page):
    """拆掉 ADF 残留遮罩：玻璃层隐藏、遮罩 iframe 指针穿透，并回报命中元素。"""
    out = page.evaluate("""() => {
        const done = [];
        document.querySelectorAll('.AFModalGlassPane').forEach(e => {
            e.style.setProperty('display','none','important');
            e.style.setProperty('pointer-events','none','important');
            done.push('glass');
        });
        document.querySelectorAll('iframe.AFMaskingFrame').forEach(e => {
            e.style.setProperty('pointer-events','none','important');
            e.style.setProperty('visibility','hidden','important');
            done.push('frame');
        });
        return done; }""")
    log("  拆遮罩:", out or "无")
    hit = page.evaluate("""() => {
        const f = [...document.querySelectorAll('iframe')]
            .find(x => (x.src||'').includes('lookupDatasheet') && x.getBoundingClientRect().width > 200);
        if (!f) return null;
        const b = f.getBoundingClientRect();
        const el = document.elementFromPoint(b.x + b.width/2, b.y + b.height/2);
        return {hit: el ? el.tagName + '.' + (el.className||'') + '#' + (el.id||'') : 'null'}; }""")
    log("  弹窗中心命中:", hit)


def wait_idle(fr, sec=1.2):
    """等 ADF 队列安静：document.readyState + 无可见忙标。"""
    for _ in range(40):
        try:
            st = fr.evaluate("""() => ({rs: document.readyState,
                busy: !![...document.querySelectorAll('.AFBusy,.p_AFBusy')].find(e => e.offsetParent)})""")
        except Exception:
            return
        if st["rs"] == "complete" and not st["busy"]:
            time.sleep(sec)
            return
        time.sleep(0.8)


def cmd_search(page, fr, imds):
    # 勾选两框
    for eid, label in SEL_CHK.items():
        h = visible_handle(fr, f'[id="{PFX}{eid}::content"]')
        if not h:
            log(f"✗ 找不到勾选框 {label}")
            continue
        if not h.is_checked():
            h.click(force=True)
            wait_idle(fr, 1.4)
        log(f"  ✓ {label}: {h.is_checked()}")

    # 填 ID
    h = visible_handle(fr, f'[id="{SEL_ID}"]')
    if not h:
        log("✗ 找不到 IMDS 号输入框")
        return False
    h.click(force=True)
    page.keyboard.press("Control+a")
    page.keyboard.type(imds, delay=45)
    page.keyboard.press("Tab")
    wait_idle(fr, 1.2)
    val = h.input_value()
    log(f"  ID 值: {val!r}")
    if not val.strip():
        h.focus()
        page.keyboard.type(imds, delay=45)
        page.keyboard.press("Tab")
        wait_idle(fr, 1.2)
        val = h.input_value()
        log(f"  ID 值(重试): {val!r}")
        if not val.strip():
            return False

    # 查找
    btn, box = text_handle(fr, "查找")
    if not btn:
        log("✗ 找不到查找按钮")
        return False
    log(f"  查找按钮 @ ({box['x']:.0f},{box['y']:.0f}) {box['width']:.0f}x{box['height']:.0f}")
    reqs = []
    page.on("request", lambda r: reqs.append(r.url.split("?")[0][-45:]) if r.method == "POST" else None)
    btn.click(force=True)
    log("  已点击查找，等待结果…")
    rows = []
    for i in range(30):
        time.sleep(1.5)
        rows = fr.evaluate("""(kw) => {
            const out = [];
            document.querySelectorAll('tr').forEach(tr => {
                const t = (tr.innerText||'').trim();
                if (!t || !tr.querySelector('td')) return;
                const b = tr.getBoundingClientRect();
                if (b.width < 100) return;
                out.push({text: t.replace(/\\s+/g,' ').slice(0,110), y: Math.round(b.y), kw: t.includes(kw)});
            });
            return out; }""", imds)
        if any(r["kw"] for r in rows):
            break
    log(f"  POST 请求数: {len(reqs)} {reqs[:3]}")
    log(f"  表格行数: {len(rows)}  命中: {sum(1 for r in rows if r['kw'])}")
    for r in rows[:6]:
        log(f"    {'★' if r['kw'] else ' '} {r['text']}")
    return any(r["kw"] for r in rows)


def cmd_apply(page, fr, imds):
    h = None
    for tr in fr.query_selector_all("tr"):
        try:
            t = tr.inner_text() or ""
            if imds in t and tr.query_selector("td"):
                h = tr
                break
        except Exception:
            continue
    if not h:
        log("✗ 没有找到命中行")
        return False
    box = h.bounding_box()
    log(f"  命中行: {(h.inner_text() or '').strip()[:90]!r}")
    # 点该行第一个单元格（勾选列不动，ADF 选中靠行点击）
    cells = h.query_selector_all("td")
    target = cells[2] if len(cells) > 2 else cells[-1]
    target.click(force=True)
    wait_idle(fr, 2.0)
    log("  已选行")

    btn, bx = None, None
    cands = []
    for b in fr.query_selector_all("a, td, button"):
        try:
            if (b.inner_text() or "").strip() not in ("应用", "确定", "Apply"):
                continue
            bo = b.bounding_box()
        except Exception:
            continue
        if bo and bo["width"] > 15:
            cands.append((bo["width"] * bo["height"], b))
    if cands:
        cands.sort(key=lambda x: -x[0])
        btn = cands[-1][1] if len(cands) > 1 else cands[0][1]
    if not btn:
        log("✗ 找不到应用按钮")
        return False
    btn.click(force=True)
    log("  已点应用，等弹窗关闭…")
    for _ in range(30):
        time.sleep(1.5)
        if not page.evaluate("""() => [...document.querySelectorAll('iframe')]
                .some(f => (f.src||'').includes('lookupDatasheet') && f.getBoundingClientRect().width > 200)"""):
            log("  ✓ 弹窗已关闭")
            break
    st = page.evaluate("""() => {
        const tree = document.getElementById('pt1:dcIngr:trStruc');
        return {nodes: tree ? tree.querySelectorAll('tr[role="treeitem"]').length : 0,
                sel: tree ? ((tree.querySelector('tr.p_AFSelected')||{}).innerText||'').trim().slice(0,60) : null};}""")
    log("  树状态:", json.dumps(st, ensure_ascii=False))
    return True


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "probe"
    imds = sys.argv[2] if len(sys.argv) > 2 else "566990131"
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(CDP)
        page = [pg for pg in b.contexts[0].pages if "mdsystem" in pg.url][0]
        if "faces/login" in page.url:
            log("!! 在登录页，停止"); b.close(); return
        fr = get_frame(page)
        if not fr:
            log("!! 没有可见的引用弹窗"); b.close(); return
        log("弹窗 frame:", fr.url.split("?")[0][-40:], "| 宽", fr.evaluate("() => window.innerWidth"))
        unmask(page)
        if mode == "search":
            ok = cmd_search(page, fr, imds)
            log("结果:", "有命中" if ok else "无命中")
        elif mode == "apply":
            cmd_apply(page, fr, imds)
        else:
            log("现状:", json.dumps(fr.evaluate("""() => ({
                title: document.title,
                inputs: [...document.querySelectorAll('input[type=text]')].map(i => ({id:i.id, v:i.value})).slice(0,6),
                checks: [...document.querySelectorAll('input[type=checkbox]')].map(c => ({id:c.id.split(':').pop(), on:c.checked})),
                rows: document.querySelectorAll('tr').length})"""), ensure_ascii=False)[:900])
        b.close()


if __name__ == "__main__":
    main()
