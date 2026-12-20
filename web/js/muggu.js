/* Muggu: the rice-flour line drawings on Telugu doorsteps. Dots first, then one line that loops around them.
   Everything is drawn from a few curves, six-fold like a snowflake, so there are no image files. */
import { stage } from "./stage.js";

const TAU = Math.PI * 2;
const n1 = x => x.toFixed(1);
const at = (r, a) => `${n1(r * Math.cos(a))} ${n1(r * Math.sin(a))}`;

/** One closed line that crosses itself into `n` loops (a sikku muggu). */
function loops(n, A, B) {
  const steps = n * 36, p = [];
  for (let i = 0; i < steps; i++) {
    const t = i / steps * TAU;
    p.push(`${n1(A * Math.cos(t) + B * Math.cos((n - 1) * t))} ${n1(A * Math.sin(t) - B * Math.sin((n - 1) * t))}`);
  }
  return line("M" + p.join("L") + "Z");
}
const line = d => `<path pathLength="1" d="${d}"/>`;
const each = (n, fn, phase = 0) => Array.from({ length: n }, (_, k) => fn(k / n * TAU + phase)).join("");
const petals = (n, r0, r1, w, phase) => each(n, a => {
  const L = r1 - r0;
  return line(`M${at(r0, a)}C${at(r0 + L * .3, a - w)} ${at(r0 + L * .75, a - w * .75)} ${at(r1, a)}C${at(r0 + L * .75, a + w * .75)} ${at(r0 + L * .3, a + w)} ${at(r0, a)}Z`);
}, phase);
const dots = (n, r, size, phase) => each(n, a => `<circle class="dot" cx="${n1(r * Math.cos(a))}" cy="${n1(r * Math.sin(a))}" r="${size}"/>`, phase);
/** Snowflake arms: a spine with three pairs of branches. */
const arms = (n, r0, r1, phase) => each(n, a => {
  let d = `M${at(r0, a)}L${at(r1, a)}`;
  for (const k of [.35, .6, .82]) {
    const r = r0 + (r1 - r0) * k, b = (r1 - r0) * (.34 - k * .22), w = b / r;
    d += `M${at(r + b, a - w)}L${at(r, a)}L${at(r + b, a + w)}`;
  }
  return line(d);
}, phase);

const svg = (size, body, cls) => `<svg class="${cls}" viewBox="${-size} ${-size} ${size * 2} ${size * 2}" aria-hidden="true" focusable="false">${body}</svg>`;

/* ---------- the two great muggus behind the page ---------- */
/* Each ring is drawn once into a picture just big enough for it. After that it is only turned, which costs almost nothing.
   `r` is how far the ring reaches out of 300, `turn` the seconds for one full turn (minus: the other way). */
const RINGS = [
  { r: 108, turn: 240, body: `${dots(1, 0, 4, 0)}${dots(6, 60, 3, TAU / 12)}${dots(6, 92, 3, 0)}${petals(6, 8, 52, .5, 0)}${petals(6, 14, 44, .28, TAU / 12)}${loops(6, 76, 30)}` },
  { r: 194, turn: -320, body: `${dots(12, 190, 3, TAU / 24)}${arms(6, 112, 186, TAU / 12)}${petals(6, 112, 178, .25, 0)}${petals(6, 120, 160, .13, 0)}` },
  { r: 294, turn: 480, body: `${dots(24, 232, 2.4, 0)}${dots(24, 290, 2, 0)}${loops(24, 222, 22)}${petals(24, 250, 284, .1, TAU / 48)}` },
];

/** The night-blue floor, painted once. Rings that don't turn are painted on to it, so they cost nothing afterwards. */
function paintFloor(W, H, k) {
  const c = document.createElement("canvas"), g = c.getContext("2d", { alpha: false });
  const css = getComputedStyle(document.documentElement), shade = name => css.getPropertyValue(name).trim();
  c.className = "floor";
  c.width = Math.ceil(W * k); c.height = Math.ceil(H * k);
  const night = g.createLinearGradient(0, 0, 0, c.height);
  night.addColorStop(0, shade("--sky")); night.addColorStop(.55, shade("--sky-2")); night.addColorStop(1, shade("--sky-3"));
  g.fillStyle = night; g.fillRect(0, 0, c.width, c.height);
  g.setTransform(c.width * 1.2, 0, 0, c.height * .7, c.width * .78, 0);
  const glow = g.createRadialGradient(0, 0, 0, 0, 0, 1);
  glow.addColorStop(0, `rgba(${shade("--glow")},1)`); glow.addColorStop(.6, `rgba(${shade("--glow")},0)`);
  g.fillStyle = glow; g.fillRect(-1, 0, 2, 1);
  g.setTransform(k, 0, 0, k, 0, 0);
  return g;
}

