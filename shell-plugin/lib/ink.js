.pragma library


var WOBBLE_PX = 1.4        
var BASE_WIDTH = 3         
var MIN_WIDTH = 1          
var DEFAULT_REVEAL_MS = 300
var REVEAL_FRACTION = 0.6  
var REVEAL_MIN_MS = 250
var REVEAL_MAX_MS = 1800
var DASH_PX = 14
var GAP_PX = 8
var CURVE_BOW = 0.22       
var REGION_ALPHA = 0.10    
var HANDLE_INNER = 0.5     
var LIGHT_BELOW = 0.179    


function seedOf(d) {
  if (typeof d.seed === "number" && isFinite(d.seed) && d.seed >= 0) return d.seed >>> 0
  var s = String(d.kind)
  var keys = ["x", "y", "r", "w", "h", "x1", "y1", "x2", "y2"]
  for (var i = 0; i < keys.length; i++) s += "|" + Math.round(Number(d[keys[i]]) || 0)
  var h = 2166136261
  for (var j = 0; j < s.length; j++) {
    h ^= s.charCodeAt(j)
    h = Math.imul(h, 16777619)
  }
  return h >>> 0
}

function rng(seed) {
  var a = seed >>> 0
  return function () {
    a = (a + 0x6D2B79F5) >>> 0
    var t = a
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}


function lerp(a, b, t) { return a + (b - a) * t }


function wander(rand, n, amp) {
  var out = [], v = 0, target = (rand() - 0.5) * 2 * amp
  for (var i = 0; i < n; i++) {
    if (i % 6 === 0) target = (rand() - 0.5) * 2 * amp
    v += (target - v) * 0.35
    out.push(v)
  }
  return out
}

function ringStroke(d, rand) {
  var n = 64
  var wob = wander(rand, n + 1, Math.min(WOBBLE_PX, d.r * 0.08))
  var a0 = rand() * Math.PI * 2
  var turns = 1.07 + rand() * 0.05          
  var grow = (rand() - 0.5) * 0.06
  var out = []
  for (var i = 0; i <= n; i++) {
    var t = i / n
    var a = a0 + t * turns * Math.PI * 2
    var rr = d.r * (1 + grow * t) + wob[i]
    out.push({ x: d.x + Math.cos(a) * rr, y: d.y + Math.sin(a) * rr })
  }
  return out
}

function line(x1, y1, x2, y2, rand, bend) {
  var dx = x2 - x1, dy = y2 - y1
  var len = Math.max(Math.sqrt(dx * dx + dy * dy), 1)
  var nx = -dy / len, ny = dx / len
  var n = Math.max(6, Math.min(40, Math.ceil(len / 10)))
  var wob = wander(rand, n + 1, WOBBLE_PX)
  var out = []
  for (var i = 0; i <= n; i++) {
    var t = i / n
    var off = Math.sin(t * Math.PI) * bend + wob[i] * Math.pow(Math.sin(t * Math.PI), 0.5)
    out.push({ x: lerp(x1, x2, t) + nx * off, y: lerp(y1, y2, t) + ny * off })
  }
  return out
}

function arrowStrokes(d, rand, curved) {
  var dx = d.x2 - d.x1, dy = d.y2 - d.y1
  var len = Math.sqrt(dx * dx + dy * dy)
  
  var bend = curved ? len * CURVE_BOW : (rand() - 0.5) * Math.min(len * 0.08, 14)
  var shaft = line(d.x1, d.y1, d.x2, d.y2, rand, bend)
  var tip = shaft[shaft.length - 1]
  var ang = Math.atan2(tip.y - shaft[shaft.length - 4 < 0 ? 0 : shaft.length - 4].y,
                       tip.x - shaft[shaft.length - 4 < 0 ? 0 : shaft.length - 4].x)
  var head = Math.min(14, Math.max(6, len * 0.35))
  var strokes = [shaft]
  var sides = [-1, 1]
  for (var i = 0; i < sides.length; i++) {
    var back = ang + Math.PI + sides[i] * (Math.PI / 6 + (rand() - 0.5) * 0.12)
    var hl = head * (0.9 + rand() * 0.2)
    strokes.push([{ x: tip.x, y: tip.y },
      { x: tip.x + Math.cos(back) * hl, y: tip.y + Math.sin(back) * hl }])
  }
  return strokes
}


var MAX_DASHES = 360
function dashed(poly) {
  var total = pathLength(poly)
  if (!isFinite(total)) return []
  var scale = Math.max(1, total / (MAX_DASHES * (DASH_PX + GAP_PX)))
  var dashPx = DASH_PX * scale, gapPx = GAP_PX * scale
  var out = [], cur = [], on = true, left = dashPx
  for (var i = 1; i < poly.length; i++) {
    var a = poly[i - 1], b = poly[i]
    var seg = Math.sqrt((b.x - a.x) * (b.x - a.x) + (b.y - a.y) * (b.y - a.y))
    var at = 0
    if (on && cur.length === 0) cur.push({ x: a.x, y: a.y })
    while (seg - at > left) {
      at += left
      var t = at / seg
      var p = { x: lerp(a.x, b.x, t), y: lerp(a.y, b.y, t) }
      if (on) { cur.push(p); out.push(cur); cur = [] ; on = false; left = gapPx }
      else { cur = [p]; on = true; left = dashPx }
    }
    left -= seg - at
    if (on) cur.push({ x: b.x, y: b.y })
  }
  if (on && cur.length > 1) out.push(cur)
  return out
}

function framePath(d, rand) {
  var x = d.x, y = d.y, w = d.w, h = d.h
  var corners = [[x, y], [x + w, y], [x + w, y + h], [x, y + h], [x, y]]
  var path = []
  for (var i = 0; i < 4; i++) {
    var seg = line(corners[i][0], corners[i][1], corners[i + 1][0], corners[i + 1][1], rand, 0)
    path = path.concat(i === 0 ? seg : seg.slice(1))
  }
  return path
}

function frameStrokes(d, rand) { return dashed(framePath(d, rand)) }


function widths(n, base) {
  var b = base === undefined ? BASE_WIDTH : base
  var out = []
  for (var i = 0; i < n; i++) {
    var t = n > 1 ? i / (n - 1) : 1
    var k = Math.min(1, t / 0.15, (1 - t) / 0.25 + 0.25)
    out.push(MIN_WIDTH + (b - MIN_WIDTH) * Math.max(0, Math.min(1, k)))
  }
  return out
}


function strokesFor(d) {
  var rand = rng(seedOf(d))
  var raw = [], fill = null
  if (d.kind === "ring") raw = [ringStroke(d, rand)]
  else if (d.kind === "arrow") raw = arrowStrokes(d, rand)
  else if (d.kind === "hl") { raw = frameStrokes(d, rand); fill = { x: d.x, y: d.y, w: d.w, h: d.h } }
  else if (d.kind === "dring") raw = dashed(ringStroke(d, rand))
  else if (d.kind === "curve") raw = arrowStrokes(d, rand, true)
  else if (d.kind === "region") {
    
    raw = [framePath(d, rand)]
    fill = { x: d.x, y: d.y, w: d.w, h: d.h, alpha: REGION_ALPHA }
  } else if (d.kind === "handle") {
    
    raw = [ringStroke(d, rand), ringStroke({ x: d.x, y: d.y, r: d.r * HANDLE_INNER }, rand)]
  }
  var strokes = []
  for (var i = 0; i < raw.length; i++) {
    var w = widths(raw[i].length)
    var s = []
    for (var j = 0; j < raw[i].length; j++) s.push({ x: raw[i][j].x, y: raw[i][j].y, w: w[j] })
    strokes.push(s)
  }
  return { strokes: strokes, fill: fill }
}


function bounds(ink, pad) {
  var x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity
  function add(x, y) {
    if (x < x0) x0 = x
    if (y < y0) y0 = y
    if (x > x1) x1 = x
    if (y > y1) y1 = y
  }
  for (var i = 0; i < ink.strokes.length; i++) {
    for (var j = 0; j < ink.strokes[i].length; j++) add(ink.strokes[i][j].x, ink.strokes[i][j].y)
  }
  if (ink.fill) { add(ink.fill.x, ink.fill.y); add(ink.fill.x + ink.fill.w, ink.fill.y + ink.fill.h) }
  if (x0 === Infinity) return { x: 0, y: 0, w: 0, h: 0 }
  return { x: x0 - pad, y: y0 - pad, w: x1 - x0 + 2 * pad, h: y1 - y0 + 2 * pad }
}

function pathLength(poly) {
  var n = 0
  for (var i = 1; i < poly.length; i++) {
    n += Math.sqrt((poly[i].x - poly[i - 1].x) * (poly[i].x - poly[i - 1].x)
      + (poly[i].y - poly[i - 1].y) * (poly[i].y - poly[i - 1].y))
  }
  return n
}


function partial(poly, p) {
  if (p >= 1) return poly
  if (p <= 0 || poly.length < 2) return poly.slice(0, 1)
  var want = pathLength(poly) * p, out = [poly[0]], run = 0
  for (var i = 1; i < poly.length; i++) {
    var a = poly[i - 1], b = poly[i]
    var seg = Math.sqrt((b.x - a.x) * (b.x - a.x) + (b.y - a.y) * (b.y - a.y))
    if (run + seg >= want) {
      var t = seg > 0 ? (want - run) / seg : 0
      out.push({ x: lerp(a.x, b.x, t), y: lerp(a.y, b.y, t), w: lerp(a.w, b.w, t) })
      return out
    }
    out.push(b)
    run += seg
  }
  return out
}


function revealMs(sentenceMs) {
  var s = Number(sentenceMs)
  if (!isFinite(s) || s <= 0) return DEFAULT_REVEAL_MS
  return Math.round(Math.max(REVEAL_MIN_MS, Math.min(REVEAL_MAX_MS, s * REVEAL_FRACTION)))
}


function animates(mode) { return mode === "full" }


function progress(startMs, ms, nowMs, mode) {
  if (!animates(mode)) return 1
  if (nowMs < startMs) return 0
  var d = ms > 0 ? ms : DEFAULT_REVEAL_MS
  var t = Math.min(1, (nowMs - startMs) / d)
  return 1 - Math.pow(1 - t, 3)
}


function finishNow(count) {
  var out = []
  for (var i = 0; i < count; i++) out.push(1)
  return out
}


function channel(v) {
  var c = Math.max(0, Math.min(255, v)) / 255
  return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4)
}


function luminance(r, g, b) {
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)
}


function tone(lum) { return lum < LIGHT_BELOW ? "dark" : "light" }


function textOn(lum) { return lum < LIGHT_BELOW ? "light" : "dark" }
