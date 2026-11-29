# -*- coding: utf-8 -*-
"""dump_ui.py —— 界面元素清单探测器（运行期用它替代截图）

一条 CDP 连接，只读，不点任何东西。输出：
  1) PAGE     页面级指纹（URL / 选中 Tab / 是否编辑器 / 树行数 / 脏标记 / 登录态）
  2) FRAMES   所有 iframe 与"是否已就绪（含目标控件）"
  3) LAYERS   弹层现状：下拉菜单项 / 计算弹窗 / 确认框的「是·否」
  4) ELEMENTS 可交互元素清单，按容器分组，含 id / 文本 / 坐标 / 是否被遮挡
  5) TREE     结构树快照（每行 aria-level + 文本 + 是否选中）

用法：
  python dump_ui.py                     # 全量打印
  python dump_ui.py --grep 删除          # 只看文本或 id 含"删除"的
  python dump_ui.py --group toolbar     # 只看某个容器
  python dump_ui.py --json out.json     # 同时落 JSON，便于脚本比对
"""
import argparse
import json
import time
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"

PAGE_JS = r"""
() => {
  const g = id => { const e = document.getElementById(id); return e ? e.value : null; };
  const tree = document.getElementById('pt1:dcIngr:trStruc');
  const selTab = (document.querySelector('a[id*="sdi"].p_AFSelected') || {}).innerText || '';
  const tabs = [...document.querySelectorAll('a[id*="sdi"]')].map(a => (a.innerText||'').trim()).filter(Boolean);
  return {
    url: location.href,
    title: document.title,
    isLogin: location.href.includes('faces/login'),
    tabs, selectedTab: selTab.trim(),
    dirty: selTab.includes('*'),
    inEditor: !!tree,
    treeRows: tree ? tree.querySelectorAll('tr[role="treeitem"]').length : 0,
    selected: tree ? ((tree.querySelector('tr.p_AFSelected')||{}).innerText||'').trim().replace(/\s+/g,' ') : null,
    detail: {
      name: g('pt1:dcIngr:dcDtail:itDescription::content'),
      part: g('pt1:dcIngr:dcDtail:itPartItemNo::content'),
      qty:  g('pt1:dcIngr:dcDtail:insQuantity::content'),
      weight: g('pt1:dcIngr:dcDtail:itWeight::content'),
      marking: (()=>{ const s=document.getElementById('pt1:dcIngr:dcDtail:socPartsMarking::content');
                      return s ? (s.selectedOptions[0]||{}).text : null; })()
    }
  };
}
"""

ELEM_JS = r"""
() => {
  const CONTAINERS = [
    ['toolbar', e => e.closest('[id^="pt1:dcIngr:ctb"], [id^="pt1:pt_ctb"]')],
    ['tree',    e => e.closest('[id="pt1:dcIngr:trStruc"]')],
    ['detail',  e => e.closest('[id^="pt1:dcIngr:dcDtail"]')],
    ['calc',    e => e.closest('[id*="dialog2"]')],
    ['menu',    e => e.closest('.AFPopupMenuContent')],
    ['panel',   e => e.closest('[id^="pt1:dcIngr:dcIngr"]')]
  ];
  const group = e => {
    for (const [name, fn] of CONTAINERS) { try { if (fn(e)) return name; } catch(_){} }
    return 'other';
  };
  const vis = b => b.width > 1 && b.height > 1;
  const out = [];
  document.querySelectorAll('a, button, img, input, select, textarea, td, span[role="button"]').forEach(e => {
    const b = e.getBoundingClientRect();
    if (!vis(b)) return;
    const id = e.id || '';
    const txt = (e.innerText || e.value || e.alt || e.getAttribute('title') || '').trim().replace(/\s+/g, ' ').slice(0, 40);
    if (!id && !txt) return;
    if (b.width > 1200 && b.height > 600) return;   // 跳过整页容器
    const cx = b.x + b.width / 2, cy = b.y + b.height / 2;
    let covered = null;
    try {
      const hit = document.elementFromPoint(cx, cy);
      if (hit && hit !== e && !e.contains(hit) && !hit.contains(e))
        covered = hit.tagName + (hit.id ? '#' + hit.id : '.' + (hit.className || ''));
    } catch(_) {}
    const cs = getComputedStyle(e);
    out.push({
      group: group(e), tag: e.tagName, id, text: txt,
      rect: [Math.round(b.x), Math.round(b.y), Math.round(b.width), Math.round(b.height)],
      center: [Math.round(cx), Math.round(cy)],
      disabled: cs.pointerEvents === 'none' || e.disabled === true || (e.getAttribute('aria-disabled') === 'true'),
      covered
    });
  });
  // 同一中心同尺寸的重复元素只留一层，避免 td>span 噪音
  const seen = new Set(), uniq = [];
  for (const o of out) {
    const k = o.text + '|' + o.center.join(',') + '|' + o.rect[2] + 'x' + o.rect[3];
    if (seen.has(k)) continue;
    seen.add(k); uniq.push(o);
  }
  return uniq.slice(0, 500);
}
"""

