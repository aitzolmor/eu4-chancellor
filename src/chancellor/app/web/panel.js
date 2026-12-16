// The Chancellor panel: asks Python for the campaign's key facts and lays them out.
// Python side: chancellor.app.ui.PanelApi, reached through pywebview's js_api bridge.

import { highlightChart, renderCharts } from "./charts.js";
import { LANGUAGES, language, setLanguage, t, translatePage } from "./i18n.js";
import { renderMarkdown } from "./markdown.js";

const $ = (id) => document.getElementById(id);
let readAt = null;
let loading = false;

const number = new Intl.NumberFormat("en", { maximumFractionDigits: 0 });
const oneDecimal = new Intl.NumberFormat("en", { maximumFractionDigits: 1 });

function signed(value, format = number) {
  const text = format.format(Math.abs(value));
  return value > 0 ? `+${text}` : value < 0 ? `−${text}` : text;
}

function thousands(men) {
  return men >= 1000 ? `${oneDecimal.format(men / 1000)}k` : number.format(men);
}

// "ready": the campaign is read; its sections show (the game's own numbers are not
// repeated here: the player sees them in the game).
function show(section) {
  for (const id of ["loading", "error"]) $(id).hidden = id !== section;
  $("alerts-section").hidden = section !== "ready";
  $("plan-section").hidden = section !== "ready";
  if (section !== "ready") $("since-section").hidden = true; // renderSince shows it
}

// A fired watch or a plan entry the player can clear; Python removes it by id.
function dismissButton(id, label) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "dismiss";
  button.textContent = "×";
  button.title = label;
  button.setAttribute("aria-label", label);
  button.addEventListener("click", async () => {
    button.disabled = true;
    const result = await window.pywebview.api.dismiss(id);
    if (!result.ok) status(result.error, "negative");
    loadAlerts();
    loadPlan();
  });
  return button;
}

function renderAlerts(alerts) {
  const list = $("alerts");
  list.replaceChildren();
  for (const alert of alerts) {
    const item = document.createElement("li");
    const dot = document.createElement("span");
    dot.className = `dot ${alert.severity}`;
    dot.setAttribute("aria-label", alert.severity);
    const text = document.createElement("span");
    text.className = "grow";
    text.textContent = alert.watch ? t("Watch: {text}", { text: alert.text }) : alert.text;
    item.append(dot, text);
    if (alert.watch) {
      item.classList.add("watch");
      item.append(dismissButton(alert.watch, t("Seen: remove this watch")));
    }
    list.append(item);
  }
  $("alerts-loading").hidden = alerts.length > 0;
  setText("alerts-loading", alerts.length ? "" : t("Nothing urgent."));
}

async function loadAlerts() {
  setText("alerts-loading", t("Checking…"));
  $("alerts-loading").hidden = false;
  try {
    const result = await window.pywebview.api.alerts();
    if (result.ok) renderAlerts(result.alerts);
    else setText("alerts-loading", t("Alerts unavailable: {error}", { error: result.error }));
  } catch (error) {
    setText("alerts-loading", t("Alerts unavailable: {error}", { error }));
  }
}

function renderPlan(plan) {
  const list = $("plan");
  list.replaceChildren();
  const rows = [
    ...plan.entries.map((e) => ({ id: e.id, label: e.label, text: e.text, title: "", progress: e.progress })),
    ...plan.waiting.map((w) => ({ id: w.id, label: t("Watching"), text: w.description, title: w.now })),
  ];
  for (const row of rows) {
    const item = document.createElement("li");
    const label = document.createElement("span");
    label.className = "plan-label";
    label.textContent = row.label;
    const text = document.createElement("span");
    text.className = "grow";
    text.textContent = row.text;
    // A measured goal's progress (D-061), on its own line under the goal.
    if (row.progress) {
      const progress = document.createElement("small");
      progress.className = "plan-progress";
      progress.textContent = row.progress;
      text.append(progress);
    }
    if (row.title) item.title = row.title;
    item.append(label, text, dismissButton(row.id, t("Remove from the plan")));
    list.append(item);
  }
  $("plan-empty").hidden = rows.length > 0;
  renderSince(plan.since ?? []);
}

// The campaign journal's latest step (D-043): what changed since the previous save read.
function renderSince(steps) {
  const list = $("since");
  list.replaceChildren();
  const step = steps[0];
  $("since-section").hidden = !step;
  if (!step) return;
  setText("since-title", t("Since your last save ({date})", { date: step.from }));
  const events = step.events.length ? step.events : [t("Nothing notable changed.")];
  for (const event of events) {
    const item = document.createElement("li");
    item.textContent = event;
    list.append(item);
  }
}

async function loadPlan() {
  try {
    const result = await window.pywebview.api.plan();
    if (result.ok) renderPlan(result.plan);
    else setText("plan-empty", t("Plan unavailable: {error}", { error: result.error }));
  } catch (error) {
    setText("plan-empty", t("Plan unavailable: {error}", { error }));
  }
}

function setText(id, text, tone = null) {
  const element = $(id);
  element.textContent = text ?? "";
  element.classList.remove("positive", "negative");
  if (tone) element.classList.add(tone);
}

function ago(seconds) {
  if (seconds < 60) return t("read just now");
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return t("read {n} min ago", { n: minutes });
  return t("read {n} h ago", { n: Math.round(minutes / 60) });
}

function renderMeta(status) {
  const parts = [status.date];
  if (status.save_name) parts.push(status.save_name);
  if (readAt !== null) parts.push(ago(Date.now() / 1000 - readAt));
  setText("meta", parts.join(" · "));
}

