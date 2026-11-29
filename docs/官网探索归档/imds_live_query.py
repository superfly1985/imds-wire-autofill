# -*- coding: utf-8 -*-
"""IMDS 官网只读查询:connect_over_cdp 连接用户浏览器,搜索两个零件号对比。
铁律:绝不 goto、不清存储、只做页面内查询操作(填零件号+点查找按钮+读结果)。
"""
import sys
import time
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"

def main():
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        ctx = browser.contexts[0]
        pages = [pg for pg in ctx.pages if "mdsystem" in pg.url]
        if not pages:
            print("NO_IMDS_TAB"); return
        page = pages[0]
        print("PAGE:", page.url[:100])
        # 读当前零件号输入框的值与按钮列表(只读 snapshot)
        inputs = page.locator("input[title*='零件'], input[name*='part'], input[id*='part']").all()
        print("part inputs:", len(inputs))
        # ADF 页面按钮:找出含 执行/查找/搜索 文字的按钮
        for sel in ["button", "a.goButton", "div.x25", "[title*='查找']", "[title*='执行']"]:
            els = page.locator(sel).all()
            if els:
                texts = []
                for e in els[:15]:
                    try:
                        t = (e.inner_text() or e.get_attribute("title") or "").strip()
                        if t: texts.append(t[:20])
                    except Exception:
                        pass
                if texts:
                    print(f"SEl {sel}: {texts}")
        browser.close()  # 仅断开 CDP 连接,不关闭用户浏览器

main()
