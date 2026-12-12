import { alias, calculate, ratio } from "./metrics.js";
import { bridge, compactMoney, count, money, pareto, share, trend } from "./charts.js";

const el = (id) => document.getElementById(id);
const controls = el("filters");
const tabs = [...document.querySelectorAll('[role="tab"]')];
let data;
let labels;
let current;

function options(select, values) {
  const fragment = document.createDocumentFragment();
  for (const [value, label] of values) fragment.append(new Option(label, value));
  select.append(fragment);
}

function selectFilter(name, value) {
  el(name).value = value;
  update();
  el(name).focus();
}

function drill(name, value, label, meaning) {
  const element = document.createElement("button");
  element.className = "filter-link";
  element.type = "button";
  element.textContent = label;
  element.setAttribute("aria-label", `Filter ${meaning}`);
  element.addEventListener("click", () => selectFilter(name, value));
  return element;
}

function table(id, columns, rows, empty = "No matching detail.") {
  const container = el(id);
  if (!rows.length) {
    const statement = document.createElement("p");
    statement.className = "panel-note";
    statement.textContent = empty;
    container.replaceChildren(statement);
    return;
  }
  const report = document.createElement("table");
  const heading = report.createTHead().insertRow();
  for (const [name, numeric] of columns) {
    const cell = document.createElement("th");
    cell.textContent = name;
    cell.scope = "col";
    if (numeric) cell.className = "number";
    heading.append(cell);
  }
  const body = report.createTBody();
  for (const row of rows) {
    const line = body.insertRow();
    row.forEach((value, index) => {
      const cell = line.insertCell();
      if (columns[index][1]) cell.className = "number";
      if (value instanceof Node) cell.append(value);
      else cell.textContent = value;
    });
  }
  container.replaceChildren(report);
}

function pscFilter(code) {
  const wrapper = document.createElement("span");
  const text = document.createElement("span");
  text.className = "label";
  text.textContent = labels.get(code) ?? "Unclassified";
  wrapper.append(drill("psc", code, code || "Unclassified", `PSC ${code || "unclassified"}`), text);
  return wrapper;
}

function recipientFilter(id) {
  return drill("recipient", id, alias(id), `recipient ${alias(id)}`);
}

function kpi(id, value, moneyValue = false) {
  const node = el(id);
  node.dataset.value = value;
  node.textContent = moneyValue ? compactMoney(value) : count(value);
  node.title = moneyValue ? money(value) : count(value);
  node.setAttribute("aria-label", node.title);
}

function signedLabel(row) {
  return row.negative ? `−${money(row.negative)}` : money(0);
}

function financeTable(id, label, rows, prefix) {
  table(id, [[label], ["Actions", true], ["Awards", true], ["Recipients", true], ["Gross positive", true],
    ["Deobligations", true], ["Net obligations", true]],
  rows.map((row) => [
    prefix(row), count(row.actions), count(row.awards), count(row.recipients),
    money(row.gross), money(row.negative), money(row.net),
  ]));
}

function concentrationPanel(result) {
  const { concentration, totals } = result;
  const { ranked, top5, top10, hhi, unidentified } = concentration;
  const submetrics = [
    ["Top 5 share", share(top5, 2)], ["Top 10 share", share(top10, 2)],
    ["HHI · identified", hhi === null ? "—" : hhi.toFixed(2)],
  ].map(([label, value]) => {
    const group = document.createElement("div");
    const caption = document.createElement("span");
    caption.textContent = label;
    const number = document.createElement("strong");
    number.textContent = value;
    group.append(caption, number);
    return group;
  });
  el("concentration-stats").replaceChildren(...submetrics);
  el("coverage-note").textContent = totals.gross
    ? `Cumulative share by recipient rank. Identified coverage ${share(ratio(totals.gross - unidentified, totals.gross), 2)}.`
    : "Positive obligations are required for supplier shares and HHI.";
  table("recipient-table", [["Recipient"], ["Positive", true], ["Share", true], ["Cumulative", true]],
    ranked.slice(0, 10).map((row) => [recipientFilter(row.id), money(row.gross), share(row.share, 2), share(row.cumulative, 2)]),
    "No identified recipients with positive obligations.");
  table("psc-table", [["PSC"], ["Actions", true], ["Gross positive", true], ["Deobligations", true], ["Net", true]],
    result.categories.slice(0, 12).map((row) => [pscFilter(row.code), count(row.actions), money(row.gross), money(row.negative), money(row.net)]));
}

function controlsPanel(months, filters) {
  const includesIdentity = filters.recipient !== "all" || filters.psc !== "all" || filters.direction !== "all";
  const matchedMonths = new Set(months.map((row) => row.month));
  const matches = data.reconciliation.filter((row) => row.grain === "month" && matchedMonths.has(row.slice));
  const rows = includesIdentity ? data.reconciliation.filter((row) => row.grain === "fiscal_year") : matches;
  const errors = rows.filter((row) => row.residual !== 0);
  const label = includesIdentity ? "Full fiscal-year controls remain in view. Selected segments use the reconciled analytical model."
    : "Source controls match the selected months in the frozen extract.";
  el("control-status").textContent = rows.length ? `${label} ${errors.length} nonzero residuals.`
    : "No publisher comparison for the selected period.";
  table("control-table", [["Matched period"], ["SQL net", true], ["Publisher net", true], ["Residual", true]],
    rows.map((row) => [row.slice, money(row.sql), money(row.publisher), money(row.residual)]));
}