function render(status) {
  setText("country", `${status.name} (${status.tag})`);
  renderMeta(status);
  // The War tab is always there: the war room while at war (D-091), and a war simulated
  // before declaring it (D-122).
  if (currentTab === "war") loadWarRoom();
  if (currentTab === "roadmap") loadRoadmap();

  show("ready");
}

let lastStatus = null;

async function load() {
  if (loading) return;
  loading = true;
  $("refresh").classList.add("busy");
  if (!lastStatus) show("loading");
  try {
    const result = await window.pywebview.api.status();
    if (result.ok) {
      readAt = result.read_at;
      lastStatus = result.status;
      render(result.status);
      loadAlerts(); // slower (aggressive expansion scan); the header shows first
      loadPlan();
    } else {
      setText("error-text", result.error);
      show("error");
    }
  } catch (error) {
    setText("error-text", t("The panel could not reach the Chancellor: {error}", { error }));
    show("error");
  } finally {
    loading = false;
    $("refresh").classList.remove("busy");
  }
}

// Python's SaveWatcher fires this once the game has finished writing a new save.
window.addEventListener("save-changed", (event) => {
  const name = event.detail?.save;
  setText("meta", name ? t("New save {name}, reading…", { name }) : t("New save, reading…"));
  load();
  if (currentTab === "charts") loadCharts(); // the new save is in the journal now
});

// --- Status line -----------------------------------------------------------------------
// One line under the header for results and errors; hidden when there is nothing to say.
// Results fade after a while; errors stay until the next action.
let statusTimer = null;

function status(text, tone = null) {
  const line = $("status");
  clearTimeout(statusTimer);
  line.textContent = text ?? "";
  line.classList.toggle("error", tone === "error");
  line.hidden = !text;
  if (text && tone !== "error" && tone !== "busy") {
    statusTimer = setTimeout(() => { line.hidden = true; }, 6000);
  }
}

// --- Menu ------------------------------------------------------------------------------
// Docking, the way back to the game and the overlay side are used now and then, so they
// live behind the "…" button instead of taking room while playing.
function setMenu(open) {
  $("menu").hidden = !open;
  $("menu-button").setAttribute("aria-expanded", String(open));
  if (open) $("menu").querySelector("button:not([hidden])")?.focus();
}

$("menu-button").addEventListener("click", (event) => {
  event.stopPropagation();
  setMenu($("menu").hidden);
});
document.addEventListener("click", (event) => {
  if (!$("menu").hidden && !$("menu").contains(event.target)) setMenu(false);
});

const DOCK_MODES = {
  two_screens: "Docked: panel and Claude Desktop on the second screen.",
  one_screen: "Docked: game on the left, panel and Claude Desktop on the right.",
};

async function dock() {
  setMenu(false);
  status(t("Docking…"), "busy");
  const result = await window.pywebview.api.dock();
  if (!result.ok) {
    status(result.error, "error");
    return;
  }
  let text = t(DOCK_MODES[result.mode] ?? "Docked.");
  if (!result.game_found) text += t(" EU4 is not running; start it in borderless windowed mode.");
  status(text);
  $("undock").hidden = false;
}

async function undock() {
  setMenu(false);
  await window.pywebview.api.undock();
  $("undock").hidden = true;
  status(t("Windows are back where they were."));
}

function closeOverlay() {
  setMenu(false);
  window.pywebview.api.toggle_overlay();
}

$("dock").addEventListener("click", dock);
$("undock").addEventListener("click", undock);
$("close-overlay").addEventListener("click", closeOverlay);
$("refresh").addEventListener("click", load);
// PDX Tools reads the save in the browser; the panel opens it and shows the file (D-067).
$("pdx-tools").addEventListener("click", async () => {
  setMenu(false);
  const result = await window.pywebview.api.open_pdx_tools();
  status(result.ok ? t("Drop the selected save on pdx.tools.") : result.error, result.ok ? null : "negative");
});
$("retry").addEventListener("click", load);
setInterval(() => lastStatus && renderMeta(lastStatus), 30_000);

// The mode can change while the app runs: a second screen appearing or dropping. With
// one screen the panel opens over the game from the floating icon (D-022), so the menu
// offers the way back and the overlay side instead of docking.
let overlayMode = false;

// The app docked by itself at start (D-106): show the undock button.
window.addEventListener("layout-changed", () => setUpLayout());

async function setUpLayout() {
  const { mode, docked, side } = await window.pywebview.api.layout_mode();
  overlayMode = mode === "overlay";
  document.body.classList.toggle("overlay", overlayMode);
  $("side-row").hidden = !overlayMode;
  showSide(side);
  $("dock").hidden = overlayMode;
  $("undock").hidden = overlayMode || !docked;
  $("close-overlay").hidden = !overlayMode;
}

// One screen: the player picks the side the overlay opens on, to keep the part of the
// game's interface they need in view. It does not follow the floating icon.
function showSide(side) {
  for (const name of ["left", "right"]) {
    $(`side-${name}`).setAttribute("aria-pressed", String(side === name));
  }
}

async function chooseSide(side) {
  const result = await window.pywebview.api.set_overlay_side(side);
  if (result.ok) showSide(result.side);
  else status(result.error, "error");
}

$("side-left").addEventListener("click", () => chooseSide("left"));
$("side-right").addEventListener("click", () => chooseSide("right"));

window.addEventListener("layout-changed", async () => {
  await setUpLayout();
  setUpHotkey();
});

