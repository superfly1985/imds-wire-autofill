# -*- coding: utf-8 -*-
"""指纹摸排 part2：组件查找 + 收件箱 + 发件箱。

导航一律走真实鼠标点击；每步等待 URL/Tab 变化，单步最长 60 秒。
只读：不点保存/提交/删除。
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
  const inputs = contentIds.filter(i => /it[A-Z]/.test(i)).slice(0, 10);
  const grids = Array.from(document.querySelectorAll('table[id]'))
    .filter(t => /t[A-Za-z]*Res|tSent|tRecv/i.test(t.id) && !/::afrSI/.test(t.id))
    .map(t => ({id: t.id.slice(0, 70), rows: t.querySelectorAll('tr[role="row"]').length}));
  const tabs = Array.from(document.querySelectorAll('a[id*="sdi"]')).map(a => ({
    text: (a.innerText||'').trim(),
    selected: a.className.includes('p_AFSelected'),
    disabled: a.className.includes('p_AFDisabled'),
  }));
  return {
    url: location.href.split('?')[0],
    selTab: (tabs.find(t => t.selected) || {}).text || '',
    sfRegions, inputs, grids, tabs,
    subTabs: Array.from(document.querySelectorAll('a[id*="tti"], a[id*="tab"]')).map(a => (a.innerText||'').trim()).filter(Boolean).slice(0, 6),
  };
}
"""


def menu_open(page):
    return page.evaluate("""
      () => {
        const cands = Array.from(document.querySelectorAll('td, div, li, a')).filter(el => {
          const t = (el.textContent||'').trim(); const b = el.getBoundingClientRect();
          return /^(组件查找|半成组件查找|材料查找|MDS\\/组件单元 查找)$/.test(t) && b.width > 90 && b.width < 300 && b.height > 10 && b.height < 40 && b.top > 55;
        });
        return cands.length;
      }
    """)


def open_menu(page, label="功能"):
    if menu_open(page) > 0:
        return True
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
    return menu_open(page) > 0


def click_menu_item(page, text):
    pos = page.evaluate("""
      (text) => {
        const out = [];
        document.querySelectorAll('td, div, li, a').forEach(el => {
          const t = (el.textContent||'').trim();
          const r = el.getBoundingClientRect();
          if (t === text && r.width > 90 && r.width < 300 && r.height > 10 && r.height < 40 && r.top > 55)
            out.push({x: r.x + r.width/2, y: r.y + r.height/2});
        });
        return out[0] || null;
      }
    """, text)
    if not pos:
        return False
    page.mouse.click(pos["x"], pos["y"])
    return True


def click_toolbar(page, label):
    """点顶部工具栏按钮（收件箱/发件箱）。"""
    pos = page.evaluate("""
      (label) => {
        const out = [];
        document.querySelectorAll('td, a, div, span').forEach(el => {
          const t = (el.textContent||'').trim();
          const r = el.getBoundingClientRect();
          if (t === label && r.width > 20 && r.width < 200 && r.height > 10 && r.height < 40 && r.top < 90)
            out.push({x: r.x + r.width/2, y: r.y + r.height/2});
        });
        return out[0] || null;
      }
    """, label)
    if not pos:
        return False
    page.mouse.click(pos["x"], pos["y"])
    return True


def wait_until(page, cond_js, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if page.evaluate(cond_js):
            return True, round(time.time() - t0, 1)
        time.sleep(2)
    return False, round(time.time() - t0, 1)


def main():
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        ctx = browser.contexts[0]
        page = [pg for pg in ctx.pages if "mdsystem" in pg.url][0]

        # 1) 组件查找
        if open_menu(page) and click_menu_item(page, "组件查找"):
            ok, secs = wait_until(page, "() => ((document.querySelector('a[id*=\"sdi\"].p_AFSelected')||{}).innerText||'').trim() === '组件查找'")
            if ok:
                data["组件查找"] = page.evaluate(PROBE)
                print(f"[组件查找] OK {secs}s | sf={data['组件查找']['sfRegions']}")
            else:
                print(f"[组件查找] 超时 {secs}s")
        else:
            print("[组件查找] 菜单操作失败")

        # 2) 收件箱
        if click_toolbar(page, "收件箱"):
            ok, secs = wait_until(page, "() => location.href.includes('sentReceivedSearch')")
            if ok:
                time.sleep(3)
                data["收件箱"] = page.evaluate(PROBE)
                print(f"[收件箱] OK {secs}s | url={data['收件箱']['url']} | subTabs={data['收件箱']['subTabs']} | grids={[g['rows'] for g in data['收件箱']['grids']]}")
            else:
                print(f"[收件箱] 跳转超时 {secs}s")

        # 3) 发件箱（收件箱页内 Tab 或工具栏）
        if click_toolbar(page, "发件箱"):
            time.sleep(5)
            data["发件箱"] = page.evaluate(PROBE)
            print(f"[发件箱] url={data['发件箱']['url']} | selTab={data['发件箱']['selTab']!r} | grids={[g['rows'] for g in data['发件箱']['grids']]}")

        # 4) 回到 MDS 查找页（收尾，方便用户继续）
        if click_toolbar(page, "MDS/组件单元查找"):
            ok, _ = wait_until(page, "() => location.href.includes('datasheetSearch')")
            print("[回查找页]", "OK" if ok else "失败")

        OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print("已写入:", OUT)
        browser.close()


if __name__ == "__main__":
    main()
