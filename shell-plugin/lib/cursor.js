.pragma library


function ghostView(target, guideMode, arrived, clickLabel, unsureLabel) {
  if (!target) return { visible: false, state: "parked", x: 0, y: 0, label: "", unsure: false }
  var state
  if (target.phase === "click") state = "clicking"
  else if (target.phase === "done") state = "returning"
  else state = (guideMode || arrived) ? "parked" : "traveling"
  var unsure = target.confidence < 0.5
  var label = target.label !== "" ? (clickLabel + " " + target.label) : ""
  if (unsure && label === "") label = unsureLabel
  return { visible: true, state: state, x: target.x, y: target.y, label: label, unsure: unsure }
}


function beacons(points, max) {
  var out = []
  var list = Array.isArray(points) ? points : []
  for (var i = 0; i < list.length; i++) {
    var p = list[i]
    if (!p || typeof p !== "object" || typeof p.x !== "number" || typeof p.y !== "number"
        || !isFinite(p.x) || !isFinite(p.y)) continue
    var s = Number(p.step)
    out.push({ x: p.x, y: p.y, label: typeof p.label === "string" ? p.label : "",
      index: isFinite(s) && s >= 1 ? Math.floor(s) : out.length + 1 })
  }
  return out.slice(0, max === undefined ? 8 : max)
}


function beaconSync(prev, next) {
  var same = next.length >= prev.length
  for (var i = 0; same && i < prev.length; i++) {
    same = prev[i].x === next[i].x && prev[i].y === next[i].y
      && prev[i].label === next[i].label && prev[i].index === next[i].index
  }
  if (!same) return { kind: "reset", from: 0 }
  if (next.length === prev.length) return { kind: "none", from: next.length }
  return { kind: "append", from: prev.length }
}


var DRAW_COORD_MAX = 32768
var DRAW_CANVAS_MAX = 4096
var DRAW_PAD = 12          
var DRAW_RING_MAX = Math.floor((DRAW_CANVAS_MAX / 2 - DRAW_PAD - 2) / 1.04)
var DRAW_SIDE_MAX = DRAW_CANVAS_MAX - 2 * DRAW_PAD - 4

function coord(v) { return Math.max(-DRAW_COORD_MAX, Math.min(DRAW_COORD_MAX, v)) }


var DRAW_ARROW_MAX = DRAW_CANVAS_MAX - 2 * DRAW_PAD - 2 * 14 - 16
function fitArrow(r, bow) {
  var dx = r.x2 - r.x1, dy = r.y2 - r.y1
  var len = Math.sqrt(dx * dx + dy * dy)
  var span = Math.max(Math.abs(dx), Math.abs(dy)) + bow * len
  if (span <= DRAW_ARROW_MAX) return
  var k = DRAW_ARROW_MAX / span
  r.x1 = r.x2 - dx * k
  r.y1 = r.y2 - dy * k
}


function drawings(list, max) {
  var out = []
  var src = Array.isArray(list) ? list : []
  function nums(o, keys) {
    for (var i = 0; i < keys.length; i++) {
      if (typeof o[keys[i]] !== "number" || !isFinite(o[keys[i]])) return false
    }
    return true
  }
  for (var i = 0; i < src.length; i++) {
    var d = src[i]
    if (!d || typeof d !== "object") continue
    var r = { kind: d.kind, x: 0, y: 0, r: 0, w: 0, h: 0, x1: 0, y1: 0, x2: 0, y2: 0,
      ms: (typeof d.ms === "number" && isFinite(d.ms) && d.ms > 0) ? d.ms : 0,
      tone: (d.tone === "light" || d.tone === "dark") ? d.tone : "", pulse: d.pulse === true,
      
      seed: (typeof d.seed === "number" && isFinite(d.seed) && d.seed >= 0) ? d.seed : -1 }
    if ((d.kind === "ring" || d.kind === "dring" || d.kind === "handle") && nums(d, ["x", "y", "r"]) && d.r > 0) {
      r.x = coord(d.x); r.y = coord(d.y); r.r = Math.min(d.r, DRAW_RING_MAX)
    } else if ((d.kind === "hl" || d.kind === "region") && nums(d, ["x", "y", "w", "h"]) && d.w > 0 && d.h > 0) {
      r.x = coord(d.x); r.y = coord(d.y)
      r.w = Math.min(d.w, DRAW_SIDE_MAX); r.h = Math.min(d.h, DRAW_SIDE_MAX)
    } else if ((d.kind === "arrow" || d.kind === "curve") && nums(d, ["x1", "y1", "x2", "y2"])) {
      r.x1 = coord(d.x1); r.y1 = coord(d.y1); r.x2 = coord(d.x2); r.y2 = coord(d.y2)
      fitArrow(r, d.kind === "curve" ? 0.22 : 0)
    } else continue
    out.push(r)
  }
  return out.slice(0, max === undefined ? 16 : max)
}


function drawSync(prev, next) {
  var keys = ["kind", "x", "y", "r", "w", "h", "x1", "y1", "x2", "y2", "ms", "tone", "pulse"]
  var same = next.length >= prev.length
  for (var i = 0; same && i < prev.length; i++) {
    for (var k = 0; same && k < keys.length; k++) same = prev[i][keys[k]] === next[i][keys[k]]
  }
  if (!same) return { kind: "reset", from: 0 }
  if (next.length === prev.length) return { kind: "none", from: next.length }
  return { kind: "append", from: prev.length }
}


var DRAW_STROKE = 3
var DRAW_HL_STROKE = 2
var DRAW_HEAD = 14
var DRAW_HEAD_DEG = 30
var DRAW_HL_ALPHA = 0.18
var DRAW_ON_MS = 300


var BEACON_HOLD_MS = 8000
var BEACON_LAND_MS = 280


function dwellMs(text) {
  var words = String(text || "").split(/\s+/).filter(function (w) { return w !== "" }).length
  return 9000 + 40 * words
}


var BUBBLE_COLS = 60
var BUBBLE_LINES = 12
