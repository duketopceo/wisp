.pragma library

// Cursor target, beacon and bubble geometry (Ember U12, U13). Pure
// functions over the reducer's `cuaTarget` and `points`: nothing here
// reads the pointer, spawns a process or owns a timer. The target shows
// where a CUA click will land while the real pointer stays put; the buddy
// (lib/buddy.js) flies there.

// cua.target view for the buddy's target. `arrived` and `guideMode` pick
// parked over traveling (the label chip stays). Returns { visible:false }
// when there is no target.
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

// Beacons from state.points: [{x,y,label,step}] -> [{x,y,label,index}],
// numbered by step (or by order), at most `max`, malformed points dropped.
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

// How a beacon ListModel follows a new beacons() list: "append" the entries
// from `from` on when `next` extends `prev` (a point landed mid-answer, the
// earlier beacons keep their delegates), "reset" when it does not (a new
// turn, or an emptied list), "none" when nothing changed.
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

// Fixed safety ceilings for drawings. state.drawings carries
// compositor-global logical coordinates that DrawLayer draws untranslated,
// so the plugin cannot clip to one screen; the daemon clamps to the monitor
// layout (wisp/points.py) and these bound whatever else reaches the state
// file. DRAW_CANVAS_MAX is the largest Canvas side DrawLayer allocates; a
// ring's radius and a frame's side are capped so their ink (wobble, ring
// overshoot and the DrawLayer stroke padding included) fits inside it.
var DRAW_COORD_MAX = 32768
var DRAW_CANVAS_MAX = 4096
var DRAW_PAD = 12          // DrawLayer's Ink.bounds pad (DRAW_STROKE * 4)
var DRAW_RING_MAX = Math.floor((DRAW_CANVAS_MAX / 2 - DRAW_PAD - 2) / 1.04)
var DRAW_SIDE_MAX = DRAW_CANVAS_MAX - 2 * DRAW_PAD - 4

function coord(v) { return Math.max(-DRAW_COORD_MAX, Math.min(DRAW_COORD_MAX, v)) }

// An arrow or curve whose ink would not fit DRAW_CANVAS_MAX keeps its head
// (x2, y2: the spot it points at) and pulls its tail in along the same line.
// `bow` is the curve's bend as a share of its length (Ink.CURVE_BOW), which
// widens its box on both axes.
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

// Drawings from state.drawings: [{kind:"ring"|"arrow"|"hl", ...}] ->
// full records {kind,x,y,r,w,h,x1,y1,x2,y2,ms,tone,pulse} (unused fields 0 or "",
// so a ListModel sees one role set), at most `max` (16 = the daemon's
// per-turn cap), malformed shapes dropped. `ms` is the spoken time of the
// sentence the mark belongs to (the pen's pace, lib/ink.js), `tone` is
// "light" or "dark" for the screen under it; both optional. The teaching
// primitives (lib/teach.js) add "dring" (dashed ring), "region" (soft
// area, x/y/w/h), "handle" (small dot, x/y/r) and "curve" (arrow-shaped);
// `pulse` is true on a click ring that breathes in full motion. Coordinates,
// radii and sides are clamped to the ceilings above.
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
      // the daemon's pen seed for lib/ink.js; -1 seeds from the geometry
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

// How the draw layer's ListModel follows a new drawings() list; same
// contract as beaconSync: "append" from `from` when `next` extends `prev`
// (a sentence's shape landed, earlier shapes never replay their draw-on),
// "reset" when it does not, "none" when nothing changed.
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

// Draw-layer look (Clacky's overlay): ~3 px strokes, a 14 px arrowhead at
// 30 degrees, a highlight fill at alpha 0.18; strokes draw on over 300 ms.
var DRAW_STROKE = 3
var DRAW_HL_STROKE = 2
var DRAW_HEAD = 14
var DRAW_HEAD_DEG = 30
var DRAW_HL_ALPHA = 0.18
var DRAW_ON_MS = 300

// Beacons hold, then fade after 8 s or on the next turn.
var BEACON_HOLD_MS = 8000
var BEACON_LAND_MS = 280

// The bubble's spot is fixed (OverlayLayer: top-center under the bar) —
// no pointer-follow placement anymore.

// Bubble dwell after the answer finishes: 9 s plus 40 ms per word.
function dwellMs(text) {
  var words = String(text || "").split(/\s+/).filter(function (w) { return w !== "" }).length
  return 9000 + 40 * words
}

// Answer limits: 60 columns, 12 lines, then "more" opens the console.
var BUBBLE_COLS = 60
var BUBBLE_LINES = 12
