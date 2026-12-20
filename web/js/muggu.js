/* Muggu: the rice-flour line drawings on Telugu doorsteps. Dots first, then one line that loops around them.
   Everything is drawn from a few curves, six-fold like a snowflake, so there are no image files. */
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

/** The great courtyard muggu behind the page: three rings, each its own layer so turning them stays cheap. */
export const grand = (cls = "") => svg(300,
  `${dots(1, 0, 4, 0)}${petals(6, 8, 52, .5, 0)}${petals(6, 14, 44, .28, TAU / 12)}${dots(6, 60, 3, TAU / 12)}${loops(6, 76, 30)}${dots(6, 92, 3, 0)}`, `muggu in ${cls}`) + svg(300,
  `${arms(6, 112, 186, TAU / 12)}${petals(6, 112, 178, .25, 0)}${petals(6, 120, 160, .13, 0)}${dots(12, 190, 3, TAU / 24)}`, `muggu mid ${cls}`) + svg(300,
  `${loops(24, 222, 22)}${dots(24, 232, 2.4, 0)}${petals(24, 250, 284, .1, TAU / 48)}${dots(24, 290, 2, 0)}`, `muggu out ${cls}`);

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

export function toranam(el) {
  const W = 132;
  const draw = () => {
    const count = Math.ceil(el.clientWidth / W) + 1;
    if (Number(el.dataset.count) === count) return;
    el.dataset.count = count;
    let out = "";
    for (let i = 0; i < count; i++) {
      const x = i * W;
      let swag = "";
      for (let k = 1; k < 10; k++) {
        const u = k / 10;
        swag += marigold(x + u * W, 6 + 4 * 22 * u * (1 - u), 5.6, k % 2);
      }
      out += `<g class="swag">${swag}</g><g class="drop-leaf s${i % 3}">${leaf(x, 8, 34, -7)}${leaf(x, 8, 34, 7)}${leaf(x, 8, 42, 0)}${marigold(x, 8, 8, 0)}</g>`;
    }
    el.innerHTML = `<svg width="${count * W}" height="60" viewBox="0 0 ${count * W} 60" aria-hidden="true" focusable="false">${out}</svg>`;
  };
  draw();
  new ResizeObserver(draw).observe(el);
}