LAYER_JS = r"""
() => {
  const res = { menus: [], calc: [], confirm: null, frames: [] };
  document.querySelectorAll('.AFPopupMenuContent').forEach(c => {
    const b = c.getBoundingClientRect();
    if (b.width < 20) return;
    const items = [];
    c.querySelectorAll('td').forEach(e => {
      const t = (e.innerText || '').trim();
      const q = e.getBoundingClientRect();
      if (!t || q.width < 15 || q.height < 8 || q.height > 60) return;
      items.push({ text: t, rect: [Math.round(q.x), Math.round(q.y), Math.round(q.width), Math.round(q.height)],
                   center: [Math.round(q.x + q.width / 2), Math.round(q.y + q.height / 2)] });
    });
    res.menus.push({ box: [Math.round(b.x), Math.round(b.y), Math.round(b.width), Math.round(b.height)], items });
  });
  const calc = document.getElementById('pt1:dcIngr:dc2:it5::content');
  if (calc && calc.getBoundingClientRect().width > 0) {
    const unit = document.getElementById('pt1:dcIngr:dc2:socDisplaySpecificUnit::content');
    const btns = [];
    document.querySelectorAll('[id*="dialog2"] a').forEach(e => {
      const t = (e.innerText || '').trim(); const q = e.getBoundingClientRect();
      if (t && q.width > 10) btns.push({ text: t, center: [Math.round(q.x + q.width / 2), Math.round(q.y + q.height / 2)] });
    });
    res.calc = { length: calc.value, unit: unit ? (unit.selectedOptions[0]||{}).text : null, buttons: btns };
  }
  // 确认框：可见的是/否
  const yesno = [];
  document.querySelectorAll('a, td, span').forEach(e => {
    const t = (e.innerText || '').trim();
    const q = e.getBoundingClientRect();
    if ((t === '是' || t === '否') && q.width > 4 && q.width < 80 && q.height > 4)
      yesno.push({ text: t, tag: e.tagName, center: [Math.round(q.x + q.width / 2), Math.round(q.y + q.height / 2)] });
  });
  const dlg = [...document.querySelectorAll('div, td')].filter(e => {
    const t = e.innerText || ''; const q = e.getBoundingClientRect();
    return q.width > 200 && q.height > 30 && t.includes('您确定要删除吗');
  });
  if (dlg.length) res.confirm = { title: dlg[dlg.length - 1].innerText.replace(/\s+/g, ' ').slice(0, 80), buttons: yesno };
  else res.confirm = yesno.length > 1 ? { title: '(有是/否按钮)', buttons: yesno } : null;

  document.querySelectorAll('iframe').forEach(f => {
    const b = f.getBoundingClientRect();
    if (b.width < 40) return;
    res.frames.push({ src: (f.getAttribute('src') || '').slice(0, 70), rect: [Math.round(b.x), Math.round(b.y), Math.round(b.width), Math.round(b.height)] });
  });
  return res;
}
"""

