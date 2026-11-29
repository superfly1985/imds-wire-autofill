# -*- coding: utf-8 -*-
"""单次连接完成三处探查（只读，不点 应用/计算/保存）：
  A. 红块（添加组件）下拉菜单项
  B. 黄球（添加半成组件）下拉菜单项 + 「引用」搜索弹窗全部控件
  C. 半成组件引用节点的计算器图标 + 计算弹窗控件
输出：docs/官网探索归档/弹窗探查.json （同时打印摘要）

铁律：一条连接做完；不 goto；不点应用/计算/保存/删除；结束前把弹窗取消干净。
"""
import json
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"
OUT = Path(__file__).with_name("弹窗探查.json")

DUMP_DIALOG = r"""
() => {
  const vis = (el) => { const b = el.getBoundingClientRect(); return b.width > 2 && b.height > 2; };
  const controls = [];
  document.querySelectorAll('input, select, button, a[role="button"], textarea').forEach(el => {
    if (!vis(el)) return;
    const b = el.getBoundingClientRect();
    controls.push({
      tag: el.tagName, type: el.type || '', id: (el.id || '').slice(0, 70),
      title: (el.getAttribute('title') || el.getAttribute('alt') || '').slice(0, 30),
      label: (el.closest('td,tr,div') ? (el.closest('td,tr,div').innerText || '') : '').replace(/\s+/g, ' ').trim().slice(0, 40),
      value: (el.value !== undefined ? String(el.value) : '').slice(0, 30),
      checked: el.type === 'checkbox' || el.type === 'radio' ? el.checked : undefined,
      x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width),
    });
  });
  const dlg = Array.from(document.querySelectorAll('[role="dialog"], .af_dialog_container'))
    .filter(d => d.getBoundingClientRect().width > 100)
    .map(d => (d.innerText || '').replace(/\s+/g, ' ').slice(0, 300));
  return {dialogTexts: dlg, controls: controls.slice(0, 60)};
}
"""

MENU_ITEMS = r"""
() => Array.from(document.querySelectorAll('[role="menuitem"], .af_menu_item, td.x19c, a[id*="mi"]'))
  .filter(el => { const b = el.getBoundingClientRect(); return b.width > 40 && b.height > 8 && b.top > 50; })
  .map(el => ({text: (el.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 30),
               id: (el.id || '').slice(0, 50),
               x: Math.round(el.getBoundingClientRect().x), y: Math.round(el.getBoundingClientRect().y)}))
  .filter(v => v.text)
  .slice(0, 15)
"""


def click_id(page, eid, wait=2.5):
    pos = page.evaluate("""
      (id) => { const el = document.getElementById(id); if (!el) return null;
        const b = el.getBoundingClientRect(); if (b.width < 1) return null;
        return {x: b.x + b.width/2, y: b.y + b.height/2}; }
    """, eid)
    if not pos:
        return False
    page.mouse.click(pos["x"], pos["y"])
    time.sleep(wait)
    return True


def click_text(page, text, extra=""):
    pos = page.evaluate("""
      (arg) => {
        const [text, extra] = arg;
        let found = null;
        document.querySelectorAll('td, div, a, span, li').forEach(el => {
          if (found) return;
          const t = (el.innerText || '').trim();
          const b = el.getBoundingClientRect();
          if (t === text && b.width > 20 && b.height > 8 && b.height < 45) {
            found = {x: b.x + b.width/2, y: b.y + b.height/2};
          }
        });
        return found;
      }
    """, [text, extra])
    if not pos:
        return False
    page.mouse.click(pos["x"], pos["y"])
    time.sleep(2.5)
    return True


def cancel_dialog(page):
    """用 Esc 或 取消 按钮关掉弹窗。"""
    page.keyboard.press("Escape")
    time.sleep(2)
    if click_text(page, "取消"):
        time.sleep(1.5)
    return True


def open_record(page, part):
    """在查找页搜索零件号并双击打开记录，等到结构树出现。全部走 UI，不改 URL。"""
    # 起点：MDS/组件单元 查找 Tab
    tab = page.evaluate("() => (document.querySelector('a[id*=\"sdi\"].p_AFSelected')||{}).innerText||''")
    if tab.strip() != "MDS/组件单元 查找":
        pos = page.evaluate("""
          () => { const el = document.getElementById('pt1:pt_ctbToolBarSearchAll::icon');
            if (!el) return null; const b = el.getBoundingClientRect();
            return {x: b.x + b.width/2, y: b.y + b.height/2}; }
        """)
        if pos:
            page.mouse.click(pos["x"], pos["y"])
            time.sleep(1.5)
            page.keyboard.press("Enter")
            time.sleep(6)

    inp = page.evaluate("""
      () => { const el = document.getElementById('pt1:dcSear:sfMdsLU:dcSearP:itPartNum::content');
        if (!el) return null; const b = el.getBoundingClientRect();
        return {x: b.x + b.width/2, y: b.y + b.height/2}; }
    """)
    if not inp:
        print("!! 找不到零件号输入框")
        return False
    page.mouse.click(inp["x"], inp["y"])
    page.keyboard.press("Control+a")
    page.keyboard.type(part, delay=40)
    page.keyboard.press("Tab")
    time.sleep(1)

    find = page.evaluate("""
      () => {
        const pane = document.getElementById('pt1:dcSear') || document;
        for (const a of pane.querySelectorAll('a')) {
          if ((a.innerText||'').trim() === '查找' && a.getBoundingClientRect().width > 2) {
            const b = a.getBoundingClientRect();
            return {x: b.x + b.width/2, y: b.y + b.height/2};
          }
        }
        return null;
      }
    """)
    if not find:
        print("!! 找不到查找按钮")
        return False
    page.mouse.click(find["x"], find["y"])

    # 等结果行
    row = None
    for _ in range(20):
        time.sleep(3)
        row = page.evaluate("""
          (kw) => {
            let hit = null;
            document.querySelectorAll('tr').forEach(tr => {
              if (!hit && (tr.innerText||'').includes(kw) && tr.querySelector('td')) hit = tr;
            });
            if (!hit) return null;
            const b = hit.getBoundingClientRect();
            return {x: b.x + 300, y: b.y + b.height/2, text: (hit.innerText||'').replace(/\\s+/g,' ').slice(0,100)};
          }
        """, part)
        if row:
            break
    if not row:
        print("!! 没等到搜索结果")
        return False
    print("命中:", row["text"])
    page.mouse.dblclick(row["x"], row["y"])

    for _ in range(40):
        time.sleep(3)
        if page.evaluate("() => !!document.getElementById('pt1:dcIngr:trStruc')"):
            print("已打开成分视图")
            time.sleep(3)
            return True
    print("!! 记录打开超时")
    return False