function adjustmentsPanel(result, filters) {
  table("adjustment-table", [["Recipient"], ["PSC"], ["Actions −", true], ["Deobligations", true]],
    result.adjustments.slice(0, 10).map((row) => [
      recipientFilter(row.entity), drill("psc", row.code, row.code || "Unclassified", `PSC ${row.code || "unclassified"}`),
      count(row.negativeActions), money(row.negative),
    ]), "No deobligations match the current filters.");
  table("award-table", [["Award"], ["Actions", true], ["Actions −", true], ["Gross", true], ["Deobligations", true],
    ["Largest negative action", true], ["Net", true]],
  result.shortlist.map((row) => [
    alias(row.award, "A"), count(row.actions), count(row.negativeActions), money(row.gross),
    money(row.negative), money(row.largest), money(row.net),
  ]), "No shortlisted award with a matching deobligation.");
  controlsPanel(result.months, filters);
}

function drawCharts() {
  if (!current) return;
  if (!el("view-financial").hidden) {
    trend(el("trend"), current.months);
    bridge(el("bridge"), current.totals);
  }
  if (!el("view-concentration").hidden) pareto(el("pareto"), current.concentration.ranked);
}

function update() {
  const filters = Object.fromEntries(new FormData(controls));
  current = calculate(data, filters);
  const { totals } = current;
  ["net", "gross", "negative"].forEach((id) => kpi(id, totals[id], true));
  ["actions", "awards", "recipients"].forEach((id) => kpi(id, totals[id]));
  el("empty").hidden = totals.actions > 0;
  const first = current.months[0]?.month;
  const last = current.months.at(-1)?.month;
  const dateRange = first ? (first === last ? first : `${first} to ${last}`) : "No months selected";
  el("selection").textContent = `${dateRange} · ${count(totals.actions)} actions · ${el("direction").selectedOptions[0].text}`;
  const adjustment = share(ratio(totals.negative, totals.gross), 2);
  el("bridge-caption").textContent = totals.actions
    ? `${money(totals.gross)} ${signedLabel(totals)} = ${money(totals.net)}. Adjustment-to-positive ratio ${adjustment}.`
    : "Select an eligible period or segment to view the bridge.";
  financeTable("monthly-table", "Action month", current.months, (row) => row.month);
  financeTable("fiscal-table", "Fiscal year", current.years, (row) => `FY${row.year}`);
  concentrationPanel(current);
  adjustmentsPanel(current, filters);
  drawCharts();
}

function switchTab(selected) {
  for (const tab of tabs) {
    tab.setAttribute("aria-selected", tab === selected ? "true" : "false");
    tab.tabIndex = tab === selected ? 0 : -1;
    el(tab.getAttribute("aria-controls")).hidden = tab !== selected;
  }
  drawCharts();
}

for (const [index, tab] of tabs.entries()) {
  tab.addEventListener("click", () => switchTab(tab));
  tab.addEventListener("keydown", (event) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!step && event.key !== "Home" && event.key !== "End") return;
    event.preventDefault();
    const target = tabs[event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1
      : (index + step + tabs.length) % tabs.length];
    target.focus();
    switchTab(target);
  });
}

try {
  const response = await fetch("../results/dashboard.json");
  if (!response.ok) throw new Error(`Aggregate export returned HTTP ${response.status}`);
  data = await response.json();
  if (data.version !== 1 || !data.cells.length) throw new Error("Unsupported aggregate export");
  labels = new Map(data.categories);
  const fiscalYears = [...new Set(data.months.map(([, year]) => year))];
  options(el("fy"), fiscalYears.map((year) => [year, `FY${year}`]));
  const monthOptions = data.months.map(([month]) => [month, month]);
  options(el("from"), monthOptions);
  options(el("through"), monthOptions);
  const recipients = Array.from({ length: data.recipient_count }, (_, index) => [index + 1, alias(index + 1)]);
  if (data.cells.some((cell) => cell[1] === 0)) recipients.unshift([0, "Unidentified"]);
  options(el("recipient"), recipients);
  options(el("psc"), data.categories.map(([code, label]) => [code, code ? `${code} · ${label}` : label]));
  el("coverage").textContent = fiscalYears.map((year) => `FY${year}`).join("–");
  el("vintage").textContent = data.vintage;
  controls.addEventListener("change", update);
  controls.addEventListener("submit", (event) => event.preventDefault());
  controls.addEventListener("reset", () => requestAnimationFrame(update));
  new ResizeObserver(drawCharts).observe(document.querySelector("main"));
  update();
  document.documentElement.dataset.ready = "true";
} catch (error) {
  el("selection").classList.add("error");
  el("selection").textContent = "Could not load the aggregate export. Start the local server from the project root and check the instructions.";
  console.error(error);
}
