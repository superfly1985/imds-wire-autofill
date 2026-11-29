# -*- coding: utf-8 -*-
"""IMDS 页面指纹摸排：4 个查找页逐一走一遍，记录指纹。

安全约束：只做菜单/Tab 导航与只读读取，绝不点保存/提交/删除。
每步轮询等待界面变化，单步最长 60 秒；任何一步超时就停下报告，不硬闯。
结果写入 docs/官网探索归档/页面指纹.json
"""
import json
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"
OUT = Path(__file__).with_name("页面指纹.json")

PROBE = r"""
() => {
  const txt = document.body.innerText || '';
  const contentIds = Array.from(document.querySelectorAll('[id$="::content"]')).map(e => e.id);
  const sfRegions = Array.from(new Set(contentIds.filter(i => /sf[A-Za-z]+LU/.test(i)).map(i => i.split(':')[2])));
  const inputs = contentIds.filter(i => /it[A-Z]/.test(i)).slice(0, 8);
  const grids = Array.from(document.querySelectorAll('table[id]'))
    .filter(t => /t[A-Za-z]*Res|tSent|tRecv/i.test(t.id) && !/::afrSI/.test(t.id))
    .map(t => ({id: t.id.slice(0, 70), rows: t.querySelectorAll('tr[role="row"]').length}));
  const tabs = Array.from(document.querySelectorAll('a[id*="sdi"]')).map(a => ({
    text: (a.innerText||'').trim().replace(/\s*\*$/,''),
    selected: a.className.includes('p_AFSelected'),
    disabled: a.className.includes('p_AFDisabled'),
  }));
  const treeMarkers = ['展开所选节点','仅删除此节点','节点ID','节点数量计算'].filter(k => txt.includes(k));
  return {
    url: location.href.split('?')[0],
    selTab: (tabs.find(t => t.selected) || {}).text || '',
    sfRegions, inputs, grids, tabs, treeMarkers,
    dirty: tabs.some(t => t.text !== (document.querySelector('a[id*="sdi"].p_AFSelected')||{}).innerText),
    hasLanding: txt.includes('Landing Page and Search'),
  };
}
"""

TARGETS = ["组件查找", "半成组件查找", "材料查找", "MDS/组件单元 查找"]


def open_menu(page, label="功能"):
    """用真实鼠标点击菜单按钮（取最后一个匹配元素，避免点到内层 span）。"""
    pos = page.evaluate("""
      (label) => {
        const cands = Array.from(document.querySelectorAll('td, span, a, div')).filter(el => {
          const t = (el.textContent||'').trim(); const b = el.getBoundingClientRect();
          return t === label && b.width > 0 && b.top < 90 && b.height < 40;
        });
        if (!cands.length) return null;
        const b = cands[cands.length-1].getBoundingClientRect();
        return {x: b.x + b.width/2, y: b.y + b.height/2};
      }
    """, label)
    if not pos:
        return False
    page.mouse.click(pos["x"], pos["y"])
    time.sleep(2.5)
    return True


def click_menu_item(page, text):
    pos = page.evaluate("""
      (text) => {
        const out = [];
        document.querySelectorAll('td, div, li, a').forEach(el => {
          const t = (el.textContent||'').trim();
          const r = el.getBoundingClientRect();
          if (t === text && r.width > 90 && r.width < 300 && r.height > 10 && r.height < 40 && r.top > 60)
            out.push({x: r.x + r.width/2, y: r.y + r.height/2});
        });
        return out[0] || null;
      }
    """, text)
    if not pos:
        return False
    page.mouse.click(pos["x"], pos["y"])
    return True


def wait_tab(page, expect, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        sel = page.evaluate("() => (document.querySelector('a[id*=\"sdi\"].p_AFSelected')||{}).innerText || ''")
        if sel.strip() == expect:
            return True, round(time.time() - t0, 1)
        time.sleep(2)
    return False, round(time.time() - t0, 1)


def main():
    result = {}
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        ctx = browser.contexts[0]
        page = [pg for pg in ctx.pages if "mdsystem" in pg.url][0]

        for target in TARGETS:
            open_menu(page, "功能")
            if not click_menu_item(page, target):
                result[target] = {"error": "菜单项未找到"}
                print(f"[{target}] 菜单项未找到")
                continue
            ok, secs = wait_tab(page, target)
            if not ok:
                result[target] = {"error": f"等待切换超时 {secs}s"}
                print(f"[{target}] 切换超时 {secs}s，停止摸排")
                break
            fp = page.evaluate(PROBE)
            result[target] = fp
            print(f"[{target}] OK {secs}s | sf={fp['sfRegions']} | grid={[g['id'].split(':')[-1] for g in fp['grids']]} | 灰={[t['text'] for t in fp['tabs'] if t['disabled']]}")

        OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print("已写入:", OUT)
        browser.close()


if __name__ == "__main__":
    main()