def main():
    result = {}
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        ctx = browser.contexts[0]
        page = [pg for pg in ctx.pages if "mdsystem" in pg.url][0]

        # 0) 登录态 + 视图自检
        url = page.url
        if "faces/login" in url:
            print("!! 当前在登录页，请先登录后再跑")
            browser.close()
            return
        tab = page.evaluate("() => (document.querySelector('a[id*=\"sdi\"].p_AFSelected')||{}).innerText||''")
        has_tree = page.evaluate("() => !!document.getElementById('pt1:dcIngr:trStruc')")
        print(f"URL={url[:70]}\nTab={tab!r}  树存在={has_tree}")
        if not has_tree:
            print("当前不在编辑器，自动打开 30G971558AB ...")
            if not open_record(page, "30G971558AB"):
                print("!! 打开记录失败，停止")
                browser.close()
                return

        # 1) 选中根节点
        page.evaluate("""
          () => {
            const tree = document.getElementById('pt1:dcIngr:trStruc');
            const first = tree.querySelector('tr[role="treeitem"]');
            const b = first.getBoundingClientRect();
            window.__rootPos = {x: b.x + 100, y: b.y + b.height/2};
          }
        """)
        root = page.evaluate("() => window.__rootPos")
        page.mouse.click(root["x"], root["y"])
        time.sleep(3)
        print("已选中根节点")

        # A) 红块下拉
        if click_id(page, "pt1:dcIngr:ctbAddComponent::popEl"):
            result["A_红块下拉"] = page.evaluate(MENU_ITEMS)
            print("A 红块下拉:", [i["text"] for i in result["A_红块下拉"]])
            page.keyboard.press("Escape"); time.sleep(1.5)

        # B1) 黄球下拉
        if click_id(page, "pt1:dcIngr:ctbAddSemiComponent::popEl"):
            result["B_黄球下拉"] = page.evaluate(MENU_ITEMS)
            print("B 黄球下拉:", [i["text"] for i in result["B_黄球下拉"]])
            page.keyboard.press("Escape"); time.sleep(1.5)

        # B2) 黄球 -> 引用 -> 搜索弹窗结构
        if click_id(page, "pt1:dcIngr:ctbAddSemiComponent::popEl"):
            if click_text(page, "引用", "menu"):
                time.sleep(3)
                result["B_引用弹窗"] = page.evaluate(DUMP_DIALOG)
                print("B 引用弹窗 控件数:", len(result["B_引用弹窗"]["controls"]))
                cancel_dialog(page)
            else:
                print("!! 黄球下拉里没找到「引用」")

        # C) 计算器：选中按克重节点（节点文本含 g 前缀，如 0.024gCoroplast）
        picked = page.evaluate("""
          () => {
            const tree = document.getElementById('pt1:dcIngr:trStruc');
            let hit = null;
            tree.querySelectorAll('tr[role="treeitem"]').forEach(tr => {
              const t = (tr.innerText || '').trim();
              if (!hit && /^\\d+(\\.\\d+)?g/.test(t)) hit = tr;   // 形如 0.024gXXX / 11.094gXXX
            });
            if (!hit) return null;
            const b = hit.getBoundingClientRect();
            return {x: b.x + 120, y: b.y + b.height/2, text: (hit.innerText||'').trim().slice(0,50)};
          }
        """)
        result["C_按克重节点"] = picked
        print("C 按克重节点:", picked)
        if picked:
            page.mouse.click(picked["x"], picked["y"])
            time.sleep(4)
            icons = page.evaluate("""
              () => Array.from(document.querySelectorAll('img[id], a[id]')).filter(el => {
                const b = el.getBoundingClientRect();
                const t = (el.getAttribute('title') || el.getAttribute('alt') || '');
                return b.top > 130 && b.width > 6 && b.width < 40 && /计算|calc|Calc|重量|Wght/i.test(t + el.id);
              }).map(el => { const b = el.getBoundingClientRect();
                return {id: el.id.slice(0,60), title: (el.getAttribute('title')||'').slice(0,20), x: Math.round(b.x), y: Math.round(b.y)}; })
            """)
            result["C_计算器候选"] = icons
            print("C 计算器候选:", icons)
            if icons:
                page.mouse.click(icons[0]["x"], icons[0]["y"])
                time.sleep(3)
                result["C_计算弹窗"] = page.evaluate(DUMP_DIALOG)
                print("C 计算弹窗 控件数:", len(result["C_计算弹窗"]["controls"]))
                cancel_dialog(page)

        OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print("\n已写入:", OUT)
        browser.close()


if __name__ == "__main__":
    main()
