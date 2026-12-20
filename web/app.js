/* Shaadi Surplus web app. Plain JS, no build step. Every decision comes from the API; this file only shows it. */
import { chain, corner, courtyard, loader, mark, toranam } from "./js/muggu.js";
import { snow } from "./js/snow.js";
import { stage } from "./js/stage.js";
import { startIce } from "./js/ice.js";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const API = (window.SURPLUS_API || "") + "/api";
const state = { boot: null, rescues: [], photoB64: null, photoType: "image/jpeg", photoKey: null, dishSeq: 0, offset: 0, postId: null };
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
function pillWord(iso) { const m = minsLeft(iso); return m <= 0 ? "Closed" : m < 35 ? "Closing" : "Safe window"; }

/* ---------------- look and feel ---------------- */
function dress() {
  $("#logo").innerHTML = mark();
  $("#garland").innerHTML = chain(11);
  flourish();
  stage.start();
  courtyard($("#courtyard"));
  toranam($("#toranam"));
  snow.start();
  startIce();
  const t = $("#snowToggle"), label = () => { t.textContent = stage.playing ? "Pause the snow" : "Let it snow"; };
  t.addEventListener("click", () => { stage.toggle(); label(); });
  label();
}
/** A quarter muggu in the corner of every card that has none yet. */
function flourish(root = document) {
  for (const c of $$(".card", root)) if (!$(".corner-clip", c)) c.insertAdjacentHTML("afterbegin", `<span class="corner-clip">${corner()}</span>`);
}
let toastTimer;
function toast(text) {
  const t = $("#toast"); t.textContent = text; t.classList.add("show");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove("show"), 5000);
}
const failed = (message, retry) => `<div class="errors" role="alert"><p>${esc(message)}</p><button type="button" data-retry="${retry}">Try again</button></div>`;
document.addEventListener("click", e => {
  const b = e.target.closest("[data-retry]"); if (!b) return;
  ({ boot, rescues: loadRescues, tonight: loadTonight })[b.dataset.retry]();
});

/* ---------------- tabs ---------------- */
function showTab() {
  const asked = location.hash.slice(1), tab = ["post", "rescues", "tonight"].includes(asked) ? asked : $(".tabs a[aria-current]")?.dataset.tab || "post";
  for (const s of $$(".tab")) s.hidden = s.id !== "tab-" + tab;
  for (const a of $$(".tabs a")) {
    if (a.dataset.tab === tab) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  }
  if (tab === "rescues") loadRescues();
  if (tab === "tonight") loadTonight();
}
window.addEventListener("hashchange", () => { showTab(); $("#main").focus({ preventScroll: true }); if (scrollY > 300) scrollTo(0, 0); });
$(".skip").addEventListener("click", e => { e.preventDefault(); $("#main").focus(); });

