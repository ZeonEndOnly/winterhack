/* Buttons under a sheet of ice. Pressing one cracks the ice where you touched it, the pieces fall away, the marigold
   underneath shows, and frost grows back from the edges. The button itself works at once; this is only the surface. */
import { stage } from "./stage.js";

const PAD = 22;                    // room around the button for falling pieces
const still = matchMedia("(prefers-reduced-motion: reduce)");
const ice = new WeakMap();

function random(seed) {            // repeatable, so a button keeps its own frost pattern
  return () => { seed = seed * 16807 % 2147483647; return seed / 2147483647; };
}

function roundRect(g, w, h, r) { g.beginPath(); g.roundRect(0, 0, w, h, Math.min(r, h / 2)); }

/** One sheet of ice, drawn once per button and reused. */
function sheet(s) {
  const { w, h, r, dpr, seed, solid, clear } = s, c = document.createElement("canvas"), rnd = random(seed);
  c.width = w * dpr; c.height = h * dpr;
  const g = c.getContext("2d");
  g.scale(dpr, dpr);
  roundRect(g, w, h, r); g.clip();
  const glass = g.createLinearGradient(0, 0, w * .6, h * 1.6);           // clear, slightly blue, thicker at the rim
  const a = clear ? [.7, .34, .5] : [.92, .8, .88];                        // the main button's marigold glows through
  glass.addColorStop(0, `rgba(255,255,255,${a[0]})`); glass.addColorStop(.45, `rgba(220,236,251,${a[1]})`); glass.addColorStop(1, clear ? "rgba(255,250,240,.5)" : `rgba(184,213,242,${a[2]})`);
  g.fillStyle = glass; g.fillRect(0, 0, w, h);
  if (solid) { g.fillStyle = "rgba(255,255,255,.35)"; g.fillRect(0, 0, w, h); }
  g.globalAlpha = .55;                                              // light sliding across the glass
  g.fillStyle = "#fff";
  for (const [x, t] of [[w * .14, 9], [w * .14 + 15, 3]]) {
    g.beginPath(); g.moveTo(x + h * .5, 0); g.lineTo(x + t + h * .5, 0); g.lineTo(x + t, h); g.lineTo(x, h); g.fill();
  }
  g.globalAlpha = .95; g.strokeStyle = "#fff"; g.lineCap = "round";        // frost ferns from the rim
  const round = 2 * (w + h), reach = Math.min(h * .42, 22);
  for (let d = 0; d < round; d += 7 + rnd() * 9) {
    let x, y, a;
    if (d < w) [x, y, a] = [d, 0, Math.PI / 2];
    else if (d < w + h) [x, y, a] = [w, d - w, Math.PI];
    else if (d < 2 * w + h) [x, y, a] = [2 * w + h - d, h, -Math.PI / 2];
    else [x, y, a] = [0, round - d, 0];
    fern(g, x, y, a + (rnd() - .5) * 1.1, reach * (.35 + rnd() * .65), rnd);
  }
  g.globalAlpha = .9; g.lineWidth = 2; g.strokeStyle = "rgba(255,255,255,.95)";
  roundRect(g, w, h, r); g.stroke();
  return c;
}

function fern(g, x, y, a, len, rnd) {
  if (len < 2) return;
  g.lineWidth = .9;
  g.beginPath(); g.moveTo(x, y);
  g.lineTo(x + Math.cos(a) * len, y + Math.sin(a) * len);
  for (let k = .25; k < .95; k += .18) {
    const bx = x + Math.cos(a) * len * k, by = y + Math.sin(a) * len * k, b = len * (.42 - k * .3) * (.7 + rnd() * .6);
    for (const side of [-1, 1]) { g.moveTo(bx, by); g.lineTo(bx + Math.cos(a + side * 1.02) * b, by + Math.sin(a + side * 1.02) * b); }
  }
  g.stroke();
}