export function courtyard(el) {
  let rings = [], floor, W = 0, H = 0, beat = 0, later = 0;
  const settle = r => {                                                  // a finished ring that stays still joins the floor
    if (r.left.length || r.moves || r.done) return;
    r.done = true;
    floor.globalAlpha = r.faint; floor.drawImage(r.c, r.x, r.y, r.size, r.size);
    r.c.remove();
  };
  const finish = () => { for (const r of rings) { r.left.forEach(draw => draw()); r.left = []; settle(r); } };
  const build = drawIn => {
    W = el.clientWidth; H = el.clientHeight;
    const { turning, sharp } = stage.now, vmin = Math.min(W, H), unit = Math.min(1050, vmin * 1.5) / 600, k = Math.min(devicePixelRatio || 1, sharp);
    floor = paintFloor(W, H, k);
    const strength = Number(getComputedStyle(el).getPropertyValue("--muggu")) || 1;
    el.replaceChildren(floor.canvas);
    rings = [0, 1].flatMap(m => RINGS.map(ring => {
      const c = document.createElement("canvas"), g = c.getContext("2d"), size = ring.r * unit * 2;
      const x = (m ? 300 * unit - Math.min(330, vmin * .4) : W - 300 * unit + Math.min(300, vmin * .32)) - size / 2;
      const y = (m ? H - 300 * unit + Math.min(330, vmin * .4) : 300 * unit - Math.min(200, vmin * .18)) - size / 2;
      c.width = c.height = Math.ceil(size * k);
      Object.assign(c.style, { width: size + "px", height: size + "px", left: x + "px", top: y + "px" });
      c.className = m ? "second" : "first";
      const moves = m ? turning > 1 : turning > 0;
      if (moves) c.style.willChange = "transform";                        // its own layer, so turning never repaints it
      g.setTransform(unit * k, 0, 0, unit * k, c.width / 2, c.height / 2);
      g.strokeStyle = g.fillStyle = "#fff"; g.lineWidth = 1.5; g.lineCap = g.lineJoin = "round";
      const left = [...ring.body.matchAll(/cx="(\S+)" cy="(\S+)" r="(\S+)"| d="([^"]+)"/g)].map(p => () => {
        if (p[4]) return g.stroke(new Path2D(p[4]));
        g.beginPath(); g.arc(p[1], p[2], p[3], 0, TAU); g.fill();
      });
      el.append(c);
      return { c, left, moves, x, y, size, faint: (m ? .2 : .3) * strength, turn: ring.turn, pace: Math.ceil(left.length / 45) };
    }));
    if (!drawIn) finish();
  };
  build(stage.now.turning > 0 && stage.running);
  stage.onTick(now => {
    if (++beat % 2) return;                                              // too slow a turn to need every tick
    for (const r of rings) {
      for (let i = 0; i < r.pace && r.left.length; i++) r.left.shift()();   // dots first, then the lines, like a hand drawing it
      settle(r);
      if (r.moves) r.c.style.transform = `rotate(${(now / 1000 / r.turn * 360 % 360).toFixed(3)}deg)`;
    }
  });
  let quality = stage.now;
  stage.onChange(q => { if (q !== quality) { quality = q; build(false); } else if (!stage.running) finish(); });
  document.addEventListener("theme", () => build(false));
  addEventListener("resize", () => {
    clearTimeout(later);
    later = setTimeout(() => { if (el.clientWidth !== W || el.clientHeight !== H) build(false); }, 150);
  });
}

/** Corner flourish for cards: a quarter of a lotus muggu shows. */
export const corner = () => svg(100,
  `${petals(8, 10, 46, .36, 0)}${petals(8, 46, 78, .2, TAU / 16)}${loops(16, 80, 10)}${dots(16, 94, 1.6, 0)}${dots(8, 54, 1.8, 0)}`, "muggu corner");

/** The mark: a snowflake that is also a muggu. */
export const mark = () => svg(50, `${loops(6, 25, 12)}${dots(6, 31, 2.6, 0)}${petals(6, 3, 18, .5, TAU / 12)}${arms(6, 20, 46, TAU / 12)}`, "muggu mark");

