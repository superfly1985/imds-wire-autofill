# -*- coding: utf-8 -*-
"""第 5 步：点详情面板「计算」-> 填长度 0.48 米 -> 计算 -> 验证重量回填。
只改这个新建的半成组件节点，不动其它节点。
"""
import json
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"
OUT = Path(__file__).with_name("run_step5.log.json")
LENGTH = "0.48"
log = []


def rec(name, **kw):
    log.append({"step": name, "t": time.strftime("%H:%M:%S"), **kw})
    print(f"[{time.strftime('%H:%M:%S')}] {name}: {json.dumps(kw, ensure_ascii=False)[:300]}")


def find_calc_link(page):
    return page.evaluate("""
      () => {
        const out = [];
        document.querySelectorAll('a, td, span, div').forEach(el => {
          const t = (el.innerText||'').trim();
          const b = el.getBoundingClientRect();
          if (t === '计算' && b.width > 10 && b.width < 200 && b.height > 6 && b.height < 40 && b.top > 120)
            out.push({x: b.x + b.width/2, y: b.y + b.height/2, w: b.width, h: b.height, tag: el.tagName});
        });
        out.sort((a,b) => a.w*a.h - b.w*b.h);
        return out;
      }
    """)


def dump_frames(page):
    return [{"id": f.name or "", "url": (f.url or "")[:90]} for f in page.frames]


def main():
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        ctx = browser.contexts[0]
        page = [pg for pg in ctx.pages if "mdsystem" in pg.url][0]
        if "faces/login" in page.url:
            print("!! 登录页，停止"); browser.close(); return

        before = page.evaluate("""
          () => {
            const w = document.getElementById('pt1:dcIngr:dcDtail:iWeight::content');
            const sel = document.getElementById('pt1:dcIngr:trStruc').querySelector('tr.p_AFSelected');
            return {weight: w ? w.value : null, node: sel ? (sel.innerText||'').trim().slice(0,60) : null};
          }
        """)
        rec("0_当前", **before)

        cands = find_calc_link(page)
        rec("1_计算入口", cands=cands[:5])
        if not cands:
            log and OUT.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
            browser.close(); return
        page.mouse.click(cands[0]["x"], cands[0]["y"])
        time.sleep(5)

        rec("2_弹窗后frames", frames=dump_frames(page))

        # 定位计算弹窗：优先 iframe，其次 popup 容器
        calc_fr = next((f for f in page.frames if any(k in (f.url or "").lower() for k in ("calc", "weight"))), None)
        scope_desc = ""
        if calc_fr:
            scope_desc = "iframe:" + calc_fr.url[:60]
            ctrls = calc_fr.evaluate("""
              () => {
                const vis = el => { const b = el.getBoundingClientRect(); return b.width > 2 && b.height > 2; };
                const out = [];
                document.querySelectorAll('input, select, a[id], td, button').forEach(el => {
                  if (!vis(el)) return;
                  const b = el.getBoundingClientRect();
                  out.push({tag: el.tagName, type: el.type||'', id: (el.id||'').slice(0,66),
                            text: (el.innerText||'').trim().slice(0,20),
                            val: (el.value!==undefined?String(el.value):'').slice(0,16),
                            x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width)});
                });
                return {text: (document.body.innerText||'').replace(/\\s+/g,' ').slice(0,300), ctrls: out.slice(0,40)};
              }
            """)
        else:
            scope_desc = "main-page"
            ctrls = page.evaluate("""
              () => {
                const roots = Array.from(document.querySelectorAll('[id*="popup"], [role="dialog"], [class*="af_dialog"]'))
                  .filter(d => { const b = d.getBoundingClientRect(); return b.width > 200 && b.height > 100; });
                const root = roots[0] || document.body;
                const vis = el => { const b = el.getBoundingClientRect(); return b.width > 2 && b.height > 2; };
                const out = [];
                root.querySelectorAll('input, select, a[id], td, button').forEach(el => {
                  if (!vis(el)) return;
                  const b = el.getBoundingClientRect();
                  out.push({tag: el.tagName, type: el.type||'', id: (el.id||'').slice(0,66),
                            text: (el.innerText||'').trim().slice(0,20),
                            val: (el.value!==undefined?String(el.value):'').slice(0,16),
                            x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width)});
                });
                return {text: (root.innerText||'').replace(/\\s+/g,' ').slice(0,300), ctrls: out.slice(0,40)};
              }
            """)
        rec("3_弹窗结构", scope=scope_desc, text=ctrls["text"][:200], n=len(ctrls["ctrls"]))
        for c in ctrls["ctrls"]:
            print(f"   {c['tag']:5s} {c['type']:8s} {c['id'][:56]:56s} txt={c['text'][:14]:14s} val={c['val'][:14]}")
        log[-1]["ctrls"] = ctrls["ctrls"]
        OUT.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
        print("已写入:", OUT)
        print(">>> 弹窗保持打开，下一步填长度并计算")
        browser.close()


if __name__ == "__main__":
    main()
