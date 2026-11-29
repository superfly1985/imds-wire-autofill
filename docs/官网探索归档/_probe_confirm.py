# -*- coding: utf-8 -*-
"""探查『您想保存修改吗？』确认框的 DOM 结构（不点击任何东西）。"""
from playwright.sync_api import sync_playwright
import run_guarded as G

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://localhost:9222")
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page); G.CUR["m"] = "PROBE"
    print("URL:", page.url)
    info = page.evaluate("""() => {
        const out = {dlg: [], btns: [], glass: 0, text: ''};
        out.glass = document.querySelectorAll('.AFModalGlassPane').length;
        ['.AFDialog', '.af_dialog', '.AFPopupWindow', '.AFPanelWindow', '[id*=dlg]'].forEach(s => {
            document.querySelectorAll(s).forEach(e => {
                const b = e.getBoundingClientRect();
                out.dlg.push(s + ' | ' + (e.id||'') + ' | ' + Math.round(b.width) + 'x' + Math.round(b.height)
                             + ' | vis=' + (getComputedStyle(e).display) + ' | ' + (e.innerText||'').replace(/\\s+/g,' ').slice(0,60));
            });
        });
        document.querySelectorAll('a,button,span,td').forEach(e => {
            const t = (e.innerText||'').trim();
            if (['是','否','取消','确定'].includes(t)) {
                const b = e.getBoundingClientRect();
                if (b.width > 1) out.btns.push(t + ' | ' + e.tagName + ' | id=' + (e.id||'-')
                    + ' | w=' + Math.round(b.width) + ' | x=' + Math.round(b.x) + ' y=' + Math.round(b.y)
                    + ' | parent=' + ((e.parentElement||{}).id||'-') + ' | cls=' + (e.className||'').toString().slice(0,40));
            }
        });
        return out;
    }""")
    print("遮罩数:", info["glass"])
    print("--- 对话框 ---")
    for x in info["dlg"]:
        print("   ", x)
    print("--- 按钮 ---")
    for x in info["btns"]:
        print("   ", x)
    page.screenshot(path="_probe_confirm.png")
    b.close()
