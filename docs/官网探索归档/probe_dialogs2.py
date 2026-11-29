# -*- coding: utf-8 -*-
"""探查第二轮（单连接）：正确打开「引用」搜索弹窗 + 找计算器。
改进：菜单项取最内层元素点击；先展开全部节点再找按克重节点；弹窗用更宽的匹配。
只读：不点 应用/计算/保存/删除，结束前取消弹窗。
"""
import json
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"
OUT = Path(__file__).with_name("弹窗探查2.json")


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
    page.mouse.click(r["x"], r["y"])
    time.sleep(wait)
    return True


def click_deep_text(page, text, wait=3.0):
    """点最内层的、文本完全等于 text 的可见元素（避免点到外层容器）。"""
    pos = page.evaluate("""
      (text) => {
        const cands = [];
        document.querySelectorAll('td, div, a, span, li').forEach(el => {
          if ((el.innerText || '').trim() !== text) return;
          const b = el.getBoundingClientRect();
          if (b.width < 20 || b.height < 8 || b.height > 45) return;
          cands.push({x: b.x + b.width/2, y: b.y + b.height/2, area: b.width * b.height,
                      cls: (el.className||'').toString().slice(0,30)});
        });
        if (!cands.length) return null;
        cands.sort((a, b) => a.area - b.area);
        return cands[0];
      }
    """, text)
    if not pos:
        return None
    page.mouse.click(pos["x"], pos["y"])
    time.sleep(wait)
    return pos


DUMP_POPUPS = r"""
() => {
  const out = [];
  document.querySelectorAll('[role="dialog"], [id*="popup"], [id*="Popup"], [id*="dcSele"], [class*="af_dialog"], [class*="AFPopup"]').forEach(el => {
    const b = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    if (b.width > 150 && b.height > 80) {
      out.push({id: (el.id||'').slice(0,60), cls: (el.className||'').toString().slice(0,40),
                disp: cs.display, x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width), h: Math.round(b.height),
                text: (el.innerText||'').replace(/\s+/g,' ').slice(0, 200)});
    }
  });
  return out.slice(0, 8);
}
"""

DUMP_SCOPE = r"""
(rootId) => {
  const root = document.getElementById(rootId) || document;
  const vis = el => { const b = el.getBoundingClientRect(); return b.width > 2 && b.height > 2; };
  const ctrls = [];
  root.querySelectorAll('input, select, button, a[role="button"], a[id*="btn"], a[id*="Btn"]').forEach(el => {
    if (!vis(el)) return;
    const b = el.getBoundingClientRect();
    ctrls.push({tag: el.tagName, type: el.type||'', id: (el.id||'').slice(0,70),
                title: (el.getAttribute('title')||el.getAttribute('alt')||'').slice(0,26),
                val: (el.value !== undefined ? String(el.value) : '').slice(0,20),
                checked: (el.type === 'checkbox' || el.type === 'radio') ? el.checked : undefined,
                x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width)});
  });
  return {text: (root.innerText||'').replace(/\s+/g,' ').slice(0, 400), ctrls: ctrls.slice(0, 45)};
}
"""


