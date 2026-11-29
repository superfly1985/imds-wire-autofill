# -*- coding: utf-8 -*-
"""操作记录器：轮询页面状态变化，逐条写 JSONL（只读，不点击任何东西）。

用户手动演示时运行，记录：选中 Tab / 选中树节点 / 详情面板字段值 / 弹窗 / 弹层菜单 / 树节点数。
用法：python record_user_actions.py [秒数, 默认 900]
输出：docs/官网探索归档/录屏_用户操作.jsonl
"""
import json
import sys
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"
OUT = Path(__file__).with_name("录屏_用户操作.jsonl")

SNAP = r"""
() => {
  const txt = document.body.innerText || '';
  const tabs = Array.from(document.querySelectorAll('a[id*="sdi"]')).map(a => ({
    t: (a.innerText||'').trim(), s: a.className.includes('p_AFSelected'), d: a.className.includes('p_AFDisabled')}));

  // 树:选中节点 + 全部节点文本
  const tree = document.getElementById('pt1:dcIngr:trStruc');
  let nodes = [], selectedNode = null;
  if (tree) {
    nodes = Array.from(tree.querySelectorAll('tr[role="treeitem"]')).map(tr => (tr.innerText||'').trim().replace(/\s+/g,' ').slice(0, 60));
    const sel = tree.querySelector('tr.p_AFSelected, tr[class*="p_AFSelected"]');
    if (sel) selectedNode = (sel.innerText||'').trim().replace(/\s+/g,' ').slice(0, 60);
  }

  // 详情面板字段
  const detail = {};
  const grab = (id, label) => {
    const el = document.getElementById(id);
    if (!el) return;
    detail[label] = (el.value !== undefined && el.value !== null && el.value !== '') ? el.value : (el.innerText||'').trim().slice(0,40);
  };
  ['pt1:dcIngr:dcDtail:iWeight::content','pt1:dcIngr:dcDtail:iCalcWeight::content','pt1:dcIngr:dcDtail:iQty::content',
   'pt1:dcIngr:dcDtail:itNodeName::content','pt1:dcIngr:dcDtail:itPartNum::content'].forEach(id => grab(id, id.split(':').pop().replace('::content','')));

  // 单选框(mg/g/kg)状态
  const radios = Array.from(document.querySelectorAll('input[type="radio"]')).filter(r => {
    const b = r.getBoundingClientRect(); return b.width > 0 && b.height > 0;
  }).map(r => ({id: (r.id||'').slice(-30), checked: r.checked})).slice(0, 10);

  // 可见弹窗
  const dialogs = Array.from(document.querySelectorAll('[role="dialog"], .af_dialog_container')).map(d => {
    const b = d.getBoundingClientRect();
    return b.width > 50 ? (d.innerText||'').trim().replace(/\s+/g,' ').slice(0, 200) : null;
  }).filter(Boolean).slice(0, 3);

  // 弹层菜单(可见的菜单项)
  const popups = Array.from(document.querySelectorAll('[role="menuitem"], .af_menu_item, .x1n2')).map(el => {
    const b = el.getBoundingClientRect();
    return b.width > 30 ? (el.innerText||'').trim().slice(0, 30) : null;
  }).filter(Boolean).slice(0, 12);

  return {
    tab: (tabs.find(t => t.s) || {}).t || '',
    nodeCount: nodes.length, selectedNode,
    detail, radios, dialogs, popups,
    nodeList: nodes.slice(0, 15),
    hasSave: /\*$/.test((tabs.find(t => t.s) || {}).t || ''),
  };
}
"""


def main():
    duration = int(sys.argv[1]) if len(sys.argv) > 1 else 900
    t0 = time.time()
    last = None
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        ctx = browser.contexts[0]
        page = [pg for pg in ctx.pages if "mdsystem" in pg.url][0]
        with OUT.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"event": "RECORD_START", "t": time.strftime("%H:%M:%S")}, ensure_ascii=False) + "\n")
            print("开始记录，最长", duration, "秒 →", OUT)
            while time.time() - t0 < duration:
                try:
                    snap = page.evaluate(SNAP)
                except Exception as e:
                    print("读取出错:", str(e)[:80])
                    time.sleep(2)
                    continue
                key = json.dumps(snap, ensure_ascii=False, sort_keys=True)
                if key != last:
                    snap["t"] = time.strftime("%H:%M:%S")
                    f.write(json.dumps(snap, ensure_ascii=False) + "\n")
                    f.flush()
                    last = key
                    print(f"[{snap['t']}] tab={snap['tab']!r} nodes={snap['nodeCount']} sel={snap['selectedNode']!r} "
                          f"dlg={bool(snap['dialogs'])} pop={len(snap['popups'])} detail={snap['detail']}")
                time.sleep(1.5)
        browser.close()
        with OUT.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"event": "RECORD_END", "t": time.strftime("%H:%M:%S")}, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
