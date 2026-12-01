// Trend charts for the panel's Charts tab (D-045, D-048): small multiples of the campaign
// journal's numbers, drawn as plain SVG so the panel works offline without a library.
//
// One measure per chart (never two y-scales); income and expenses share one because they
// share a unit. Lines are 2px, gridlines hairline and recessive, text in text colours,
// a crosshair and tooltip on hover, and a table of the same numbers for every chart.
// Colours go in a fixed order: the player is always the first, the rivals follow.

import { t } from "./i18n.js";

const SVG = "http://www.w3.org/2000/svg";
const HEIGHT = 128;
const PAD = { top: 10, right: 12, bottom: 20, left: 44 };

// The player's own charts: an id, a title and the journal keys of its series. The ids are
// the ones the show_chart tool names (chancellor.context.charts, D-068): keep them equal.
export const CHARTS = [
  { id: "treasury", title: "Treasury (ducats)", keys: ["treasury"] },
  { id: "income_expenses", title: "Income and expenses (a month)", keys: ["income", "expenses"] },
  { id: "regiments", title: "Regiments", keys: ["regiments"] },
  { id: "manpower", title: "Manpower (thousands)", keys: ["manpower"] },
  { id: "development", title: "Development", keys: ["development"] },
  { id: "coalition_ae", title: "Countries at 50+ AE", keys: ["at_coalition_ae"] },
];
// The comparison charts (D-048): the player against up to three rivals.
export const COMPARE_CHARTS = [
  { id: "compare_development", title: "Development", key: "development" },
  { id: "compare_regiments", title: "Regiments", key: "regiments" },
  { id: "compare_income", title: "Monthly income", key: "income" },
];
// The budget charts (D-053).
export const BUDGET_CHARTS = {
  income: { id: "income_by_source", title: "Income by source (a month)" },
  expenses: { id: "recurring_expenses", title: "Recurring expenses (a month)" },
  oneOff: { id: "one_off_spending", title: "One-off spending (a month)" },
};
// The dataviz reference palette's dark steps, validated on the panel's surface for every
// pair (lines cross). Only three hues pass that; a fourth country is a dashed neutral line,
// so it never relies on colour alone.
const SERIES = ["var(--series-1)", "var(--series-2)", "var(--series-3)", "var(--series-other)"];
const DASHED = 3; // the index drawn dashed
const LEGEND = { income: "income", expenses: "expenses" };
// The budget charts (D-053): the journal's largest categories by name in the three hues,
// everything else as the dashed "Other" line, so the four colour slots are never exceeded.
const OTHER = "Other";

function budgetSeries(categories) {
  const slots = [null, null, null, null];
  Object.entries(categories ?? {}).forEach(([name, values], i) => {
    const index = name === OTHER ? DASHED : i;
    // bridge: saves recorded before D-053 (or since overwritten) are missing, not zero.
    if (index <= DASHED) slots[index] = { label: name, values, bridge: true };
  });
  return slots;
}

function budgetColumns(data) {
  const budget = data.budget ?? {};
  const columns = [];
  for (const [side, suffix] of [["income", "income"], ["expenses", "cost"]]) {
    for (const [name, values] of Object.entries(budget[side] ?? {})) {
      columns.push({ label: `${name} (${t(suffix)})`, values });
    }
  }
  if (budget.one_off) columns.push({ label: t("One-off spending"), values: budget.one_off });
  return columns;
}

const number = new Intl.NumberFormat("en", { maximumFractionDigits: 1 });

function el(name, attributes = {}, parent = null) {
  const node = document.createElementNS(SVG, name);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  if (parent) parent.append(node);
  return node;
}

// Round the axis to readable steps: about three gridlines from 0 (or the minimum) up.
function niceScale(min, max) {
  const low = Math.min(0, min);
  const span = Math.max(max - low, 1);
  const raw = span / 3;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((s) => s >= raw);
  return { low: Math.floor(low / step) * step, high: Math.ceil(max / step) * step, step };
}

