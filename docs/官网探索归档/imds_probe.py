# -*- coding: utf-8 -*-
"""IMDS 页面指纹探测器（纯只读，零点击）。

用途：自动化每一步前后先确认"我在哪个页面/哪个视图"，避免在错误页面上操作。
输出结构化 JSON：URL / 页面类型 / 选中 Tab / 脏标记 / 关键区域存在性 / Tab 灰活。

用法：python imds_probe.py
"""
import json
import sys
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"

PROBE_JS = r"""
() => {
  const txt = document.body.innerText || '';
  const q = (s) => document.querySelector(s);

  // 1) 搜索表单：枚举所有搜索输入框的 region 前缀（pt1:xxx:...::content）
  const contentIds = Array.from(document.querySelectorAll('[id$="::content"]'))
    .map(e => e.id).filter(id => /it[A-Z]/.test(id));

  // 2) 结果网格
  const grid = Array.from(document.querySelectorAll('table[id]'))
    .filter(t => /tMdsRes|tRes|tSentRec|tRecv|tSent/i.test(t.id))
    .map(t => ({
      id: t.id.slice(0, 80),
      rows: t.querySelectorAll('tr[role="row"]').length,
      hasHeader: !!t.querySelector('th'),
    }));

  // 3) 树/编辑器特征
  const treeMarkers = ['展开所选节点', '仅删除此节点', '节点ID', '节点数量计算']
    .filter(k => txt.includes(k));

  // 4) 主区 Tab
  const tabs = Array.from(document.querySelectorAll('a[id*="sdi"]')).map(a => {
    const t = (a.innerText || '').trim();
    return {
      text: t.replace(/\s*\*$/, ''),
      selected: a.className.includes('p_AFSelected'),
      disabled: a.className.includes('p_AFDisabled'),
      dirty: /\*$/.test(t),
    };
  });

  // 5) 页面级特征词（判断是哪个功能页）
  const featureWords = [
    'Landing Page and Search', 'Search Results',
    '收件箱', '发件箱', '新建 MDS', '零件标注',
    '全部接受', '拒绝', '转发',
  ].filter(k => txt.includes(k));

  // 6) 是否有未保存/未完成态
  const dirtyAny = /\*\s*$/m.test(txt) || tabs.some(t => t.dirty);

  return {
    url: location.href,
    title: document.title,
    contentIds: contentIds.slice(0, 12),
    grids: grid,
    treeMarkers,
    tabs,
    featureWords,
    dirtyAny,
    bodyLen: txt.length,
  };
}
"""


SEARCH_TABS = {"组件查找", "半成组件查找", "材料查找", "MDS/组件单元 查找"}


def classify(state):
    """两层识别：URL 定页面大类，选中 Tab 定子页。"""
    url = state["url"]
    sel = next((t["text"] for t in state["tabs"] if t["selected"]), "")
    has_tree = bool(state["treeMarkers"])
    has_grid = any(g["rows"] > 0 for g in state["grids"])

    if "/error" in url or "AdfFacesException" in url:
        return "ERROR_PAGE", "服务器错误页"
    if has_tree:
        return "MDS_EDITOR", f"记录编辑器/结构树（Tab: {sel or '未知'}）"
    if "sentReceivedSearch" in url:
        kind = "INBOX" if "已接收" in sel else ("OUTBOX" if "已发送" in sel else "SENTRECV_UNKNOWN")
        return kind, f"收发件箱（Tab: {sel}）"
    if "datasheetSearch" in url:
        if sel in SEARCH_TABS:
            sub = "SEARCH_RESULTS" if has_grid else "SEARCH_LANDING"
            return sub, f"{sel}（{'已有结果' if has_grid else '表单未搜索'}）"
        return "DATASHEET_UNKNOWN", f"查找页但 Tab 未识别: {sel}"
    return "UNKNOWN", "未识别页面"


def main():
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        ctx = browser.contexts[0]
        pages = [pg for pg in ctx.pages if "mdsystem" in pg.url]
        if not pages:
            print(json.dumps({"error": "没有找到 mdsystem 页面"}, ensure_ascii=False))
            return 1
        page = pages[0]
        state = page.evaluate(PROBE_JS)
        kind, desc = classify(state)
        out = {"page_type": kind, "description": desc, **state}
        print(json.dumps(out, ensure_ascii=False, indent=2))
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
