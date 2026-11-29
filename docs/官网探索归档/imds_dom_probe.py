# -*- coding: utf-8 -*-
"""DOM 探查:列出 datasheetSearch 页的输入框与按钮(只读)。"""
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"

def main():
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        ctx = browser.contexts[0]
        page = [pg for pg in ctx.pages if "mdsystem" in pg.url][0]
        print("URL:", page.url[:90])
        print("=== INPUTS ===")
        for e in page.locator("input[type='text'], input:not([type])").all():
            try:
                if not e.is_visible():
                    continue
                info = {
                    "id": e.get_attribute("id") or "",
                    "name": e.get_attribute("name") or "",
                    "title": e.get_attribute("title") or "",
                    "val": (e.input_value() or "")[:30],
                }
                print("IN id=%(id)s name=%(name)s title=%(title)s val=%(val)r" % info)
            except Exception:
                pass
        print("=== BUTTONS/LINKS(可点击文本) ===")
        seen = set()
        for e in page.locator("button, a, [onclick], input[type='button'], input[type='submit'], span[onclick]").all():
            try:
                if not e.is_visible():
                    continue
                t = (e.inner_text() or e.get_attribute("title") or e.get_attribute("value") or "").strip()
                key = t[:30]
                if t and key not in seen:
                    seen.add(key)
                    print("BTN id=%s tag=%s text=%r" % (
                        (e.get_attribute("id") or "")[:40], e.evaluate("el.tagName"), t[:30]))
            except Exception:
                pass
        browser.close()

main()
