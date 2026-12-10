const API = "/api/v1";
const $ = (id) => document.getElementById(id);
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const pct = (x, d = 0) => `${(x * 100).toFixed(d)}%`;
const DAYS = ["", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const MONTHS = ["", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const hourLabel = (h) => `${h % 12 || 12}${h < 12 ? "a" : "p"}`;
const charts = {};
let airports = [];

async function getJSON(url) {
  const res = await fetch(url);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `Request failed (${res.status})`);
  }
  return res.json();
}

function text(tag, value, cls) {
  const n = document.createElement(tag);
  n.textContent = value;
  if (cls) n.className = cls;
  return n;
}

function draw(id, config) {
  charts[id]?.destroy();
  const grid = { color: css("--line") }, ticks = { color: css("--muted") };
  config.options = Object.assign({ maintainAspectRatio: false, plugins: { legend: { display: false } } }, config.options);
  if (config.type === "bar") {
    const horizontal = config.options.indexAxis === "y";
    const value = { grid, ticks: { ...ticks, callback: (v) => `${v}%` }, beginAtZero: true };
    const label = { grid: { display: false }, ticks };
    config.options.scales = horizontal ? { x: value, y: label } : { x: label, y: value };
  }
  charts[id] = new Chart($(id), config);
}

function fillAirportSelect(select, selected) {
  select.replaceChildren(...airports.map((a) => {
    const o = new Option(`${a.code} · ${a.city}`, a.code);
    o.selected = a.code === selected;
    return o;
  }));
}

async function init() {
  airports = await getJSON(`${API}/airports`);
  fillAirportSelect($("origin"), "ORD");
  fillAirportSelect($("dest"), "LGA");
  fillAirportSelect($("l-airport"), "ORD");
  const d = new Date(); d.setDate(d.getDate() + 3);
  $("date").value = d.toISOString().slice(0, 10);

  getJSON(`${API}/meta`).then((m) => {
    if (!m.flights) return;
    $("h-flights").textContent = m.flights.toLocaleString();
    if (m.source === "sample") {
      $("h-kind").textContent = "synthetic demo";
      document.querySelector(".topnav .brand").append(text("span", "DEMO DATA", "demo"));
    }
    const auc = m.model.roc_auc ? ` · Model ROC-AUC ${m.model.roc_auc} on held-out ${m.model.test_period}` : "";
    $("f-meta").textContent = `Data: ${m.source === "sample" ? "synthetic sample in BTS format" : "BTS on-time records"} ${m.period_start} to ${m.period_end} · ${m.flights.toLocaleString()} flights across ${m.routes} routes and ${m.airports} airports${auc}.`;
  }).catch(() => {});

  $("search").addEventListener("submit", (e) => { e.preventDefault(); search(); });
  $("layover").addEventListener("submit", (e) => { e.preventDefault(); checkLayover(); });
  $("swap").addEventListener("click", () => { [$("origin").value, $("dest").value] = [$("dest").value, $("origin").value]; });
  document.querySelectorAll("[data-route]").forEach((b) => b.addEventListener("click", () => {
    [$("origin").value, $("dest").value] = b.dataset.route.split("-");
    search();
  }));
}

function query() {
  const p = new URLSearchParams({ date: $("date").value });
  if ($("block").value) p.set("time_block", $("block").value);
  return p;
}

async function search() {
  const o = $("origin").value, d = $("dest").value;
  $("results").hidden = false;
  $("r-title").textContent = "Loading…";
  try {
    const t = await getJSON(`${API}/trips/${o}/${d}?${query()}`);
    renderTrip(t);
    loadAdvice(o, d);
    loadLive(o, d);
    $("l-airport").value = d;
    $("results").scrollIntoView({ behavior: "smooth" });
  } catch (err) {
    $("r-title").textContent = err.message;
    $("r-scope").textContent = "";
  }
}

