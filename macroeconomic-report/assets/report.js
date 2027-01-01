(() => {
  "use strict";
  const byId = id => document.getElementById(id);
  const rows = Array.from(document.querySelectorAll('[data-section="audit-trail"] tbody tr[data-audit-row]'));
  const economy = byId("auditEconomyFilter");
  const status = byId("auditStatusFilter");
  const search = byId("auditSearchInput");
  const count = byId("auditVisibleCount");
  const fields = [economy, status, search];
  const trail = document.querySelector('[data-section="audit-trail"]');

  // Progressive enhancement keeps the full ledger readable without JavaScript.
  // Preserve the report mandate outside the disclosure, including while filtering.
  const panel = document.createElement("details");
  panel.setAttribute("data-audit-panel", "");
  const summary = document.createElement("summary");
  const title = trail.querySelector(":scope > h2") || document.createElement("h2");
  if (!title.textContent.trim()) title.textContent = "指标数据与出处核验附录";
  const total = document.createElement("span");
  total.textContent = rows.length.toLocaleString("zh-CN") + " 条记录";
  summary.append(title, total);
  panel.append(summary);
  for (const child of [...trail.childNodes]) {
    if (child.nodeType === 1 && child.matches("#report-mandate, [data-disclaimer], script, style")) continue;
    panel.append(child);
  }
  trail.insertBefore(panel, trail.querySelector(":scope > [data-disclaimer]"));
  const auditStyle = document.createElement("style");
  auditStyle.textContent = `
    [data-audit-panel] > summary {
      display: flex; flex-wrap: wrap; gap: .5em 1em; align-items: baseline;
      cursor: pointer; padding-block: .85em; list-style: none; text-align: start;
    }
    [data-audit-panel] > summary::-webkit-details-marker { display: none; }
    [data-audit-panel] > summary > h2 { margin: 0; font-size: 1.2em; }
    [data-audit-panel] > summary > span { font-size: .875em; font-variant-numeric: tabular-nums; }
    [data-audit-panel] > summary::after { content: "展开"; margin-inline-start: auto; text-decoration: underline; }
    [data-audit-panel][open] > summary::after { content: "收起"; }
    [data-audit-panel] > summary:focus-visible { outline: 2px solid currentColor; outline-offset: 3px; }
    @media print {
      [data-audit-panel] > summary::after { display: none; }
      [data-audit-panel], [data-audit-panel] > [data-audit-scroll] {
        overflow: visible !important; max-height: none !important; break-inside: auto !important;
      }
    }`;
  // Size only long ledgers for landscape printing. Do not constrain the entire
  // table to a single page, even when the author's body tables are kept together.
  const table = rows[0]?.closest("table");
  if (table) {
    table.setAttribute("data-audit-table", "");
    if (table.parentElement !== panel) table.parentElement.setAttribute("data-audit-scroll", "");
  }
  if (rows.length >= 1000) {
    const widths = [14, 5, 11, 8, 8, 17, 6, 10, 9, 12];
    auditStyle.textContent += `
      @media print {
        @page { size: A3 landscape; margin: 9mm; }
        [data-audit-panel] [data-audit-scroll] { max-height: none !important; overflow: visible !important; }
        [data-audit-panel] table[data-audit-table] {
          width: 100%; min-width: 0; table-layout: fixed; font-size: 8pt;
          line-height: 1.2; break-inside: auto !important;
        }
        [data-audit-table] thead { display: table-header-group; }
        [data-audit-table] tr { break-inside: avoid; }
        [data-audit-panel] [data-audit-table] :is(th, td) {
          padding: 1.2pt 2pt; overflow-wrap: anywhere; white-space: normal;
        }
        [data-audit-table] th { position: static; }
        ${widths.map((w, i) => `[data-audit-table] th:nth-child(${i + 1}) {width:${w}%}`).join("\n")}
      }`;
  }
  document.head.append(auditStyle);

  function filter() {
    let total = 0;
    const query = search.value.trim().toLowerCase();
    for (const row of rows) {
      const match = (economy.value === "all" || economy.value === row.dataset.economy)
        && (status.value === "all" || status.value === row.dataset.status)
        && (!query || Array.from(row.cells).some(cell => cell.textContent.toLowerCase().includes(query)));
      row.hidden = !match;
      if (match) total++;
    }
    count.textContent = '当前显示 ' + total + ' / ' + rows.length + ' 条';
  }
  function restore(values = ["all", "all", ""]) {
    fields.forEach((field, i) => { field.value = values[i]; });
    filter();
  }
  function revealMatches() {
    panel.open = true;
    filter();
  }
  economy.addEventListener("change", revealMatches);
  status.addEventListener("change", revealMatches);
  search.addEventListener("input", revealMatches);
  byId("auditResetBtn").addEventListener("click", () => restore());
  restore();

  const highlights = new WeakMap();
  function revealTarget(target) {
    if (!target || !(target === trail || panel.contains(target))) return false;
    panel.open = true;
    const row = target.closest("[data-audit-row]");
    if (row?.hidden) restore();
    if (!row) return false;
    row.scrollIntoView({
      behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth",
      block: "center"
    });
    clearTimeout(highlights.get(row));
    row.classList.add("is-highlighted");
    highlights.set(row, setTimeout(() => row.classList.remove("is-highlighted"), 2200));
    return true;
  }
  document.addEventListener("click", event => {
    const link = event.target.closest('a[href^="#"]');
    if (link && revealTarget(byId(link.hash.slice(1)))) event.preventDefault();
  });
  const followHash = () => revealTarget(byId(location.hash.slice(1)));
  window.addEventListener("hashchange", followHash);
  followHash();

  const charts = new Map();
  const groups = new Set();
  function fallback(el) {
    charts.get(el)?.dispose();
    charts.delete(el);
    el.hidden = true;
    byId("fallback-" + el.id).hidden = false;
  }
  const slots = Array.from(document.querySelectorAll("[data-chart]"));
  try {
    const specs = JSON.parse(byId("report-chart-data").textContent).charts;
    for (const el of slots) {
      const spec = specs.find(item => item?.id === el.id);
      if (!window.echarts || !spec?.option?.series) {
        fallback(el);
        continue;
      }
      try {
        const chart = window.echarts.init(el, null, { renderer: "canvas" });
        charts.set(el, chart);
        chart.setOption(spec.option);
        if (spec.group) {
          chart.group = spec.group;
          groups.add(spec.group);
        }
      } catch {
        fallback(el);
      }
    }
    for (const group of groups) window.echarts.connect(group);
  } catch {
    // Fallback text lives outside JSON so that a malformed payload cannot erase it.
    for (const el of slots) if (!charts.has(el)) fallback(el);
  }

  function resize() {
    for (const [el, chart] of charts) {
      try { chart.resize(); } catch { fallback(el); }
    }
  }
  window.addEventListener("resize", resize);
  let saved = null;
  window.addEventListener("beforeprint", () => {
    saved ??= { open: panel.open, values: fields.map(field => field.value) };
    panel.open = true;
    restore();
    resize();
  });
  window.addEventListener("afterprint", () => {
    if (!saved) return;
    restore(saved.values);
    panel.open = saved.open;
    saved = null;
    resize();
  });
  byId("printReportBtn").addEventListener("click", () => window.print());
})();
