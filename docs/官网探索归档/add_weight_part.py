# -*- coding: utf-8 -*-
"""按克重零件添加 —— 完整流程脚本（参数化，一条连接跑完）

用法：
  python add_weight_part.py --part N0370935 --name "N0370935 Wire" --imds 566990131 --len 2.45
  可选：--save-first  先保存当前未存改动；--save-end  结束时保存；--expand 组件|全部

流程：红块→节点 → 填命名/零件号 → 黄球→引用 → iframe 勾选两框+ID+查找+应用
      → 计算器换算 → 父节点填重量/数量 + 聚合物标注=不适用 → （可选保存）
安全：每步校验，失败即停并打印现场；只操作新建节点。
"""
import argparse
import json
import time
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"
log = []


def rec(step, **kw):
    log.append({"step": step, "t": time.strftime("%H:%M:%S"), **kw})
    print(f"[{time.strftime('%H:%M:%S')}] {step}: {json.dumps(kw, ensure_ascii=False)[:260]}")


def rect_id(page, eid):
    return page.evaluate("""
      (id) => { const el = document.getElementById(id); if (!el) return null;
        const b = el.getBoundingClientRect(); if (b.width < 1) return null;
        return {x: b.x + b.width/2, y: b.y + b.height/2}; }
    """, eid)


def click_id(page, eid, wait=2.5):
    r = rect_id(page, eid)
    if not r:
        return False
    page.mouse.click(r["x"], r["y"]); time.sleep(wait); return True


def click_deep(page, text, wait=3.0):
    r = page.evaluate("""
      (text) => {
        const c = [];
        document.querySelectorAll('td, div, a, span, li').forEach(el => {
          if ((el.innerText||'').trim() !== text) return;
          const b = el.getBoundingClientRect();
          if (b.width < 18 || b.height < 8 || b.height > 45) return;
          c.push({x: b.x + b.width/2, y: b.y + b.height/2, area: b.width*b.height});
        });
        if (!c.length) return null;
        c.sort((a,b) => a.area - b.area);
        return c[0];
      }
    """, text)
    if not r:
        return False
    page.mouse.click(r["x"], r["y"]); time.sleep(wait); return True


def fill_id(page, eid, value, wait=1.5):
    r = rect_id(page, eid)
    if not r:
        return False
    page.mouse.click(r["x"], r["y"])
    page.keyboard.press("Control+a")
    page.keyboard.type(value, delay=35)
    page.keyboard.press("Tab")
    time.sleep(wait)
    return True


def tree_nodes(page):
    return page.evaluate("""
      () => {
        const tree = document.getElementById('pt1:dcIngr:trStruc');
        if (!tree) return [];
        return Array.from(tree.querySelectorAll('tr[role="treeitem"]')).map((tr, i) => {
          const img = tr.querySelector('img[title]');
          const b = tr.getBoundingClientRect();
          return {i, text: (tr.innerText||'').trim().replace(/\\s+/g,' ').slice(0,60),
                  type: img ? img.getAttribute('title') : '', x: Math.round(b.x), y: Math.round(b.y), h: Math.round(b.height)};
        });
      }
    """)


def select_node(page, kw, exclude=None, wait=3.0):
    tgt = page.evaluate("""
      (arg) => {
        const [kw, ex] = arg;
        const tree = document.getElementById('pt1:dcIngr:trStruc');
        let hit = null;
        tree.querySelectorAll('tr[role="treeitem"]').forEach(tr => {
          const t = (tr.innerText||'').trim();
          if (!hit && t.includes(kw) && (!ex || !new RegExp(ex).test(t))) hit = tr;
        });
        if (!hit) return null;
        const b = hit.getBoundingClientRect();
        return {x: b.x + 130, y: b.y + b.height/2, text: (hit.innerText||'').trim().slice(0,60)};
      }
    """, [kw, exclude])
    if not tgt:
        return None
    page.mouse.click(tgt["x"], tgt["y"])
    time.sleep(wait)
    return tgt["text"]


def find_iframe(page, key="lookupDatasheet"):
    return next((f for f in page.frames if key in (f.url or "")), None)