// Escape closes the menu first; with the menu closed it puts the overlay away.
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  if (!$("menu").hidden) {
    setMenu(false);
    $("menu-button").focus();
  } else if (overlayMode) {
    closeOverlay();
  }
});

async function setUpHotkey() {
  const hotkey = await window.pywebview.api.hotkey();
  const hint = $("menu-hotkey");
  hint.hidden = !hotkey.registered;
  if (!hotkey.registered) return;
  const keys = document.createElement("kbd");
  keys.textContent = hotkey.keys;
  const what = t(overlayMode ? "opens or closes this panel over the game." : "brings Claude Desktop forward.");
  hint.replaceChildren(keys, ` ${what}`);
}

// --- API chat (build order step 6, D-020, D-028) ---------------------------------------
// Off by default and only for this session. Turning it on asks once per session; while it
// is on, the header shows what has been spent of the budget.
let chat = { mode: "claude_desktop" };
let confirmedThisSession = false;
let answer = null; // the assistant bubble being streamed: { text, body, tools, frame }

const dollars = (value) => `$${Number(value ?? 0).toFixed(2)}`;
// One question usually costs cents: show a tenth of a cent.
const cents = (value) => `$${Number(value ?? 0).toFixed(3)}`;

function showChatMode(state) {
  chat = { ...chat, ...state };
  const on = chat.mode === "api";
  $("chat-desktop").setAttribute("aria-pressed", String(!on));
  $("chat-api").setAttribute("aria-pressed", String(on));
  $("chat-api").disabled = !on && !chat.api_available;
  $("chat-api").title = chat.api_available ? "" : chat.reason ?? "";
  $("api-badge").hidden = !on;
  setText("api-badge", t("API · {spent} of {budget} spent", { spent: dollars(chat.spent), budget: dollars(chat.budget) }));
  setText(
    "chat-hint",
    on
      ? t("API chat on: {model}, up to {cap} a question.", { model: chat.model, cap: dollars(chat.question_cap) })
      : t("The chat runs in Claude Desktop and reads the same save."),
  );
  $("tab-chat").hidden = !on;
  if (!on && currentTab === "chat") showTab("campaign");
  setBusy(Boolean(chat.busy));
}

let currentTab = "campaign";

// Three tabs: Campaign (the default), Charts (D-045) and Chat (only in API mode).
function showTab(name) {
  if (name === "chat" && chat.mode !== "api") name = "campaign";
  currentTab = name;
  for (const tab of ["campaign", "roadmap", "claude", "war", "charts", "chat"]) {
    $(`tab-${tab}`).setAttribute("aria-selected", String(tab === name));
  }
  $("content").hidden = name !== "campaign";
  $("war").hidden = name !== "war";
  $("roadmap").hidden = name !== "roadmap";
  $("claude").hidden = name !== "claude";
  $("charts").hidden = name !== "charts";
  $("chat").hidden = name !== "chat";
  if (name === "chat") $("chat-input").focus();
  if (name === "charts") loadCharts();
  if (name === "war") loadWarRoom();
  if (name === "roadmap") loadRoadmap();
  if (name === "claude") loadClaudeLog();
}

// --- The war room (D-091) --------------------------------------------------------------
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// The two sides side by side (D-110): each measure as one bar split between them.
const COMPARED = [
  ["Regiments", (t) => t.regiments, (v) => number.format(v)],
  ["Infantry", (t) => t.infantry, (v) => number.format(v)],
  ["Cavalry", (t) => t.cavalry, (v) => number.format(v)],
  ["Artillery", (t) => t.artillery, (v) => number.format(v)],
  ["Men", (t) => t.men, thousands],
  ["Ships", (t) => t.fleet, (v) => number.format(v)],
  ["Discipline", (t) => t.discipline, (v) => `${Math.round(v * 100)}%`],
  ["Morale", (t) => t.morale, (v) => v.toFixed(2)],
  ["Force", (t) => t.force, (v) => number.format(Math.round(v))],
];

function sideComparison(totals) {
  const box = el("div", "compare");
  const head = el("div", "compare-row compare-head");
  head.append(el("span", "ours", t("Your side")), el("span", "", ""), el("span", "theirs", t("Their side")));
  box.append(head);
  for (const [label, get, format] of COMPARED) {
    const ours = get(totals.ours);
    const theirs = get(totals.theirs);
    if (ours === null || ours === undefined || theirs === null || theirs === undefined) continue;
    const row = el("div", "compare-row");
    row.append(el("span", "ours", format(ours)));
    const middle = el("div", "compare-bar");
    const share = ours + theirs > 0 ? (ours / (ours + theirs)) * 100 : 50;
    const fill = el("span");
    fill.style.width = `${share}%`;
    middle.append(fill, el("em", "", t(label)));
    row.append(middle, el("span", "theirs", format(theirs)));
    if (label === "Force") row.classList.add("compare-force");
    box.append(row);
  }
  box.append(el("p", "quiet", t("Force: regiments × strength, what a regiment is worth (discipline, morale, damage, unit power and pips, the best general).")));
  return box;
}

