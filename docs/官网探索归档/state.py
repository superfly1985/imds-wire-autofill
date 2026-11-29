# -*- coding: utf-8 -*-
"""只读体检：一条 CDP 连接，打印当前页面状态。不点任何东西。"""
import json
import sys
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"

JS = r"""
() => {
  const g = id => { const e = document.getElementById(id); return e ? e.value : null; };
  const tree = document.getElementById('pt1:dcIngr:trStruc');
  const tab = (document.querySelector('a[id*="sdi"].p_AFSelected')||{}).innerText||'';
  const frames = Array.from(document.querySelectorAll('iframe')).map(f => {
    const b = f.getBoundingClientRect();
    return {id: f.id, cls: f.className, src: (f.src||'').slice(-60),
            x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width), h: Math.round(b.height)};
  }).filter(o => o.w > 40);
  return {
    url: location.href, title: document.title, tab,
    login: location.href.includes('faces/login'),
    inEditor: !!tree,
    nodes: tree ? tree.querySelectorAll('tr[role="treeitem"]').length : 0,
    sel: tree ? ((tree.querySelector('tr.p_AFSelected')||{}).innerText||'').trim().slice(0,60) : null,
    fields: {name: g('pt1:dcIngr:dcDtail:itDescription::content'),
             part: g('pt1:dcIngr:dcDtail:itPartItemNo::content'),
             qty: g('pt1:dcIngr:dcDtail:insQuantity::content'),
             weight: g('pt1:dcIngr:dcDtail:itWeight::content')},
    masks: Array.from(document.querySelectorAll('.AFMaskingFrame,.AFModalGlassPane')).map(e => e.className),
    frames
  };
}
"""

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(CDP)
    ctx = b.contexts[0]
    pages = [pg for pg in ctx.pages if "mdsystem" in pg.url]
    for pg in pages:
        print(json.dumps(pg.evaluate(JS), ensure_ascii=False, indent=1)[:2200])
        print("帧列表:", [f.url[:70] for f in pg.frames][:8])
    b.close()
