const $ = (id) => document.getElementById(id);
const NAMES = {
  "covered-call": ["Covered call", "Own shares, sell a call above the price"],
  "cash-secured-put": ["Cash-secured put", "Keep cash aside, sell a put below the price"],
  "protective-put": ["Protective put", "Own shares, buy a put as insurance"],
  "collar": ["Collar", "Own shares, buy a put, sell a call"],
};
const RANGES = { "3m": "3M", "6m": "6M", "1y": "1Y", all: "All" };
const PERIOD = { "3m": "last 3 months", "6m": "last 6 months", "1y": "last year", all: "whole test" };
const ICONS = {
  sold: "M12 19V5m0 0l-6 6m6-6l6 6",
  bought: "M12 5v14m0 0l-6-6m6 6l6-6",
  settle: "M5 13l4 4L19 7",
  shares: "M4 17l5-6 4 3 7-8",
  call: "M3 17h8l9-10",
  put: "M4 7l9 10h8",
  rejected: "M6 6l12 12M18 6L6 18",
};
const state = { strategy: "covered-call", range: "all", seed: 7, cash: 100000, kind: "call", all: false, table: false };
let data;

/* Building blocks. Text always goes in as text, never as HTML. */
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) k in node ? (node[k] = v) : node.setAttribute(k, v);
  node.append(...children);
  return node;
}
function svg(tag, attrs = {}, ...children) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  node.append(...children);
  return node;
}
const icon = (name) => svg("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }, svg("path", { d: ICONS[name] }));
const accent = (node, name) => (node.style.setProperty("--accent", `var(--${name})`), node);
const money = (v, digits = 2) => (v < 0 ? "−$" : "$") + Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
const signed = (v) => (v > 0 ? "+" : "") + money(v);
const percent = (v) => (v < 0 ? "−" : "") + (Math.abs(v) * 100).toFixed(1) + "%";
const day = (iso, options = { day: "numeric", month: "short", year: "numeric" }) => new Date(iso + "T00:00").toLocaleDateString("en-GB", options);
const plural = (n, word) => `${n.toLocaleString("en-US")} ${word}${n === 1 ? "" : "s"}`;
function bigMoney(node, v) {
  const [whole, cents] = money(v).split(".");
  node.replaceChildren(whole, el("small", {}, "." + cents));
}
function row(iconName, title, subtitle, end, endSubtitle) {
  return el("div", { className: "row" },
    el("span", { className: "badge" }, icon(iconName)),
    el("span", { className: "text" }, el("b", {}, title), el("span", {}, subtitle)),
    el("span", { className: "end" }, el("b", {}, end), el("span", {}, endSubtitle ?? "")));
}
const tile = (label, value) => el("div", { className: "tile" }, el("span", {}, label), el("b", {}, value));
const empty = (text) => el("p", { className: "empty" }, text);
function buttons(box, options, key, onPick) {
  box.replaceChildren(...Object.entries(options).map(([value, label]) =>
    el("button", { type: "button", ariaPressed: String(state[key] === value), onclick: () => {
      state[key] = value;
      for (const b of box.children) b.ariaPressed = String(b.textContent === label);
      onPick();
    } }, label)));
}

async function api(path, body) {
  const response = await fetch("/api/" + path, body && {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error);
  return result;
}
async function attempt(action) {
  try {
    await action();
    $("error").hidden = true;
  } catch (e) {
    $("error").textContent = e instanceof TypeError ? "Can't reach options-lab. Is it still running in your terminal?" : e.message;
    $("error").hidden = false;
    $("error").scrollIntoView({ block: "nearest" });
  }
}

/* Line chart with a crosshair that also follows the arrow keys. */
function chart(box, { series, x, label, tip, zero = false, area = true }) {
  const width = box.clientWidth, height = box.clientHeight;
  if (!width) return;
  const pad = { left: 4, right: 52, top: 12, bottom: 24 };
  const all = series.flatMap((s) => s.values).concat(zero ? [0] : []);
  const ticks = niceTicks(Math.min(...all), Math.max(...all));
  const low = ticks[0], high = ticks.at(-1), n = series[0].values.length;
  const px = (i) => pad.left + (i / (n - 1)) * (width - pad.left - pad.right);
  const py = (v) => pad.top + (1 - (v - low) / (high - low)) * (height - pad.top - pad.bottom);
  const path = (values) => values.map((v, i) => `${i ? "L" : "M"}${px(i).toFixed(1)},${py(v).toFixed(1)}`).join("");
  const root = svg("svg", { role: "img", "aria-label": label });
  for (const t of ticks) {
    root.append(svg("line", { class: zero && t === 0 ? "zero" : "grid", x1: pad.left, x2: width - pad.right, y1: py(t), y2: py(t) }),
      svg("text", { x: width - pad.right + 8, y: py(t) + 4 }, compact(t)));
  }
  const labels = width < 480 ? 3 : 5;
  for (let k = 0; k < labels; k++) {
    const i = Math.round((k / (labels - 1)) * (n - 1));
    root.append(svg("text", { x: px(i), y: height - 4, "text-anchor": k === 0 ? "start" : k === labels - 1 ? "end" : "middle" }, x(i)));
  }
  const main = series[0];
  if (area) root.append(svg("path", { class: "area", d: `${path(main.values)}L${px(n - 1)},${py(low)}L${px(0)},${py(low)}Z` }));
  for (const s of [...series].reverse()) root.append(svg("path", { class: s === main ? "line" : "ref-line", d: path(s.values) }));
  const cross = svg("line", { class: "cross", y1: pad.top, y2: height - pad.bottom });
  const dot = svg("circle", { class: "dot", r: 5 });
  const bubble = el("div", { className: "tip", hidden: true });
  cross.style.display = "none";
  root.append(cross, dot);
  let at = n - 1;
  const place = (i) => { dot.setAttribute("cx", px(i)); dot.setAttribute("cy", py(main.values[i])); };
  const show = (i) => {
    at = Math.max(0, Math.min(n - 1, i));
    place(at);
    cross.setAttribute("x1", px(at)); cross.setAttribute("x2", px(at));
    cross.style.display = "";
    const [value, ...rest] = tip(at);
    bubble.replaceChildren(el("b", {}, value), ...rest.map((t) => el("div", {}, t)));
    bubble.hidden = false;
    const left = px(at) + 12;  // beside the line, so it never hides the point
    bubble.style.left = (left + bubble.offsetWidth > width ? px(at) - bubble.offsetWidth - 12 : left) + "px";
  };
  const hide = () => { bubble.hidden = true; cross.style.display = "none"; place(n - 1); };
  place(n - 1);
  box.replaceChildren(root, bubble);
  box.tabIndex = 0;
  box.onpointermove = box.onpointerdown = (e) => show(Math.round(((e.clientX - box.getBoundingClientRect().left - pad.left) / (width - pad.left - pad.right)) * (n - 1)));
  box.onpointerleave = box.onblur = hide;
  box.onkeydown = (e) => {
    const step = { ArrowLeft: -1, ArrowRight: 1, PageDown: -20, PageUp: 20 }[e.key];
    if (step) { e.preventDefault(); show(at + step); }
  };
}
function niceTicks(low, high) {
  if (low === high) { const room = Math.abs(low) * 0.01 || 1; low -= room; high += room; }  // flat data
  const raw = (high - low) / 4, power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((s) => s >= raw);
  const ticks = [];
  for (let k = Math.floor(low / step); k <= Math.ceil(high / step); k++) ticks.push(k * step);
  return ticks;
}
const compact = (v) => (v < 0 ? "−$" : "$") + new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }).format(Math.abs(v));