// One table of every country at war, sortable by any column (D-110).
const COUNTRY_COLUMNS = [
  { key: "name", label: "Country", text: true, value: (f) => f.name },
  // Only in a simulated war (D-122): how likely each country is to come.
  { key: "likelihood", label: "Joins", value: (f) => (f.likelihood ? LIKELIHOODS.indexOf(f.likelihood) : undefined), format: (v) => t(LIKELIHOOD_TEXT[LIKELIHOODS[v]]), ascending: true, optional: true },
  { key: "infantry", label: "Inf", value: (f) => f.infantry },
  { key: "cavalry", label: "Cav", value: (f) => f.cavalry },
  { key: "artillery", label: "Art", value: (f) => f.artillery },
  { key: "men", label: "Men", value: (f) => f.men, format: thousands },
  { key: "fleet", label: "Ships", value: (f) => f.fleet },
  { key: "discipline", label: "Disc.", value: (f) => f.quality?.discipline, format: (v) => `${Math.round(v * 100)}%` },
  { key: "morale", label: "Morale", value: (f) => f.quality?.morale, format: (v) => v.toFixed(2) },
  { key: "tactics", label: "Tact.", value: (f) => f.quality?.tactics, format: (v) => v.toFixed(2) },
  { key: "siege", label: "Siege", value: (f) => f.quality?.siege, format: (v) => `${v >= 0 ? "+" : ""}${Math.round(v * 100)}%` },
  { key: "tradition", label: "Trad.", value: (f) => f.quality?.tradition },
  { key: "strength", label: "Str.", value: (f) => f.quality?.strength, format: (v) => v.toFixed(2) },
  { key: "force", label: "Force", value: (f) => f.force ?? f.regiments, format: (v) => number.format(Math.round(v)) },
];
const COUNTRIES_SHOWN = 14;
const warSort = { key: "force", descending: true, all: false };

function countriesTable(war, redraw) {
  const rows = [
    ...war.ours.map((f) => ({ ...f, side: "ours" })),
    ...war.theirs.map((f) => ({ ...f, side: "theirs" })),
  ];
  const columns = COUNTRY_COLUMNS.filter((c) => !c.optional || rows.some((r) => c.value(r) !== undefined));
  const column = columns.find((c) => c.key === warSort.key) || columns.find((c) => c.key === "force");
  rows.sort((a, b) => {
    const x = column.value(a);
    const y = column.value(b);
    if (x === undefined || x === null) return 1;
    if (y === undefined || y === null) return -1;
    const order = column.text ? String(x).localeCompare(String(y)) : x - y;
    return warSort.descending ? -order : order;
  });
  const wrap = el("div", "countries");
  const table = el("table", "war-table sortable");
  const head = el("tr");
  for (const c of columns) {
    const mark = c.key === warSort.key ? (warSort.descending ? " ▼" : " ▲") : "";
    const th = el("th", c.key === warSort.key ? "sorted" : "", t(c.label) + mark);
    th.title = t("Sort by this column");
    th.addEventListener("click", () => {
      warSort.descending = warSort.key === c.key ? !warSort.descending : !(c.text || c.ascending);
      warSort.key = c.key;
      redraw();
    });
    head.append(th);
  }
  table.append(head);
  const shown = warSort.all ? rows : rows.slice(0, COUNTRIES_SHOWN);
  for (const f of shown) {
    const tr = el("tr", f.side);
    if (f.roles) tr.title = f.roles.join("; ");
    for (const c of columns) {
      const v = c.value(f);
      const text = v === undefined || v === null ? "–" : c.format ? c.format(v) : c.text ? v : number.format(v);
      tr.append(el("td", "", text));
    }
    table.append(tr);
  }
  wrap.append(table);
  if (rows.length > COUNTRIES_SHOWN) {
    const more = el("button", "link-button", warSort.all ? t("Show the first {n}", { n: COUNTRIES_SHOWN }) : t("Show all {n}", { n: rows.length }));
    more.type = "button";
    more.addEventListener("click", () => {
      warSort.all = !warSort.all;
      redraw();
    });
    wrap.append(more);
  }
  return wrap;
}

function scoreBar(score) {
  const bar = el("div", "war-bar");
  if (score === null || score === undefined) return bar;
  const fill = el("span");
  const width = Math.min(Math.abs(score), 100) / 2;
  fill.style.left = score >= 0 ? "50%" : `${50 - width}%`;
  fill.style.width = `${width}%`;
  fill.style.background = score >= 0 ? "var(--positive)" : "var(--danger)";
  bar.append(fill);
  return bar;
}

function renderWar(war) {
  const card = el("article", "war-card");
  const draw = () => card.replaceWith(renderWar(war));  // re-sort in place
  card.append(el("h2", "", war.name));
  const score = el("div", "war-score");
  const value = war.score === null ? "?" : signed(war.score);
  score.append(el("span", "", t("War score {value}", { value })), scoreBar(war.score));
  card.append(score);
  card.append(el("p", "quiet", t("Held by your side: {ours} provinces · by theirs: {theirs}. Score from {source}.", { ours: war.held_by_us, theirs: war.held_by_them, source: war.score_source })));
  if (war.ask_peace && war.covered.length) {
    const peace = el("div", "war-peace");
    peace.append(el("strong", "", t("Ask for peace now. ")));
    const names = war.covered.map((d) => `${d.name} (${d.cost}${d.war_goal ? `, ${t("war goal")}` : ""})`);
    peace.append(document.createTextNode(t("The score covers: {names}.", { names: names.join(", ") })));
    card.append(peace);
  }
  const grid = el("div", "war-grid");
  const left = el("div", "war-column");
  const right = el("div", "war-column");
  left.append(el("h3", "", t("What to do")));
  const advice = el("ol");
  for (const line of war.advice) advice.append(el("li", "", line));
  left.append(advice);
  if (war.sieges.length) {
    left.append(el("h3", "", t("Sieges, in order")));
    const table = el("table", "war-table");
    const head = el("tr");
    for (const label of ["Province", "Why", "Closest army"]) {
      head.append(el("th", label === "Why" ? "why" : "", t(label)));
    }
    table.append(head);
    for (const s of war.sieges) {
      const tr = el("tr");
      tr.append(el("td", "", `${s.name}${s.harsh_winter ? " ❄" : ""}`));
      tr.append(el("td", "why", s.why));
      tr.append(el("td", "", s.closest || "–"));
      table.append(tr);
    }
    left.append(table);
  }
  right.append(el("h3", "", t("Your side against theirs")));
  right.append(sideComparison(war.totals));
  right.append(el("h3", "", t("Countries")));
  right.append(countriesTable(war, draw));
  grid.append(right, left);
  card.append(grid);
  return card;
}

