/* Shaadi Surplus web app. Plain JS, no build step. Every decision comes from the API; this file only shows it. */
"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const API = (window.SURPLUS_API || "") + "/api";
const state = { boot: null, rescues: [], photoB64: null, photoType: "image/jpeg", photoKey: null, dishSeq: 0, offset: 0 };
/* The server's clock is the one that decides (it may be set to a demo time), so the page follows it. */
const nowMs = () => Date.now() + state.offset;

function esc(s) { return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }
async function api(path, opts = {}) {
  const r = await fetch(API + path, { headers: { "content-type": "application/json" }, ...opts });
  const ct = r.headers.get("content-type") || "";
  const body = ct.includes("json") ? await r.json() : await r.text();
  if (!r.ok) throw new Error(body && body.error ? body.error : `Request failed (${r.status})`);
  return body;
}
const fmtTime = iso => new Date(iso).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata" });
function minsLeft(iso) { return Math.floor((new Date(iso) - nowMs()) / 60000); }
function leftText(iso) {
  const m = minsLeft(iso);
  if (m <= 0) return `closed at ${fmtTime(iso)}`;
  const h = Math.floor(m / 60), mm = m % 60;
  return `${h ? h + " h " : ""}${mm} min left (until ${fmtTime(iso)})`;
}
function pillForMinutes(iso) { const m = minsLeft(iso); return m <= 0 ? "bad" : m < 35 ? "warn" : "ok"; }
/* Kolam loader from effects.js; plain text if that file didn't load. */
const loading = text => window.kolamLoader ? window.kolamLoader(esc(text)) : `<span role="status">${esc(text)}</span>`;
function pillWord(iso) { const m = minsLeft(iso); return m <= 0 ? "Closed" : m < 35 ? "Closing" : "Safe window"; }

/* ---------------- tabs ---------------- */
function showTab() {
  const tab = (location.hash || "#post").slice(1);
  for (const s of $$(".tab")) s.hidden = s.id !== "tab-" + tab;
  for (const a of $$(".tabs a")) {
    if (a.dataset.tab === tab) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  }
  if (tab === "rescues") loadRescues();
  if (tab === "tonight") loadTonight();
}
window.addEventListener("hashchange", () => { showTab(); $("#main").focus(); });

/* ---------------- boot ---------------- */
async function boot() {
  try {
    state.boot = await api("/bootstrap");
    state.offset = new Date(state.boot.now) - Date.now();
  } catch (e) {
    $("#banner").textContent = "Can't reach the server right now. " + e.message;
    return;
  }
  const b = state.boot, f = $("#postForm");
  f.venue_name.value = b.demo_venue.name; f.venue_address.value = b.demo_venue.address;
  f.lat.value = b.demo_venue.lat; f.lon.value = b.demo_venue.lon;
  $("#locHint").textContent = `Using ${b.demo_venue.address} (demo venue).`;
  const notes = [];
  if (!b.features.photo_estimate) notes.push("Photo estimate is off on this server, so type the dishes in.");
  if (b.cold_night.cold) notes.push(`Cold night (${b.cold_night.min_c}°C forecast): night shelters and street clusters are served first.`);
  $("#banner").textContent = notes.join(" ");
  if (!$$(".dish").length) addDish();
  showTab();
  refreshCount();
}

/* ---------------- dish rows ---------------- */
/* All times are India time, whatever the phone's own time zone is. */
const istParts = ms => Object.fromEntries(new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit",
  day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(new Date(ms)).map(p => [p.type, p.value]));