/* Backtest */
let shownRange = state.range, backtestRequest = 0;  // the range that data covers
async function loadBacktest() {
  const id = ++backtestRequest, range = state.range;
  $("home").ariaBusy = "true";
  try {
    const result = await api("backtest?" + new URLSearchParams({ seed: state.seed, cash: state.cash, range }));
    if (id !== backtestRequest) return;
    data = result;
    shownRange = range;
    drawBacktest();
  } catch (e) {
    if (id !== backtestRequest) return;
    state.range = shownRange;
    for (const b of $("ranges").children) b.ariaPressed = String(b.textContent === RANGES[shownRange]);
    throw e;
  } finally {
    if (id === backtestRequest) $("home").ariaBusy = "false";
  }
}
function drawBacktest() {
  if (!data) return;
  const s = data.strategies[state.strategy], name = NAMES[state.strategy][0];
  accent($("home"), state.strategy);
  $("hero-label").textContent = `${name}, simulated balance`;
  bigMoney($("balance"), s.equity.at(-1));
  $("change").textContent = `${s.return > 0 ? "▲" : s.return < 0 ? "▼" : ""} ${percent(s.return)}`;
  $("change").className = "pill " + (s.return > 0 ? "up" : s.return < 0 ? "down" : "");
  $("period").textContent = PERIOD[shownRange];
  $("legend-name").textContent = name;
  $("source").textContent = data.synthetic
    ? `These prices are made up (set ${data.seed}). They say nothing about real performance.`
    : "Prices come from your CSV file. Option prices come from a model, so real premiums differ.";
  $("shuffle").hidden = !data.synthetic;

  const shares = data.prices.map((p) => (p / data.prices[0]) * s.equity[0]);
  $("equity").hidden = state.table;
  $("equity-table").hidden = !state.table;
  $("to-table").ariaPressed = String(state.table);
  chart($("equity"), {
    series: [{ values: s.equity }, { values: shares }],
    x: (i) => day(data.dates[i], { month: "short", year: "2-digit" }),
    label: `${name} balance over time compared with holding only shares. Use the arrow keys to read values.`,
    tip: (i) => [money(s.equity[i]), `Shares only: ${money(shares[i])}`, day(data.dates[i])],
  });
  if (state.table) $("equity-table").replaceChildren(el("table", {},
    el("thead", {}, el("tr", {}, el("th", {}, "Date"), el("th", {}, name), el("th", {}, "Shares only"))),
    el("tbody", {}, ...data.dates.map((d, i) => el("tr", {}, el("td", {}, day(d)), el("td", {}, money(s.equity[i])), el("td", {}, money(shares[i])))).reverse())));

  $("stats").replaceChildren(tile("Largest drop", percent(s.drawdown)), tile("Sharpe ratio", s.sharpe.toFixed(2).replace("-", "−")),
    tile("Legs opened", s.opened), ...(s.halted ? [tile("Drawdown stop", "Hit")] : []));

  $("compare").replaceChildren(...Object.entries(data.strategies).map(([key, r]) => {
    const low = Math.min(...r.equity), span = Math.max(...r.equity) - low || 1;
    const line = r.equity.map((v, i) => `${i ? "L" : "M"}${((i / (r.equity.length - 1)) * 72).toFixed(1)},${(26 - ((v - low) / span) * 24).toFixed(1)}`).join("");
    return accent(el("button", { className: "row", onclick: () => { pickStrategy(key); scrollTo(0, 0); } },
      el("span", { className: "badge tint" }, icon(key === "protective-put" ? "put" : key === "collar" ? "shares" : "call")),
      el("span", { className: "text" }, el("b", {}, NAMES[key][0]), el("span", {}, money(r.equity.at(-1), 0))),
      svg("svg", { class: "spark", viewBox: "0 0 72 28", "aria-hidden": "true" }, svg("path", { class: "line", d: line })),
      el("span", { className: "end" }, el("b", { className: r.return > 0 ? "up" : r.return < 0 ? "down" : "" }, (r.return > 0 ? "+" : "") + percent(r.return)))), key);
  }));

  const shown = state.all ? s.trades : s.trades.slice(0, 6);
  const rows = [];
  let last;
  for (const t of shown) {
    if (t.date !== last) rows.push(el("p", { className: "day" }, day((last = t.date))));
    const action = t.action === "settle" ? (t.cash ? "settled" : "expired worthless") : t.quantity > 0 ? "bought" : "sold";
    rows.push(row(t.action === "settle" ? "settle" : action, `${t.type === "call" ? "Call" : "Put"} ${action}`,
      `${plural(Math.abs(t.quantity), "contract")}, strike ${money(t.strike)}`, signed(t.cash)));
  }
  $("activity").replaceChildren(...(rows.length ? rows : [empty("No trades in this period.")]));
  $("more").hidden = s.trades.length <= 6;
  $("more").textContent = state.all ? "Show less" : `Show all ${s.trades.length}`;
}
function pickStrategy(key) {
  state.strategy = key;
  state.all = false;
  [...$("strategies").children].forEach((b) => (b.ariaPressed = String(b.textContent === NAMES[key][0])));
  drawBacktest();
}

