# -*- coding: utf-8 -*-
"""探查第三轮（单连接、零写入）：
 1. 展开全部节点，列出节点 + 每个节点的类型图标
 2. 选一个已有「组件」节点 -> 黄球下拉 -> 引用 -> 抓搜索弹窗控件 -> 取消
 3. 选一个已有按克重半成组件节点（形如 0.024gXXX）-> 找计算器 -> 抓弹窗 -> 取消
绝不点 应用 / 计算 / 保存 / 删除。若弹窗没开就放弃该项，不强试。
"""
import json
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"
OUT = Path(__file__).with_name("弹窗探查3.json")


def click_xy(page, x, y, wait=2.5):
    page.mouse.click(x, y)
    time.sleep(wait)


def click_id(page, eid, wait=2.5):
    pos = page.evaluate("""
      (id) => { const el = document.getElementById(id); if (!el) return null;
        const b = el.getBoundingClientRect(); if (b.width < 1) return null;
        return {x: b.x + b.width/2, y: b.y + b.height/2}; }
    """, eid)
    if not pos:
        return False
    click_xy(page, pos["x"], pos["y"], wait)
    return True


def click_deep(page, text, wait=3.0):
    pos = page.evaluate("""
      (text) => {
        const c = [];
        document.querySelectorAll('td, div, a, span, li').forEach(el => {
          if ((el.innerText||'').trim() !== text) return;
          const b = el.getBoundingClientRect();
          if (b.width < 20 || b.height < 8 || b.height > 45) return;
          c.push({x: b.x + b.width/2, y: b.y + b.height/2, area: b.width*b.height});
        });
        if (!c.length) return null;
        c.sort((a,b) => a.area - b.area);
        return c[0];
      }
    """, text)
    if not pos:
        return False
    click_xy(page, pos["x"], pos["y"], wait)
    return True


DUMP_NODES = r"""
() => {
  const tree = document.getElementById('pt1:dcIngr:trStruc');
  if (!tree) return [];
  return Array.from(tree.querySelectorAll('tr[role="treeitem"]')).map((tr, i) => {
    const img = tr.querySelector('img[title]');
    const b = tr.getBoundingClientRect();
    return {
      i, text: (tr.innerText||'').trim().replace(/\s+/g,' ').slice(0,60),
      type: img ? (img.getAttribute('title')||'') : '',
      y: Math.round(b.y), x: Math.round(b.x), h: Math.round(b.height),
    };
  });
}
"""

FIND_POPUP = r"""
() => {
  const list = [];
  document.querySelectorAll('[role="dialog"], [id*="popup"], [id*="Popup"], [id*="dcSele"], [class*="af_dialog"]').forEach(el => {
    const b = el.getBoundingClientRect();
    if (b.width > 250 && b.height > 100) {
      list.push({id: (el.id||''), w: Math.round(b.width), h: Math.round(b.height),
                 text: (el.innerText||'').replace(/\s+/g,' ').slice(0,150)});
    }
  });
  list.sort((a,b) => b.w*b.h - a.w*a.h);
  return list.slice(0, 5);
}
"""

DUMP_SCOPE = r"""
(rootId) => {
  const root = rootId ? document.getElementById(rootId) : document;
  if (!root) return {err: 'no root'};
  const vis = el => { const b = el.getBoundingClientRect(); return b.width > 2 && b.height > 2; };
  const ctrls = [];
  root.querySelectorAll('input, select, button, a[id]').forEach(el => {
    if (!vis(el)) return;
    const b = el.getBoundingClientRect();
    ctrls.push({tag: el.tagName, type: el.type||'', id: (el.id||'').slice(0,72),
                title: (el.getAttribute('title')||el.getAttribute('alt')||'').slice(0,26),
                val: (el.value !== undefined ? String(el.value) : '').slice(0,20),
                checked: (el.type==='checkbox'||el.type==='radio') ? el.checked : undefined,
                x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width)});
  });
  return {text: (root.innerText||'').replace(/\s+/g,' ').slice(0, 500), ctrls: ctrls.slice(0, 50)};
}
"""