function nowHHMM() { const p = istParts(nowMs()); return `${p.hour}:${p.minute}`; }
function addDish(pre = {}) {
  const n = ++state.dishSeq, node = $("#dishTpl").content.firstElementChild.cloneNode(true);
  node.setAttribute("aria-label", `Dish ${n}`);
  for (const r of $$("input[type=radio]", node)) { r.name = "type" + n; r.id = `t${n}${r.value}`; }
  for (const i of $$("input", node)) if (i.name && !i.id) i.id = `${i.name}-${n}`;
  node.querySelector("[name=name]").value = pre.name || "";
  node.querySelector("[name=servings]").value = pre.servings || "";
  node.querySelector("[name=cooked_at]").value = pre.cooked_at || "";
  if (pre.veg === false) node.querySelector("input[value=nonveg]").checked = true;
  if (pre.veg === true) node.querySelector("input[value=veg]").checked = true;
  if (pre.ai) { const p = node.querySelector(".ai"); p.hidden = false; p.textContent = pre.ai; }
  const hot = node.querySelector("[name=kept_hot]");
  hot.addEventListener("change", () => { const o = node.querySelector(".offheat"); o.hidden = !hot.checked; if (hot.checked && !o.querySelector("input").value) o.querySelector("input").value = nowHHMM(); });
  node.querySelector(".remove").addEventListener("click", () => { node.remove(); const first = $(".dish [name=name]"); (first || $("#addDish")).focus(); });
  $("#dishes").append(node);
  return node;
}
$("#addDish").addEventListener("click", () => addDish().querySelector("[name=name]").focus());

/* times typed as HH:MM; a time later than now means yesterday (a 1 AM post about food cooked at 8 PM) */
function timeToIso(hhmm) {
  if (!hhmm) return null;
  const p = istParts(nowMs());
  let t = Date.parse(`${p.year}-${p.month}-${p.day}T${hhmm}:00+05:30`);
  if (t - nowMs() > 10 * 60000) t -= 24 * 3600000;
  return new Date(t).toISOString();
}

/* ---------------- location ---------------- */
$("#useLocation").addEventListener("click", () => {
  if (!navigator.geolocation) { $("#locHint").textContent = "This browser can't share location. The demo venue is used."; return; }
  $("#locHint").textContent = "Finding you…";
  navigator.geolocation.getCurrentPosition(p => {
    const f = $("#postForm"); f.lat.value = p.coords.latitude.toFixed(5); f.lon.value = p.coords.longitude.toFixed(5);
    $("#locHint").textContent = `Using your location (±${Math.round(p.coords.accuracy)} m).`;
  }, () => { $("#locHint").textContent = "Couldn't get your location. The demo venue is used."; }, { timeout: 8000 });
});

/* ---------------- photo ---------------- */
$("#photo").addEventListener("change", async e => {
  const file = e.target.files[0]; if (!file) return;
  const img = new Image(); img.src = URL.createObjectURL(file); await img.decode();
  const scale = Math.min(1, 1280 / Math.max(img.width, img.height));
  const c = document.createElement("canvas"); c.width = Math.round(img.width * scale); c.height = Math.round(img.height * scale);
  c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
  const url = c.toDataURL("image/jpeg", 0.8);
  state.photoB64 = url.split(",")[1]; state.photoType = "image/jpeg";
  const pv = $("#photoPreview"); pv.src = url; pv.alt = "Photo of the leftover vessels"; pv.hidden = false;
  $("#estimateBtn").disabled = false;
  $("#estimateNote").textContent = "Photo ready. Press “Estimate from photo”, or type the dishes yourself.";
});
$("#estimateBtn").addEventListener("click", async () => {
  const btn = $("#estimateBtn"); btn.disabled = true; $("#estimateNote").textContent = "Looking at the photo…";
  try {
    const r = await api("/estimate", { method: "POST", body: JSON.stringify({ image_b64: state.photoB64, media_type: state.photoType }) });
    state.photoKey = r.photo_key;
    $("#estimateNote").textContent = r.note;
    if (r.dishes.length) {
      const empty = $$(".dish").filter(d => !d.querySelector("[name=name]").value);
      empty.forEach(d => d.remove());
      for (const d of r.dishes) addDish({ name: d.name, servings: d.servings, veg: d.veg,
        ai: `AI guess: ${d.servings_low}–${d.servings_high} servings${d.vessel ? " in a " + d.vessel : ""}. Please check.` });
      $(".dish [name=servings]").focus();
    }
  } catch (e) { $("#estimateNote").textContent = "Estimate failed: " + e.message + ". Please type the dishes in."; }
  btn.disabled = false;
});