/* ---------------- boot ---------------- */
async function boot() {
  try {
    state.boot = await api("/bootstrap");
    state.offset = new Date(state.boot.now) - Date.now();
  } catch (e) {
    $("#banner").innerHTML = `Can't reach the server right now. ${navigator.onLine ? "" : "This device looks offline. "}<button type="button" class="plain" data-retry="boot">Try again</button>`;
    if (!$$(".dish").length) addDish();
    showTab();
    return;
  }
  const b = state.boot, f = $("#postForm");
  f.venue_name.value = b.demo_venue.name; f.venue_address.value = b.demo_venue.address;
  f.lat.value = b.demo_venue.lat; f.lon.value = b.demo_venue.lon;
  $("#locHint").textContent = `Using ${b.demo_venue.address} (demo venue).`;
  const notes = [];
  if (!b.features.photo_estimate) {                      // no dead button: the photo is still kept with the post
    $("#estimateBtn").hidden = true;
    $("#photoHint").textContent = "Photo estimates are off on this server, so type the dishes in below.";
  }
  try { f.donor.value = f.donor.value || localStorage.getItem("donor") || ""; } catch { /* private mode */ }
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
  const img = new Image(); img.src = URL.createObjectURL(file);
  try { await img.decode(); } catch { $("#estimateNote").textContent = "That file isn't a photo this browser can open. Try a JPEG or PNG."; return; }
  const scale = Math.min(1, 1280 / Math.max(img.width, img.height));
  const c = document.createElement("canvas"); c.width = Math.round(img.width * scale); c.height = Math.round(img.height * scale);
  c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
  URL.revokeObjectURL(img.src);
  const url = c.toDataURL("image/jpeg", 0.8);
  state.photoB64 = url.split(",")[1]; state.photoType = "image/jpeg";
  const pv = $("#photoPreview"); pv.src = url; pv.alt = "Photo of the leftover vessels"; pv.hidden = false;
  $("#estimateBtn").disabled = false;
  $("#estimateNote").textContent = $("#estimateBtn").hidden ? "Photo ready. Type the dishes in below." : "Photo ready. Press “Estimate from photo”, or type the dishes yourself.";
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
/* One id per post, kept until it succeeds: pressing Post again after a bad connection can't create a second rescue. */
const newPostId = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
$("#postForm").addEventListener("submit", async e => {
  e.preventDefault();
  const f = e.target, errs = [];
  for (const i of $$("input[required]", f)) i.dataset.touched = "1";
  if (!f.donor.value.trim()) errs.push(["donor", "Add the caterer or family name."]);
  if (!f.venue_name.value.trim()) errs.push(["venue_name", "Add the venue name."]);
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
  const btn = $("#postBtn"), label = $("span", btn); btn.disabled = true; label.textContent = "Posting…";
  $("#postResult").innerHTML = loader("Finding shelters and a volunteer…");
  state.postId = state.postId || newPostId();
  try {
    const r = await api("/rescues", { method: "POST", body: JSON.stringify({
      request_id: state.postId, donor: { name: f.donor.value.trim() }, photo_key: state.photoKey,
      venue: { name: f.venue_name.value, address: f.venue_address.value, lat: f.lat.value, lon: f.lon.value }, dishes }) });
    state.postId = null;
    try { localStorage.setItem("donor", f.donor.value.trim()); } catch { /* private mode */ }
    resetDishes();                                       // first, so the page has its final height before it scrolls
    renderPostResult(r);
    refreshCount();
  } catch (err) {
    $("#postResult").innerHTML = "";
    box.innerHTML = `<p>${esc(friendly(err))} Nothing you typed is lost.</p>`; box.focus();
  }
  btn.disabled = false; label.textContent = "Post for rescue";
});
/* The links in the error list jump to the field; they must not change the page's tab. */
$("#postErrors").addEventListener("click", e => {
  const a = e.target.closest("a"); if (!a) return;
  e.preventDefault(); document.getElementById(a.getAttribute("href").slice(1))?.focus();
});
const friendly = e => e instanceof TypeError ? "Couldn't reach the server. Check the connection and post again." : e.message;
/** After a post, start the next one clean so the same food can't be posted twice by accident. */
function resetDishes() {
  $("#dishes").innerHTML = ""; addDish();
  state.photoB64 = state.photoKey = null;
  $("#photo").value = ""; $("#photoPreview").hidden = true; $("#estimateNote").textContent = ""; $("#estimateBtn").disabled = true;
  for (const i of $$("[data-touched]")) delete i.dataset.touched;
}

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
    <div class="drops">${drops.map(d => dropHtml(d)).join("")}</div>
    ${(r.unplaced || []).length ? `<h4>Not routed</h4><ul>${r.unplaced.map(u => `<li>${esc(u.dish)}, ${u.servings} servings: ${esc(u.reason)}</li>`).join("")}</ul>
      <p class="hint">Food that is not safe for people should go to compost or a biogas plant, not the bin.</p>` : ""}
    ${r.cold_night && r.cold_night.min_c != null ? `<p class="hint">Tonight's low: ${r.cold_night.min_c}°C (${esc(r.cold_night.source)}).</p>` : ""}
    <p><a href="#rescues">Track it in Rescues</a></p></section>`;
  flourish(el); tick(el);
  el.focus({ preventScroll: true });
  el.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
}

/* ---------------- rescues ---------------- */
function mapsLink(d) { return `https://www.google.com/maps/dir/?api=1&destination=${d.lat},${d.lon}`; }
/** Where this drop has got to. Only for drops that are still moving or have arrived. */
function stepsHtml(d) {
  const at = { planned: 0, needs_volunteer: 0, dispatched: 1, picked_up: 2, delivered: 3 }[d.status];
  if (at === undefined) return "";
  return `<ol class="steps">${["Matched", "Volunteer", "Picked up", "Delivered"].map((s, i) =>
    `<li class="${i <= at ? "done" : ""}"${i === at ? ' aria-current="step"' : ""}>${s}</li>`).join("")}</ol>`;
}
/** Share of a 4-hour window that is left, as a transform (set from script: the page allows no inline styles). */
const share = iso => Math.max(0, Math.min(1, minsLeft(iso) / 240));
function tick(root = document) {
  for (const p of $$("[data-closes]", root)) {
    const kind = pillForMinutes(p.dataset.closes);
    if (p.classList.contains("window")) { p.className = "window " + kind; p.firstElementChild.style.transform = `scaleX(${share(p.dataset.closes)})`; }
    else { p.textContent = leftText(p.dataset.closes); p.className = "pill " + kind; }
  }
}
function dropHtml(d, rescue) {
  const first = d.items.map(i => i.closes_at).sort()[0];
  const status = { planned: "Planned", dispatched: "Volunteer on the way", needs_volunteer: "Needs a volunteer", picked_up: "Picked up",
    delivered: "Delivered", expired: "Expired: do not collect", rejected_at_pickup: "Not accepted at pickup" }[d.status] || d.status;
  const live = !["delivered", "expired", "rejected_at_pickup"].includes(d.status);
  const rid = rescue ? rescue.id : null;
  return `<article class="drop ${d.status}" tabindex="-1" data-drop="${rid}-${d.drop_id}" aria-label="Drop ${d.drop_id} to ${esc(d.recipient)}">
    <h4>${esc(d.recipient)}</h4>
    ${stepsHtml(d)}
    <p><span class="pill ${d.status === "delivered" ? "ok" : live ? "info" : "bad"}">${esc(status)}</span>
      ${live ? `<span class="pill ${pillForMinutes(first)}" data-closes="${first}">${esc(leftText(first))}</span>` : ""}</p>
    ${live ? `<div class="window" data-closes="${first}" aria-hidden="true"><i></i></div>` : ""}
    <ul>${d.items.map(i => `<li>${i.servings} × ${esc(i.dish)} ${i.veg ? "(veg)" : "(non-veg)"}</li>`).join("")}</ul>
    <p>${d.volunteer ? `Volunteer: <strong>${esc(d.volunteer)}</strong> (${esc(d.vehicle)}), about ${d.volunteer_eta_min} min to the venue. ` : ""}
       Arrive by ${fmtTime(d.arrive_by)} · ${d.km} km · <a href="${mapsLink(d)}" target="_blank" rel="noopener">Directions<span class="sr"> to ${esc(d.recipient)} (opens Google Maps)</span></a></p>
    <p class="why"><strong>Why here?</strong> ${esc(d.why)}</p>
    <p class="hint">Route time: ${esc(d.route_source)}</p>
    ${d.note ? `<p class="hint">${esc(d.note)}</p>` : ""}
    ${d.delivered ? `<p>Handed over ${d.delivered.served} servings at ${fmtTime(d.delivered.at)}.</p>` : ""}
    ${rid && live ? `<div class="actions">
        ${!["dispatched", "needs_volunteer"].includes(d.status) ? "" : Date.parse(first) <= nowMs() ? "<p>Too late to collect. Do not take this food.</p>"
          : `<button type="button" data-act="pickup" data-rid="${rid}" data-did="${d.drop_id}">Check and pick up</button>`}
        ${d.status === "picked_up" ? `<button type="button" data-act="deliver" data-rid="${rid}" data-did="${d.drop_id}" data-max="${d.servings}">Hand over</button>` : ""}
      </div>` : ""}
  </article>`;
}
let loadedOnce = false;
async function loadRescues() {
  const list = $("#rescueList");
  if (!loadedOnce) list.innerHTML = loader("Fetching tonight's rescues…");
  try { state.rescues = await api("/rescues"); } catch (e) {
    if (loadedOnce) $("#rescuesUpdated").textContent = "Couldn't refresh. Showing the last list.";
    else list.innerHTML = failed(friendly(e).replace(" and post again", ""), "rescues");
    return;
  }
  loadedOnce = true;
  $("#rescuesUpdated").textContent = "Updated " + fmtTime(new Date(nowMs()).toISOString());
  if (!state.rescues.length) {
    list.innerHTML = `<div class="card"><h3>No rescues yet tonight</h3><p>When a caterer posts food, it shows up here.</p><p><a href="#post">Post leftover food</a></p></div>`;
    flourish(list); refreshCount(); return;
  }
  const focused = document.activeElement?.dataset?.did && { ...document.activeElement.dataset };
  const html = state.rescues.map(r => `<section class="card" aria-labelledby="h-${r.id}">
      <h3 id="h-${r.id}">${esc(r.venue.name)} <span class="pill info">${r.id}</span></h3>
      <p class="hint">Posted ${fmtTime(r.created_at)} by ${esc(r.donor.name)} · ${esc(r.venue.address)}</p>
      ${r.summary ? `<p>${esc(r.summary)}</p>` : ""}
      ${(r.drops || []).length ? `<div class="drops">${r.drops.map(d => dropHtml(d, r)).join("")}</div>` : "<p>No shelter could take this food in time.</p>"}
      ${(r.drops || []).some(d => d.delivered) ? `<p class="meta"><a href="${API}/rescues/${r.id}/fssai.pdf" target="_blank" rel="noopener">FSSAI donation record (PDF)</a></p>` : ""}
      ${r.receipt ? `<p class="pill ok">${esc(r.receipt)}</p>` : ""}
    </section>`).join("");
  if (html !== list.lastHtml || !$(".card", list)) {       // redraw only on a change, so snow, focus and scroll stay put
    list.innerHTML = list.lastHtml = html;
    flourish(list);
    if (focused) $(`button[data-rid="${focused.rid}"][data-did="${focused.did}"]`, list)?.focus();
  }
  tick(list);
  refreshCount();
}
$("#refreshRescues").addEventListener("click", loadRescues);
/* Volunteers and caterers watch the same list, so it keeps itself fresh while it is on screen. */
setInterval(() => { if (!document.hidden && !$("#tab-rescues").hidden && !$("dialog[open]")) loadRescues(); }, 20000);
$("#rescueList").addEventListener("click", e => {
  const b = e.target.closest("button[data-act]"); if (!b) return;
  (b.dataset.act === "pickup" ? pickupDialog : deliverDialog)(b);
});

function dialog(html, onSubmit, opener, action) {
  const d = document.createElement("dialog");
  d.innerHTML = `<form method="dialog">${html}<p class="errors" role="alert"></p><div class="actions"><button type="submit" class="primary">${action}</button><button type="button" data-close>Cancel</button></div></form>`;
  const h = $("h3", d); h.id = "dlg-h"; d.setAttribute("aria-labelledby", "dlg-h");
  document.body.append(d); d.showModal();
  const { rid, did } = opener.dataset;
  const close = () => { d.close(); d.remove(); ($(`button[data-rid="${rid}"][data-did="${did}"]`) || $(`[data-drop="${rid}-${did}"]`) || $("#refreshRescues")).focus({ preventScroll: true }); };
  d.querySelector("[data-close]").addEventListener("click", close);
  d.addEventListener("cancel", close);
  d.querySelector("form").addEventListener("submit", async ev => {
    ev.preventDefault();
    send(d, close, () => onSubmit(d));
  });
  return { d, close };
}
/** One request at a time from a dialog; it closes only when the server has said yes. */
async function send(d, close, work) {
  const buttons = $$("button", d); buttons.forEach(b => { b.disabled = true; });
  $(".errors", d).textContent = "";
  try { const done = await work(); await loadRescues(); close(); toast(done); }
  catch (err) { $(".errors", d).textContent = friendly(err).replace("post again", "try again"); buttons.forEach(b => { b.disabled = false; }); }
}
function pickupDialog(b) {
  const { d, close } = dialog(`<h3>Check the food before you take it</h3>
    <label class="check"><input type="checkbox" name="look" required> Looks normal (no mould, no film, no fizz)</label>
    <label class="check"><input type="checkbox" name="smell" required> Smells normal (not sour)</label>
    <label class="check"><input type="checkbox" name="cover" required> Containers are covered and clean</label>
    <label>Food temperature in °C (if you have a thermometer)<input name="temp" type="number" step="0.5" inputmode="decimal"></label>
    <p class="hint">If anything is off, press “Not safe”. Do not take it.</p>
    <button type="button" data-reject>Not safe, don't take it</button>`,
    async d => {
      const f = d.querySelector("form");
      if (!(f.look.checked && f.smell.checked && f.cover.checked)) throw new Error("Tick all three checks, or press “Not safe”.");
      await api(`/rescues/${b.dataset.rid}/drops/${b.dataset.did}/pickup`, { method: "POST", body: JSON.stringify({ food_ok: true, temp_c: f.temp.value || null }) });
      return "Picked up. Drive safely.";
    }, b, "Take the food");
  d.querySelector("[data-reject]").addEventListener("click", () => send(d, close, async () => {
    await api(`/rescues/${b.dataset.rid}/drops/${b.dataset.did}/pickup`, { method: "POST", body: JSON.stringify({ food_ok: false }) });
    return "Marked not safe. Nobody will collect it.";
  }));
}
function deliverDialog(b) {
  const { d } = dialog(`<h3>Hand over the food</h3>
    <label>Servings handed over<input name="served" type="number" min="0" max="${b.dataset.max}" value="${b.dataset.max}" required inputmode="numeric"></label>
    <label class="file"><span>Add a delivery photo (optional)</span><input type="file" name="photo" accept="image/*" capture="environment"></label>`,
    async d => {
      const f = d.querySelector("form"); let photo = null;
      if (f.photo.files[0]) photo = await fileToB64(f.photo.files[0]);
      await api(`/rescues/${b.dataset.rid}/drops/${b.dataset.did}/deliver`, { method: "POST", body: JSON.stringify({ served: Number(f.served.value), photo_b64: photo }) });
      snow.petals();
      return `${f.served.value} servings handed over.`;
    }, b, "Confirm handover");
  $("[name=photo]", d).addEventListener("change", e => { $(".file span", d).textContent = e.target.files[0] ? "Photo added" : "Add a delivery photo (optional)"; });
}
async function fileToB64(file) {
  const img = new Image(); img.src = URL.createObjectURL(file);
  try { await img.decode(); } catch { throw new Error("That file isn't a photo this browser can open. Try a JPEG or PNG."); }
  const s = Math.min(1, 1024 / Math.max(img.width, img.height)), c = document.createElement("canvas");
  c.width = img.width * s; c.height = img.height * s; c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
  return c.toDataURL("image/jpeg", 0.75).split(",")[1];
}

async function refreshCount() {
  try {
    const rs = loadedOnce && !$("#tab-rescues").hidden ? state.rescues : await api("/rescues");
    const n = rs.reduce((a, r) => a + (r.drops || []).filter(d => ["dispatched", "needs_volunteer", "picked_up"].includes(d.status)).length, 0);
    $("#activeCount").innerHTML = n ? `${n}<span class="sr"> active drops</span>` : "";
  } catch { /* the count is a nicety */ }
}

/* ---------------- tonight ---------------- */
async function loadTonight() {
  const status = $("#tonightStatus"), body = $("#tonightBody");
  if (body.hidden) status.innerHTML = loader("Reading tonight's weather and wedding dates…");
  let b;
  try { b = state.boot = await api("/bootstrap"); } catch (e) { status.innerHTML = failed(friendly(e).replace(" and post again", ""), "tonight"); body.hidden = true; return; }
  status.innerHTML = ""; body.hidden = false;
  $("#cityName").textContent = b.city;
  const c = b.cold_night;
  $("#coldCard").innerHTML = `<h3>Weather</h3><span class="figure">${c.min_c != null ? c.min_c + "°C" : "No reading"}</span>
    <p>${c.min_c == null ? "Forecast unavailable, so no cold-night priority." : c.cold ? "Cold night: shelters and street clusters first." : "Not a cold night: nearest suitable place first."}</p>
    <p class="hint">Source: ${esc(c.source)}. Cold below ${c.threshold_c}°C.</p>`;
  const i = b.impact;
  $("#impactCard").innerHTML = `<h3>Rescued so far</h3><span class="figure">${i.meals_served}</span><p>meals handed over</p>
    <dl class="facts"><dt>Food kept out of the bin</dt><dd>${i.kg_diverted} kg</dd><dt>Places reached</dt><dd>${i.recipients_reached}</dd><dt>Posts rescued</dt><dd>${i.posts_rescued} of ${i.posts}</dd></dl>
    <p class="hint">Counted only after delivery. Weight: ${esc(i.kg_note)}.</p>`;
  const f = b.forecast;
  $("#forecastCard").innerHTML = `<h3>Wedding forecast</h3><p><strong>${esc(f.headline)}</strong></p>
    ${f.dates.length ? `<p>${f.dates.map(d => new Date(d + "T00:00:00+05:30").toLocaleDateString("en-IN", { day: "numeric", month: "short", timeZone: "Asia/Kolkata" })).join(", ")}</p>` : ""}
    <p class="hint">${esc(f.surge_note)} Dates: ${esc(f.note)}</p>`;
  $("#seedNote").textContent = b.seed_note;
  const label = { night_shelter: "Night shelter", street_cluster: "Street cluster", old_age_home: "Old-age home", orphanage: "Children's home", ngo_kitchen: "Community kitchen" };
  $("#recipientsTable tbody").innerHTML = b.recipients.map(r => `<tr><td>${esc(r.name)}</td><td>${label[r.type] || esc(r.type)}</td><td class="num">${r.capacity}</td><td>${r.accepts_nonveg ? "Veg and non-veg" : "Veg only"}</td><td>${r.open === "24h" ? "24 hours" : esc(r.open.join("–"))}</td></tr>`).join("");
  const ft = b.features;
  $("#featureLine").innerHTML = [["Workflow", ft.workflow], ["Storage", ft.storage], ["Photo estimate", ft.photo_estimate ? "Amazon Bedrock" : "Off"],
    ["Routes", ft.location_service ? "Amazon Location Service" : "Distance estimate"]].map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("");
  flourish();
}

/* keep countdowns honest without a full reload */
setInterval(tick, 30000);
dress();
boot();
