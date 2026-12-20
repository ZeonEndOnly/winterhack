/* One clock for everything that moves, and the quality level that decides how much does.
   The level starts from what the device says about itself and steps down by itself if the page can't keep up.
   Add ?quality=high (or medium, low) to the address to fix it, e.g. for recording. */
export const LEVELS = {
  high: { fps: 60, flakes: 150, petals: 70, turning: 2, sharp: 1.5, sway: true },
  medium: { fps: 30, flakes: 85, petals: 40, turning: 1, sharp: 1, sway: true },
  low: { fps: 30, flakes: 45, petals: 24, turning: 0, sharp: 1, sway: false },
};
const ORDER = ["high", "medium", "low"];
const still = matchMedia("(prefers-reduced-motion: reduce)");
const jobs = [], watchers = [];
let level, fixed = false, playing = true, running = false, last = 0, count = 0, since = 0, slow = 0, started = 0;

/** True when the browser draws without a graphics chip, which makes every full-screen effect expensive. */
function noGraphics() {
  const gl = document.createElement("canvas").getContext("webgl", { failIfMajorPerformanceCaveat: true });
  gl?.getExtension("WEBGL_lose_context")?.loseContext();
  return !gl;
}

function firstLevel() {
  const asked = new URLSearchParams(location.search).get("quality");
  if (LEVELS[asked]) { fixed = true; return asked; }
  try { const kept = sessionStorage.getItem("quality"); if (LEVELS[kept]) return kept; } catch { /* private mode */ }
  const cores = navigator.hardwareConcurrency || 4, memory = navigator.deviceMemory || 4;
  if (navigator.connection?.saveData || memory <= 2 || cores <= 2 || noGraphics()) return "low";
  return cores >= 8 && memory >= 8 && !matchMedia("(pointer: coarse)").matches ? "high" : "medium";
}

function setLevel(next) {
  level = next;
  document.documentElement.dataset.quality = level;
  watchers.forEach(fn => fn(LEVELS[level]));
}

/** Frames really shown in the last second; two bad seconds in a row and the level goes down one step. */
function judge(now) {
  count++;
  if (now - since < 1000) return;
  const rate = count * 1000 / (now - since);
  since = now; count = 0;
  if (fixed || now - started < 2500 || level === "low") return;
  slow = rate < 48 ? slow + 1 : 0;
  if (slow < 2) return;
  slow = 0; started = now;
  setLevel(ORDER[ORDER.indexOf(level) + 1]);
  try { sessionStorage.setItem("quality", level); } catch { /* private mode */ }
}

function loop(now) {
  if (!running) return;
  requestAnimationFrame(loop);
  judge(now);
  const gap = 1000 / LEVELS[level].fps;
  if (now - last < gap - 3) return;
  const dt = Math.min((now - last) / 1000, .06);
  last = now;
  for (const job of jobs) job(now, dt);
}

function update() {
  const go = playing && !still.matches && !document.hidden;
  if (go && !running) { running = true; last = since = started = performance.now(); count = slow = 0; requestAnimationFrame(loop); }
  if (!go && running) { running = false; watchers.forEach(fn => fn(LEVELS[level])); }
}

export const stage = {
  start() {
    try { playing = localStorage.getItem("motion") !== "off"; } catch { /* private mode */ }
    setLevel(level || firstLevel());
    document.addEventListener("visibilitychange", update);
    still.addEventListener("change", update);
    update();
  },
  /** Called on every tick with the time and the seconds since the last one. */
  onTick(fn) { jobs.push(fn); },
  /** Called when the level changes or motion stops. */
  onChange(fn) { watchers.push(fn); },
  get now() { return LEVELS[level || (level = firstLevel())]; },
  get running() { return running; },
  get playing() { return playing; },
  toggle() {
    playing = !playing;
    try { localStorage.setItem("motion", playing ? "on" : "off"); } catch { /* private mode */ }
    update();
  },
};