/* ---------------- post ---------------- */
$("#postForm").addEventListener("submit", async e => {
  e.preventDefault();
  const f = e.target, errs = [];
  for (const i of $$("input[required]", f)) i.dataset.touched = "1";
  if (!f.donor.value.trim()) errs.push(["donor", "Add the caterer or family name."]);
  const dishes = $$(".dish").map((d, i) => {
    const g = n => d.querySelector(`[name=${n}]`);
    const name = g("name").value.trim(), servings = Number(g("servings").value), cooked = g("cooked_at").value;
    if (!name) errs.push([g("name").id, `Dish ${i + 1}: add a name.`]);
    if (!(servings >= 1 && servings <= 1500)) errs.push([g("servings").id, `Dish ${i + 1}: servings must be 1 to 1500.`]);
    if (!cooked) errs.push([g("cooked_at").id, `Dish ${i + 1}: when was it cooked?`]);
    const typed = d.querySelector("input[type=radio]:checked");
    if (!typed) errs.push([d.querySelector("input[value=veg]").id, `Dish ${i + 1}: choose veg or non-veg.`]);
    const hot = g("kept_hot").checked;
    return { name, servings, veg: typed ? typed.value === "veg" : null, cooked_at: timeToIso(cooked),
      kept_hot: hot, off_heat_at: hot ? timeToIso(g("off_heat_at").value) : null,
      estimated_by: d.querySelector(".ai").hidden ? "caterer" : "ai_confirmed_by_caterer" };
  });
  if (!dishes.length) errs.push(["addDish", "Add at least one dish."]);
  const box = $("#postErrors");
  if (errs.length) {
    box.innerHTML = "<p><strong>Please fix these:</strong></p><ul>" + errs.map(([id, m]) => `<li><a href="#${esc(id)}">${esc(m)}</a></li>`).join("") + "</ul>";
    box.focus(); return;
  }
  box.innerHTML = "";
  const btn = $("#postBtn"); btn.disabled = true; btn.innerHTML = loading("Finding shelters and a volunteer…");
  try {
    const r = await api("/rescues", { method: "POST", body: JSON.stringify({
      donor: { name: f.donor.value.trim() }, photo_key: state.photoKey,
      venue: { name: f.venue_name.value, address: f.venue_address.value, lat: f.lat.value, lon: f.lon.value }, dishes }) });
    renderPostResult(r);
    refreshCount();
  } catch (err) { box.innerHTML = `<p>${esc(err.message)}</p>`; box.focus(); }
  btn.disabled = false; btn.textContent = "Post for rescue";
});