TREE_JS = r"""
() => {
  const t = document.getElementById('pt1:dcIngr:trStruc');
  if (!t) return [];
  return [...t.querySelectorAll('tr[role="treeitem"]')].map(tr => ({
    level: +(tr.getAttribute('aria-level') || 0),
    selected: tr.classList.contains('p_AFSelected'),
    text: (tr.innerText || '').trim().replace(/\s+/g, ' ')
  }));
}
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--grep", default=None)
    ap.add_argument("--group", default=None)
    ap.add_argument("--json", default=None)
    ap.add_argument("--max", type=int, default=200)
    a = ap.parse_args()

    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(CDP)
        page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
        stamp = time.strftime("%H:%M:%S")

        pg = page.evaluate(PAGE_JS)
        print(f"\n=== PAGE @{stamp} ===")
        print(f"  URL      : {pg['url'][:95]}")
        print(f"  登录态   : {'!! 登录页' if pg['isLogin'] else 'ok'}")
        print(f"  预览页签 : {[t for t in pg['tabs']][:8]}")
        print(f"  选中页签 : {pg['selectedTab']!r}   脏标记(*): {pg['dirty']}")
        print(f"  编辑器   : {pg['inEditor']}   树行数: {pg['treeRows']}   选中: {pg['selected']}")
        print(f"  详情     : {json.dumps(pg['detail'], ensure_ascii=False)}")

        layers = page.evaluate(LAYER_JS)
        print("\n=== LAYERS ===")
        print(f"  iframe   : {len(layers['frames'])} 个")
        for f in layers["frames"]:
            print(f"     {f['rect']} {f['src']}")
        for i, m in enumerate(layers["menus"]):
            print(f"  下拉菜单{i}: box={m['box']}")
            for it in m["items"]:
                print(f"     · {it['text'][:26]:<28} center={it['center']}")
        if layers["calc"]:
            c = layers["calc"]
            print(f"  计算弹窗 : 长度={c['length']!r} 单位={c['unit']} 按钮={[x['text'] for x in c['buttons']]}")
        if layers["confirm"]:
            print(f"  确认框   : {layers['confirm']['title']}")
            for it in layers["confirm"]["buttons"]:
                print(f"     · {it['text']} {it['tag']} center={it['center']}")

        els = page.evaluate(ELEM_JS)
        if a.grep:
            els = [e for e in els if a.grep in e["text"] or a.grep in e["id"]]
        if a.group:
            els = [e for e in els if e["group"] == a.group]
        print(f"\n=== ELEMENTS ({len(els)}) ===")
        for e in els[: a.max]:
            flag = ""
            if e["covered"]:
                flag += f"  ⚠被遮挡→{e['covered'][:22]}"
            if e["disabled"]:
                flag += "  ⚠不可点"
            parts = e["id"].split(":") if e["id"] else []
            key = ":".join(parts[-2:]) if len(parts) > 1 else (e["id"] or "")
            print(f"  [{e['group']:<7}] {e['tag']:<6} {key[:26]:<27} {e['text'][:22]:<23} c={tuple(e['center'])}{flag}")

        tree = page.evaluate(TREE_JS)
        print(f"\n=== TREE ({len(tree)}) ===")
        for t in tree[:60]:
            print(f"  {'▶' if t['selected'] else ' '} L{t['level']} {'  '*(t['level']-1)}{t['text'][:58]}")

        if a.json:
            payload = {"ts": stamp, "page": pg, "layers": layers, "elements": els, "tree": tree}
            with open(a.json, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=1)
            print(f"\n已写 {a.json}")
        b.close()


if __name__ == "__main__":
    main()