async function loadWarRoom() {
  $("war-loading").hidden = false;
  try {
    const result = await window.pywebview.api.war_room();
    if (!result.ok) {
      setText("war-loading", t("War room unavailable: {error}", { error: result.error }));
      return;
    }
    $("war-loading").hidden = true;
    const body = $("war-body");
    body.replaceChildren();
    if (!result.wars.length) body.append(el("p", "quiet", t("At peace.")));
    for (const war of result.wars) body.append(renderWar(war));
  } catch (error) {
    setText("war-loading", t("War room unavailable: {error}", { error }));
  }
  loadWarCandidates();
}

// --- A war before declaring it (D-122) ---------------------------------------------------
const LIKELIHOODS = ["certain", "likely", "possible", "unlikely"];
const LIKELIHOOD_TEXT = { certain: "Certain", likely: "Likely", possible: "Possible", unlikely: "Unlikely" };
const REASON_TEXT = { rival: "your rival", "rivals you": "rivals you", neighbour: "neighbour" };
let lastSimulation = null;

async function loadWarCandidates() {
  try {
    const result = await window.pywebview.api.war_candidates();
    if (!result.ok) return;
    const list = $("sim-list");
    const chips = $("sim-chips");
    list.replaceChildren();
    chips.replaceChildren();
    for (const c of result.countries) {
      const option = el("option");
      option.value = c.name;
      option.label = c.why.map((w) => t(REASON_TEXT[w] || w)).join(", ");
      list.append(option);
    }
    for (const c of result.countries.slice(0, 8)) {
      const chip = el("button", "chip", c.name);
      chip.type = "button";
      chip.title = c.why.map((w) => t(REASON_TEXT[w] || w)).join(", ");
      chip.addEventListener("click", () => {
        $("sim-country").value = c.name;
        simulateWar(c.tag);
      });
      chips.append(chip);
    }
  } catch (error) {
    // the chips are a convenience; the box still takes any name
  }
}

async function simulateWar(target) {
  if (!target) return;
  const body = $("sim-body");
  body.replaceChildren(el("p", "quiet", t("Working out who would fight…")));
  try {
    const result = await window.pywebview.api.war_simulation(target);
    if (!result.ok) {
      body.replaceChildren(el("p", "quiet", t("Could not simulate it: {error}", { error: result.error })));
      return;
    }
    lastSimulation = result.war;
    body.replaceChildren(renderSimulation(result.war));
  } catch (error) {
    body.replaceChildren(el("p", "quiet", t("Could not simulate it: {error}", { error })));
  }
}

function renderSimulation(war) {
  const box = el("div", "sim-result");
  const draw = () => box.replaceWith(renderSimulation(war));  // re-sort in place
  box.append(el("h3", "", t("You against {name}", { name: war.name })));
  const warnings = el("ul", "sim-warnings");
  if (war.truce) {
    const ends = war.truce.ends || "?";
    warnings.append(el("li", "danger", t("Truce until about {date}: declaring now breaks it.", { date: ends })));
  }
  if (war.allies_against.length) {
    warnings.append(el("li", "danger", t("Allies of yours bound to defend them: {names}.", { names: war.allies_against.join(", ") })));
  }
  if (war.coalition) {
    const text = t("Coalition risk: {level}. They hold {ae} aggressive expansion against you; {count} countries in the world are at 50 or more.", {
      level: t({ low: "low", medium: "medium", high: "high" }[war.coalition.level] || war.coalition.level),
      ae: war.coalition.target_ae,
      count: war.coalition.at_threshold,
    });
    warnings.append(el("li", war.coalition.level === "low" ? "" : "danger", text));
  }
  if (war.neutral.length) {
    warnings.append(el("li", "", t("Tied to both sides, likely to stay out: {names}.", { names: war.neutral.join(", ") })));
  }
  if (warnings.childElementCount) box.append(warnings);
  const grid = el("div", "war-grid");
  const left = el("div", "war-column");
  const right = el("div", "war-column");
  left.append(el("h3", "", t("Expected: who is certain or likely to come")));
  left.append(sideComparison(war.totals));
  const worst = war.worst.theirs;
  left.append(el("p", "quiet", t("Worst case, if every possible defender comes: {regiments} regiments, force {force}.", {
    regiments: number.format(worst.regiments),
    force: number.format(Math.round(worst.force)),
  })));
  right.append(el("h3", "", t("Countries")));
  right.append(countriesTable(war, draw));
  grid.append(left, right);
  box.append(grid);
  box.append(el("p", "quiet", t("Allies answer a call to arms by the game's own factors: trust, attitudes, other wars, truces, debt and distance. Hover a country to see them.")));
  return box;
}

$("sim-form").addEventListener("submit", (event) => {
  event.preventDefault();
  simulateWar($("sim-country").value.trim());
});

