import { lineChart, barChart, color } from "./charts.js";

const $ = (id) => document.getElementById(id);
const get = (n) => fetch(`data/${n}.json`).then((r) => r.json());
const [meta, revisions, kinds, daily, largest, recent, changes] = await Promise.all(["meta", "revisions", "changes", "daily", "largest", "recent", "latest_changes"].map(get));
const esc = (s) => String(s ?? "").replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c]);
const t = (iso) => (iso ? iso.replace("T", " ").slice(0, 16) : "—");

const ageH = (Date.now() - Date.parse(meta.generated_at)) / 3.6e6;
$("fresh").innerHTML = `Last run ${t(meta.generated_at)} UTC ${ageH > 9 ? '<span class="badge b-bad">stale</span>' : '<span class="badge b-good">fresh</span>'}`;
const o = meta.overall;
$("kpis").innerHTML = [
  [o.events.toLocaleString(), "events tracked"],
  [o.history_rows.toLocaleString(), "rows of history (versions)"],
  [`${(100 * (o.history_rows - o.events) / o.history_rows).toFixed(1)}%`, "of rows are revisions"],
  [kinds.filter((k) => k.change_kind !== "insert").reduce((s, k) => s + k.rows, 0).toLocaleString(), "revisions captured so far"],
].map(([b, s]) => `<div class="kpi"><b>${b}</b><span>${s}</span></div>`).join("");

// map (Leaflet from jsDelivr; degrade gracefully if blocked)
if (window.L) {
  const map = L.map("map", { worldCopyJump: true }).setView([15, 10], 2);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 8, attribution: "&copy; OpenStreetMap contributors" }).addTo(map);
  const depthColor = (d) => (d < 35 ? "#d7301f" : d < 70 ? "#fc8d59" : d < 300 ? "#4393c3" : "#2166ac");
  for (const e of recent) {
    L.circleMarker([e.lat, e.lon], { radius: Math.max(2, (e.mag - 2) * 3.2), color: depthColor(e.depth_km), weight: 1, fillOpacity: 0.55 })
      .bindPopup(`<b>M${e.mag} — ${esc(e.place)}</b><br>${t(e.event_time)} UTC · depth ${e.depth_km} km<br>status: ${e.status} · version ${e.version}<br><a href="https://earthquake.usgs.gov/earthquakes/eventpage/${e.event_id}" target="_blank" rel="noopener">USGS event page</a>`)
      .addTo(map);
  }
} else {
  $("map").innerHTML = `<p class="muted" style="padding:12px">Map library could not load on this network. ${recent.length} events are in <a href="data/recent.json">recent.json</a>.</p>`;
}

lineChart($("daily"), {
  series: [
    { name: "M < 2.5", points: daily.map((d) => [Date.parse(d.day), d.m_lt_2_5]) },
    { name: "M 2.5–4.5", points: daily.map((d) => [Date.parse(d.day), d.m_2_5_4_5]) },
    { name: "M ≥ 4.5", points: daily.map((d) => [Date.parse(d.day), d.m_ge_4_5]) },
  ], yLabel: "events/day", height: 260,
});
$("revisions").innerHTML = `<thead><tr><th>network</th><th class="num">events</th><th class="num">revised</th><th class="num">avg versions</th><th class="num">|Δ mag|</th><th class="num">h to review</th></tr></thead><tbody>${revisions.map((r) => `<tr><td>${esc(r.net)}</td><td class="num">${r.events}</td><td class="num">${r.pct_revised}%</td><td class="num">${r.avg_versions}</td><td class="num">${r.mean_abs_mag_change ?? "—"}</td><td class="num">${r.median_hours_to_review ?? "—"}</td></tr>`).join("")}</tbody>`;
const k2 = kinds.filter((k) => k.change_kind !== "insert");
if (k2.length) barChart($("kinds"), { labels: k2.map((k) => k.change_kind.replace("_", " ")), values: k2.map((k) => k.rows), colors: k2.map((_, i) => color(i + 1)) });
else $("kinds").innerHTML = '<p class="muted">No revisions captured yet — they accumulate run by run.</p>';
$("changes").innerHTML = `<thead><tr><th>event</th><th class="num">version</th><th>change</th><th>valid from (UTC)</th><th class="num">mag</th><th>status</th><th>place</th></tr></thead><tbody>${changes.map((c) => `<tr><td><a href="https://earthquake.usgs.gov/earthquakes/eventpage/${c.event_id}" target="_blank" rel="noopener">${esc(c.event_id)}</a></td><td class="num">${c.version}</td><td>${esc(c.change_kind)}</td><td>${t(c.valid_from)}</td><td class="num">${c.mag ?? "—"}</td><td>${esc(c.status)}</td><td>${esc(c.place)}</td></tr>`).join("") || '<tr><td colspan="7" class="muted">none yet</td></tr>'}</tbody>`;
$("largest").innerHTML = `<thead><tr><th>time (UTC)</th><th class="num">mag</th><th>place</th><th class="num">depth km</th><th>status</th><th class="num">versions</th></tr></thead><tbody>${largest.map((e) => `<tr><td>${t(e.event_time)}</td><td class="num">${e.mag} ${esc(e.mag_type)}</td><td>${esc(e.place)}</td><td class="num">${e.depth_km}</td><td>${esc(e.status)}</td><td class="num">${e.version}</td></tr>`).join("")}</tbody>`;
