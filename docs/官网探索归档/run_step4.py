# -*- coding: utf-8 -*-
"""第 4 步：在 lookupDatasheet iframe 内 勾选(已接受+已发布) -> 填 IMDS ID -> 查找 -> 选行 -> 应用。
只读边界：应用会把引用挂到新建节点上（用户已批准本次模拟）。
"""
import json
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"
OUT = Path(__file__).with_name("run_step4.log.json")
IMDS_ID = "561151725"
log = []


def rec(name, **kw):
    log.append({"step": name, "t": time.strftime("%H:%M:%S"), **kw})
    print(f"[{time.strftime('%H:%M:%S')}] {name}: {json.dumps(kw, ensure_ascii=False)[:280]}")


def frame_offset(page):
    r = page.evaluate("""
      () => { const f = document.getElementById('j_id69::f');
        if (!f) return null; const b = f.getBoundingClientRect();
        return {x: b.x, y: b.y}; }
    """)
    return r or {"x": 0, "y": 0}


def elem_rect(fr, js):
    return fr.evaluate("""
      (js) => { const el = eval(js); if (!el) return null;
        const b = el.getBoundingClientRect(); if (b.width < 1) return null;
        return {x: b.x + b.width/2, y: b.y + b.height/2, w: b.width, h: b.height}; }
    """, js)


def click_in_frame(page, fr, off, js, wait=2.0):
    r = elem_rect(fr, js)
    if not r:
        return False
    page.mouse.click(off["x"] + r["x"], off["y"] + r["y"])
    time.sleep(wait)
    return True


def main():
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        ctx = browser.contexts[0]
        page = [pg for pg in ctx.pages if "mdsystem" in pg.url][0]
        fr = next((f for f in page.frames if "lookupDatasheet" in (f.url or "")), None)
        if not fr:
            rec("0_无弹窗", msg="lookupDatasheet iframe 不存在")
            OUT.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
            browser.close(); return
        off = frame_offset(page)
        rec("0_弹窗已开", offset=off)

        # 1) 勾选 已接受的MDS / 已发布的MDS
        for eid, label in [("sbcAcceptedMDSs", "已接受的MDS"), ("sbcPublishedMDSs", "已发布的MDS")]:
            js = f"""document.getElementById('pt1:dcSearc:sfMdsLU:dcSearP:{eid}::content')"""
            st = fr.evaluate("""(js) => { const el = eval(js); return el ? el.checked : null; }""", js)
            if st is False:
                ok = click_in_frame(page, fr, off, js, 1.5)
                st2 = fr.evaluate("""(js) => { const el = eval(js); return el ? el.checked : null; }""", js)
                rec("1_勾选", label=label, before=st, clicked=ok, after=st2)
            else:
                rec("1_勾选", label=label, before=st, note="已是勾选状态，跳过")

        # 2) 填 IMDS ID
        js_id = "document.getElementById('pt1:dcSearc:sfMdsLU:dcSearP:itModuleId::content')"
        r = elem_rect(fr, js_id)
        if r:
            page.mouse.click(off["x"] + r["x"], off["y"] + r["y"])
            page.keyboard.press("Control+a")
            page.keyboard.type(IMDS_ID, delay=40)
            page.keyboard.press("Tab")
            time.sleep(1.5)
            val = fr.evaluate("""(js) => { const el = eval(js); return el ? el.value : null; }""", js_id)
            rec("2_填ID", value=val)
        else:
            rec("2_填ID", error="找不到 ID 输入框")

        # 3) 查找按钮
        btn = fr.evaluate("""
          () => {
            const out = [];
            document.querySelectorAll('a, td, button').forEach(el => {
              const t = (el.innerText||'').trim();
              const b = el.getBoundingClientRect();
              if (t === '查找' && b.width > 20 && b.height > 8) out.push({x: b.x + b.width/2, y: b.y + b.height/2, w: b.width, h: b.height, tag: el.tagName});
            });
            out.sort((a,b) => a.w*a.h - b.w*b.h);
            return out.slice(0, 3);
          }
        """)
        rec("3_查找按钮", cands=btn)
        if btn:
            page.mouse.click(off["x"] + btn[0]["x"], off["y"] + btn[0]["y"])
            time.sleep(10)

        # 4) 结果行
        rows = fr.evaluate("""
          () => Array.from(document.querySelectorAll('tr')).map(tr => {
            const tds = Array.from(tr.querySelectorAll('td')).map(td => (td.innerText||'').trim());
            return tds.length >= 3 ? tds.join(' | ').slice(0,140) : null;
          }).filter(Boolean).slice(0, 10)
        """)
        rec("4_结果行", rows=rows)

        # 5) 选中命中行
        hit = fr.evaluate("""
          (kw) => {
            let row = null;
            document.querySelectorAll('tr').forEach(tr => {
              if (!row && (tr.innerText||'').includes(kw) && tr.querySelector('td')) row = tr;
            });
            if (!row) return null;
            const b = row.getBoundingClientRect();
            return {x: b.x + 200, y: b.y + b.height/2, text: (row.innerText||'').replace(/\\s+/g,' ').slice(0,140)};
          }
        """, IMDS_ID)
        rec("5_命中行", hit=hit)
        if hit:
            page.mouse.click(off["x"] + hit["x"], off["y"] + hit["y"])
            time.sleep(3)

        # 6) 应用按钮
        apply_btn = fr.evaluate("""
          () => {
            const out = [];
            document.querySelectorAll('a, td, button').forEach(el => {
              const t = (el.innerText||'').trim();
              const b = el.getBoundingClientRect();
              if (/^(应用|确定|OK|Apply)$/.test(t) && b.width > 20 && b.height > 8) out.push({x: b.x + b.width/2, y: b.y + b.height/2, t, w: b.width});
            });
            return out;
          }
        """)
        rec("6_应用按钮", cands=apply_btn)
        if apply_btn:
            page.mouse.click(off["x"] + apply_btn[-1]["x"], off["y"] + apply_btn[-1]["y"])
            time.sleep(8)

        # 7) 回主页面看新节点
        after = page.evaluate("""
          () => {
            const tree = document.getElementById('pt1:dcIngr:trStruc');
            if (!tree) return {err: '无树'};
            const sel = tree.querySelector('tr.p_AFSelected');
            return {count: tree.querySelectorAll('tr[role="treeitem"]').length,
                    sel: sel ? (sel.innerText||'').trim().slice(0,60) : null,
                    dialog: !!document.getElementById('j_id69::f')};
          }
        """)
        rec("7_回主页", state=after)

        OUT.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
        print("已写入:", OUT)
        browser.close()


if __name__ == "__main__":
    main()