def main():
    res = {}
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        ctx = browser.contexts[0]
        page = [pg for pg in ctx.pages if "mdsystem" in pg.url][0]
        if "faces/login" in page.url:
            print("!! 登录页，停止"); browser.close(); return
        if not page.evaluate("() => !!document.getElementById('pt1:dcIngr:trStruc')"):
            print("!! 不在成分编辑器，停止"); browser.close(); return

        # 展开全部节点
        click_id(page, "pt1:dcIngr:ctbExpandAll::icon", 4)
        nodes = page.evaluate("""
          () => Array.from(document.querySelectorAll('#pt1\\\\:dcIngr\\\\:trStruc tr[role="treeitem"], [id="pt1:dcIngr:trStruc"] tr[role="treeitem"]'))
            .map(tr => (tr.innerText||'').trim().replace(/\\s+/g,' ').slice(0,60))
        """)
        print("树节点数:", len(nodes))
        for n in nodes:
            print("   ", n)
        res["节点"] = nodes

        # 选中根节点
        page.evaluate("""
          () => { const tree = document.getElementById('pt1:dcIngr:trStruc');
            const first = tree.querySelector('tr[role="treeitem"]');
            const b = first.getBoundingClientRect();
            window.__p = {x: b.x + 100, y: b.y + b.height/2}; }
        """)
        pos = page.evaluate("() => window.__p")
        page.mouse.click(pos["x"], pos["y"]); time.sleep(3)

        # 黄球 -> 引用（取最内层元素）
        click_id(page, "pt1:dcIngr:ctbAddSemiComponent::popEl", 3)
        items = page.evaluate("""
          () => Array.from(document.querySelectorAll('td, div, a, span, li')).filter(el => {
            const t = (el.innerText||'').trim(); const b = el.getBoundingClientRect();
            return (t === '引用' || t === '节点') && b.width > 20 && b.height > 8 && b.height < 45;
          }).map(el => { const b = el.getBoundingClientRect();
            return {t: (el.innerText||'').trim(), x: Math.round(b.x), y: Math.round(b.y), area: Math.round(b.width*b.height)}; })
            .sort((a,b) => a.area - b.area)
        """)
        print("黄球菜单候选:", items[:6])
        clicked = click_deep_text(page, "引用", 6)
        print("点击引用:", clicked)
        res["弹窗列表"] = page.evaluate(DUMP_POPUPS)
        print("弹窗数量:", len(res["弹窗列表"]))
        for d in res["弹窗列表"]:
            print("  ", d["id"], d["w"], "x", d["h"], "|", d["text"][:80])

        if res["弹窗列表"]:
            top = max(res["弹窗列表"], key=lambda d: d["w"] * d["h"])
            res["弹窗内容"] = page.evaluate(DUMP_SCOPE, top["id"]) if top["id"] else page.evaluate(DUMP_SCOPE, "")
            print("\n--- 弹窗内控件 ---")
            for c in res["弹窗内容"]["ctrls"]:
                extra = f" checked={c['checked']}" if c.get("checked") is not None else ""
                print(f"  {c['tag']:5s} {c['type']:8s} {c['id'][:58]:58s} val={c['val'][:14]}{extra}")
            print("弹窗文本:", res["弹窗内容"]["text"][:200])

        # 取消弹窗
        page.keyboard.press("Escape"); time.sleep(2)
        click_deep_text(page, "取消", 2)
        page.keyboard.press("Escape"); time.sleep(1.5)

        # 按克重节点 + 计算器
        picked = page.evaluate("""
          () => {
            const tree = document.getElementById('pt1:dcIngr:trStruc');
            let hit = null;
            tree.querySelectorAll('tr[role="treeitem"]').forEach(tr => {
              const t = (tr.innerText||'').trim();
              if (!hit && /^\\s*\\d+(\\.\\d+)?\\s*g/i.test(t)) hit = tr;
            });
            if (!hit) return null;
            const b = hit.getBoundingClientRect();
            return {x: b.x + 120, y: b.y + b.height/2, text: (hit.innerText||'').trim().slice(0,50)};
          }
        """)
        print("\n按克重节点:", picked)
        res["按克重节点"] = picked
        if picked:
            page.mouse.click(picked["x"], picked["y"]); time.sleep(5)
            icons = page.evaluate("""
              () => Array.from(document.querySelectorAll('img[id], a[id]')).filter(el => {
                const b = el.getBoundingClientRect();
                const t = (el.getAttribute('title')||el.getAttribute('alt')||'') + ' ' + el.id;
                return b.top > 120 && b.width > 5 && b.width < 40 && /计算|calc|Calc|重量|Wght|weight/i.test(t);
              }).map(el => { const b = el.getBoundingClientRect();
                return {id: el.id.slice(0,60), title: (el.getAttribute('title')||'').slice(0,20), x: Math.round(b.x), y: Math.round(b.y)}; })
            """)
            print("计算器候选:", icons)
            res["计算器候选"] = icons
            if icons:
                page.mouse.click(icons[0]["x"], icons[0]["y"]); time.sleep(4)
                dlgs = page.evaluate(DUMP_POPUPS)
                print("计算弹窗:", [(d["id"], d["text"][:60]) for d in dlgs])
                res["计算弹窗"] = dlgs
                if dlgs:
                    top = max(dlgs, key=lambda d: d["w"] * d["h"])
                    res["计算弹窗内容"] = page.evaluate(DUMP_SCOPE, top["id"])
                    for c in res["计算弹窗内容"]["ctrls"]:
                        print(f"  {c['tag']:5s} {c['type']:8s} {c['id'][:58]:58s} val={c['val'][:14]}")
                    print("文本:", res["计算弹窗内容"]["text"][:200])
                page.keyboard.press("Escape"); time.sleep(2)
                click_deep_text(page, "取消", 2)

        OUT.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print("\n已写入:", OUT)
        browser.close()


if __name__ == "__main__":
    main()
