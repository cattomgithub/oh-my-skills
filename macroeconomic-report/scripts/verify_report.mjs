#!/usr/bin/env node
// Operate a trusted, generated report in the same isolated Chrome used by look.mjs.
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

function operate() {
  const byId = id => document.getElementById(id);
  const rows = [...document.querySelectorAll("[data-audit-row]")];
  const fields = ["auditEconomyFilter", "auditStatusFilter", "auditSearchInput"].map(byId);
  const visible = el => !!el?.getClientRects().length && getComputedStyle(el).visibility !== "hidden";
  const require = (ok, label) => { if (!ok) throw Error(label); };
  const trail = byId("review-trail");
  const badge = byId("review-status");
  const records = [...(trail?.querySelectorAll("[data-review-event]") || [])];
  const reviewVisible = () => !trail || (visible(trail) && visible(badge) &&
    records.length > 0 && records.every(visible));
  function check(predicate, label) {
    require(reviewVisible(), label + " review hidden");
    const expected = rows.filter(predicate);
    require(rows.every(row => visible(row) === expected.includes(row)), label);
    require(byId("auditVisibleCount").textContent.includes(expected.length + " / " + rows.length), label + " count");
  }
  function set(i, value) {
    fields[i].value = value;
    require(fields[i].value === value, "filter option " + value);
    fields[i].dispatchEvent(new Event(i === 2 ? "input" : "change", { bubbles: true }));
  }
  try {
    check(() => true, "initial visibility");
    for (const [i, key] of ["economy", "status"].entries()) {
      for (const value of new Set(rows.map(row => row.dataset[key]))) {
        set(i, value);
        check(row => row.dataset[key] === value, key + " filter: " + value);
      }
      set(i, "all");
    }
    set(2, rows[0].cells[0].textContent.trim());
    check(row => [...row.cells].some(c => c.textContent.toLowerCase().includes(fields[2].value.toLowerCase())), "search");
    byId("auditResetBtn").click();
    check(() => true, "reset");
    const link = document.querySelector('[data-section="report-body"] a[href^="#audit-"], [data-section="abstract"] a[href^="#audit-"]');
    if (link) {
      set(2, "__no_audit_match__");
      check(() => false, "hide citation");
      const target = byId(link.getAttribute("href").slice(1));
      link.click();
      require(visible(target) && target.classList.contains("is-highlighted"), "citation reveal/highlight");
    }
    let reviewCitation = false;
    if (trail) {
      require(badge.querySelector('a[href="#review-trail"]') && badge.textContent.includes(
        document.title.includes("【待审稿") ? "待审稿" : "正式报告"), "review status");
      require(!trail.querySelector("[data-audit-row]"), "review polluted audit rows");
      const a = trail.querySelector('a[href^="#audit-"]');
      if (a) {
        set(2, "__hidden_review__");
        check(() => false, "hide review evidence");
        const row = byId(a.hash.slice(1));
        a.click();
        require(visible(row) && row.classList.contains("is-highlighted"), "review evidence link");
        reviewCitation = true;
      }
      require(trail.scrollWidth <= trail.clientWidth + 2, "review overflow");
    }
    set(0, rows[0].dataset.economy);
    set(1, rows[0].dataset.status);
    set(2, "__print_no_match__");
    check(() => false, "pre-print filters");
    const before = fields.map(f => f.value);
    const snapshot = () => ({ review: reviewVisible(), shown: rows.filter(visible).length, values: fields.map(f => f.value) });
    window.printChecks = { before, count: rows.length };
    window.addEventListener("beforeprint", () => { window.printChecks.during = snapshot(); });
    window.addEventListener("afterprint", () => { window.printChecks.after = snapshot(); });
    return { citation: !!link, reviewCitation, records: records.length, rows: rows.length };
  } catch (err) {
    return { error: err.message };
  }
}