/** Loading: the dots are laid, then the line is drawn around them. */
export const loader = text => `<div class="loading" role="status">${svg(50, `${dots(6, 30, 3, 0)}${dots(1, 0, 3, 0)}${loops(6, 27, 13)}${petals(6, 5, 17, .45, TAU / 12)}`, "muggu loader")}<p>${text}</p></div>`;

/** A row of dots joined by a looping line, used as a divider. */
export function chain(count = 13) {
  let d = "M0 12", c = "";
  for (let i = 0; i < count; i++) {
    const x = i * 24;
    d += `C${x + 8} ${i % 2 ? 26 : -2} ${x + 16} ${i % 2 ? 26 : -2} ${x + 24} 12`;
    c += `<circle class="dot" cx="${x + 12}" cy="12" r="2"/>`;
  }
  for (let i = count - 1; i >= 0; i--) {
    const x = i * 24;
    d += `C${x + 16} ${i % 2 ? -2 : 26} ${x + 8} ${i % 2 ? -2 : 26} ${x} 12`;
  }
  return `<svg class="muggu chain" viewBox="-2 0 ${count * 24 + 4} 24" aria-hidden="true" focusable="false"><path d="${d}"/>${c}</svg>`;
}

/* ---------- toranam: marigolds and mango leaves strung over the doorway ---------- */
function marigold(x, y, r, deep) {
  const bumps = 9, d = [];
  for (let i = 0; i < bumps; i++) {
    const a = i / bumps * TAU, b = (i + 1) / bumps * TAU, m = (a + b) / 2;
    d.push(`${i ? "" : `M${n1(x + r * Math.cos(a))} ${n1(y + r * Math.sin(a))}`}Q${n1(x + r * 1.42 * Math.cos(m))} ${n1(y + r * 1.42 * Math.sin(m))} ${n1(x + r * Math.cos(b))} ${n1(y + r * Math.sin(b))}`);
  }
  return `<path class="${deep ? "bloom deep" : "bloom"}" d="${d.join("")}Z"/><circle class="heart" cx="${n1(x)}" cy="${n1(y)}" r="${n1(r * .45)}"/>`;
}
const leaf = (x, y, len, lean) => `<path class="leaf" d="M${x} ${y}C${x - 7 + lean} ${y + len * .3} ${x - 5 + lean} ${y + len * .75} ${x + lean} ${y + len}C${x + 5 + lean} ${y + len * .75} ${x + 7 + lean} ${y + len * .3} ${x} ${y}Z"/><path class="vein" d="M${x} ${y + 3}L${x + lean} ${y + len - 5}"/>`;

/** The string of flowers is one still drawing; only the small leaf bunches move. */
export function toranam(el) {
  const W = 132;
  let bunches = [], beat = 0;
  const draw = () => {
    const count = Math.ceil(el.clientWidth / W) + 1;
    if (Number(el.dataset.count) === count) return;
    el.dataset.count = count;
    let out = "", leaves = "";
    for (let i = 0; i < count; i++) {
      const x = i * W;
      let swag = "";
      for (let k = 1; k < 10; k++) {
        const u = k / 10;
        swag += marigold(x + u * W, 6 + 4 * 22 * u * (1 - u), 5.6, k % 2);
      }
      out += swag;
      leaves += `<svg class="bunch" width="40" height="60" viewBox="-20 0 40 60" aria-hidden="true" focusable="false">${leaf(0, 8, 34, -7)}${leaf(0, 8, 34, 7)}${leaf(0, 8, 42, 0)}${marigold(0, 8, 8, 0)}</svg>`;
    }
    el.innerHTML = `<svg width="${count * W}" height="60" viewBox="0 0 ${count * W} 60" aria-hidden="true" focusable="false">${out}</svg>${leaves}`;
    bunches = [...el.querySelectorAll(".bunch")];
    bunches.forEach((b, i) => { b.style.left = i * W - 20 + "px"; });
  };
  draw();
  stage.onTick(now => {
    if (++beat % 4 || !stage.now.sway || scrollY > 70) return;            // they move under a pixel at a time
    bunches.forEach((b, i) => { b.style.transform = `rotate(${(Math.sin(now / (850 + i % 3 * 140) + i * 2) * 3).toFixed(2)}deg)`; });
  });
  new ResizeObserver(draw).observe(el);
}