def wait_popup(page, timeout=15):
    t0 = time.time()
    while time.time() - t0 < timeout:
        lst = page.evaluate(FIND_POPUP)
        if lst:
            return lst
        time.sleep(1.5)
    return []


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

        # 1) 展开全部
        click_id(page, "pt1:dcIngr:ctbExpandAll::icon", 5)
        nodes = page.evaluate(DUMP_NODES)
        res["节点"] = nodes
        print("=== 节点列表 ===")
        for n in nodes:
            print(f"  [{n['i']:2d}] type={n['type'][:8]:8s} {n['text']}")

        # 2) 选一个「组件」类型节点（非根），点黄球->引用
        target = next((n for n in nodes if n["i"] > 0 and n["type"] == "组件"), None)
        if not target:
            target = next((n for n in nodes if n["i"] > 0), None)
        print("\n选中用于引用的父节点:", target["text"] if target else None)
        if target:
            click_xy(page, target["x"] + 120, target["y"] + target["h"]/2, 4)
            click_id(page, "pt1:dcIngr:ctbAddSemiComponent::popEl", 3)
            if click_deep(page, "引用", 4):
                popups = wait_popup(page)
                res["引用弹窗"] = popups
                print("引用弹窗:", [(x["id"][:40], x["w"], x["h"]) for x in popups])
                if popups:
                    res["引用弹窗内容"] = page.evaluate(DUMP_SCOPE, popups[0]["id"])
                    print("--- 控件 ---")
                    for c in res["引用弹窗内容"]["ctrls"]:
                        ex = f" checked={c['checked']}" if c.get("checked") is not None else ""
                        print(f"  {c['tag']:5s} {c['type']:8s} {c['id'][:60]:60s} val={c['val'][:16]}{ex}")
                    print("文本:", res["引用弹窗内容"]["text"][:220])
                    # 取消
                    page.keyboard.press("Escape"); time.sleep(2)
                    click_deep(page, "取消", 2)
                    page.keyboard.press("Escape"); time.sleep(1.5)
                else:
                    print("!! 引用弹窗未出现")
            else:
                print("!! 黄球下拉里没点到「引用」")

        # 3) 按克重节点 -> 计算器
        weight_node = next((n for n in nodes if n["i"] > 0 and n["text"][:1].isdigit() and "g" in n["text"][:12]), None)
        print("\n按克重节点:", weight_node["text"] if weight_node else None)
        res["按克重节点"] = weight_node
        if weight_node:
            click_xy(page, weight_node["x"] + 130, weight_node["y"] + weight_node["h"]/2, 5)
            icons = page.evaluate("""
              () => Array.from(document.querySelectorAll('img[id], a[id]')).filter(el => {
                const b = el.getBoundingClientRect();
                const t = (el.getAttribute('title')||el.getAttribute('alt')||'') + ' ' + el.id;
                return b.top > 120 && b.width > 5 && b.width < 45 && /计算|calc|Calc|重量|weight/i.test(t);
              }).map(el => { const b = el.getBoundingClientRect();
                return {id: el.id.slice(0,60), title: (el.getAttribute('title')||'').slice(0,24), x: Math.round(b.x), y: Math.round(b.y)}; })
            """)
            print("计算器候选:", icons)
            res["计算器候选"] = icons
            if icons:
                click_xy(page, icons[0]["x"], icons[0]["y"], 3)
                popups = wait_popup(page, 12)
                res["计算弹窗"] = popups
                print("计算弹窗:", [(x["id"][:40], x["text"][:60]) for x in popups])
                if popups:
                    res["计算弹窗内容"] = page.evaluate(DUMP_SCOPE, popups[0]["id"])
                    for c in res["计算弹窗内容"]["ctrls"]:
                        print(f"  {c['tag']:5s} {c['type']:8s} {c['id'][:60]:60s} val={c['val'][:16]}")
                    print("文本:", res["计算弹窗内容"]["text"][:220])
                page.keyboard.press("Escape"); time.sleep(2)
                click_deep(page, "取消", 2)
                page.keyboard.press("Escape"); time.sleep(1.5)

        OUT.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print("\n已写入:", OUT)
        browser.close()


if __name__ == "__main__":
    main()
