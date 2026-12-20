/* Snow that falls, settles on the page's edges and letters, and can be brushed off with the pointer.
   Kept light on purpose: falling flakes share one small canvas stretched over the screen, and every ledge (a card, a
   button, the title) has its own tiny canvas that is part of the page, so it scrolls for free and is redrawn only when
   its snow changes. Nothing here takes clicks or changes layout. */
import { stage } from "./stage.js";

const CELL = 4;                                                          // width of one column of settled snow
const PX = 2;                                                            // one canvas pixel covers 2 by 2 on the page
const READING = ".tag, .head p, .head .hint, .banner, .errors, .tabs, .foot p, .loading p";   // no flakes in front of these
const LEDGES = `[data-snow], .card, ${READING}`;

const canvas = document.createElement("canvas");
canvas.className = "snow";
canvas.setAttribute("aria-hidden", "true");
const ctx = canvas.getContext("2d");

let W = 0, H = 0, ledges = [], flakes = [], falling = 0, seen = new WeakMap(), found = 0;
const mouse = { x: -999, y: -999, vx: 0, vy: 0, t: 0 };
const rand = (a, b) => a + Math.random() * (b - a);

function size() {
  if (innerWidth === W && Math.abs(innerHeight - H) < 160 && innerHeight <= H) return;   // a phone's address bar sliding away
  W = innerWidth; H = innerHeight;
  canvas.width = Math.ceil(W / PX); canvas.height = Math.ceil(H / PX);
  canvas.style.width = canvas.width * PX + "px"; canvas.style.height = canvas.height * PX + "px";
}