// series: [{ label, values } | null], drawn in SERIES order; a null keeps its colour slot
// empty. A legend shows for two or more.
function lineChart(data, title, series, width, id = null) {
  const drawn = series.filter(Boolean);
  const figure = document.createElement("figure");
  figure.className = "chart";
  if (id) figure.dataset.chart = id;
  const caption = document.createElement("figcaption");
  caption.textContent = t(title);
  figure.append(caption);

  const values = drawn.flatMap((s) => s.values.filter((v) => v !== null && v !== undefined));
  if (values.length < 2) {
    const note = document.createElement("p");
    note.className = "quiet";
    note.textContent = t("Not enough saves recorded yet.");
    figure.append(note);
    return figure;
  }
  const svg = el("svg", { viewBox: `0 0 ${width} ${HEIGHT}`, role: "img", "aria-label": t(title) });
  figure.append(svg);

  const years = data.years;
  const x0 = years[0];
  const x1 = years[years.length - 1] === x0 ? x0 + 1 : years[years.length - 1];
  const { low, high, step } = niceScale(Math.min(...values), Math.max(...values));
  const plotW = width - PAD.left - PAD.right;
  const plotH = HEIGHT - PAD.top - PAD.bottom;
  const x = (year) => PAD.left + ((year - x0) / (x1 - x0)) * plotW;
  const y = (value) => PAD.top + plotH - ((value - low) / (high - low || 1)) * plotH;
  const known = (value) => value !== null && value !== undefined;

  for (let tick = low; tick <= high + step / 2; tick += step) {
    el("line", { x1: PAD.left, x2: width - PAD.right, y1: y(tick), y2: y(tick), class: "grid" }, svg);
    el("text", { x: PAD.left - 6, y: y(tick) + 4, class: "tick", "text-anchor": "end" }, svg).textContent =
      number.format(tick);
  }
  for (const year of [x0, Math.round((x0 + x1) / 2), x1]) {
    el("text", { x: x(year), y: HEIGHT - 4, class: "tick", "text-anchor": "middle" }, svg).textContent =
      String(Math.floor(year));
  }
  // The journal's main events (wars, rulers, provinces) as small marks on the time axis,
  // at the save that first saw them. They are only a hint: hovering anywhere near a save
  // lists its events in the tooltip, so nobody has to aim at a mark (D-112).
  const eventsAt = new Map();
  for (const event of data.events) {
    if (!eventsAt.has(event.date)) eventsAt.set(event.date, []);
    eventsAt.get(event.date).push(event.text);
  }
  const marks = new Map();
  for (const date of eventsAt.keys()) {
    const year = data.years[data.dates.indexOf(date)];
    if (year === undefined) continue;
    marks.set(date, el("circle", { cx: x(year), cy: PAD.top + plotH + 1, r: 2.5, class: "event" }, svg));
  }

  series.forEach((line, index) => {
    if (!line) return;
    // Gaps (a country not recorded on some saves) break the line instead of bridging it.
    let run = [];
    const flush = () => {
      if (run.length) {
        const attributes = { points: run.join(" "), class: "line", stroke: SERIES[index] };
        if (index === DASHED) attributes["stroke-dasharray"] = "5 4";
        el("polyline", attributes, svg);
      }
      run = [];
    };
    // A series marked `bridge` joins its known points across gaps: older saves keep the
    // other countries' numbers once a year only (D-048), which is thinning, not absence.
    line.values.forEach((value, i) => {
      if (known(value)) run.push(`${x(years[i])},${y(value)}`);
      else if (!line.bridge) flush();
    });
    flush();
  });

  // Hover: a crosshair at the nearest save, a dot on each line and a tooltip.
  const cross = el("line", { y1: PAD.top, y2: PAD.top + plotH, class: "cross", visibility: "hidden" }, svg);
  const dots = series.map((_, index) =>
    el("circle", { r: 4, class: "dot", fill: SERIES[index], visibility: "hidden" }, svg),
  );
  const tip = document.createElement("div");
  tip.className = "tip";
  tip.hidden = true;
  figure.append(tip);
  // The hover area covers the plot and the axis band where the event marks sit.
  const hit = el("rect", { x: PAD.left - 6, y: PAD.top, width: plotW + 12, height: plotH + 8, class: "hit" }, svg);
  let marked = null;
  hit.addEventListener("mousemove", (event) => {
    const box = svg.getBoundingClientRect();
    const px = ((event.clientX - box.left) / box.width) * width;
    let nearest = 0;
    years.forEach((year, i) => {
      if (Math.abs(x(year) - px) < Math.abs(x(years[nearest]) - px)) nearest = i;
    });
    const cx = x(years[nearest]);
    cross.setAttribute("x1", cx);
    cross.setAttribute("x2", cx);
    cross.setAttribute("visibility", "visible");
    const parts = [data.dates[nearest]];
    series.forEach((line, index) => {
      if (!line) return;
      const value = line.values[nearest];
      dots[index].setAttribute("visibility", known(value) ? "visible" : "hidden");
      if (known(value)) {
        dots[index].setAttribute("cx", cx);
        dots[index].setAttribute("cy", y(value));
      }
      const label = drawn.length > 1 ? `${line.label}: ` : "";
      parts.push(`${label}${known(value) ? number.format(value) : "?"}`);
    });
    const values = document.createElement("div");
    values.textContent = parts.join(" · ");
    tip.replaceChildren(values);
    const happened = eventsAt.get(data.dates[nearest]) ?? [];
    if (happened.length) {
      const list = document.createElement("ul");
      for (const text of happened) list.append(Object.assign(document.createElement("li"), { textContent: text }));
      tip.append(list);
    }
    marked?.classList.remove("active");
    marked = marks.get(data.dates[nearest]) ?? null;
    marked?.classList.add("active");
    tip.hidden = false;
    tip.style.left = `${Math.min(Math.max((cx / width) * 100, 15), 65)}%`;
  });
  hit.addEventListener("mouseleave", () => {
    cross.setAttribute("visibility", "hidden");
    dots.forEach((dot) => dot.setAttribute("visibility", "hidden"));
    marked?.classList.remove("active");
    marked = null;
    tip.hidden = true;
  });

  if (drawn.length > 1) {
    const legend = document.createElement("p");
    legend.className = "legend";
    series.forEach((line, index) => {
      if (!line) return;
      const item = document.createElement("span");
      const swatch = document.createElement("span");
      swatch.className = index === DASHED ? "swatch dashed" : "swatch";
      swatch.style.background = index === DASHED ? "" : SERIES[index];
      if (index === DASHED) swatch.style.borderColor = SERIES[index];
      item.append(swatch, line.label);
      legend.append(item);
    });
    figure.append(legend);
  }
  return figure;
}