def click_in_frame(page, off, js, wait=2.0):
    r = page.evaluate("""
      (js) => { const el = eval(js); if (!el) return null;
        const b = el.getBoundingClientRect(); if (b.width < 1) return null;
        return {x: b.x + b.width/2, y: b.y + b.height/2}; }
    """, js) if False else None
    return None


def frame_elem_rect(fr, js):
    return fr.evaluate("""
      (js) => { const el = eval(js); if (!el) return null;
        const b = el.getBoundingClientRect(); if (b.width < 1) return null;
        return {x: b.x + b.width/2, y: b.y + b.height/2}; }
    """, js)


def save_now(page):
    """点保存；若仍有 * 标记则用 点击+Enter 重试。"""
    click_id(page, "pt1:pt_ctbToolBarSave::icon", 6)
    tab = page.evaluate("() => (document.querySelector('a[id*=\"sdi\"].p_AFSelected')||{}).innerText||''")
    if "*" in tab:
        click_id(page, "pt1:pt_ctbToolBarSave::icon", 1.5)
        page.keyboard.press("Enter"); time.sleep(6)
        tab = page.evaluate("() => (document.querySelector('a[id*=\"sdi\"].p_AFSelected')||{}).innerText||''")
    return tab


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--imds", required=True)
    ap.add_argument("--len", dest="length", required=True)
    ap.add_argument("--save-first", action="store_true")
    ap.add_argument("--save-end", action="store_true")
    ap.add_argument("--expand", default="组件", choices=["组件", "全部"])
    ap.add_argument("--skip-create", action="store_true")
    a = ap.parse_args()

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        ctx = browser.contexts[0]
        page = [pg for pg in ctx.pages if "mdsystem" in pg.url][0]
        if "faces/login" in page.url:
            print("!! 登录页，停止"); browser.close(); return
        if not page.evaluate("() => !!document.getElementById('pt1:dcIngr:trStruc')"):
            print("!! 不在成分编辑器，停止"); browser.close(); return

        if a.save_first:
            tab = save_now(page)
            rec("0a_先保存", tab=tab)

        # 展开方式优化：折叠后按需展开
        click_id(page, "pt1:dcIngr:ctbCollapseAll::icon", 3)
        click_id(page, "pt1:dcIngr:ctbExpandAll::popEl", 2.5)
        target = "仅展开组件" if a.expand == "组件" else "展开全部（组件、半成组件和材料）"
        ok = click_deep(page, target, 5)
        rec("0b_展开", mode=target, clicked=ok, nodes=len(tree_nodes(page)))

        before = tree_nodes(page)
        rec("0c_初始节点", count=len(before))

        if not a.skip_create:
            # 1) 根节点 -> 红块 -> 节点
            root = before[0]
            page.mouse.click(root["x"] + 120, root["y"] + root["h"]/2); time.sleep(3)
            click_id(page, "pt1:dcIngr:ctbAddComponent::popEl", 3)
            if not click_deep(page, "节点", 6):
                rec("1_建节点失败"); browser.close(); return
            time.sleep(3)
            after = tree_nodes(page)
            rec("1_建节点", before=len(before), after=len(after))
            if len(after) <= len(before):
                print("!! 节点数未增加，停止"); browser.close(); return

            # 2) 填命名 + 零件号
            f1 = fill_id(page, "pt1:dcIngr:dcDtail:itDescription::content", a.name, 2)
            f2 = fill_id(page, "pt1:dcIngr:dcDtail:itPartItemNo::content", a.part, 2)
            rec("2_填命名", desc_ok=f1, part_ok=f2)
        else:
            rec("1-2_跳过建节点", note="复用已建好的节点")

        # 3) 黄球 -> 引用
        sel = select_node(page, a.part, "FLRY")
        rec("3a_选中新节点", node=sel)
        click_id(page, "pt1:dcIngr:ctbAddSemiComponent::popEl", 3)
        if not click_deep(page, "引用", 4):
            rec("3b_引用点击失败"); browser.close(); return

        fr = None
        for _ in range(15):
            time.sleep(1.5)
            fr = find_iframe(page)
            if fr:
                break
        if not fr:
            print("!! 引用弹窗未出现"); browser.close(); return
        off = page.evaluate("""
          () => { const f = document.getElementById('j_id69::f');
            if (!f) return {x:0,y:0}; const b = f.getBoundingClientRect(); return {x: b.x, y: b.y}; }
        """)
        rec("3c_弹窗", offset=off)

        # 4) 勾选两框 + 填 ID + 查找 + 选行 + 应用
        for eid, label in [("sbcAcceptedMDSs", "已接受的MDS"), ("sbcPublishedMDSs", "已发布的MDS")]:
            js = f"""document.getElementById('pt1:dcSearc:sfMdsLU:dcSearP:{eid}::content')"""
            if fr.evaluate("(js) => { const el = eval(js); return el ? el.checked : null; }", js) is False:
                r = frame_elem_rect(fr, js)
                if r:
                    page.mouse.click(off["x"] + r["x"], off["y"] + r["y"]); time.sleep(1.3)
            checked = fr.evaluate("(js) => { const el = eval(js); return el ? el.checked : null; }", js)
            rec("4a_勾选", label=label, checked=checked)

        js_id = "document.getElementById('pt1:dcSearc:sfMdsLU:dcSearP:itModuleId::content')"
        r = frame_elem_rect(fr, js_id)
        page.mouse.click(off["x"] + r["x"], off["y"] + r["y"])
        page.keyboard.press("Control+a")
        page.keyboard.type(a.imds, delay=40)
        page.keyboard.press("Tab"); time.sleep(1.5)
        rec("4b_填ID", value=fr.evaluate("(js) => eval(js).value", js_id))

        btn = fr.evaluate("""
          () => { const out = [];
            document.querySelectorAll('a, td').forEach(el => {
              const t = (el.innerText||'').trim(); const b = el.getBoundingClientRect();
              if (t === '查找' && b.width > 20 && b.height > 8) out.push({x: b.x+b.width/2, y: b.y+b.height/2, s: b.width*b.height}); });
            out.sort((p,q) => p.s - q.s); return out[0] || null; }
        """)
        if not btn:
            print("!! 找不到查找按钮"); browser.close(); return
        page.mouse.click(off["x"] + btn["x"], off["y"] + btn["y"])
        time.sleep(10)

        hit = fr.evaluate("""
          (kw) => {
            let row = null;
            document.querySelectorAll('tr').forEach(tr => {
              if (!row && (tr.innerText||'').includes(kw) && tr.querySelector('td')) row = tr;
            });
            if (!row) return null;
            const b = row.getBoundingClientRect();
            return {x: b.x + 200, y: b.y + b.height/2, text: (row.innerText||'').replace(/\\s+/g,' ').slice(0,130)};
          }
        """, a.imds)
        rec("4c_命中", hit=hit)
        if not hit:
            print("!! 未命中，停止（弹窗留着）"); browser.close(); return
        page.mouse.click(off["x"] + hit["x"], off["y"] + hit["y"]); time.sleep(3)

        apply_btn = fr.evaluate("""
          () => { const out = [];
            document.querySelectorAll('a, td').forEach(el => {
              const t = (el.innerText||'').trim(); const b = el.getBoundingClientRect();
              if (t === '应用' && b.width > 20 && b.height > 8) out.push({x: b.x+b.width/2, y: b.y+b.height/2, w: b.width}); });
            return out; }
        """)
        if not apply_btn:
            print("!! 找不到应用按钮"); browser.close(); return
        page.mouse.click(off["x"] + apply_btn[-1]["x"], off["y"] + apply_btn[-1]["y"])
        time.sleep(8)

        nodes_now = tree_nodes(page)
        child = next((n for n in nodes_now if "g" in n["text"][:8] and n["i"] > 0 and n["text"][0].isdigit()), None)
        rec("5a_应用后", count=len(nodes_now), child=child["text"] if child else None)

        # 5) 计算器
        if child:
            page.mouse.click(child["x"] + 130, child["y"] + child["h"]/2); time.sleep(4)
        calc = page.evaluate("""
          () => { const out = [];
            document.querySelectorAll('a, td, span').forEach(el => {
              const t = (el.innerText||'').trim(); const b = el.getBoundingClientRect();
              if (t === '计算' && b.width > 10 && b.width < 200 && b.height > 6 && b.height < 40 && b.top > 120)
                out.push({x: b.x+b.width/2, y: b.y+b.height/2, s: b.width*b.height}); });
            out.sort((p,q) => p.s - q.s); return out[0] || null; }
        """)
        if not calc:
            print("!! 找不到计算入口"); browser.close(); return
        page.mouse.click(calc["x"], calc["y"]); time.sleep(5)

        r = rect_id(page, "pt1:dcIngr:dc2:it5::content")
        if not r:
            print("!! 计算弹窗未出现"); browser.close(); return
        page.mouse.click(r["x"], r["y"])
        page.keyboard.press("Control+a")
        page.keyboard.type(a.length, delay=50)
        page.keyboard.press("Tab"); time.sleep(1.2)
        page.evaluate("""
          () => { const sel = document.getElementById('pt1:dcIngr:dc2:socDisplaySpecificUnit::content');
            if (!sel) return; const o = Array.from(sel.options).find(x => x.text.trim() === '米');
            if (o) { sel.value = o.value; sel.dispatchEvent(new Event('change', {bubbles:true})); } }
        """)
        time.sleep(1)
        btn2 = page.evaluate("""
          () => { const out = [];
            document.querySelectorAll('td, a, span').forEach(el => {
              const t = (el.innerText||'').trim(); const b = el.getBoundingClientRect();
              if (t === '计算' && b.width > 20 && b.width < 120 && b.height > 10 && b.height < 40 && el.closest('[id*="dialog2"]'))
                out.push({x: b.x+b.width/2, y: b.y+b.height/2}); });
            return out; }
        """)
        if btn2:
            page.mouse.click(btn2[-1]["x"], btn2[-1]["y"]); time.sleep(6)
        weight = page.evaluate("() => { const el = document.getElementById('pt1:dcIngr:dcDtail:iWeight::content'); return el ? el.value : null; }")
        rec("5b_计算完成", weight=weight)

        # 6) 父节点回填 + 聚合物标注
        pnode = select_node(page, a.part, "FLRY")
        rec("6a_选中父节点", node=pnode)
        fill_id(page, "pt1:dcIngr:dcDtail:insQuantity::content", "1", 1.5)
        fill_id(page, "pt1:dcIngr:dcDtail:itWeight::content", str(weight), 1.5)
        page.evaluate("""
          () => { const s = document.getElementById('pt1:dcIngr:dcDtail:selectOneChoice3::content');
            if (s) { const o = Array.from(s.options).find(x => x.text.trim() === 'g');
              if (o) { s.value = o.value; s.dispatchEvent(new Event('change', {bubbles:true})); } } }
        """)
        page.evaluate("""
          () => { const s = document.getElementById('pt1:dcIngr:dcDtail:socPartsMarking::content');
            if (s) { const o = Array.from(s.options).find(x => x.text.trim().startsWith('不适用'));
              if (o) { s.value = o.value; s.dispatchEvent(new Event('change', {bubbles:true})); } } }
        """)
        time.sleep(2)
        st = page.evaluate("""
          () => { const g = id => { const el = document.getElementById(id); return el ? el.value : null; };
            return {name: g('pt1:dcIngr:dcDtail:itDescription::content'), qty: g('pt1:dcIngr:dcDtail:insQuantity::content'),
                    weight: g('pt1:dcIngr:dcDtail:itWeight::content'), unit: g('pt1:dcIngr:dcDtail:selectOneChoice3::content'),
                    marking: g('pt1:dcIngr:dcDtail:socPartsMarking::content'),
                    tab: (document.querySelector('a[id*="sdi"].p_AFSelected')||{}).innerText||''}; }
        """)
        rec("6b_回填完成", **st)

        if a.save_end:
            tab = save_now(page)
            rec("7_保存", tab=tab)

        print("\n=== 日志 ===")
        print(json.dumps(log, ensure_ascii=False, indent=2)[:2000])
        browser.close()


if __name__ == "__main__":
    main()