/* ---------- ledges ---------- */
/** Top edge of the letters, column by column, so snow sits on the S and not on the box around it. */
function textProfile(el, width) {
  const cs = getComputedStyle(el), px = parseFloat(cs.fontSize);
  if (el.offsetHeight > px * 1.9) return [];                             // wrapped on to two lines: leave it bare
  const c = document.createElement("canvas"), g = c.getContext("2d", { willReadFrequently: true });
  c.width = Math.max(1, Math.ceil(width)); c.height = el.offsetHeight;
  g.font = `${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
  g.letterSpacing = cs.letterSpacing === "normal" ? "0px" : cs.letterSpacing;
  const m = g.measureText(el.textContent);
  const half = (el.offsetHeight - (m.fontBoundingBoxAscent + m.fontBoundingBoxDescent)) / 2;
  g.fillText(el.textContent.trim(), 0, half + m.fontBoundingBoxAscent);
  const data = g.getImageData(0, 0, c.width, c.height).data, out = [];
  for (let x = 0; x < c.width; x += CELL) {
    let y = 0;
    while (y < c.height && data[(y * c.width + Math.min(x + 2, c.width - 1)) * 4 + 3] < 120) y++;
    out.push(y < c.height ? y : NaN);
  }
  return out;
}

function measure(l, width) {
  l.w = width;
  if (l.kind === "reading") return;
  const old = l.h;
  if (l.kind === "text") l.base = textProfile(l.el, width);
  else {
    const r = Math.min(parseFloat(getComputedStyle(l.el).borderTopLeftRadius) || 0, 40);
    l.base = Array.from({ length: Math.max(1, Math.floor(width / CELL)) }, (_, i) => {
      const x = Math.min(i * CELL + 2, width - i * CELL - 2);
      return x >= r ? 0 : r - Math.sqrt(Math.max(0, r * r - (r - x) * (r - x)));
    });
  }
  const wave = rand(0, 9), dust = l.cap * .3;                            // a light dusting to start with
  l.h = l.base.map((b, i) => Number.isNaN(b) ? 0 : old && old[i] !== undefined ? old[i] : Math.max(0, dust * (.8 + Math.sin(i * .21 + wave) * .6 + Math.sin(i * .07) * .5)));
  if (!l.pile) {
    l.pile = document.createElement("canvas");
    l.pile.className = "pile"; l.pile.setAttribute("aria-hidden", "true");
    l.g = l.pile.getContext("2d");
  }
  l.over = Math.ceil(l.cap * 1.5) + 8;                                   // room above the edge
  const deep = l.base.reduce((m, b) => b > m ? b : m, 0);
  l.pile.width = Math.max(1, l.base.length); l.pile.height = Math.ceil(l.over + deep + 2);
  l.pile.style.width = l.pile.width * CELL + "px"; l.pile.style.height = l.pile.height + "px"; l.pile.style.top = -l.over + "px";
  if (l.pile.parentNode !== l.el) l.el.append(l.pile);
  l.busy = true;
  drawPile(l);
}

/** Where every ledge is on the page. Read twice a second, not on every frame. */
function findLedges() {
  const sx = scrollX, sy = scrollY, next = [], fresh = [];
  for (const el of document.querySelectorAll(LEDGES)) {
    const r = el.getBoundingClientRect();
    if (!r.width) continue;
    let l = seen.get(el);
    if (!l) {
      const kind = el.dataset.snow || (el.matches(READING) ? "reading" : "box");
      l = { el, kind, cap: kind === "text" ? parseFloat(getComputedStyle(el).fontSize) * .24 : kind === "button" ? 9 : 22, w: -1, h: [], base: [] };
      seen.set(el, l);
    }
    l.left = r.left + sx; l.right = r.right + sx; l.top = r.top + sy; l.bottom = r.bottom + sy;
    const width = kindWidth(l, r);
    if (Math.abs(width - l.w) > 1) fresh.push([l, width]);
    next.push(l);
  }
  ledges = next;
  for (const [l, width] of fresh) measure(l, width);                     // writes after all the reads
}
const kindWidth = (l, r) => l.kind === "text" ? l.el.offsetWidth : r.width;

const shed = (x, y, vx, vy, s = 4) => { if (flakes.length < 420) flakes.push({ x, y, vx, vy, s, loose: .35, sway: rand(0, 6) }); };

/** Steep piles slide; snow pushed past an edge falls off as flakes. Returns false once the pile is at rest. */
function settle(l, top, left) {
  const { h, base } = l, n = h.length;
  let moved = false;
  for (let i = 0; i < n; i++) {
    if (!(h[i] > 0)) continue;
    const first = Math.random() < .5 ? -1 : 1;
    for (let pass = 0; pass < 2; pass++) {
      const j = i + (pass ? -first : first), edge = j < 0 || j >= n || Number.isNaN(base[j]);
      const drop = edge ? h[i] - CELL * 1.6 : (base[j] - h[j]) - (base[i] - h[i]) - CELL * 1.15;
      if (drop <= .05) continue;
      const move = Math.min(h[i], drop * .4);
      h[i] -= move; moved = true;
      if (!edge) h[j] += move;
      else if (move > .9 && Math.random() < .5) shed(left + i * CELL + (j < i ? -4 : 8), top + base[i] - h[i], j < i ? -14 : 14, 8, 3);
    }
  }
  return moved;
}

function brush(l, top, left) {
  if (mouse.y < top - l.cap - 16 || mouse.y > top + 46) return;
  const c = Math.round((mouse.x - left) / CELL);
  for (let i = Math.max(0, c - 4); i <= Math.min(l.h.length - 1, c + 4); i++) {
    const surface = top + l.base[i] - l.h[i];
    if (!(l.h[i] > 1) || mouse.y < surface - 12 || mouse.y > top + l.base[i] + 10) continue;
    const taken = l.h[i] * .75;
    l.h[i] -= taken; l.busy = l.dirty = true;
    for (let k = 0; k < Math.ceil(taken / 5); k++)
      shed(left + i * CELL, surface + rand(0, taken), mouse.vx * rand(.25, .6) + rand(-30, 30), Math.min(mouse.vy * .4, 60) - rand(40, 130), rand(3, 5));
  }
}

function drawPile(l) {
  const { g, h, base, over } = l, unit = 3;
  g.clearRect(0, 0, l.pile.width, l.pile.height);
  for (let white = 0; white < 2; white++) {                              // a blue shadow row under the white
    g.fillStyle = white ? "#fff" : "#b9d3ee";
    for (let i = 0; i < h.length; i++) {
      const d = Math.round(h[i] / unit) * unit;
      if (d < unit || (white && d <= unit)) continue;
      g.fillRect(i, over + Math.round(base[i]) + 1 - d, 1, d - (white ? unit : 0));
    }
  }
  l.dirty = false;
}

/* ---------- one tick ---------- */
function newFlake(y = -8) {
  const near = Math.random();
  falling++;
  return { x: rand(-40, W + 40), y, vx: 0, vy: 26 + near * 50, s: near > .9 ? 6 : near > .35 ? 4 : 2, sway: rand(0, 6), a: .55 + near * .45 };
}

/** Moves one flake; false when it has landed or left. */
function move(f, live, now, dt, wind, sx, sy) {
  const y0 = f.y;
  if (f.petal) { f.vx *= .985; f.vy = Math.min(f.vy + 40 * dt, 85); }
  else if (f.loose !== undefined) { f.vx *= .985; f.vy += 420 * dt; f.loose -= dt; }
  else {
    const dx = f.x - mouse.x, dy = f.y - mouse.y, d = dx * dx + dy * dy;
    if (d < 4900) { f.x += mouse.vx * dt * .5 * (1 - d / 4900); f.y += mouse.vy * dt * .3 * (1 - d / 4900); }
  }
  f.x += (f.vx + (f.loose === undefined || f.petal ? wind + Math.sin(now / 900 + f.sway) * 12 : 0)) * dt;
  f.y += f.vy * dt;
  if (f.y > H + 12 || f.x < -60 || f.x > W + 60) return false;
  f.hidden = false;
  if (f.petal) return true;
  for (const l of live) {
    const left = l.left - sx;
    if (f.x < left || f.x >= l.right - sx) continue;
    const top = l.top - sy;
    if (l.kind !== "reading" && !(f.loose > 0)) {
      const i = Math.min(l.h.length - 1, Math.floor((f.x - left) / CELL)), surface = top + l.base[i] - l.h[i];
      if (y0 <= surface + 2 && f.y >= surface) {                         // false for gaps between letters (NaN)
        if (l.h[i] < l.cap) { l.h[i] += f.s * .8; l.busy = l.dirty = true; }
        return false;
      }
    }
    if (l.kind !== "text" && f.y > top + 2 && f.y < l.bottom - sy) f.hidden = true;        // never in front of what people read
  }
  return true;
}

function tick(now, dt) {
  if (now - found > 500) { findLedges(); found = now; }
  const sx = scrollX, sy = scrollY, live = ledges.filter(l => l.bottom - sy > -30 && l.top - sy < H + 30);
  if (falling < Math.min(stage.now.flakes, W * H / 7000) && Math.random() < dt * 30) flakes.push(newFlake());

  const fade = Math.pow(.0005, dt), brushing = Math.abs(mouse.vx) + Math.abs(mouse.vy) > 14;
  mouse.vx *= fade; mouse.vy *= fade;
  for (const l of live) {
    if (l.kind === "reading") continue;
    if (brushing) brush(l, l.top - sy, l.left - sx);
    if (l.busy) { l.busy = settle(l, l.top - sy, l.left - sx); if (l.busy || l.dirty) drawPile(l); }
  }

  const wind = Math.sin(now / 7000) * 12;
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  let kept = 0;
  for (const f of flakes) {
    if (!move(f, live, now, dt, wind, sx, sy)) { if (f.a) falling--; continue; }
    flakes[kept++] = f;
    if (f.hidden) continue;
    ctx.globalAlpha = f.a || 1;
    ctx.fillStyle = f.petal || "#fff";
    const s = Math.max(1, Math.round(f.s / PX));
    ctx.fillRect(Math.round(f.x / PX), Math.round(f.y / PX), f.petal ? s + Math.round(Math.sin(now / 160 + f.sway) + 1) : s, s);
  }
  flakes.length = kept;
}

export const snow = {
  start() {
    size();
    document.body.append(canvas);
    for (let i = 0; i < Math.min(stage.now.flakes * .6, W * H / 12000); i++) flakes.push(newFlake(rand(0, H)));
    addEventListener("resize", () => { size(); found = 0; if (!stage.running) findLedges(); });
    /* Paused or reduced motion: the snow that has settled stays, nothing falls. */
    new MutationObserver(() => { if (!stage.running) requestAnimationFrame(findLedges); }).observe(document.querySelector("main"), { childList: true, subtree: true, attributes: true, attributeFilter: ["hidden"] });
    addEventListener("pointermove", e => {
      const dt = Math.max(8, e.timeStamp - mouse.t) / 1000;
      if (dt < .2) {
        mouse.vx = Math.max(-900, Math.min(900, (e.clientX - mouse.x) / dt));
        mouse.vy = Math.max(-900, Math.min(900, (e.clientY - mouse.y) / dt));
      }
      mouse.x = e.clientX; mouse.y = e.clientY; mouse.t = e.timeStamp;
    }, { passive: true });
    document.fonts?.ready.then(() => { for (const l of ledges) l.w = -1; findLedges(); });   // letters have their final shape now
    stage.onTick(tick);
    stage.onChange(() => { if (!stage.running) ctx.clearRect(0, 0, canvas.width, canvas.height); });
    findLedges();
  },
  /** Marigold petals, once, when food has reached people. */
  petals() {
    if (!stage.running) return;
    for (let i = 0; i < stage.now.petals; i++) {
      flakes.push({ x: rand(0, W), y: rand(-H * .5, -10), vx: rand(-20, 20), vy: rand(40, 85), s: rand(4, 8), sway: rand(0, 6), loose: 0,
        petal: ["#f6a821", "#f28c1c", "#ffc94d", "#c9303c"][i % 4] });
    }
  },
};