function table(data) {
  const details = document.createElement("details");
  details.className = "chart-table";
  const summary = document.createElement("summary");
  summary.textContent = t("Show the numbers as a table");
  const grid = document.createElement("table");
  const keys = CHARTS.flatMap((c) => c.keys);
  const extra = budgetColumns(data);
  const head = grid.createTHead().insertRow();
  for (const text of [t("Date"), ...keys.map((k) => data.labels[k] ?? k), ...extra.map((c) => c.label)]) {
    const cell = document.createElement("th");
    cell.textContent = text;
    head.append(cell);
  }
  const body = grid.createTBody();
  data.dates.forEach((date, i) => {
    const row = body.insertRow();
    row.insertCell().textContent = date;
    for (const key of keys) {
      const value = data.series[key][i];
      row.insertCell().textContent = value === null ? "-" : number.format(value);
    }
    for (const column of extra) {
      const value = column.values[i];
      row.insertCell().textContent = value === null || value === undefined ? "-" : number.format(value);
    }
  });
  details.append(summary, grid);
  return details;
}

function heading(text) {
  const title = document.createElement("h2");
  title.className = "section-title charts-heading";
  title.textContent = text;
  return title;
}

// "Compare with": the countries picked (each removable), or the rivals by default, and a
// list to add one (D-049). onChange receives the new list; an empty one means the rivals.
function comparePicker(picker, data) {
  const row = document.createElement("div");
  row.className = "compare-picker";
  const label = document.createElement("span");
  label.className = "quiet";
  label.textContent = t("Compare with:");
  row.append(label);
  if (picker.picked.length) {
    for (const tag of picker.picked) {
      const chip = document.createElement("span");
      chip.className = "chip";
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "×";
      remove.title = t("Remove");
      remove.setAttribute("aria-label", t("Stop comparing with {name}", { name: data.names[tag] ?? tag }));
      remove.addEventListener("click", () => picker.onChange(picker.picked.filter((picked) => picked !== tag)));
      chip.append(data.names[tag] ?? tag, remove);
      row.append(chip);
    }
    const back = document.createElement("button");
    back.type = "button";
    back.className = "link";
    back.textContent = t("Back to your rivals");
    back.addEventListener("click", () => picker.onChange([]));
    row.append(back);
  } else {
    const basis = document.createElement("span");
    basis.textContent = t("your {basis}", { basis: t(data.compare_basis) });
    row.append(basis);
  }
  if (picker.picked.length < 3) {
    const select = document.createElement("select");
    select.setAttribute("aria-label", t("Add a country to compare with"));
    select.append(new Option(t("Add a country…"), ""));
    for (const option of picker.options) {
      if (!picker.picked.includes(option.tag)) select.append(new Option(option.name, option.tag));
    }
    select.addEventListener("change", () => {
      if (select.value) picker.onChange([...picker.picked, select.value]);
    });
    row.append(select);
  }
  return row;
}

