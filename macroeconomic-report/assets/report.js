(() => {
  "use strict";
  const byId = id => document.getElementById(id);
  const rows = Array.from(document.querySelectorAll('[data-section="audit-trail"] tbody tr[data-audit-row]'));
  const economy = byId("auditEconomyFilter");
  const status = byId("auditStatusFilter");
  const search = byId("auditSearchInput");
  const count = byId("auditVisibleCount");
  const fields = [economy, status, search];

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
  economy.addEventListener("change", filter);
  status.addEventListener("change", filter);
  search.addEventListener("input", filter);
  byId("auditResetBtn").addEventListener("click", () => restore());
  restore();

  const highlights = new WeakMap();
  document.addEventListener("click", event => {
    const link = event.target.closest('a[href^="#audit-"]');
    if (!link) return;
    const target = byId(link.getAttribute("href").slice(1));
    if (!target || !rows.includes(target)) return;
    event.preventDefault();
    if (target.hidden) restore();
    target.scrollIntoView({
      behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth",
      block: "center"
    });
    clearTimeout(highlights.get(target));
    target.classList.add("is-highlighted");
    highlights.set(target, setTimeout(() => target.classList.remove("is-highlighted"), 2200));
  });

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
    saved ??= fields.map(field => field.value);
    restore();
    resize();
  });
  window.addEventListener("afterprint", () => {
    if (!saved) return;
    restore(saved);
    saved = null;
    resize();
  });
  byId("printReportBtn").addEventListener("click", () => window.print());
})();