/* Simulated trading */
const contract = (o) => o.type === "shares" ? `${o.symbol} shares` : `${o.symbol} ${o.strike} ${o.type}`;
const amount = (o) => plural(Math.abs(o.quantity), o.type === "shares" ? "share" : "contract") + (o.expiry ? `, expires ${day(o.expiry)}` : "");
function drawPaper(p) {
  bigMoney($("paper-equity"), p.equity);
  $("paper-cash").textContent = `${money(p.cash)} in cash. ${p.symbol} is fixed at ${money(p.spot)} here.`;
  $("positions").replaceChildren(...(p.positions.length ? p.positions.map((o) =>
    row(o.type, contract(o), `${o.quantity < 0 ? "Sold" : "Own"} ${amount(o)}`, money(o.value))) : [empty("Nothing open yet. Pick a strategy to start.")]));
  $("orders").replaceChildren(...(p.orders.length ? p.orders.map((o) =>
    row(o.status === "filled" ? "settle" : "rejected", contract(o), `${o.quantity > 0 ? "Buy" : "Sell"} ${amount(o)}`, signed(o.cash), o.status)) : [empty("Orders you send appear here.")]));
  $("reset").hidden = !p.orders.length;
}
function openSheet(title, ...body) {
  $("sheet-title").textContent = title;
  $("sheet-body").replaceChildren(...body);
  if (!$("sheet").open) $("sheet").showModal();
}
const closeButton = (text = "Cancel") => el("button", { type: "button", className: "more", onclick: () => $("sheet").close() }, text);
async function review(event) {
  event.preventDefault();
  const form = new FormData($("order"));
  const p = await api("paper/plan", { strategy: form.get("pick"), units: form.get("units"), days: form.get("days") });
  const total = p.orders.reduce((sum, o) => sum + o.cash, 0);
  const send = el("button", { type: "button", className: "primary" }, "Send simulated orders");
  send.onclick = () => {
    send.disabled = true;
    attempt(async () => {
      try {
        const r = await api("paper/submit", { id: p.id });
        drawPaper(r.paper);
        const filled = r.sent.filter((o) => o.status === "filled").length;
        openSheet(filled === r.planned ? "Orders filled" : "Not every order filled",
          el("p", {}, `${filled} of ${plural(r.planned, "order")} filled with simulated money.`), closeButton("Done"));
      } catch (e) { $("sheet").close(); throw e; }
    });
  };
  openSheet(`Review ${NAMES[form.get("pick")][0].toLowerCase()}`,
    ...p.orders.map((o) => row(o.type, `${o.quantity > 0 ? "Buy" : "Sell"} ${contract(o)}`, `${amount(o)}, limit ${money(o.limit)}`, signed(o.cash))),
    row("settle", "Total", total < 0 ? "Leaves your cash" : "Added to your cash", signed(total)), send, closeButton());
}