function renderTrip(t) {
  const r = t.report, date = new Date(t.travel_date + "T12:00");
  const when = date.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
  $("r-title").textContent = `${r.origin} → ${r.dest} · ${when}${r.time_block ? ` · ${r.time_block}` : ""}`;
  $("r-scope").textContent = `Based on ${r.flights_analyzed.toLocaleString()} nonstop flights ${r.month ? `in ${MONTHS[r.month]}` : "across the year (too few flights that month)"}.`;
  $("k-ontime").textContent = pct(r.on_time_rate);
  $("k-delay").textContent = `${r.avg_delay_minutes} min`;
  $("k-cancel").textContent = pct(r.cancel_rate, 1);
  $("k-model").textContent = t.predicted_disruption == null ? "n/a" : pct(t.predicted_disruption);

  const accent = css("--sky"), soft = css("--sky-soft");
  draw("c-airlines", {
    type: "bar",
    data: { labels: r.airlines.map((a) => a.name),
      datasets: [{ label: "On time", data: r.airlines.map((a) => +(a.on_time_rate * 100).toFixed(1)), backgroundColor: accent, borderRadius: 6 }] },
    options: { indexAxis: "y", plugins: { legend: { display: false },
      tooltip: { callbacks: { afterLabel: (c) => { const a = r.airlines[c.dataIndex];
        return `${a.flights} flights · avg delay ${a.avg_delay_minutes} min${a.predicted_disruption != null ? ` · model ${pct(a.predicted_disruption)}` : ""}`; } } } } },
  });
  draw("c-causes", {
    type: "bar",
    data: { labels: r.causes.map((c) => c.label), datasets: [{ data: r.causes.map((c) => +(c.share * 100).toFixed(1)), backgroundColor: accent, borderRadius: 6 }] },
    options: { indexAxis: "y" },
  });
  draw("c-hours", {
    type: "bar",
    data: { labels: r.by_hour.map((h) => hourLabel(h.slot)),
      datasets: [{ data: r.by_hour.map((h) => +(h.disruption_rate * 100).toFixed(1)), backgroundColor: soft, borderColor: accent, borderWidth: 1.5, borderRadius: 4 }] },
  });
  draw("c-days", {
    type: "bar",
    data: { labels: r.by_day.map((d) => DAYS[d.slot]),
      datasets: [{ data: r.by_day.map((d) => +(d.disruption_rate * 100).toFixed(1)),
        backgroundColor: r.by_day.map((d) => (d.slot === date.getDay() || (d.slot === 7 && date.getDay() === 0) ? accent : soft)),
        borderColor: accent, borderWidth: 1.5, borderRadius: 4 }] },
  });
}

async function loadAdvice(o, d) {
  $("advice").textContent = "Analyzing…";
  $("a-engine").textContent = "";
  try {
    const a = await getJSON(`${API}/trips/${o}/${d}/advice?${query()}`);
    $("advice").textContent = a.text;
    $("a-engine").textContent = a.generated_by === "llm" ? "AI generated" : "Auto summary";
  } catch {
    $("advice").textContent = "Advice is unavailable right now.";
  }
}

async function loadLive(o, d) {
  const box = $("live");
  box.replaceChildren();
  for (const code of [o, d]) {
    const el = document.createElement("div");
    el.className = "live-box";
    el.append(text("h4", `${code} · ${airports.find((a) => a.code === code)?.city ?? ""}`));
    box.append(el);
    try {
      const s = await getJSON(`${API}/live/${code}?date=${$("date").value}`);
      if (!s.status_available) el.append(text("p", "FAA status feed unavailable right now.", "muted"));
      else if (!s.alerts.length) el.append(text("p", "No FAA delay programs right now.", "ok"));
      for (const a of s.alerts) {
        el.append(text("p", `${a.kind}${a.reason ? `: ${a.reason}` : ""}`, "alert"));
        if (a.detail) el.append(text("p", a.detail, "muted"));
      }
      for (const f of s.forecast || []) el.append(text("p", `${f.name}: ${f.summary}, ${f.temperature}°${f.unit}, wind ${f.wind}`, "muted"));
    } catch {
      el.append(text("p", "Live data unavailable.", "muted"));
    }
  }
}

async function checkLayover() {
  const p = new URLSearchParams({ airport: $("l-airport").value, date: $("date").value,
    time_block: $("l-block").value, layover_minutes: $("l-min").value });
  const out = $("l-result");
  out.hidden = false;
  out.replaceChildren(text("p", "Checking…", "muted"));
  try {
    const r = await getJSON(`${API}/layover?${p}`);
    const color = { comfortable: css("--good"), reasonable: css("--warn"), tight: css("--bad") }[r.rating];
    const gauge = document.createElement("div");
    gauge.className = "gauge";
    gauge.style.background = `conic-gradient(${color} ${r.buffer_coverage * 360}deg, ${css("--line")} 0)`;
    gauge.append(text("span", pct(r.buffer_coverage)));
    const info = document.createElement("div");
    const rating = text("p", `${r.rating} layover`, "rating");
    rating.style.color = color;
    info.append(rating,
      text("p", `A ${r.layover_minutes}-minute layover at ${r.airport} leaves enough time in ${pct(r.buffer_coverage)} of ${r.time_block} arrivals (assuming ${r.min_connection_minutes} min to make the connection), based on ${r.flights_analyzed.toLocaleString()} arrivals.`),
      text("p", `For 90% confidence, plan about ${r.recommended_layover_minutes} minutes.`, "muted"));
    out.replaceChildren(gauge, info);
  } catch (err) {
    out.replaceChildren(text("p", err.message, "muted"));
  }
}

init();
