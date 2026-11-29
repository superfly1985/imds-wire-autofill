# -*- coding: utf-8 -*-
"""按克重零件添加（模拟）：N0370988 导线 / IMDS 561151725 / 0.48 米
六步：红块建节点 -> 填命名与零件号 -> 黄球引用 -> 搜索并应用 -> 计算器换算 -> 回填重量数量
安全：只操作新建节点；不保存；每步失败即停并 dump 现场；控件用运行时查找。
"""
import json
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"
LOG = Path(__file__).with_name("run_add_weight_part.log.json")

PART_NO = "N0370988"
PART_NAME = "N0370988 Wire"
IMDS_ID = "561151725"
LENGTH_M = "0.48"

steps = []


def log(step, **kw):
    rec = {"step": step, "t": time.strftime("%H:%M:%S"), **kw}
    steps.append(rec)
    print(f"[{rec['t']}] {step}: {json.dumps(kw, ensure_ascii=False)[:300]}")


def rect(page, js, arg=None):
    return page.evaluate(js, arg) if arg is not None else page.evaluate(js)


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


def click_deep(page, text, wait=3.0, root_js=None):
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
    page.mouse.click(pos["x"], pos["y"])
    time.sleep(wait)
    return True


def fill_id(page, eid, value, wait=1.5):
    pos = page.evaluate("""
      (id) => { const el = document.getElementById(id); if (!el) return null;
        const b = el.getBoundingClientRect(); return {x: b.x + b.width/2, y: b.y + b.height/2}; }
    """, eid)
    if not pos:
        return False
    page.mouse.click(pos["x"], pos["y"])
    page.keyboard.press("Control+a")
    page.keyboard.type(value, delay=35)
    page.keyboard.press("Tab")
    time.sleep(wait)
    return True


def nodes(page):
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


def find_popup(page, timeout=15):
    t0 = time.time()
    while time.time() - t0 < timeout:
        lst = page.evaluate("""
          () => {
            const out = [];
            document.querySelectorAll('[role="dialog"], [id*="popup"], [id*="Popup"], [id*="dcSele"], [class*="af_dialog"]').forEach(el => {
              const b = el.getBoundingClientRect();
              if (b.width > 250 && b.height > 100) out.push({id: el.id || '', w: Math.round(b.width), h: Math.round(b.height),
                text: (el.innerText||'').replace(/\\s+/g,' ').slice(0, 200)});
            });
            out.sort((a,b) => b.w*b.h - a.w*a.h);
            return out.slice(0,4);
          }
        """)
        if lst:
            return lst
        time.sleep(1.5)
    return []


def dump_popup_controls(page, root_id):
    return page.evaluate("""
      (rootId) => {
        const root = rootId ? document.getElementById(rootId) : document.body;
        if (!root) return {err: 'no root'};
        const vis = el => { const b = el.getBoundingClientRect(); return b.width > 2 && b.height > 2; };
        const out = [];
        root.querySelectorAll('input, select, button, a[id], td').forEach(el => {
          if (!vis(el)) return;
          if (el.tagName === 'TD' && !(el.getAttribute('role') === 'gridcell' || el.closest('table'))) return;
          const b = el.getBoundingClientRect();
          out.push({tag: el.tagName, type: el.type || '', id: (el.id||'').slice(0,70),
                    text: (el.innerText||'').replace(/\\s+/g,' ').trim().slice(0,24),
                    val: (el.value !== undefined ? String(el.value) : '').slice(0,20),
                    checked: (el.type==='checkbox'||el.type==='radio') ? el.checked : undefined,
                    x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width)});
        });
        return {text: (root.innerText||'').replace(/\\s+/g,' ').slice(0,400), ctrls: out.slice(0, 80)};
      }
    """, root_id)


def main():
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        ctx = browser.contexts[0]
        page = [pg for pg in ctx.pages if "mdsystem" in pg.url][0]

        if "faces/login" in page.url:
            print("!! 登录页，停止"); browser.close(); return
        if not page.evaluate("() => !!document.getElementById('pt1:dcIngr:trStruc')"):
            print("!! 不在成分编辑器，停止"); browser.close(); return

        before = nodes(page)
        log("0_初始节点", count=len(before), texts=[n["text"] for n in before])

        # 1) 选中根节点 -> 红块 -> 节点
        root = before[0]
        page.mouse.click(root["x"] + 120, root["y"] + root["h"]/2)
        time.sleep(3)
        ok = click_id(page, "pt1:dcIngr:ctbAddComponent::popEl", 3)
        log("1a_红块下拉", opened=ok)
        if not ok or not click_deep(page, "节点", 6):
            pop = find_popup(page, 6)
            log("1b_建节点失败", popups=[x["text"][:60] for x in pop])
            LOG.write_text(json.dumps(steps, ensure_ascii=False, indent=2), encoding="utf-8")
            browser.close(); return

        time.sleep(3)
        after_add = nodes(page)
        log("1c_建节点后", count=len(after_add), texts=[n["text"] for n in after_add])
        if len(after_add) <= len(before):
            log("1d_节点数未增加，停止")
            LOG.write_text(json.dumps(steps, ensure_ascii=False, indent=2), encoding="utf-8")
            browser.close(); return

        # 2) 填命名 + 零件号
        f1 = fill_id(page, "pt1:dcIngr:dcDtail:itDescription::content", PART_NAME, 2)
        f2 = fill_id(page, "pt1:dcIngr:dcDtail:itPartItemNo::content", PART_NO, 2)
        log("2_填命名与零件号", name=f1, part=f2)

        # 3) 黄球 -> 引用
        cur = nodes(page)
        newnode = [n for n in cur if n["text"] and PART_NO in n["text"]] or cur[-1:]
        log("3a_新节点定位", node=newnode[0]["text"] if newnode else None)
        if newnode:
            page.mouse.click(newnode[0]["x"] + 130, newnode[0]["y"] + newnode[0]["h"]/2)
            time.sleep(3)
        click_id(page, "pt1:dcIngr:ctbAddSemiComponent::popEl", 3)
        if not click_deep(page, "引用", 4):
            log("3b_黄球引用点击失败")
            LOG.write_text(json.dumps(steps, ensure_ascii=False, indent=2), encoding="utf-8")
            browser.close(); return

        popups = find_popup(page, 20)
        log("3c_引用弹窗", popups=[{"id": x["id"][:40], "w": x["w"], "h": x["h"], "text": x["text"][:80]} for x in popups])
        if not popups:
            LOG.write_text(json.dumps(steps, ensure_ascii=False, indent=2), encoding="utf-8")
            browser.close(); return

        detail = dump_popup_controls(page, popups[0]["id"])
        log("3d_弹窗控件", count=len(detail["ctrls"]))
        for c in detail["ctrls"]:
            print(f"   {c['tag']:5s} {c['type']:8s} {c['id'][:58]:58s} txt={c['text'][:16]:16s} val={c['val'][:14]}")
        print("弹窗文本:", detail["text"][:250])

        LOG.write_text(json.dumps({"steps": steps, "popup": detail}, ensure_ascii=False, indent=2), encoding="utf-8")
        print("\n已写入:", LOG)
        print(">>> 停在这里，弹窗保持打开，供下一步继续")
        browser.close()


if __name__ == "__main__":
    main()
