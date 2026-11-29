# -*- coding: utf-8 -*-
"""实测三种填值方式是否在 ADF 输入框上生效。
每个方法都把「名称」框写回它当前的原值，最后值不变（不产生任何数据改动，也不 Tab 提交）。"""
import time
from playwright.sync_api import sync_playwright
import run_guarded as G

EID = "pt1:dcIngr:dcDtail:itDescription::content"

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://localhost:9222")
    ctx = b.contexts[0]
    page = next(pg for pg in ctx.pages if "mdsystem" in pg.url)
    G.install_watch(page); G.CUR["m"] = "PROBE"

    def val():
        return page.evaluate("(i) => { const e = document.getElementById(i); return e ? e.value : null; }", EID)

    orig = val()
    print("原值:", repr(orig))
    if not orig:
        raise SystemExit("名称为空，不适合测试")

    def prep():
        page.evaluate("(i) => { const e = document.getElementById(i); e.focus(); e.select(); }", EID)
        page.keyboard.press("Delete")
        time.sleep(0.15)
        return val()

    # ① insertText（等价于一次性粘贴，无逐字按键）
    print("① 清空后:", repr(prep()))
    page.evaluate("(i) => document.getElementById(i).focus()", EID)
    t = time.time()
    page.keyboard.insert_text(orig)
    dt = time.time() - t
    print(f"① insertText: {val()!r}  {dt:.3f}s  {'OK' if val() == orig else '不一致'}")

    # ② 剪贴板 + Ctrl+V
    try:
        ctx.grant_permissions(["clipboard-read", "clipboard-write"]); perm = "ok"
    except Exception as e:
        perm = "grant失败:" + str(e)[:30]
    w = page.evaluate("""async (t) => { try { await navigator.clipboard.writeText(t); return 'ok'; }
        catch (e) { return 'ERR ' + e.name; } }""", orig)
    print("② 剪贴板:", perm, "/", w)
    print("② 清空后:", repr(prep()))
    page.evaluate("(i) => document.getElementById(i).focus()", EID)
    t = time.time()
    page.keyboard.press("Control+V")
    time.sleep(0.2)
    print(f"② 粘贴: {val()!r}  {time.time()-t:.3f}s  {'OK' if val() == orig else '不一致'}")

    # ③ 逐字（现状 60ms/字符）
    print("③ 清空后:", repr(prep()))
    page.evaluate("(i) => document.getElementById(i).focus()", EID)
    t = time.time()
    page.keyboard.type(orig, delay=60)
    print(f"③ 逐字60ms: {val()!r}  {time.time()-t:.3f}s  {'OK' if val() == orig else '不一致'}")

    # 还原
    if val() != orig:
        prep(); page.evaluate("(i) => document.getElementById(i).focus()", EID)
        page.keyboard.insert_text(orig)
    print("最终:", repr(val()), "与原值一致:", val() == orig)
    b.close()
