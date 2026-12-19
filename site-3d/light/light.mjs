
import {createSim} from "../wisp/sim.mjs";
import {createGlView, TAIL_N} from "../wisp/gl.mjs";

const host = document.getElementById("light");
const canvas = document.getElementById("gl");
const stops = [...document.querySelectorAll("[data-stop]")];
const marks = stops.map(s => s.querySelector(".mark"));
const reducedQuery = matchMedia("(prefers-reduced-motion: reduce)");

const DRAW_GAP_MS = 33;        
const MARGIN = 24;             
const TIERS = [["high", 1], ["mid", 0.75], ["low", 0.5]];
const SLOW_MS = 42;            
const BREACH_FRAMES = 30;      
const SETTLE_SKIP = 8;         

let geo = {mx: [], my: [], mid: [], vw: innerWidth, vh: innerHeight, size: 400};
let sim = null, view = null, mode = "init";          
let raf = 0, awake = false, hidden = document.visibilityState === "hidden", offscreen = false;
let lastMs = 0, lastDraw = -1e9, tier = 0, ema = 0, slow = 0, skip = SETTLE_SKIP, lastTransform = "";
let activeIndex = 0;


function measure() {
  const sx = scrollX, sy = scrollY;
  const rects = marks.map(m => m.getBoundingClientRect());
  geo = {
    mx: rects.map(r => r.left + sx + 0.5),
    my: rects.map(r => r.top + sy + 0.5),
    mid: stops.map(s => { const r = s.getBoundingClientRect(); return r.top + sy + r.height / 2; }),
    vw: innerWidth, vh: innerHeight, size: host.clientWidth || 400,
  };
}

function nearestStop(docY) {                         
  let lo = 0, hi = geo.mid.length - 1;
  while (lo < hi) { const m = (lo + hi) >> 1; if (geo.mid[m] < docY) lo = m + 1; else hi = m; }
  return lo > 0 && docY - geo.mid[lo - 1] < geo.mid[lo] - docY ? lo - 1 : lo;
}

const clampX = x => Math.min(Math.max(x, MARGIN), geo.vw - MARGIN);
const clampY = y => Math.min(Math.max(y, MARGIN), geo.vh - MARGIN);

function liveTarget() {                              
  const sy = scrollY;
  activeIndex = nearestStop(sy + geo.vh / 2);
  return [clampX(geo.mx[activeIndex]), clampY(geo.my[activeIndex] - sy)];
}

function stopTarget(i) {                             
  return [clampX(geo.mx[i]), clampY(geo.my[i] - (geo.mid[i] - geo.vh / 2))];
}

function place(x, y) {
  const d = devicePixelRatio || 1;
  const t = `translate3d(${(Math.round(x * d) / d).toFixed(3)}px,${(Math.round(y * d) / d).toFixed(3)}px,0)`;
  if (t !== lastTransform) { host.style.transform = t; lastTransform = t; }
}


let cssStop = -1;
function placeCss() {
  const i = nearestStop(scrollY + geo.vh / 2);
  if (i === cssStop) return;                          
  cssStop = i;
  const [x, y] = stopTarget(i);
  place(x, y);
}

function toCss(reason) {
  if (mode === "css") return;
  const keep = lastTransform;
  const atRest = sim?.settled;
  stopLoop();
  mode = "css";
  view?.dispose(); view = null; sim = null;
  canvas.remove();
  host.dataset.renderer = "static";
  host.dataset.rendering = "paused";
  host.dataset.tier = "css";
  host.dataset.reason = reason;
  host.style.transform = keep;                        
  
  cssStop = keep && atRest ? nearestStop(scrollY + geo.vh / 2) : -1;
  placeCss();
  host.dataset.rendered = "true";
}


function stopLoop() {
  if (raf) cancelAnimationFrame(raf);
  raf = 0; awake = false;
  if (host.dataset.renderer === "webgl") host.dataset.rendering = "paused";
}

function wake() {
  if (mode !== "gl" || awake || hidden) return;
  awake = true; skip = SETTLE_SKIP; lastMs = 0;
  host.dataset.rendering = "running";
  raf = requestAnimationFrame(tick);
}

function budget(dt) {
  if (skip > 0) { skip--; return; }
  ema += (dt - ema) * 0.1;
  slow = ema > SLOW_MS ? slow + 1 : 0;
  if (slow < BREACH_FRAMES) return;
  slow = 0; ema = 0; skip = SETTLE_SKIP;
  if (tier < TIERS.length - 1) {                      
    tier++;
    host.dataset.tier = TIERS[tier][0];
    view.resize(geo.size, devicePixelRatio, TIERS[tier][1]);
  } else toCss("budget");
}

function tick(ms) {
  raf = 0;
  if (mode !== "gl" || hidden) { awake = false; return; }
  try {
    const first = lastMs === 0;
    const dt = first ? 1 / 60 : (ms - lastMs) / 1000;
    if (!first) budget(ms - lastMs);
    lastMs = ms;
    if (mode !== "gl") return;                       
    const [tx, ty] = liveTarget();
    sim.setTarget(tx, ty);
    const s = sim.step(dt);
    place(s.x, s.y);
    const rest = sim.settled;
    
    if (!offscreen && (rest || ms - lastDraw >= DRAW_GAP_MS)) { view.draw(s, ms / 1000); lastDraw = ms; }
    if (rest) { awake = false; host.dataset.rendering = "paused"; return; }   
    raf = requestAnimationFrame(tick);
  } catch { toCss("draw-failed"); }
}


function refresh() {
  measure();
  if (mode === "css") { cssStop = -1; placeCss(); return; }
  if (view) view.resize(geo.size, devicePixelRatio, TIERS[tier][1]);
  skip = SETTLE_SKIP;
  wake();
}

function syncBreath() { host.dataset.breath = hidden || offscreen ? "paused" : "running"; }

function onVisibility() {
  hidden = document.visibilityState === "hidden";
  syncBreath();
  if (hidden) stopLoop(); else wake();
}

function start() {
  measure();
  if (reducedQuery.matches) { toCss("reduced-motion"); return; }
  view = createGlView(canvas, {onLost: () => toCss("context-lost")});
  if (!view) { toCss("no-webgl"); return; }
  const [x, y] = liveTarget();
  sim = createSim({x, y, tailN: TAIL_N});
  mode = "gl";
  place(x, y);
  try {
    view.resize(geo.size, devicePixelRatio, TIERS[0][1]);
    view.draw(sim.state, 0);
  } catch { toCss("draw-failed"); return; }
  host.dataset.renderer = "webgl";
  host.dataset.rendering = "paused";
  host.dataset.tier = TIERS[0][0];
  host.dataset.rendered = "true";
}

start();
addEventListener("scroll", () => { if (mode === "gl") wake(); else placeCss(); }, {passive: true});
addEventListener("resize", refresh);
addEventListener("orientationchange", refresh);
document.addEventListener("visibilitychange", onVisibility);
document.fonts?.ready.then(refresh);
if (typeof ResizeObserver === "function") new ResizeObserver(refresh).observe(document.body);
if (typeof IntersectionObserver === "function") {
  new IntersectionObserver(entries => {
    offscreen = !entries[entries.length - 1].isIntersecting;
    syncBreath();
    if (!offscreen) wake();                             
  }).observe(host);
}
reducedQuery.addEventListener?.("change", () => { if (reducedQuery.matches) toCss("reduced-motion"); });