/* Pricer */
const SLIDERS = {
  spot: ["Share price", 10, 500, 1, 100, (v) => money(v)],
  strike: ["Strike", 10, 500, 1, 105, (v) => money(v)],
  days: ["Days to expiry", 1, 365, 1, 30, (v) => String(v)],
  vol: ["Volatility", 0.05, 1, 0.01, 0.2, (v) => Math.round(v * 100) + "%"],
  rate: ["Interest rate", 0, 0.1, 0.005, 0.03, (v) => (v * 100).toFixed(1) + "%"],
};
let option, optionRequest = 0;
async function loadOption() {
  const id = ++optionRequest;
  const values = Object.fromEntries(Object.keys(SLIDERS).map((k) => [k, $("s-" + k).value]));
  const result = await api("option?" + new URLSearchParams({ kind: state.kind, ...values }));
  if (id === optionRequest) { option = result; drawOption(); }
}
function drawOption() {
  if (!option) return;
  const o = option;
  bigMoney($("option-price"), o.price);
  $("option-under").textContent = `One contract costs ${money(o.price * 100)}. Breaks even at ${money(o.breakeven)}.`;
  chart($("payoff"), {
    series: [{ values: o.profit }], zero: true, area: false,
    x: (i) => money(o.spots[i], 0),
    label: "Profit or loss at expiry by share price. Use the arrow keys to read values.",
    tip: (i) => [signed(o.profit[i]), `Share price ${money(o.spots[i])}`],
  });
  const f = (v, d) => v.toFixed(d).replace("-", "−");
  $("greeks").replaceChildren(tile("Delta", f(o.delta, 3)), tile("Gamma", f(o.gamma, 4)),
    tile("Theta, per day", f(o.theta, 3)), tile("Vega, per point", f(o.vega, 3)));
}