// --- The roadmap (D-094) ---------------------------------------------------------------
const STEP_LABEL = { done: "Done", current: "Now", next: "Later" };

function renderStep(step, number) {
  const item = el("li", `step ${step.state}${step.late ? " late" : ""}`);
  const head = el("div", "step-head");
  head.append(el("span", "step-mark", step.state === "done" ? "✓" : String(number)));
  head.append(el("span", "step-title", step.title));
  const tags = [t(STEP_LABEL[step.state])];
  if (step.by) tags.push(t("by {year}", { year: step.by }));
  if (step.late) tags.push(t("late"));
  head.append(el("span", "step-tags", tags.join(" · ")));
  item.append(head);
  if (step.why) item.append(el("p", "step-why", step.why));
  if (step.state !== "done" && step.share !== null) {
    const bar = el("div", "step-bar");
    const fill = el("span");
    fill.style.width = `${Math.round(step.share * 100)}%`;
    bar.append(fill);
    item.append(bar);
  }
  if (step.progress.length) {
    const list = el("ul", "step-progress");
    for (const p of step.progress) list.append(el("li", p.done ? "done" : "", (p.done ? "✓ " : "") + p.text));
    item.append(list);
  } else if (step.marked) {
    item.append(el("p", "step-why", t("Marked done by Claude.")));
  } else if (step.state !== "done") {
    item.append(el("p", "step-why", t("Not measured: Claude marks it done when it is.")));
  }
  return item;
}

// An empty roadmap: one button asks Claude Desktop for it, then the tab fills in (D-110).
let roadmapWaiting = false;
let roadmapTimer = null;

function roadmapAsk() {
  const box = el("div", "roadmap-ask");
  if (roadmapWaiting) {
    box.append(el("p", "", t("Claude is drawing up the roadmap… it shows here as soon as it is saved.")));
    return box;
  }
  box.append(el("p", "quiet", t("No roadmap yet. Claude plans the steps from your goals, the missions, the formable nations and where to expand; they show here, measured on every save.")));
  const button = el("button", "primary-button", t("Draw up a roadmap"));
  button.type = "button";
  button.addEventListener("click", async () => {
    button.disabled = true;
    const result = await window.pywebview.api.ask_claude("roadmap");
    if (!result.ok) {
      status(result.error, "negative");
      button.disabled = false;
      return;
    }
    roadmapWaiting = true;
    clearInterval(roadmapTimer);
    // Poll until Claude saves it (a few minutes at most).
    let tries = 0;
    roadmapTimer = setInterval(() => {
      tries += 1;
      if (!roadmapWaiting || tries > 100) {
        clearInterval(roadmapTimer);
        roadmapWaiting = false;
      }
      if (currentTab === "roadmap") loadRoadmap();
    }, 3000);
    loadRoadmap();
  });
  box.append(button);
  box.append(el("p", "quiet", t("The request appears in Claude Desktop as if you had typed it.")));
  return box;
}

async function loadRoadmap() {
  $("roadmap-loading").hidden = false;
  try {
    const result = await window.pywebview.api.roadmap();
    if (!result.ok) {
      setText("roadmap-loading", t("Roadmap unavailable: {error}", { error: result.error }));
      return;
    }
    $("roadmap-loading").hidden = true;
    const body = $("roadmap-body");
    body.replaceChildren();
    const roadmap = result.roadmap;
    if (!roadmap) {
      body.append(roadmapAsk());
      return;
    }
    roadmapWaiting = false;
    if (roadmap.summary) body.append(el("p", "roadmap-summary", roadmap.summary));
    body.append(el("p", "quiet", t("{done} of {total} steps done · drawn up on {date}", { done: roadmap.done, total: roadmap.steps.length, date: roadmap.game_date })));
    const list = el("ol", "steps");
    roadmap.steps.forEach((step, index) => list.append(renderStep(step, index + 1)));
    body.append(list);
  } catch (error) {
    setText("roadmap-loading", t("Roadmap unavailable: {error}", { error }));
  }
}

let trends = null;
let compareOptions = null;

// The picker's choice is saved with the player's context (D-049), then the charts reload.
async function pickCountries(countries) {
  const result = await window.pywebview.api.set_compare(countries);
  if (!result.ok) status(result.error, "negative");
  loadCharts();
}

function drawCharts() {
  const picker = compareOptions ? { ...compareOptions, onChange: pickCountries } : null;
  renderCharts($("charts-body"), trends, picker);
}

// The Chancellor pointed to a chart (show_chart, D-068): open the tab, draw, then mark it.
let pendingChart = null;
window.addEventListener("show-chart", (event) => {
  pendingChart = event.detail.chart;
  if (currentTab === "charts") loadCharts();
  else showTab("charts");
});

async function loadCharts() {
  $("charts-loading").hidden = false;
  try {
    const result = await window.pywebview.api.trends();
    if (!result.ok) {
      setText("charts-loading", t("Charts unavailable: {error}", { error: result.error }));
      return;
    }
    trends = result.trends;
    compareOptions = result.compare;
    $("charts-loading").hidden = true;
    drawCharts();
    if (pendingChart) {
      highlightChart($("charts-body"), pendingChart);
      pendingChart = null;
    }
  } catch (error) {
    setText("charts-loading", t("Charts unavailable: {error}", { error }));
  }
}

// The charts are drawn to the panel's width; draw them again when it changes.
let resizeTimer = null;
window.addEventListener("resize", () => {
  if (currentTab !== "charts" || !trends) return;
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(drawCharts, 150);
});

