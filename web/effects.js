/* Shaadi Surplus: look-and-feel only. Nothing here changes what the app does.
   1. Kolam drawings (header mark, hero, loader) built from real curves: one unbroken line looping round dots, as muggulu are drawn.
   2. Snow that falls, settles on the top edge of cards, and can be pushed off with the pointer.
   3. Frosted buttons that crack when pressed and freeze over again. The click itself is never delayed.
   Everything motion-based is skipped when the person has asked for reduced motion. */
"use strict";
(() => {
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const NS = "http://www.w3.org/2000/svg";

  /* ---------- kolam geometry ---------- */
  // Hypotrochoid: one closed line with `lobes` loops, the way a sikku kolam weaves round its dots.
  function loopPath(cx, cy, size, lobes, inner, reach, steps = 720) {
    const R = lobes * inner, r = inner, d = reach, k = (R - r) / r, scale = size / (R - r + d);
    const turns = r / gcd(R, r);
    let p = "";
    for (let i = 0; i <= steps; i++) {
      const t = (i / steps) * Math.PI * 2 * turns;
      const x = cx + scale * ((R - r) * Math.cos(t) + d * Math.cos(k * t));
      const y = cy + scale * ((R - r) * Math.sin(t) - d * Math.sin(k * t));
      p += (i ? "L" : "M") + x.toFixed(2) + " " + y.toFixed(2);
    }
    return p + "Z";
  }
  // Rose curve: petals for the centre lotus.
  function rosePath(cx, cy, size, k, steps = 360) {
    let p = "";
    const turns = k % 2 ? 1 : 2;
    for (let i = 0; i <= steps; i++) {
      const t = (i / steps) * Math.PI * turns, r = size * Math.cos(k * t);
      p += (i ? "L" : "M") + (cx + r * Math.cos(t)).toFixed(2) + " " + (cy + r * Math.sin(t)).toFixed(2);
    }
    return p + "Z";
  }
  function gcd(a, b) { return b ? gcd(b, a % b) : a; }
  function dots(cx, cy, radius, n, offset = 0) {
    return Array.from({ length: n }, (_, i) => {
      const a = offset + (i / n) * Math.PI * 2;
      return [cx + radius * Math.cos(a), cy + radius * Math.sin(a)];
    });
  }
  function svg(tag, attrs) { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); return e; }

  function drawKolam(host, { size = 200, lobes = 8, detail = true } = {}) {
    const c = size / 2, s = svg("svg", { viewBox: `0 0 ${size} ${size}`, "aria-hidden": "true", focusable: "false", class: "kolam-svg" });
    const outer = svg("path", { d: loopPath(c, c, c * 0.92, lobes, 3, 5), class: "k-line", pathLength: "1" });
    s.append(outer);
    if (detail) {
      s.append(svg("path", { d: rosePath(c, c, c * 0.36, lobes / 2), class: "k-petal", pathLength: "1" }));
      s.append(svg("circle", { cx: c, cy: c, r: c * 0.07, class: "k-line k-ring", pathLength: "1" }));
    }
    const g = svg("g", { class: "k-dots" });
    // Dots sit inside each outer loop and between the petals, as the pulli grid would.
    for (const [x, y] of dots(c, c, c * 0.74, lobes, Math.PI / lobes)) g.append(svg("circle", { cx: x, cy: y, r: Math.max(1.4, size / 110) }));
    if (detail) for (const [x, y] of dots(c, c, c * 0.5, lobes)) g.append(svg("circle", { cx: x, cy: y, r: Math.max(1.2, size / 140) }));
    g.append(svg("circle", { cx: c, cy: c, r: Math.max(1.4, size / 110) }));
    s.append(g);
    host.replaceChildren(s);
    return s;
  }
  for (const el of document.querySelectorAll("[data-kolam]")) {
    drawKolam(el, { size: Number(el.dataset.size || 200), lobes: Number(el.dataset.lobes || 8), detail: el.dataset.kolam !== "simple" });
  }
  // Small loader kolam, used by app.js while it waits on the server.
  const loaderPath = loopPath(12, 12, 10, 4, 3, 5, 240);
  window.kolamLoader = (text) =>
    `<span class="loader" role="status"><svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="${loaderPath}" pathLength="1"/><circle cx="12" cy="12" r="1.4"/></svg><span>${text}</span></span>`;

  /* ---------- ice buttons ---------- */
  const ICE = "button:not(.link)";
  document.addEventListener("click", (e) => {
    const b = e.target.closest(ICE);
    if (!b) return;
    // Restart the re-freeze animation. This runs alongside the button's own handler; it never waits.
    b.classList.remove("thaw"); void b.offsetWidth; b.classList.add("thaw");
    if (reduce) return;
    const r = b.getBoundingClientRect();
    const x = e.clientX || r.left + r.width / 2, y = e.clientY || r.top + r.height / 2;
    crack(b, x - r.left, y - r.top, r);
    shards(x, y);
  }, true);

  function crack(b, x, y, r) {
    const s = svg("svg", { class: "crack", viewBox: `0 0 ${r.width} ${r.height}`, "aria-hidden": "true" });
    const n = 5 + Math.floor(Math.random() * 3);
    for (let i = 0; i < n; i++) {
      let a = (i / n) * Math.PI * 2 + Math.random() * 0.6, px = x, py = y, d = `M${x} ${y}`;
      const len = 14 + Math.random() * Math.max(r.width, r.height) * 0.5;
      for (let step = 0; step < 4; step++) {
        a += (Math.random() - 0.5) * 0.8;
        px += Math.cos(a) * len / 4; py += Math.sin(a) * len / 4;
        d += ` L${px.toFixed(1)} ${py.toFixed(1)}`;
      }
      s.append(svg("path", { d }));
    }
    b.append(s);
    setTimeout(() => s.remove(), 650);
  }
  function shards(x, y) {
    for (let i = 0; i < 9; i++) {
      const el = document.createElement("i");
      el.className = "shard";
      const w = 5 + Math.random() * 9;
      el.style.cssText = `left:${x}px;top:${y}px;width:${w}px;height:${w * (0.8 + Math.random())}px;clip-path:polygon(${rnd()}% 0,100% ${rnd()}%,${rnd()}% 100%,0 ${rnd()}%)`;
      document.body.append(el);
      const a = Math.random() * Math.PI * 2, dist = 22 + Math.random() * 38;
      el.animate([
        { transform: "translate(-50%,-50%) rotate(0deg)", opacity: 0.95 },
        { transform: `translate(calc(-50% + ${Math.cos(a) * dist}px), calc(-50% + ${Math.sin(a) * dist + 26}px)) rotate(${(Math.random() - 0.5) * 540}deg)`, opacity: 0 },
      ], { duration: 520 + Math.random() * 260, easing: "cubic-bezier(.2,.7,.4,1)" }).onfinish = () => el.remove();
    }
  }
  const rnd = () => Math.round(Math.random() * 40 + (Math.random() < 0.5 ? 0 : 50));

  /* ---------- snow ---------- */
  if (reduce) return;
  const canvas = document.getElementById("snow");
  if (!canvas || !canvas.getContext) return;
  const ctx = canvas.getContext("2d");
  const TARGETS = ".card, .drop, button.big, .hero-kolam";
  const COL = 4, MAX_PILE = 11, PUSH_R = 22;
  let W = 0, H = 0, dpr = 1, rects = [], pointer = null, running = true;
  const piles = new WeakMap();
  const flakes = [], loose = [];

  function resize() {
    dpr = Math.min(2, window.devicePixelRatio || 1);
    W = innerWidth; H = innerHeight;
    canvas.width = W * dpr; canvas.height = H * dpr;
    canvas.style.width = W + "px"; canvas.style.height = H + "px";
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const want = Math.round(Math.min(90, Math.max(35, (W * H) / 16000)));
    while (flakes.length < want) flakes.push(newFlake(true));
    flakes.length = want;
    measure();
  }
  function newFlake(anywhere) {
    const r = 0.8 + Math.random() * 2.1;
    return { x: Math.random() * W, y: anywhere ? Math.random() * H : -6, r, vy: 0.25 + r * 0.22, sway: Math.random() * 6.28, sw: 0.3 + Math.random() * 0.5 };
  }
  function measure() {
    rects = [];
    for (const el of document.querySelectorAll(TARGETS)) {
      const r = el.getBoundingClientRect();
      if (r.width < 40 || r.bottom < 0 || r.top > H) continue;
      if (el.closest("dialog")) continue;
      const cols = Math.ceil(r.width / COL);
      let p = piles.get(el);
      if (!p || p.length !== cols) { const n = new Float32Array(cols); if (p) n.set(p.subarray(0, Math.min(cols, p.length))); p = n; piles.set(el, p); }
      // A fieldset's box starts at the top of its legend; its visible border is halfway down the legend.
      const lg = el.tagName === "FIELDSET" && el.querySelector(":scope > legend");
      const top = lg ? r.top + lg.offsetHeight / 2 : r.top;
      rects.push({ el, l: r.left, t: top, w: r.width, p, radius: parseFloat(getComputedStyle(el).borderTopLeftRadius) || 0 });
    }
  }
  let measureQueued = false;
  const queueMeasure = () => { if (!measureQueued) { measureQueued = true; requestAnimationFrame(() => { measureQueued = false; measure(); }); } };
  addEventListener("resize", resize);
  addEventListener("scroll", queueMeasure, { passive: true });
  new MutationObserver(queueMeasure).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["hidden", "class", "open"] });
  setInterval(measure, 1000); // catches layout shifts the observer can't see (fonts, images)

  addEventListener("pointermove", (e) => { pointer = { x: e.clientX, y: e.clientY, vx: e.movementX || 0 }; push(); }, { passive: true });
  addEventListener("pointerleave", () => { pointer = null; });
  document.addEventListener("visibilitychange", () => { running = !document.hidden; if (running) requestAnimationFrame(tick); });

  function push() {
    if (!pointer) return;
    for (const R of rects) {
      if (pointer.x < R.l - PUSH_R || pointer.x > R.l + R.w + PUSH_R) continue;
      if (pointer.y < R.t - MAX_PILE - 16 || pointer.y > R.t + 12) continue;
      const c0 = Math.max(0, Math.floor((pointer.x - R.l - PUSH_R) / COL)), c1 = Math.min(R.p.length - 1, Math.ceil((pointer.x - R.l + PUSH_R) / COL));
      for (let c = c0; c <= c1; c++) {
        const h = R.p[c];
        if (h < 0.6) continue;
        const cx = R.l + c * COL + COL / 2, dir = Math.sign(cx - pointer.x) || 1;
        const bits = Math.min(3, Math.ceil(h / 3));
        for (let i = 0; i < bits; i++) {
          loose.push({ x: cx, y: R.t - Math.random() * h, vx: dir * (0.6 + Math.random() * 1.6) + pointer.vx * 0.15, vy: -0.6 - Math.random() * 1.2, r: 0.9 + Math.random() * 1.3, life: 1 });
        }
        R.p[c] = 0;
      }
    }
    if (loose.length > 400) loose.splice(0, loose.length - 400);
  }

  function settle(R, x, amount) {
    const c = Math.floor((x - R.l) / COL);
    if (c < 1 || c >= R.p.length - 1) return false;
    // Keep snow off the rounded corners and let it slump a little to its neighbours, like real powder.
    const inset = Math.ceil(R.radius / COL);
    if (c < inset || c >= R.p.length - inset) return false;
    if (R.p[c] >= MAX_PILE) return false;
    R.p[c] = Math.min(MAX_PILE, R.p[c] + amount);
    for (let k = 1; k <= 3; k++) {
      const share = amount * (0.5 / k);
      if (c - k >= inset) R.p[c - k] = Math.min(MAX_PILE, Math.max(R.p[c - k], R.p[c] - k * 1.4, R.p[c - k] + share * 0.4));
      if (c + k < R.p.length - inset) R.p[c + k] = Math.min(MAX_PILE, Math.max(R.p[c + k], R.p[c] - k * 1.4, R.p[c + k] + share * 0.4));
    }
    return true;
  }

  let last = performance.now();
  function tick(now) {
    if (!running) return;
    const dt = Math.min(3, (now - last) / 16.7); last = now;
    ctx.clearRect(0, 0, W, H);

    // piles
    ctx.fillStyle = "rgba(246,249,255,.94)";
    ctx.shadowColor = "rgba(160,205,235,.55)"; ctx.shadowBlur = 4; ctx.shadowOffsetY = 1;
    for (const R of rects) {
      const p = R.p; let any = false;
      for (let i = 0; i < p.length; i++) if (p[i] > 0.3) { any = true; break; }
      if (!any) continue;
      ctx.beginPath();
      ctx.moveTo(R.l, R.t + 1);
      for (let i = 0; i < p.length; i++) {
        const x = R.l + i * COL + COL / 2, prev = p[i - 1] ?? 0, next = p[i + 1] ?? 0;
        ctx.lineTo(x, R.t + 1 - (prev + p[i] * 2 + next) / 4);
      }
      ctx.lineTo(R.l + R.w, R.t + 1);
      ctx.closePath();
      ctx.fill();
    }
    ctx.shadowBlur = 0; ctx.shadowOffsetY = 0;

    // falling flakes
    ctx.fillStyle = "rgba(240,246,255,.85)";
    ctx.beginPath();
    for (const f of flakes) {
      const py = f.y;
      f.sway += 0.012 * dt;
      f.x += Math.sin(f.sway) * f.sw * dt;
      f.y += f.vy * dt;
      if (pointer) {
        const dx = f.x - pointer.x, dy = f.y - pointer.y, d2 = dx * dx + dy * dy;
        if (d2 < 3600 && d2 > 1) { const d = Math.sqrt(d2), k = (60 - d) / 60 * 2.2 * dt; f.x += dx / d * k; f.y += dy / d * k * 0.6; }
      }
      let landed = false;
      if (f.r > 1.2) for (const R of rects) {
        if (f.x < R.l || f.x > R.l + R.w) continue;
        const c = Math.floor((f.x - R.l) / COL), surface = R.t - (R.p[c] || 0);
        if (py <= surface && f.y >= surface) { landed = settle(R, f.x, f.r * 0.55); if (landed) break; }
      }
      if (landed || f.y > H + 8) Object.assign(f, newFlake(false));
      if (f.x < -8) f.x = W + 6; else if (f.x > W + 8) f.x = -6;
      ctx.moveTo(f.x + f.r, f.y); ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2);
    }
    ctx.fill();

    // snow knocked loose by the pointer
    for (let i = loose.length - 1; i >= 0; i--) {
      const s = loose[i];
      s.vy += 0.09 * dt; s.vx *= 0.99; s.x += s.vx * dt; s.y += s.vy * dt; s.life -= 0.008 * dt;
      if (s.life <= 0 || s.y > H + 10) { loose.splice(i, 1); continue; }
      ctx.globalAlpha = Math.max(0, Math.min(1, s.life * 1.4));
      ctx.beginPath(); ctx.arc(s.x, s.y, s.r, 0, Math.PI * 2); ctx.fill();
    }
    ctx.globalAlpha = 1;
    requestAnimationFrame(tick);
  }
  resize();
  requestAnimationFrame(tick);
  // Test hook: lets the automated check confirm snow settles and clears, without reading pixels.
  window.__snow = { pileTotal: () => rects.reduce((a, R) => a + R.p.reduce((x, y) => x + y, 0), 0), rects: () => rects.length };
})();