// Bring one chart into view and mark it for a few seconds (the show_chart tool, D-068).
export function highlightChart(container, id) {
  const figure = container.querySelector(`[data-chart="${CSS.escape(id)}"]`);
  if (!figure) return false;
  figure.scrollIntoView({ block: "center", behavior: "smooth" });
  figure.classList.add("chart-highlight");
  setTimeout(() => figure.classList.remove("chart-highlight"), 4000);
  return true;
}

export function renderCharts(container, data, picker = null) {
  container.replaceChildren();
  const width = Math.max(container.clientWidth || 320, 240);
  if (!data.dates.length) {
    const note = document.createElement("p");
    note.className = "quiet";
    note.textContent = t(
      "No saves recorded yet. Each save the Chancellor reads is added to the campaign journal; " +
        "`chancellor journal --backfill` can add older ones.",
    );
    container.append(note);
    return;
  }
  const intro = document.createElement("p");
  intro.className = "quiet";
  intro.textContent = t(
    "{n} saves, {first} to {last}. Dots on the time axis mark wars, rulers and provinces; hover a chart to see what happened at each save.",
    { n: data.dates.length, first: data.dates[0], last: data.dates[data.dates.length - 1] },
  );
  container.append(intro);
  for (const chart of CHARTS) {
    const series = chart.keys.map((key) => ({ label: t(LEGEND[key] ?? key), values: data.series[key] }));
    container.append(lineChart(data, chart.title, series, width, chart.id));
  }

  const budget = data.budget;
  if (budget && budget.one_off?.some((v) => v !== null && v !== undefined)) {
    container.append(heading(t("Where the money comes from and goes")));
    const { income, expenses, oneOff } = BUDGET_CHARTS;
    container.append(lineChart(data, income.title, budgetSeries(budget.income), width, income.id));
    container.append(lineChart(data, expenses.title, budgetSeries(budget.expenses), width, expenses.id));
    const spent = [{ label: t("one-off"), values: budget.one_off, bridge: true }];
    container.append(lineChart(data, oneOff.title, spent, width, oneOff.id));
  }

  const compare = data.compare ?? [];
  if (compare.some(Boolean) || picker) {
    const player = Object.keys(data.names)[0];
    container.append(heading(t("You and the {basis}", { basis: t(data.compare_basis) })));
    if (picker) container.append(comparePicker(picker, data));
    for (const chart of COMPARE_CHARTS) {
      // compare holds colour slots: an empty slot (null) keeps the others' colours put.
      const series = [
        { label: data.names[player], values: data.series[chart.key], bridge: true },
        ...compare.map((tag) =>
          tag ? { label: data.names[tag] ?? tag, values: data.others[tag][chart.key], bridge: true } : null,
        ),
      ];
      container.append(lineChart(data, chart.title, series, width, chart.id));
    }
  }
  container.append(table(data));
}
