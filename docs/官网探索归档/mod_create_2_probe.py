# -*- coding: utf-8 -*-
"""第 2 步：在组件查找页按 Alt+Shift+1，看新建组件弹窗的结构（不提交）。"""
import time
from playwright.sync_api import sync_playwright
import run_guarded as G

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://localhost:9222")
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    G.install_watch(page); G.CUR["m"] = "NEW"
    G.kill_glass(page, "NEW")
    print("按 Alt+Shift+1 ...", flush=True)
    page.keyboard.press("Alt+Shift+1")
    G.slp(2.0)
    G.settle(page, 0.5, 20)
    print("URL:", page.url[-50:], flush=True)
    info = page.evaluate("""() => {
        const out = {dlgs: [], inputs: [], labels: [], btns: []};
        document.querySelectorAll('.AFDialog, .AFPopupWindow, [id*=popupContainer]').forEach(e => {
            const b = e.getBoundingClientRect();
            if (b.width > 100 && getComputedStyle(e).display !== 'none')
                out.dlgs.push((e.id||'-') + ' ' + Math.round(b.width) + 'x' + Math.round(b.height)
                              + ' | ' + (e.innerText||'').replace(/\\s+/g,' ').slice(0, 90));
        });
        document.querySelectorAll('input[id], select[id], textarea[id]').forEach(e => {
            const b = e.getBoundingClientRect();
            if (b.width < 5) return;
            out.inputs.push((e.id||'-') + ' |' + e.tagName + '| w=' + Math.round(b.width)
                            + ' val=' + JSON.stringify((e.value||'').slice(0,24)));
        });
        document.querySelectorAll('a,td,span').forEach(e => {
            const t = (e.innerText||'').trim();
            if (['创建','确定','取消','保存','是','否','下一步'].includes(t)) {
                const b = e.getBoundingClientRect();
                if (b.width > 1) out.btns.push(t + ' |' + e.tagName + '| parent=' + ((e.parentElement||{}).id||'-'));
            }
        });
        return out;
    }""")
    print("--- 弹窗 ---")
    for x in info["dlgs"][:4]: print("  ", x)
    print("--- 输入框 ---")
    for x in info["inputs"][:24]: print("  ", x)
    print("--- 按钮 ---")
    for x in info["btns"][:10]: print("  ", x)
    page.screenshot(path="_module_new_dlg.png")
    b.close()