async function inspect(browser, openTab, html, width, offline) {
  const tab = await openTab(browser);
  try {
    await tab.call("Page.enable");
    await tab.call("Network.enable");
    if (offline || blockCDN) await tab.call("Network.setBlockedURLs", { urls: ["*"] });
    await tab.call("Emulation.setDeviceMetricsOverride", {
      width, height: 900, deviceScaleFactor: 1, mobile: width < 600
    });
    const { frameTree } = await tab.call("Page.getFrameTree");
    await tab.call("Page.setDocumentContent", { frameId: frameTree.frame.id, html });
    const result = await tab.evaluate(async blocked => {
      for (let i = 0; i < 150 && document.readyState !== "complete"; i++) {
        await new Promise(resolve => setTimeout(resolve, 100));
      }
      const specs = JSON.parse(document.getElementById("report-chart-data").textContent).charts;
      const online = !!window.echarts;
      const visible = el => !!el?.getClientRects().length && getComputedStyle(el).visibility !== "hidden";
      const errors = [];
      if (blocked && online) errors.push("offline simulation did not block the CDN");
      for (const { id, fallbackSummary } of specs) {
        const slot = document.getElementById(id);
        const fb = document.getElementById("fallback-" + id);
        if (online) {
          if (!visible(slot.querySelector("canvas")) || visible(fb)) errors.push(id + " failed to render");
        } else if (visible(slot) || !visible(fb) || fb.textContent.trim() !== fallbackSummary.trim()) {
          errors.push(id + " missing offline summary");
        }
      }
      return { errors, online, count: specs.length };
    }, offline);
    if (result.errors.length) throw Error(result.errors.join(", "));
    if (!offline && result.count && !result.online) {
      console.warn("[WARN] CDN unavailable. Live charts unverified.");
      process.exitCode = 2;
    }
    const flow = await tab.evaluate(operate);
    if (flow.error) throw Error(flow.error);
    if (!flow.citation) console.warn("[WARN] No citation to exercise");
    const { stream } = await tab.call("Page.printToPDF", { transferMode: "ReturnAsStream" });
    if (stream) {
      try {
        if (proofDir) {
          const chunks = [];
          while (true) {
            const part = await tab.call("IO.read", { handle: stream });
            chunks.push(Buffer.from(part.data, part.base64Encoded ? "base64" : "utf8"));
            if (part.eof) break;
          }
          writeFileSync(resolve(proofDir, width + ".pdf"), Buffer.concat(chunks), { flag: "wx" });
        }
      } finally {
        await tab.call("IO.close", { handle: stream });
      }
    }
    const state = await tab.evaluate(() => window.printChecks);
    if (!state.during?.review || !state.after?.review || state.during?.shown !== state.count || state.after?.shown !== 0 ||
        JSON.stringify(state.before) !== JSON.stringify(state.after?.values)) {
      throw Error("print visibility/restoration: " + JSON.stringify(state));
    }
    console.log("[PASS]", width, offline ? "offline" : "normal", result.count, "charts, filters, print",
                flow.citation ? "and citation" : "", flow.rows, "data rows,", flow.records,
                "review events", flow.reviewCitation ? "and review evidence link" : "");
  } finally {
    await tab.close();
  }
}

const args = process.argv.slice(2);
const blockCDN = args.includes('--block-cdn');
const [file, skill, proofDir] = args.filter(arg => arg !== '--block-cdn');
if (!file || !skill) throw Error("Usage: verify_report.mjs report.html <design-taste-frontend directory> [proof-directory] [--block-cdn]");
const html = readFileSync(file, "utf8");
const { startChrome, openTab } = await import(pathToFileURL(resolve(skill, "scripts/lib/browser.mjs")));
const browser = startChrome({ args: ["--disable-extensions", "--disable-background-networking"] });
try {
  await browser.ready;
  for (const [width, offline] of [[390, true], [1440, false]]) {
    await inspect(browser, openTab, html, width, offline);
  }
} finally {
  await browser.close();
}
