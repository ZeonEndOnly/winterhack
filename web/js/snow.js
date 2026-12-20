/* Snow that falls, settles on the page's edges and letters, and can be brushed off with the pointer.
   Each "ledge" (a card, a button, a heading) keeps one snow depth per 4px column, so the snow moves with it on scroll.
   Nothing here takes clicks or changes layout. */
const CELL = 4;
const READING = ".tag, .head p, .head .hint, .banner, .errors, .tabs, .foot p, .loading p";   // no flakes in front of these
const LEDGES = `[data-snow], .card, ${READING}`;
const still = matchMedia("(prefers-reduced-motion: reduce)");

const canvas = document.createElement("canvas");
canvas.className = "snow";
canvas.setAttribute("aria-hidden", "true");
const ctx = canvas.getContext("2d");

let W = 0, H = 0, ledges = [], flakes = [], seen = new WeakMap(), running = false, on = true, last = 0, found = 0;
const mouse = { x: -999, y: -999, vx: 0, vy: 0, t: 0 };
const rand = (a, b) => a + Math.random() * (b - a);

function size() {
  W = canvas.width = innerWidth;
  H = canvas.height = innerHeight;
}

/* ---------- ledges ---------- */
/** Top edge of the letters, column by column, so snow sits on the W and not on the box around it. */
function textProfile(el, width) {
  const cs = getComputedStyle(el), size = parseFloat(cs.fontSize);
  if (el.offsetHeight > size * 1.9) return null;                       // wrapped on to two lines: leave it bare
  const c = document.createElement("canvas"), g = c.getContext("2d", { willReadFrequently: true });
  c.width = Math.max(1, Math.ceil(width)); c.height = el.offsetHeight;
  g.font = `${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
  g.letterSpacing = cs.letterSpacing === "normal" ? "0px" : cs.letterSpacing;
  const m = g.measureText(el.textContent);
  const half = (el.offsetHeight - (m.fontBoundingBoxAscent + m.fontBoundingBoxDescent)) / 2;
  g.fillText(el.textContent.trim(), 0, half + m.fontBoundingBoxAscent);
  const px = g.getImageData(0, 0, c.width, c.height).data, out = [];
  for (let x = 0; x < c.width; x += CELL) {
    let y = 0;
    while (y < c.height && px[(y * c.width + Math.min(x + 2, c.width - 1)) * 4 + 3] < 120) y++;
    out.push(y < c.height ? y : NaN);
  }
  return out;
}

function measure(l, width) {
  l.w = width;
  const cols = Math.max(1, Math.floor(width / CELL)), old = l.h;
  if (l.kind === "reading") { l.base = l.h = []; return; }
  if (l.kind === "text") {
    l.base = textProfile(l.el, width) || [];
  } else {
    const r = Math.min(parseFloat(getComputedStyle(l.el).borderTopLeftRadius) || 0, 40);
    l.base = Array.from({ length: cols }, (_, i) => {
      const x = Math.min(i * CELL + 2, width - i * CELL - 2);
      return x >= r ? 0 : r - Math.sqrt(Math.max(0, r * r - (r - x) * (r - x)));
    });
  }
  const wave = rand(0, 9), dust = l.cap * .3;                          // a light dusting to start with
  l.h = l.base.map((_, i) => old && old[i] !== undefined ? old[i] : Math.max(0, dust * (.8 + Math.sin(i * .21 + wave) * .6 + Math.sin(i * .07) * .5)));
}

function findLedges() {
  ledges = [...document.querySelectorAll(LEDGES)].map(el => {
    let l = seen.get(el);
    if (!l) {
      const kind = el.dataset.snow || (el.matches(READING) ? "reading" : "box");
      l = { el, kind, cap: kind === "text" ? parseFloat(getComputedStyle(el).fontSize) * .24 : kind === "button" ? 9 : 22, w: -1, h: null, base: [] };
      seen.set(el, l);
    }
    return l;
  });
}

const shed = (x, y, vx, vy, s = 4) => { if (flakes.length < 700) flakes.push({ x, y, vx, vy, s, loose: .35, sway: rand(0, 6) }); };

/** Steep piles slide; snow pushed past an edge falls off as flakes. */
function settle(l, top, left) {
  const { h, base } = l, n = h.length;
  for (let i = 0; i < n; i++) {
    if (!(h[i] > 0) || Number.isNaN(base[i])) { if (Number.isNaN(base[i])) h[i] = 0; continue; }
    for (const j of Math.random() < .5 ? [i - 1, i + 1] : [i + 1, i - 1]) {
      const edge = j < 0 || j >= n || Number.isNaN(base[j]);
      const drop = edge ? h[i] - CELL * 1.6 : (base[j] - h[j]) - (base[i] - h[i]) - CELL * 1.15;
      if (drop <= 0) continue;
      const move = Math.min(h[i], drop * .4);
      h[i] -= move;
      if (!edge) h[j] += move;
      else if (move > .9 && Math.random() < .5) shed(left + i * CELL + (j < i ? -4 : 8), top + base[i] - h[i], j < i ? -14 : 14, 8, 3);
    }
    if (h[i] > l.cap) h[i] -= (h[i] - l.cap) * .02;
  }
}

function brush(l, rect) {
  const speed = Math.hypot(mouse.vx, mouse.vy);
  if (speed < 12 || mouse.y < rect.top - l.cap - 16 || mouse.y > rect.top + 46) return;
  const c = Math.round((mouse.x - rect.left) / CELL);
  for (let i = Math.max(0, c - 4); i <= Math.min(l.h.length - 1, c + 4); i++) {
    const surface = rect.top + l.base[i] - l.h[i];
    if (!(l.h[i] > 1) || mouse.y < surface - 12 || mouse.y > rect.top + l.base[i] + 10) continue;
    const taken = l.h[i] * .75;
    l.h[i] -= taken;
    for (let k = 0; k < Math.ceil(taken / 5); k++)
      shed(rect.left + i * CELL, surface + rand(0, taken), mouse.vx * rand(.25, .6) + rand(-30, 30), Math.min(mouse.vy * .4, 60) - rand(40, 130), rand(3, 5));
  }
}

/* ---------- frame ---------- */
function newFlake(y = -8) {
  const near = Math.random();
  return { x: rand(-40, W + 40), y, vx: 0, vy: 26 + near * 50, s: near > .85 ? 5 : near > .4 ? 4 : 3, sway: rand(0, 6), a: .5 + near * .5 };
}

function frame(now) {
  if (!running) return;
  const dt = Math.min((now - last) / 1000 || 0, .05);
  last = now;
  if (now - found > 400) { findLedges(); found = now; }

  const live = [];
  for (const l of ledges) {
    const r = l.el.getBoundingClientRect();
    if (!r.width || r.bottom < 0 || r.top > H + 30) continue;
    const width = l.kind === "text" ? l.el.offsetWidth : r.width;
    if (Math.abs(width - l.w) > 1) measure(l, width);
    live.push([l, r]);
  }
  const want = Math.min(170, W * H / 8200);
  if (flakes.reduce((n, f) => n + (f.a ? 1 : 0), 0) < want && Math.random() < .5) flakes.push(newFlake());

  ctx.clearRect(0, 0, W, H);
  const wind = Math.sin(now / 7000) * 12;
  mouse.vx *= .88; mouse.vy *= .88;

  for (const [l, r] of live) {
    brush(l, r);
    settle(l, r.top, r.left);
  }
  flakes = flakes.filter(f => {
    const y0 = f.y;
    if (f.petal) { f.vy += 40 * dt; f.vx *= .985; f.vy = Math.min(f.vy, 85); }
    else if (f.loose !== undefined) { f.vy += 420 * dt; f.vx *= .985; f.loose -= dt; }
    const dx = f.x - mouse.x, dy = f.y - mouse.y, d = dx * dx + dy * dy;
    if (f.a && d < 4900) { f.x += mouse.vx * dt * .5 * (1 - d / 4900); f.y += mouse.vy * dt * .3 * (1 - d / 4900); }
    f.x += (f.vx + (f.loose === undefined || f.petal ? wind + Math.sin(now / 900 + f.sway) * 12 : 0)) * dt;
    f.y += f.vy * dt;
    if (f.y > H + 12 || f.x < -60 || f.x > W + 60) return false;

    let hidden = false;
    for (const [l, r] of live) {
      if (f.x < r.left || f.x >= r.right) continue;
      const i = Math.min(l.h.length - 1, Math.floor((f.x - r.left) / CELL));
      if (i >= 0 && !f.petal && !(f.loose > 0) && !Number.isNaN(l.base[i])) {
        const surface = r.top + l.base[i] - l.h[i];
        if (y0 <= surface + 2 && f.y >= surface) {
          if (l.h[i] < l.cap) l.h[i] += f.s * .8;
          return false;
        }
      }
      if (l.kind !== "text" && f.y > r.top + 2 && f.y < r.bottom) hidden = true;     // never in front of what people read
    }
    if (!hidden || f.petal) {
      ctx.globalAlpha = f.a || 1;
      ctx.fillStyle = f.petal || "#fff";
      const s = Math.round(f.s);
      ctx.fillRect(Math.round(f.x), Math.round(f.y), f.petal ? s + 2 * Math.round(Math.sin(now / 160 + f.sway) + 1) : s, s);
    }
    return true;
  });
  ctx.globalAlpha = 1;
  for (const [l, r] of live) drawPile(l, r);
  requestAnimationFrame(frame);
}

function drawPile(l, r) {
  const unit = 3;
  for (const [colour, lift] of [["#b9d3ee", 0], ["#ffffff", unit]]) {           // a blue shadow row under the white
    ctx.fillStyle = colour;
    for (let i = 0; i < l.h.length; i++) {
      const d = Math.round(l.h[i] / unit) * unit;
      if (d < unit || Number.isNaN(l.base[i]) || (lift && d <= unit)) continue;
      const foot = Math.round(r.top + l.base[i]) + 1;
      ctx.fillRect(Math.round(r.left) + i * CELL, foot - d, CELL, d - lift);
    }
  }
}

/** Reduced motion or paused: a still dusting, redrawn only when the page moves. */
function drawStill() {
  findLedges();
  ctx.clearRect(0, 0, W, H);
  if (!on) return;
  for (const l of ledges) {
    const r = l.el.getBoundingClientRect();
    if (!r.width || r.bottom < 0 || r.top > H + 30) continue;
    const width = l.kind === "text" ? l.el.offsetWidth : r.width;
    if (Math.abs(width - l.w) > 1) measure(l, width);
    drawPile(l, r);
  }
}

function update() {
  const go = on && !still.matches && !document.hidden;
  if (go && !running) { running = true; last = performance.now(); requestAnimationFrame(frame); }
  if (!go) { running = false; requestAnimationFrame(drawStill); }
}

export const snow = {
  start() {
    size();
    document.body.append(canvas);
    try { on = localStorage.getItem("snow") !== "off"; } catch { /* private mode */ }
    for (let i = 0; i < W * H / 16000; i++) flakes.push(newFlake(rand(0, H)));
    addEventListener("resize", () => { size(); if (!running) drawStill(); });
    addEventListener("scroll", () => { if (!running) drawStill(); }, { passive: true });
    addEventListener("pointermove", e => {
      const dt = Math.max(8, e.timeStamp - mouse.t) / 1000;
      if (dt < .2) { mouse.vx = (e.clientX - mouse.x) / dt; mouse.vy = (e.clientY - mouse.y) / dt; }
      mouse.vx = Math.max(-900, Math.min(900, mouse.vx)); mouse.vy = Math.max(-900, Math.min(900, mouse.vy));
      mouse.x = e.clientX; mouse.y = e.clientY; mouse.t = e.timeStamp;
    }, { passive: true });
    document.addEventListener("visibilitychange", update);
    still.addEventListener("change", update);
    document.fonts?.ready.then(() => { seen = new WeakMap(); findLedges(); if (!running) drawStill(); });
    update();
  },
  get on() { return on; },
  toggle() {
    on = !on;
    try { localStorage.setItem("snow", on ? "on" : "off"); } catch { /* private mode */ }
    update();
    return on;
  },
  /** Marigold petals, once, when food has reached people. */
  petals() {
    if (!running) return;
    for (let i = 0; i < 70; i++) {
      flakes.push({ x: rand(0, W), y: rand(-H * .5, -10), vx: rand(-20, 20), vy: rand(40, 85), s: rand(5, 8), sway: rand(0, 6), loose: 0,
        petal: ["#f6a821", "#f28c1c", "#ffc94d", "#c9303c"][i % 4] });
    }
  },
};
