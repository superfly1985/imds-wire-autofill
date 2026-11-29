# -*- coding: utf-8 -*-
"""_probe_tree.py —— 只读探测：树的组件类型/可编程选中能力/是否有可滚动祖先"""
import json
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"

JS = """() => {
  const out = {};
  const t = document.getElementById('pt1:dcIngr:trStruc');
  if (!t) return {err: 'no tree'};
  const tb = t.getBoundingClientRect();
  out.tree = [Math.round(tb.x), Math.round(tb.y), Math.round(tb.width), Math.round(tb.height)];

  // 1) 组件类型与 API
  let comp = null, api = {};
  try {
    comp = AdfPage.PAGE.findComponentByAbsoluteId('pt1:dcIngr:trStruc');
    out.compType = comp ? (comp.constructor && comp.constructor.name) : null;
    out.hasSetCurrentRowKey = !!(comp && comp.setCurrentRowKey);
    out.hasGetCurrentRowKey = !!(comp && comp.getCurrentRowKey);
    out.hasScrollToRow = !!(comp && (comp.scrollToRow || comp.scrollToRowIndex));
    if (comp && comp.getCurrentRowKey) { try { out.currentRowKey = String(comp.getCurrentRowKey()).slice(0, 60); } catch (e) { out.currentRowKey = 'ERR'; } }
    api = Object.keys(comp || {}).filter(k => typeof comp[k] === 'function' && /row|scroll|select|expand/i.test(k));
    out.apiHints = api.slice(0, 20);
  } catch (e) { out.compErr = String(e).slice(0, 80); }

  // 2) 祖先容器是否可滚动
  const chain = [];
  let el = t;
  for (let i = 0; i < 6 && el; i++) {
    const cs = getComputedStyle(el);
    chain.push({tag: el.tagName, id: (el.id || '').slice(-28),
                ovY: cs.overflowY, clientH: el.clientHeight, scrollH: el.scrollHeight,
                scrollable: el.scrollHeight > el.clientHeight + 2});
    el = el.parentElement;
  }
  out.chain = chain;

  // 3) 末行位置 & scrollIntoView 是否有效
  const rows = [...t.querySelectorAll('tr[role="treeitem"]')];
  const last = rows[rows.length - 1];
  const lb = last.getBoundingClientRect();
  out.rows = rows.length;
  out.lastRow = {text: (last.innerText||'').trim().slice(0,20), y: Math.round(lb.y), bottom: Math.round(lb.bottom)};
  out.outOfPanel = rows.filter(r => { const b = r.getBoundingClientRect();
      return b.bottom > tb.bottom + 1 || b.top < tb.top - 1; }).length;
  try {
    last.scrollIntoView({block: 'center'});
  } catch (e) {}
  const lb2 = last.getBoundingClientRect();
  out.afterScroll = {y: Math.round(lb2.y), bottom: Math.round(lb2.bottom),
                     inside: lb2.bottom <= tb.bottom + 1 && lb2.top >= tb.top - 1};
  return out;
}"""

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
    print(json.dumps(page.evaluate(JS), ensure_ascii=False, indent=1))
    b.close()
