# -*- coding: utf-8 -*-
"""页面指纹摸排 part3：用工具栏稳定 ID 导航（不用坐标）。

覆盖：4 个查找页 + 收件箱 + 发件箱，最后回到 MDS 查找页。
安全：只点查找/收件箱/发件箱这类只读入口，绝不点 保存/检查/新建/退出。
"""
import json
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"
OUT = Path(__file__).with_name("页面指纹.json")

BTN = {
    "组件查找": "pt1:pt_ctbToolBarSearchComponent::icon",
    "半成组件查找": "pt1:pt_ctbToolBarSearchSemicomponent::icon",
    "材料查找": "pt1:pt_ctbToolBarSearchMaterial::icon",
    "MDS/组件单元 查找": "pt1:pt_ctbToolBarSearchAll::icon",
    "收件箱": "pt1:pt_ctbToolBarInbound::icon",
    "发件箱": "pt1:pt_ctbToolBarOutbound::icon",
}


def click_toolbar(page, name):
    """按稳定 id 取坐标，再用真实鼠标点击（ADF id 含冒号，Playwright 选择器不可靠）。"""
    pos = page.evaluate("""
      (eid) => {
        const el = document.getElementById(eid);
        if (!el) return null;
        const b = el.getBoundingClientRect();
        if (b.width < 1) return null;
        return {x: b.x + b.width/2, y: b.y + b.height/2};
      }
    """, BTN[name])
    if not pos:
        return False
    page.mouse.click(pos["x"], pos["y"])
    return True

PROBE = r"""
() => {
  const txt = document.body.innerText || '';
  const ids = Array.from(document.querySelectorAll('[id$="::content"]')).map(e => e.id);
  const sfRegions = Array.from(new Set(ids.filter(i => /sf[A-Za-z]+LU/.test(i)).map(i => i.split(':')[2])));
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
    sfRegions,
    inputs: ids.filter(i => /it[A-Z]/.test(i)).map(i => i.split(':').slice(-2)[0]).slice(0, 8),
    grids, tabs,
  };
}
"""


def wait_for(page, js, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if page.evaluate(js):
            return True, round(time.time() - t0, 1)
        time.sleep(2)
    return False, round(time.time() - t0, 1)


def main():
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        ctx = browser.contexts[0]
        page = [pg for pg in ctx.pages if "mdsystem" in pg.url][0]

        # 1) 4 个查找页
        for name in ["组件查找", "半成组件查找", "材料查找", "MDS/组件单元 查找"]:
            click_toolbar(page, name)
            ok, secs = wait_for(page, f"() => ((document.querySelector('a[id*=\"sdi\"].p_AFSelected')||{{}}).innerText||'').trim() === {json.dumps(name, ensure_ascii=False)}")
            if not ok:
                print(f"[{name}] 切换超时 {secs}s")
                continue
            fp = page.evaluate(PROBE)
            data[name] = fp
            print(f"[{name}] OK {secs}s | selTab={fp['selTab']!r} | sf={fp['sfRegions']} | 灰={[t['text'] for t in fp['tabs'] if t['disabled']]}")

        # 2) 收件箱
        click_toolbar(page, "收件箱")
        ok, secs = wait_for(page, "() => location.href.includes('sentReceivedSearch')")
        if ok:
            time.sleep(3)
            fp = page.evaluate(PROBE)
            data["收件箱"] = fp
            print(f"[收件箱] OK {secs}s | url={fp['url']} | selTab={fp['selTab']!r} | grids={[g['rows'] for g in fp['grids']]}")
        else:
            print(f"[收件箱] 超时 {secs}s")

        # 3) 发件箱
        click_toolbar(page, "发件箱")
        time.sleep(6)
        fp = page.evaluate(PROBE)
        data["发件箱"] = fp
        print(f"[发件箱] url={fp['url']} | selTab={fp['selTab']!r} | grids={[g['rows'] for g in fp['grids']]}")

        # 4) 回 MDS 查找页
        click_toolbar(page, "MDS/组件单元 查找")
        ok, secs = wait_for(page, "() => location.href.includes('datasheetSearch')")
        print("[回查找页]", "OK " + str(secs) + "s" if ok else "失败")

        OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print("已写入:", OUT)
        browser.close()


if __name__ == "__main__":
    main()
