.pragma library
.import "cursor.js" as Cursor


var KINDS = ["click", "hover", "area", "handle", "motion", "voice-confirm"]


var PRIMITIVE = {
  "click": "ring", "hover": "dashed-ring", "area": "region",
  "handle": "handle", "motion": "arrow", "voice-confirm": "none"
}


var ENDED = ["off-target", "done"]


var RING_R = 28
var AREA_R = 84
var HANDLE_R = 7


var MOTION_SWEEP = 3

function isObj(v) { return v !== null && typeof v === "object" && !Array.isArray(v) }

function num(v, fallback) {
  var n = Number(v)
  return typeof v === "number" && isFinite(n) ? n : fallback
}


function normalize(raw) {
  if (!isObj(raw)) return null
  var kind = KINDS.indexOf(raw.kind) >= 0 ? raw.kind : "voice-confirm"
  var index = Math.max(1, Math.floor(num(raw.index, 1)))
  var total = Math.max(index, Math.floor(num(raw.total, index)))
  var to = isObj(raw.to) && typeof raw.to.x === "number" && typeof raw.to.y === "number"
    && isFinite(raw.to.x) && isFinite(raw.to.y) ? { x: raw.to.x, y: raw.to.y } : null
  return { kind: kind, radius: Math.max(0, num(raw.radius, 0)),
    index: index, total: total,
    wait: typeof raw.wait === "string" ? raw.wait : "", to: to }
}

function primitive(kind) {
  return PRIMITIVE.hasOwnProperty(kind) ? PRIMITIVE[kind] : "none"
}


function marks(t, px, py) {
  var r = t.radius > 0 ? t.radius : RING_R
  var a = t.radius > 0 ? t.radius : AREA_R
  if (t.kind === "click") return [{ kind: "ring", x: px, y: py, r: r, pulse: true }]
  if (t.kind === "hover") return [{ kind: "dring", x: px, y: py, r: r }]
  if (t.kind === "area") return [{ kind: "region", x: px - a, y: py - a, w: 2 * a, h: 2 * a }]
  if (t.kind === "handle") return [{ kind: "handle", x: px, y: py, r: HANDLE_R }]
  if (t.kind === "motion") {
    var ex = t.to ? t.to.x : px + MOTION_SWEEP * r
    var ey = t.to ? t.to.y : py
    return [{ kind: "curve", x1: px, y1: py, x2: ex, y2: ey }]
  }
  return []
}


function view(teach, points, ui) {
  var none = { visible: false, kind: "", primitive: "none", marks: [], chip: "", counter: "" }
  var t = normalize(teach)
  if (!t || ENDED.indexOf(t.wait) >= 0) return none
  var pts = Cursor.beacons(points)
  var p = pts.length > 0 ? pts[pts.length - 1] : null
  
  var chip = (t.kind === "voice-confirm" || t.wait === "voice" || t.wait === "settle")
    ? ui("ui.teach.say_continue") : ""
  return {
    visible: true, kind: t.kind, primitive: primitive(t.kind),
    marks: p ? marks(t, p.x, p.y) : [], chip: chip,
    counter: t.total > 1 ? t.index + " " + ui("ui.teach.of") + " " + t.total : ""
  }
}


function pulses(mode) { return mode === "full" }


var PULSE_MS = 900
var PULSE_COUNT = 3
var PULSE_MIN = 0.55