function askToTurnOn() {
  const text = t(
    "Each question is billed to your API key: {model}, effort {effort}, up to {cap} a question. " +
      "{spent} of {budget} spent so far. It stays on until you switch back or close the app.",
    {
      model: chat.model,
      effort: chat.effort,
      cap: dollars(chat.question_cap),
      spent: dollars(chat.spent),
      budget: dollars(chat.budget),
    },
  );
  setText("api-confirm-text", text);
  $("api-confirm").hidden = false;
  $("api-confirm-yes").focus();
}

async function setChatMode(mode) {
  $("api-confirm").hidden = true;
  const result = await window.pywebview.api.set_chat_mode(mode);
  if (!result.ok) {
    status(result.error, "error");
    return;
  }
  showChatMode(result);
  if (mode === "api") {
    setMenu(false);
    showTab("chat");
    status(t("API chat on: questions are billed."));
  } else {
    status(t("Back to Claude Desktop."));
  }
}

$("chat-desktop").addEventListener("click", () => setChatMode("claude_desktop"));
$("chat-api").addEventListener("click", () => {
  if (chat.mode === "api") return;
  if (confirmedThisSession) setChatMode("api");
  else askToTurnOn();
});
$("api-confirm-yes").addEventListener("click", () => {
  confirmedThisSession = true;
  setChatMode("api");
});
$("api-confirm-no").addEventListener("click", () => {
  $("api-confirm").hidden = true;
});
$("tab-campaign").addEventListener("click", () => showTab("campaign"));
$("tab-chat").addEventListener("click", () => showTab("chat"));
$("tab-charts").addEventListener("click", () => showTab("charts"));
$("tab-war").addEventListener("click", () => showTab("war"));
$("tab-roadmap").addEventListener("click", () => showTab("roadmap"));
$("tab-claude").addEventListener("click", () => showTab("claude"));

function setBusy(busy) {
  $("chat-send").disabled = busy;
  $("chat-send").textContent = t(busy ? "Answering…" : "Send");
}

function bubble(role, text = "") {
  $("chat-empty").hidden = true;
  const item = document.createElement("article");
  item.className = `bubble ${role}`;
  const tools = document.createElement("p");
  tools.className = "tools";
  tools.hidden = true;
  const body = document.createElement("div");
  body.className = "body";
  if (role === "user") body.textContent = text;
  item.append(tools, body);
  $("chat-log").append(item);
  item.scrollIntoView({ block: "end" });
  return { item, body, tools };
}

function renderAnswer() {
  if (!answer) return;
  answer.frame = null;
  answer.body.innerHTML = renderMarkdown(answer.text);
  answer.item.scrollIntoView({ block: "end" });
}

async function sendToApi(question) {
  const text = question.trim();
  if (!text) return;
  bubble("user", text);
  const pending = bubble("assistant");
  pending.body.innerHTML = `<p class="quiet">${t("Thinking…")}</p>`;
  answer = { ...pending, text: "", frame: null };
  setBusy(true);
  const result = await window.pywebview.api.ask_api(text);
  if (!result.ok) {
    answer.body.innerHTML = "";
    answer.body.append(Object.assign(document.createElement("p"), { className: "error", textContent: result.error }));
    answer = null;
    setBusy(false);
  }
}

window.addEventListener("chat-delta", (event) => {
  if (!answer) return;
  answer.text += event.detail.text;
  if (!answer.frame) answer.frame = requestAnimationFrame(renderAnswer);
});

window.addEventListener("chat-tool", (event) => {
  if (!answer) return;
  answer.tools.hidden = false;
  const chip = document.createElement("span");
  chip.textContent = event.detail.name.replaceAll("_", " ");
  answer.tools.append(chip);
});

window.addEventListener("chat-done", (event) => {
  const { cost, note } = event.detail;
  if (answer) {
    renderAnswer();
    if (note) answer.body.append(Object.assign(document.createElement("p"), { className: "note", textContent: note }));
    answer.item.append(Object.assign(document.createElement("p"), { className: "cost", textContent: cents(cost) }));
    answer = null;
  }
  showChatMode(event.detail);
});

window.addEventListener("chat-error", (event) => {
  if (answer) {
    renderAnswer();
    answer.body.append(Object.assign(document.createElement("p"), { className: "error", textContent: event.detail.error }));
    answer = null;
  }
  showChatMode(event.detail);
});

$("chat-form").addEventListener("submit", (event) => {
  event.preventDefault();
  if ($("chat-send").disabled) return;
  const input = $("chat-input");
  sendToApi(input.value);
  input.value = "";
});

// Enter sends, Shift+Enter starts a new line.
$("chat-input").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    $("chat-form").requestSubmit();
  }
});

// Autonomous mode (D-070): the banner and the frame while it runs, and Stop; after it
// stops, the run's report until the player closes it (D-075). The decisions themselves
// are in the Claude tab only (D-112).
let lastAutonomy = null;

function closedReport() {
  try { return localStorage.getItem("autonomy-closed"); } catch { return null; }
}

// --- Claude's decisions (D-110) ---------------------------------------------------------
const KIND_LABEL = {
  start: "Start", action: "Decision", event: "Event", note: "Reasoning", verified: "Checked",
  progress: "Progress", roadmap: "Roadmap", resume: "Resumed", stop: "Stop",
};
let claudeTabOpened = false;