/* Start */
function route() {
  const view = ["home", "trade", "price"].includes(location.hash.slice(1)) ? location.hash.slice(1) : "home";
  for (const s of document.querySelectorAll("main > section")) s.hidden = s.id !== view;
  for (const a of document.querySelectorAll(".nav a")) a.hash === "#" + view ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current");
  $("error").hidden = true;
  scrollTo(0, 0);
  attempt({ home: loadBacktest, trade: async () => drawPaper(await api("paper")), price: loadOption }[view]);
}
buttons($("strategies"), Object.fromEntries(Object.entries(NAMES).map(([k, v]) => [k, v[0]])), "strategy", () => pickStrategy(state.strategy));
buttons($("ranges"), RANGES, "range", () => attempt(loadBacktest));
buttons($("kind"), { call: "Call", put: "Put" }, "kind", () => attempt(loadOption));
$("pick").append(...Object.entries(NAMES).map(([key, [title, text]], i) => el("label", { className: "row" },
  el("span", { className: "text" }, el("b", {}, title), el("span", {}, text)),
  el("input", { type: "radio", name: "pick", value: key, checked: i === 0 }))));
$("sliders").append(...Object.entries(SLIDERS).map(([key, [title, min, max, step, value, format]]) => {
  const shown = el("b", {}, format(value));
  const input = el("input", { type: "range", id: "s-" + key, min, max, step, value });
  input.oninput = () => { shown.textContent = format(+input.value); attempt(loadOption); };
  return el("label", { className: "slider" }, el("span", {}, title, shown), input);
}));
$("shuffle").onclick = () => { state.seed = Math.floor(Math.random() * 10000); attempt(loadBacktest); };
$("to-table").onclick = () => { state.table = !state.table; drawBacktest(); };
$("more").onclick = () => { state.all = !state.all; drawBacktest(); };
$("to-trade").onclick = () => {
  document.querySelector(`#pick [value="${state.strategy}"]`).checked = true;
  location.hash = "trade";
};
$("edit-cash").onclick = () => {
  const input = el("input", { type: "number", min: 1000, max: 100000000, value: state.cash, required: true });
  const form = el("form", {}, el("p", {}, "The backtest starts again with this amount."),
    el("label", { className: "field" }, "Starting cash", input), el("button", { className: "primary" }, "Run again"), closeButton());
  form.onsubmit = (e) => { e.preventDefault(); state.cash = +input.value; $("sheet").close(); attempt(loadBacktest); };
  openSheet("Set starting cash", form);
};
$("order").onsubmit = async (e) => {
  e.preventDefault();
  const button = $("order").querySelector(".primary");
  button.disabled = true;  // one plan at a time, so the sheet shows the one the server holds
  await attempt(() => review(e));
  button.disabled = false;
};
$("reset").onclick = () => {
  const yes = el("button", { type: "button", className: "primary", onclick: () => { $("sheet").close(); attempt(async () => drawPaper(await api("paper/reset", {}))); } }, "Reset account");
  openSheet("Reset the simulated account?", el("p", {}, "This clears its positions and orders and starts again with $100,000."), yes, closeButton());
};
addEventListener("hashchange", route);
let resizing;
addEventListener("resize", () => { clearTimeout(resizing); resizing = setTimeout(() => { drawBacktest(); drawOption(); }, 100); });
route();