/** Cut the sheet into pieces around the point that was hit: spokes and rings, all uneven. */
function shards(s, hx, hy) {
  const far = Math.hypot(Math.max(hx, s.w - hx), Math.max(hy, s.h - hy)) + 4;
  const lite = stage.now.fps < 60, spokes = (s.w > 260 ? 15 : 9) - (lite ? 2 : 0), rings = [0, Math.min(16, s.h * .3), Math.min(46, far * .5)];
  while (rings.at(-1) < far) rings.push(rings.at(-1) + (lite ? 52 : 34) + Math.random() * 26);          // wide buttons break into more pieces, not bigger ones
  const turn = Math.random() * 6, grid = [];
  for (let i = 0; i < spokes; i++) {
    const a = turn + (i + (Math.random() - .5) * .6) / spokes * Math.PI * 2;
    grid.push(rings.map((r, k) => { const q = r * (k && k < rings.length - 1 ? .9 + Math.random() * .2 : 1), b = a + (Math.random() - .5) * .18; return [hx + Math.cos(b) * q, hy + Math.sin(b) * q]; }));
  }
  const out = [];
  for (let i = 0; i < spokes; i++) for (let k = 0; k < rings.length - 1; k++) {
    const A = grid[i], B = grid[(i + 1) % spokes], pts = k ? [A[k], A[k + 1], B[k + 1], B[k]] : [A[0], A[1], B[1]];
    const cx = pts.reduce((t, p) => t + p[0], 0) / pts.length, cy = pts.reduce((t, p) => t + p[1], 0) / pts.length;
    const d = Math.hypot(cx - hx, cy - hy) || 1, push = 46 * Math.exp(-d / 130) + 8;
    out.push({ pts, cx, cy, vx: (cx - hx) / d * push, vy: (cy - hy) / d * push - 12, spin: (Math.random() - .5) * 1.6, wait: d / far * .16 });
  }
  return out;
}

function poly(g, pts, ox = 0, oy = 0) {
  g.beginPath(); pts.forEach(([x, y], i) => i ? g.lineTo(x - ox, y - oy) : g.moveTo(x - ox, y - oy)); g.closePath();
}

function paint(s, draw) {
  const g = s.canvas.getContext("2d");
  g.setTransform(s.dpr, 0, 0, s.dpr, 0, 0);
  g.clearRect(0, 0, s.w + PAD * 2, s.h + PAD * 2);
  g.translate(PAD, PAD);
  draw(g);
}

function rest(s) { paint(s, g => g.drawImage(s.sheet, 0, 0, s.w, s.h)); }

function crack(btn, hx, hy) {
  const s = ice.get(btn);
  if (!s || !s.sheet || still.matches) return;
  cancelAnimationFrame(s.raf);
  const pieces = shards(s, hx, hy), whole = document.createElement("canvas"), g = whole.getContext("2d");
  whole.width = s.sheet.width; whole.height = s.sheet.height;
  g.drawImage(s.sheet, 0, 0); g.scale(s.dpr, s.dpr);
  g.globalAlpha = 1; g.strokeStyle = "#fff"; g.lineWidth = 1.5;
  for (const p of pieces) { poly(g, p.pts); g.stroke(); }
  g.strokeStyle = "rgba(48,96,150,.55)"; g.lineWidth = .7;
  for (const p of pieces) { poly(g, p.pts, .8, .8); g.stroke(); }
  const glass = s.canvas.getContext("2d").createPattern(whole, "no-repeat");
  glass.setTransform(new DOMMatrix().scale(1 / s.dpr));
  btn.classList.add("broken");
  let drawn = 0;
  const t0 = performance.now(), run = now => {
    if (!btn.isConnected) return;
    if (now - drawn < 13) { s.raf = requestAnimationFrame(run); return; }      // 60 a second is plenty, also on fast screens
    drawn = now;
    const t = (now - t0) / 1000, back = Math.max(0, Math.min(1, (t - .75) / .9));
    if (back > 0) btn.classList.remove("broken");
    paint(s, g => {
      if (back > 0) {                                                        // frost creeps in from the rim
        const open = 1 - Math.pow(1 - back, 3), ix = s.w / 2 * open, iy = s.h / 2 * open;
        g.save(); g.globalAlpha = Math.min(1, back * 2.5);
        g.beginPath(); g.rect(0, 0, s.w, s.h); g.roundRect(ix, iy, s.w - ix * 2, s.h - iy * 2, s.h / 3); g.clip("evenodd");
        g.drawImage(s.sheet, 0, 0, s.w, s.h); g.restore();
        g.globalAlpha = open * .9; g.drawImage(s.sheet, 0, 0, s.w, s.h); g.globalAlpha = 1;
      }
      if (t < .85) for (const p of pieces) {
        const u = Math.max(0, t - .05 - p.wait), fade = 1 - Math.max(0, u - .18) / .5;
        if (fade <= 0) continue;
        g.save();
        g.globalAlpha = Math.min(1, fade);
        g.translate(p.cx + p.vx * u, p.cy + p.vy * u + 100 * u * u);
        g.rotate(p.spin * u);
        g.translate(-p.cx, -p.cy);
        g.fillStyle = glass; poly(g, p.pts); g.fill();
        g.restore();
      }
    });
    if (back < 1) s.raf = requestAnimationFrame(run); else rest(s);
  };
  s.raf = requestAnimationFrame(run);
}