function claudeEntry(entry) {
  const item = el("li", `claude-entry kind-${entry.kind}`);
  const head = el("div", "claude-head");
  head.append(el("span", "claude-kind", KIND_LABEL[entry.kind] ? t(KIND_LABEL[entry.kind]) : entry.kind), el("span", "claude-date", entry.date));
  item.append(head);
  // An action's line ends with ". Why: …" (the reason Claude gave): shown apart.
  const [what, why] = entry.text.split(/\.\s+(?:Why|Por qué|Pourquoi)\s*:\s+/);
  item.append(el("p", "claude-what", what));
  if (why) item.append(el("p", "claude-why", why));
  if (entry.kind === "verified") item.classList.add(entry.done === "yes" ? "done" : "not-done");
  return item;
}

async function loadClaudeLog() {
  const result = await window.pywebview.api.autonomy_log();
  if (!result.ok) return;
  const state = result.state;
  const list = $("claude-entries");
  list.replaceChildren();
  if (!state) {
    $("claude-summary").textContent = t("Claude has not played on its own yet.");
    return;
  }
  const playing = state.running ? t("Playing now") : t("Stopped: {reason}", { reason: state.reason || state.status });
  $("claude-summary").textContent = `${playing}. ${t("Goal #{goal}: {text} ({mode} mode).", { goal: state.goal, text: state.goal_text, mode: state.mode })} ${state.summary}.`;
  for (const entry of [...result.diary].reverse()) list.append(claudeEntry(entry));
}

function showAutonomy(state) {
  lastAutonomy = state;
  const running = Boolean(state?.running);
  // The Claude tab while it plays and after, with the run's decisions (D-110).
  $("tab-claude").hidden = !(running || state?.entries);
  if (running && !claudeTabOpened) {
    claudeTabOpened = true;
    showTab("claude");
  } else if (!$("tab-claude").hidden && currentTab === "claude") {
    loadClaudeLog();
  }
  const report = Boolean(state && !running && state.entries && closedReport() !== String(state.updated));
  document.body.classList.toggle("autonomous", running);
  const box = $("autonomy");
  box.hidden = !(running || report);
  box.classList.toggle("finished", report);
  $("autonomy-stop").hidden = !running;
  $("autonomy-close").hidden = running;
  if (box.hidden) return;
  if (running) {
    const stopping = state.stop_requested ? t(" Stopping at its next step…") : "";
    const drill = state.drill ? t(" Drill: no clicks in the game.") : "";
    $("autonomy-title").textContent = t("Claude is playing");
    $("autonomy-goal").textContent = `${t("Goal #{goal}: {text} ({mode} mode).", { goal: state.goal, text: state.goal_text, mode: state.mode })}${drill}${stopping}`;
    $("autonomy-stop").disabled = Boolean(state.stop_requested);
    $("autonomy-stop").textContent = t("Stop") + (state.stop_keys ? ` (${state.stop_keys})` : "");
    return;
  }
  const more = t(" Its decisions are in the Claude tab.");
  $("autonomy-title").textContent = t("Claude stopped playing");
  const why = state.reason || state.status;
  $("autonomy-goal").textContent = `${t("Goal #{goal}: {text}.", { goal: state.goal, text: state.goal_text })} ${why.charAt(0).toUpperCase()}${why.slice(1)}. ${state.summary}.${more}`;
}

$("autonomy-close").addEventListener("click", () => {
  try { localStorage.setItem("autonomy-closed", String(lastAutonomy?.updated)); } catch { /* the report shows again next time */ }
  $("autonomy").hidden = true;
});

window.addEventListener("autonomy-changed", (event) => {
  showAutonomy(event.detail);
  if (event.detail && !event.detail.running && event.detail.reason) {
    status(t("Claude stopped playing: {reason}.", { reason: event.detail.reason }));
  }
});

$("autonomy-stop").addEventListener("click", async () => {
  const result = await window.pywebview.api.stop_autonomy();
  if (!result.ok) status(result.error, "negative");
  else showAutonomy(result.autonomy);
});

// --- Language (D-111) --------------------------------------------------------------------
// The panel's own words in English, French or Spanish; Python keeps the choice.
function showLanguage() {
  for (const button of document.querySelectorAll("#language-choice button")) {
    button.setAttribute("aria-pressed", String(button.dataset.language === language()));
  }
}

// Everything on screen is drawn again in the new language.
function redraw() {
  translatePage();
  showLanguage();
  showChatMode({});
  setUpHotkey();
  if (lastAutonomy) showAutonomy(lastAutonomy);
  if (lastStatus) {
    render(lastStatus);
    loadAlerts();
    loadPlan();
  }
  if (currentTab === "charts") loadCharts();
  if (currentTab === "claude") loadClaudeLog();
}

for (const button of document.querySelectorAll("#language-choice button")) {
  button.title = LANGUAGES[button.dataset.language];
  button.addEventListener("click", async () => {
    const result = await window.pywebview.api.set_panel_language(button.dataset.language);
    if (!result.ok) {
      status(result.error, "error");
      return;
    }
    setLanguage(result.language);
    redraw();
  });
}

async function start() {
  const chosen = await window.pywebview.api.panel_language();
  setLanguage(chosen.language);
  translatePage();
  showLanguage();
  const autonomy = await window.pywebview.api.autonomy();
  if (autonomy.ok) showAutonomy(autonomy.autonomy);
  await setUpLayout();
  setUpHotkey();
  showChatMode(await window.pywebview.api.chat_mode());
  load();
}

// The bridge may be ready before this module runs; then the event has already fired.
if (window.pywebview?.api?.status) start();
else window.addEventListener("pywebviewready", start);
