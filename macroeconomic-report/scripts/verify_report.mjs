#!/usr/bin/env node
// Operate a trusted, generated report in the same isolated Chrome used by look.mjs.
import { readFileSync, writeFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

// The second call verifies the result of a real pointer click sent through CDP.
function operate(clickedId) {
  const byId = id => document.getElementById(id);
  const rows = [...document.querySelectorAll("[data-audit-row]")];
  const fields = ["auditEconomyFilter", "auditStatusFilter", "auditSearchInput"].map(byId);
  const visible = el => el?.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })
    && [...el.getClientRects()].some(r => r.width > 0 && r.height > 0);
  const require = (ok, label) => { if (!ok) throw Error(label); };
  const mandate = byId("report-mandate");
  const mandateVisible = () => !mandate || visible(mandate);
  const panel = document.querySelector('[data-section="audit-trail"] > details[data-audit-panel]');
  const summary = panel?.querySelector(":scope > summary");
  function check(predicate, label) {
    require(mandateVisible(), label + " report mandate hidden");
    const expected = new Set(rows.filter(predicate));
    require(rows.every(row => visible(row) === expected.has(row)), label);
    require(byId("auditVisibleCount").textContent.includes(expected.size + " / " + rows.length), label + " count");
  }
  function set(i, value) {
    fields[i].value = value;
    require(fields[i].value === value, "filter option " + value);
    fields[i].dispatchEvent(new Event(i === 2 ? "input" : "change", { bubbles: true }));
  }
  function checkText() {
    const keys = new Set(rows.map(row => row.id.slice(6)));
    function checkFootnotes(text) {
      require(!/#audit-[A-Za-z0-9_-]+/.test(text), "unexpected footnote in abstract/report-body");
      for (const [, group] of text.matchAll(/[\[［【]([^\[\]［］【】]+)[\]］】]/g)) {
        const ids = group.trim().split(/[\s,，、;；/|]+/);
        require(!ids.some(id => keys.has(id) || /^(US|CN|EU|UK|JP|GL|XA)-[A-Za-z0-9_-]+$/.test(id)),
                "unexpected footnote in abstract/report-body: " + group);
      }
    }
    for (const section of document.querySelectorAll('[data-section="report-body"], [data-section="abstract"]')) {
      checkFootnotes(section.innerText);
      for (const a of section.querySelectorAll("a[href]")) {
        require(!visible(a) || !a.getAttribute("href").trim().replace(/[\r\n\t]/g, "").startsWith("#audit-"),
                "unexpected footnote link in abstract/report-body");
      }
      // Canvas text does not appear in innerText. Inspect the rendered display list,
      // not chart data arrays or the invisible row bindings in the JSON payload.
      for (const slot of section.querySelectorAll("[data-chart]")) {
        const chart = window.echarts?.getInstanceByDom(slot);
        if (!chart) continue;
        for (const part of chart.getZr().storage.getDisplayList(true)) {
          if (!part.invisible && !part.ignore && typeof part.style?.text === "string") checkFootnotes(part.style.text);
        }
      }
    }
    for (const li of document.querySelectorAll('[data-section="audit-trail"] [data-research-refs] li')) {
      const readable = el => visible(el) && el.innerText.trim();
      const titles = [...li.querySelectorAll("a")];
      require(readable(li) && titles.length && titles.every(readable) && readable(li.querySelector("time")),
              "public research reference, title or date hidden");
    }
  }
  function prepareClick() {
    const links = document.querySelectorAll('[data-section="audit-trail"] [data-audit-row] a[href^="#audit-"]');
    for (const link of links) {
      require(visible(link) && getComputedStyle(link).pointerEvents !== "none", "citation not clickable");
    }
    for (const link of links) {
      const source = link.closest("[data-audit-row]");
      const target = byId(link.getAttribute("href").slice(1));
      require(rows.includes(target), "missing citation target");
      const targetText = [...target.cells].map(cell => cell.textContent.toLowerCase());
      // A short ID may also appear in the target. Use any distinguishing cell.
      const query = [...source.cells].map(cell => cell.textContent.trim().toLowerCase())
        .find(value => value && !targetText.some(text => text.includes(value)));
      if (!query) continue;
      set(2, query);
      check(row => [...row.cells].some(cell => cell.textContent.toLowerCase().includes(query)), "filter citation target");
      require(visible(source) && visible(link) && !visible(target), "citation source/target visibility");
      link.scrollIntoView({ behavior: "instant", block: "center", inline: "center" });
      for (const rect of link.getClientRects()) {
        const x = rect.left + rect.width / 2, y = rect.top + rect.height / 2;
        if (link.contains(document.elementFromPoint(x, y))) return { x, y, id: target.id };
      }
      throw Error("citation not clickable");
    }
    require(!links.length, "no filter can isolate a citation target");
    return null;
  }
  function exerciseControls() {
    require(panel && !panel.open && visible(summary) && summary.textContent.trim() && mandateVisible()
            && !visible(rows[0]) && rows.every(r => panel.contains(r)), "initial collapsed appendix");
    summary.click();
    require(panel.open && visible(rows[0]), "open appendix");
    check(() => true, "initial visibility");
    summary.click();
    require(!panel.open && !visible(rows[0]), "close appendix");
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
    checkText();
    // A direct jump must work even if the appendix was manually collapsed.
    const link = document.createElement("a");
    link.href = "#" + rows[0].id;
    panel.open = false;
    document.body.append(link);
    link.click();
    link.remove();
    require(panel.open && visible(rows[0]), "reveal collapsed appendix on a row link");
    if (mandate) {
      require(mandate.textContent.trim(), "empty report mandate");
      require(!mandate.querySelector("[data-audit-row]"), "report mandate contains audit rows");
      require(mandate.scrollWidth <= mandate.clientWidth + 2, "report mandate overflow");
    }
  }
  try {
    if (!clickedId) {
      exerciseControls();
      const point = prepareClick();
      if (point) return { point };
    } else {
      const target = byId(clickedId);
      require(visible(target) && target.classList.contains("is-highlighted"), "citation reveal/highlight");
      check(() => true, "citation reset");
    }
    set(0, rows[0].dataset.economy);
    set(1, rows[0].dataset.status);
    set(2, "__print_no_match__");
    check(() => false, "pre-print filters");
    const before = fields.map(f => f.value);
    panel.open = false;
    const snapshot = () => ({ mandate: mandateVisible(), open: panel.open,
      shown: rows.filter(visible).length, values: fields.map(f => f.value) });
    window.printChecks = { before, count: rows.length };
    window.addEventListener("beforeprint", () => { window.printChecks.during = snapshot(); });
    window.addEventListener("afterprint", () => { window.printChecks.after = snapshot(); });
    return { citation: !!clickedId, mandate: !!mandate, rows: rows.length };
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
    let flow = await tab.evaluate(operate);
    if (flow.point) {
      const { x, y, id } = flow.point;
      for (const type of ["mousePressed", "mouseReleased"]) {
        await tab.call("Input.dispatchMouseEvent", { type, x, y, button: "left", clickCount: 1 });
      }
      flow = await tab.evaluate(operate, id);
    }
    if (flow.error) throw Error(flow.error);
    if (!flow.citation) console.warn("[WARN] No citation to exercise");
    const { stream } = await tab.call("Page.printToPDF", {
      transferMode: "ReturnAsStream", preferCSSPageSize: true
    });
    if (!stream) throw Error("empty print stream");
    if (stream) {
      try {
        if (proofDir) {
          const chunks = [];
          while (true) {
            const part = await tab.call("IO.read", { handle: stream });
            chunks.push(Buffer.from(part.data, part.base64Encoded ? "base64" : "utf8"));
            if (part.eof) break;
          }
          const pdf = Buffer.concat(chunks);
          if (!pdf.subarray(0, 5).equals(Buffer.from("%PDF-")) || !pdf.subarray(-128).includes("%%EOF")) {
            throw Error("invalid PDF");
          }
          writeFileSync(resolve(proofDir, width + ".pdf"), pdf, { flag: "wx" });
        } else {
          const first = await tab.call("IO.read", { handle: stream, size: 16 });
          if (!Buffer.from(first.data, first.base64Encoded ? "base64" : "utf8").subarray(0, 5).equals(Buffer.from("%PDF-"))) {
            throw Error("empty PDF");
          }
        }
      } finally {
        await tab.call("IO.close", { handle: stream });
      }
    }
    const state = await tab.evaluate(() => window.printChecks);
    if (!state.during?.mandate || !state.after?.mandate || !state.during.open || state.after.open ||
        state.during?.shown !== state.count || state.after?.shown !== 0 ||
        JSON.stringify(state.before) !== JSON.stringify(state.after?.values)) {
      throw Error("print visibility/restoration: " + JSON.stringify(state));
    }
    const restored = await tab.evaluate(() => {
      const panel = document.querySelector("[data-audit-panel]");
      panel.open = true;
      // A collapsed container alone would mask rows whose filter wasn't restored.
      return [...document.querySelectorAll("[data-audit-row]")].every(row => row.hidden);
    });
    if (!restored) throw Error("print row filters not restored");
    console.log("[PASS]", width, offline ? "offline" : "normal", result.count, "charts, filters, print",
                flow.citation ? "and citation" : "", flow.rows, "data rows" + (flow.mandate ? ", report mandate visible" : ""));
  } finally {
    await tab.close();
  }
}

const args = process.argv.slice(2);
const blockCDN = args.includes('--block-cdn');
const [file, skill, proofDir] = args.filter(arg => arg !== '--block-cdn');
if (!file || !skill) throw Error("Usage: verify_report.mjs report.html <design-taste-frontend directory> [proof-directory] [--block-cdn]");
const html = readFileSync(file, "utf8");
if (process.platform === "darwin") {
  const guard = fileURLToPath(new URL("./collection_runtime.py", import.meta.url));
  execFileSync("python3", ["-I", "-B", guard], { stdio: "inherit" });
}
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