const resized = new ResizeObserver(list => { for (const { target } of list) fit(target); });

function fit(btn) {
  const s = ice.get(btn), w = btn.offsetWidth, h = btn.offsetHeight, solid = !!btn.disabled;
  if (!w || (s.w === w && s.h === h && s.solid === solid && s.sheet)) return;
  Object.assign(s, { w, h, solid, clear: btn.classList.contains("primary"), dpr: Math.min(devicePixelRatio || 1, stage.now.fps < 60 ? 1.5 : 2), r: parseFloat(getComputedStyle(btn).borderTopLeftRadius) || 0 });
  s.canvas.width = (w + PAD * 2) * s.dpr; s.canvas.height = (h + PAD * 2) * s.dpr;
  s.canvas.style.width = w + PAD * 2 + "px"; s.canvas.style.height = h + PAD * 2 + "px";
  s.sheet = sheet(s);
  rest(s);
}

const ICED = "button:not(.plain), .file";
function freeze(btn) {
  if (ice.has(btn) && btn.contains(ice.get(btn).canvas)) return;
  const canvas = document.createElement("canvas");
  canvas.className = "ice"; canvas.setAttribute("aria-hidden", "true");
  btn.prepend(canvas);
  ice.set(btn, { canvas, seed: 1 + Math.floor(Math.random() * 1e6) });
  btn.classList.add("iced");
  resized.observe(btn);
  fit(btn);
}

export function startIce() {
  const all = root => { if (root.matches?.(ICED)) freeze(root); root.querySelectorAll?.(ICED).forEach(freeze); };
  all(document.body);
  new MutationObserver(list => {
    for (const m of list) {
      if (m.type === "attributes") { if (ice.has(m.target)) fit(m.target); continue; }
      m.addedNodes.forEach(n => n.nodeType === 1 && n.tagName !== "CANVAS" && all(n));
    }
  }).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["disabled"] });

  const hit = e => {
    const btn = e.target.closest?.(ICED);
    if (!btn || btn.disabled) return;
    const r = btn.getBoundingClientRect(), keyed = e.type === "click" && !e.detail;
    crack(btn, keyed ? r.width / 2 : e.clientX - r.left, keyed ? r.height / 2 : e.clientY - r.top);
  };
  /* Mouse: on press. Touch and keyboard: on click, so scrolling past a button never breaks it. */
  let pressed = 0;
  document.addEventListener("pointerdown", e => { if (e.pointerType === "mouse" && e.button === 0) { pressed = e.timeStamp; hit(e); } }, true);
  document.addEventListener("click", e => { if (!e.detail || e.timeStamp - pressed > 1500) hit(e); }, true);
}