function renderPostResult(r) {
  const drops = r.drops || [], sum = ds => ds.reduce((a, d) => a + d.servings, 0);
  const moving = sum(drops.filter(d => d.status === "dispatched")), waiting = sum(drops.filter(d => d.status === "needs_volunteer"));
  const verdict = r.status === "blocked" ? ["bad", "Can't be routed safely"]
    : moving && !waiting ? ["ok", `${moving} servings have a volunteer on the way`]
    : moving ? ["warn", `${moving} servings have a volunteer; ${waiting} still need one`]
    : waiting ? ["warn", `${waiting} servings matched to shelters, but no volunteer is free yet`]
    : ["warn", "No shelter could take it in time"];
  const el = $("#postResult");
  el.innerHTML = `<section class="card" aria-labelledby="res-h">
    <p class="pill ${verdict[0]}">${r.id}</p>
    <h3 id="res-h" class="verdict">${esc(verdict[1])}</h3>
    ${r.summary ? `<p>${esc(r.summary)}</p>` : ""}
    <h4>Safety window per dish</h4><ul>${r.dishes.map(d => `<li><strong>${esc(d.name)}</strong> (${d.veg ? "veg" : "non-veg"}, ${d.risk} risk): <span class="pill ${pillForMinutes(d.window.closes_at)}">${pillWord(d.window.closes_at)}</span> ${esc(leftText(d.window.closes_at))}</li>`).join("")}</ul>
    ${(r.drops || []).map(d => dropHtml(d)).join("")}
    ${(r.unplaced || []).length ? `<h4>Not routed</h4><ul>${r.unplaced.map(u => `<li>${esc(u.dish)}, ${u.servings} servings: ${esc(u.reason)}</li>`).join("")}</ul>
      <p class="hint">Food that is not safe for people should go to compost or a biogas plant, not the bin.</p>` : ""}
    ${r.cold_night && r.cold_night.min_c != null ? `<p class="hint">Tonight's low: ${r.cold_night.min_c}°C (${esc(r.cold_night.source)}).</p>` : ""}
    <p><a href="#rescues">Track it in Rescues</a></p></section>`;
  el.focus();
}

/* ---------------- rescues ---------------- */
function mapsLink(d) { return `https://www.google.com/maps/dir/?api=1&destination=${d.lat},${d.lon}`; }
function dropHtml(d, rescue) {
  const first = d.items.map(i => i.closes_at).sort()[0];
  const status = { planned: "Planned", dispatched: "Volunteer on the way", needs_volunteer: "Needs a volunteer", picked_up: "Picked up",
    delivered: "Delivered", expired: "Expired: do not collect", rejected_at_pickup: "Not accepted at pickup" }[d.status] || d.status;
  const live = !["delivered", "expired", "rejected_at_pickup"].includes(d.status);
  const rid = rescue ? rescue.id : null;
  return `<article class="drop ${d.status}" aria-label="Drop ${d.drop_id} to ${esc(d.recipient)}">
    <h4>${d.drop_id}: ${esc(d.recipient)}</h4>
    <p><span class="pill ${d.status === "delivered" ? "ok" : live ? "info" : "bad"}">${esc(status)}</span>
      ${live ? `<span class="pill ${pillForMinutes(first)}" data-closes="${first}">${esc(leftText(first))}</span>` : ""}</p>
    <ul>${d.items.map(i => `<li>${i.servings} × ${esc(i.dish)} ${i.veg ? "(veg)" : "(non-veg)"}</li>`).join("")}</ul>
    <p>${d.volunteer ? `Volunteer: <strong>${esc(d.volunteer)}</strong> (${esc(d.vehicle)}), about ${d.volunteer_eta_min} min to the venue. ` : ""}
       Arrive by ${fmtTime(d.arrive_by)} · ${d.km} km · <a href="${mapsLink(d)}" target="_blank" rel="noopener">Directions<span class="sr"> to ${esc(d.recipient)} (opens Google Maps)</span></a></p>
    <p class="why"><strong>Why here?</strong> ${esc(d.why)}</p>
    <p class="hint">Route time: ${esc(d.route_source)}</p>
    ${d.note ? `<p class="hint">${esc(d.note)}</p>` : ""}
    ${d.delivered ? `<p>Handed over ${d.delivered.served} servings at ${fmtTime(d.delivered.at)}.</p>` : ""}
    ${rid && live ? `<div class="actions">
        ${["dispatched", "needs_volunteer"].includes(d.status) ? `<button type="button" data-act="pickup" data-rid="${rid}" data-did="${d.drop_id}">Picked up</button>` : ""}
        ${d.status === "picked_up" ? `<button type="button" data-act="deliver" data-rid="${rid}" data-did="${d.drop_id}" data-max="${d.servings}">Delivered</button>` : ""}
      </div>` : ""}
  </article>`;
}
async function loadRescues() {
  if (!$("#rescueList").children.length) $("#rescueList").innerHTML = loading("Loading tonight's rescues…");
  try { state.rescues = await api("/rescues"); } catch (e) { $("#rescueList").innerHTML = `<p class="errors">${esc(e.message)}</p>`; return; }
  $("#rescuesUpdated").textContent = "Updated " + fmtTime(new Date(nowMs()).toISOString());
  if (!state.rescues.length) { $("#rescueList").innerHTML = `<div class="card"><p>No rescues yet tonight. When a caterer posts food, it shows up here.</p></div>`; return; }
  $("#rescueList").innerHTML = state.rescues.map(r => `<section class="card" aria-labelledby="h-${r.id}">
      <h3 id="h-${r.id}">${esc(r.venue.name)} <span class="pill info">${r.id}</span></h3>
      <p class="hint">Posted ${fmtTime(r.created_at)} by ${esc(r.donor.name)} · ${esc(r.venue.address)}</p>
      ${r.summary ? `<p>${esc(r.summary)}</p>` : ""}
      ${(r.drops || []).map(d => dropHtml(d, r)).join("") || "<p>No drops.</p>"}
      ${(r.drops || []).some(d => d.delivered) ? `<p><a href="${API}/rescues/${r.id}/fssai.pdf" target="_blank" rel="noopener">FSSAI donation record (PDF)</a></p>` : ""}
      ${r.receipt ? `<p class="pill ok">${esc(r.receipt)}</p>` : ""}
    </section>`).join("");
  refreshCount();
}
$("#refreshRescues").addEventListener("click", loadRescues);
$("#rescueList").addEventListener("click", e => {
  const b = e.target.closest("button[data-act]"); if (!b) return;
  (b.dataset.act === "pickup" ? pickupDialog : deliverDialog)(b);
});

function dialog(html, onSubmit, opener) {
  const d = document.createElement("dialog");
  d.innerHTML = `<form method="dialog">${html}<p class="errors" role="alert"></p><div class="actions"><button type="submit">Confirm</button><button type="button" class="secondary" data-close>Cancel</button></div></form>`;
  document.body.append(d); d.showModal();
  const close = () => { d.close(); d.remove(); opener && opener.focus(); };
  d.querySelector("[data-close]").addEventListener("click", close);
  d.addEventListener("cancel", close);
  d.querySelector("form").addEventListener("submit", async ev => {
    ev.preventDefault();
    const ok = d.querySelector("button[type=submit]"); ok.disabled = true;
    try { await onSubmit(d); close(); loadRescues(); } catch (err) { d.querySelector(".errors").textContent = err.message; ok.disabled = false; }
  });
}
function pickupDialog(b) {
  dialog(`<h3>Check the food before you take it</h3>
    <label class="check"><input type="checkbox" name="look" required> Looks normal (no mould, no film, no fizz)</label>
    <label class="check"><input type="checkbox" name="smell" required> Smells normal (not sour)</label>
    <label class="check"><input type="checkbox" name="cover" required> Containers are covered and clean</label>
    <label>Food temperature in °C (if you have a thermometer)<input name="temp" type="number" step="0.5" inputmode="decimal"></label>
    <p class="hint">If anything is off, press “Not safe”. Do not take it.</p>
    <button type="button" class="secondary" data-reject>Not safe, don't take it</button>`,
    async d => {
      const f = d.querySelector("form");
      if (!(f.look.checked && f.smell.checked && f.cover.checked)) throw new Error("Tick all three checks, or press “Not safe”.");
      await api(`/rescues/${b.dataset.rid}/drops/${b.dataset.did}/pickup`, { method: "POST", body: JSON.stringify({ food_ok: true, temp_c: f.temp.value || null }) });
    }, b);
  const d = $$("dialog").pop();
  d.querySelector("[data-reject]").addEventListener("click", async () => {
    try {
      await api(`/rescues/${b.dataset.rid}/drops/${b.dataset.did}/pickup`, { method: "POST", body: JSON.stringify({ food_ok: false }) });
      d.close(); d.remove(); b.focus(); loadRescues();
    } catch (err) { d.querySelector(".errors").textContent = err.message; }
  });
}
function deliverDialog(b) {
  dialog(`<h3>Handed over</h3>
    <label>Servings handed over<input name="served" type="number" min="0" max="${b.dataset.max}" value="${b.dataset.max}" required inputmode="numeric"></label>
    <label class="file"><span>Add a delivery photo (optional)</span><input type="file" name="photo" accept="image/*" capture="environment"></label>`,
    async d => {
      const f = d.querySelector("form"); let photo = null;
      if (f.photo.files[0]) photo = await fileToB64(f.photo.files[0]);
      await api(`/rescues/${b.dataset.rid}/drops/${b.dataset.did}/deliver`, { method: "POST", body: JSON.stringify({ served: Number(f.served.value), photo_b64: photo }) });
    }, b);
}
async function fileToB64(file) {
  const img = new Image(); img.src = URL.createObjectURL(file); await img.decode();
  const s = Math.min(1, 1024 / Math.max(img.width, img.height)), c = document.createElement("canvas");
  c.width = img.width * s; c.height = img.height * s; c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
  return c.toDataURL("image/jpeg", 0.75).split(",")[1];
}

async function refreshCount() {
  try {
    const rs = state.rescues.length ? state.rescues : await api("/rescues");
    const n = rs.reduce((a, r) => a + (r.drops || []).filter(d => ["dispatched", "needs_volunteer", "picked_up"].includes(d.status)).length, 0);
    $("#activeCount").textContent = n ? String(n) : "";
  } catch { /* the count is a nicety */ }
}

/* ---------------- tonight ---------------- */
async function loadTonight() {
  if (!state.tonightShown) for (const id of ["#coldCard", "#impactCard", "#forecastCard"]) $(id).innerHTML = loading("Loading…");
  let b;
  try { b = state.boot = await api("/bootstrap"); }
  catch (e) { $("#coldCard").innerHTML = `<p class="errors">Can't load tonight's figures. ${esc(e.message)}</p>`; return; }
  $("#cityName").textContent = b.city;
  const c = b.cold_night;
  $("#coldCard").innerHTML = `<h3>Weather</h3><span class="big">${c.min_c != null ? c.min_c + "°C" : "?"}</span>
    <p>${c.min_c == null ? "Forecast unavailable, so no cold-night priority." : c.cold ? "Cold night: shelters and street clusters first." : "Not a cold night: nearest suitable place first."}</p>
    <p class="hint">Source: ${esc(c.source)}. Cold below ${c.threshold_c}°C.</p>`;
  const i = b.impact;
  $("#impactCard").innerHTML = `<h3>Rescued so far</h3><span class="big">${i.meals_served}</span><p>meals handed over</p>
    <p class="hint">${i.kg_diverted} kg (${esc(i.kg_note)}) · ${i.recipients_reached} places · ${i.posts_rescued} of ${i.posts} posts. Counted only after delivery.</p>`;
  const f = b.forecast;
  $("#forecastCard").innerHTML = `<h3>Wedding forecast</h3><p><strong>${esc(f.headline)}</strong></p>
    ${f.dates.length ? `<p>${f.dates.map(d => new Date(d + "T00:00:00+05:30").toLocaleDateString("en-IN", { day: "numeric", month: "short", timeZone: "Asia/Kolkata" })).join(", ")}</p>` : ""}
    <p class="hint">${esc(f.surge_note)} Dates: ${esc(f.note)}</p>`;
  $("#seedNote").textContent = b.seed_note;
  const label = { night_shelter: "Night shelter", street_cluster: "Street cluster", old_age_home: "Old-age home", orphanage: "Children's home", ngo_kitchen: "Community kitchen" };
  $("#recipientsTable tbody").innerHTML = b.recipients.map(r => `<tr><td>${esc(r.name)}</td><td>${label[r.type] || esc(r.type)}</td><td>${r.capacity}</td><td>${r.accepts_nonveg ? "Veg and non-veg" : "Veg only"}</td><td>${r.open === "24h" ? "24 hours" : esc(r.open.join("–"))}</td></tr>`).join("");
  const ft = b.features;
  state.tonightShown = true;
  $("#featureLine").textContent = `Workflow: ${ft.workflow} · Storage: ${ft.storage} · Photo estimate: ${ft.photo_estimate ? "Amazon Bedrock" : "off"} · Routes: ${ft.location_service ? "Amazon Location Service" : "distance estimate"}.`;
}

/* keep countdowns honest without a full reload */
setInterval(() => { for (const p of $$("[data-closes]")) { p.textContent = leftText(p.dataset.closes); p.className = "pill " + pillForMinutes(p.dataset.closes); } }, 30000);
boot();
