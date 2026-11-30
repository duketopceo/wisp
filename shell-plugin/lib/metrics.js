.pragma library
.import "status.js" as Status

// Layout and state-to-visual maps shared by the window-free components
// (DESIGN-v2 5.3 to 5.5, 5.8). Pure data and functions, no colors: every
// color comes from service.tokens. Sizes are fixed here rather than read
// from the Omarchy Style so a component renders the same inside the shell
// and in the offscreen snapshot harness (which has no Style).

var radius = { chrome: 8, chip: 4 }
var size = {
  control: 28,          // minimum hit target
  creatureRest: 28, creatureListening: 40, creaturePill: 20, creatureBar: 14,
  cursorHeight: 22, beacon: 20, tabUnderline: 2, tick: 2, keyline: 1
}
var lineHeight = 1.35

// The one type and spacing scale. Sizes are pixels at text scale 1.
//
// It replaced the older font and spacing blocks (one-surface U4), which are
// gone; tests/test_components.py keeps them gone. Each old step moved by
// this table: type by role, so text took the larger scale; spacing to the
// nearest 4 px step, ties rounding up; glyphs to the fixed icon step, which
// text scale never changes (like a hit target).
//
//   old              new                       old              new
//   font.caption 10  fontSize("caption") 12    spacing.xs 3     space.xs 4
//   font.label 11    fontSize("label") 13      spacing.sm 4     space.xs 4
//   font.body 12     fontSize("body") 14       spacing.md 6     space.sm 8
//   font.answer 13   fontSize("answer") 15     spacing.lg 8     space.sm 8
//   font.title 14    fontSize("title") 17      spacing.xl 10    space.md 12
//   font.icon 14     scale.icon 14             spacing.xxl 12   space.md 12
//                                              spacing.huge 18  space.lg 16
//
// Text reads the host's scale as M.fontSize(step, service.textScale).
// minimum holds independent floors (checked by tests, not derived from the
// scale): body text 14, secondary text 12; a control is 32 tall in the
// settings window and Panel, 28 on the overlay and bar.
var scale = {
  font: { caption: 12, label: 13, body: 14, answer: 15, title: 17, heading: 20 },
  space: { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32, huge: 48 },
  control: { window: 32, compact: 28 },
  minimum: { body: 14, secondary: 12, control: 28, windowControl: 32 },
  icon: 14,
  // settings window controls (U3): keyboard focus ring, switch track,
  // widest number or text field, and the width below which a setting row
  // stacks its control under the label
  focusRing: 2,
  toggle: { width: 40, height: 22 },
  field: { number: 140, text: 320 },
  rowStack: 560,
  textScaleRange: { min: 1, max: 2 }
}

// Text-scale hook: the host passes the desktop text size as a
// multiplier. Anything that is not a positive number reads as 1. The result
// is clamped to 1..2: a larger system text size enlarges Wisp, a smaller one
// never takes text under the minimums above.
function textScale(value) {
  var n = Number(value)
  if (!isFinite(n) || n <= 0) return 1
  return Math.max(scale.textScaleRange.min, Math.min(scale.textScaleRange.max, n))
}

// Pixel size of a named step at a text scale. Text grows and shrinks;
// hit targets do not (see controlHeight).
function fontSize(name, ts) {
  var base = scale.font.hasOwnProperty(name) ? scale.font[name] : scale.font.body
  return Math.round(base * textScale(ts))
}

// Control height: never scaled by text size, so a larger font cannot move
// the hit target (and a smaller one cannot shrink it below the minimum).
function controlHeight(compact) {
  return compact ? scale.control.compact : scale.control.window
}

// A text control's height: the compact hit target as its floor, grown to
// hold its words plus padding when a large text scale needs the room.
function fitControl(contentHeight) {
  return Math.max(scale.control.compact, contentHeight + 2 * scale.space.xs)
}

// Width of a table column that holds every one of `texts` on one line in
// the font of `fm` (a FontMetrics), never under `floor`. It reads fm.font
// so a binding that calls it measures again when the font family, size or
// text scale changes (advanceWidth is a method, which a binding cannot
// track).
function widest(fm, texts, floor) {
  var w = floor
  if (!fm || !fm.font || !(fm.height > 0)) return w
  for (var i = 0; i < texts.length; i++) w = Math.max(w, Math.ceil(fm.advanceWidth(texts[i])))
  return w
}

// Pill radius: square themes stay square.
function pillRadius(height, chromeRadius) {
  return chromeRadius === 0 ? 0 : height / 2
}

// Status-table tone (lib/status.js) -> token name.
var TONE_TOKEN = { ember: "ember", needsYou: "needsYou", fail: "fail",
  ok: "ok", muted: "inkMuted" }
function toneToken(tone) { return TONE_TOKEN.hasOwnProperty(tone) ? TONE_TOKEN[tone] : "inkMuted" }

// Status -> bar glyph name (assets/icons/src bar-*) and mark color token,
// both rows of the status table (lib/status.js).
function markIcon(status) { return Status.markIcon(status) }
function markToken(status) { return Status.markToken(status) }

// Creature energy (DESIGN-v2 5.5 table), 0 to 1; listening adds mic level.
var ENERGY = { offline: 0.05, idle: 0.25, listening: 0.6, transcribing: 0.5,
  deciding: 0.55, speaking: 0.5, acting: 0.7, awaiting_choice: 0.65,
  suggestion: 0.4, done: 0.25, error: 0.2 }
function energy(status, level) {
  var e = ENERGY.hasOwnProperty(status) ? ENERGY[status] : 0.25
  if (status === "listening") e += 0.3 * Math.max(0, Math.min(1, Number(level) || 0))
  return Math.min(1, e)
}

function creatureSize(status) {
  return status === "listening" ? size.creatureListening : size.creatureRest
}

// "1m 05s" style elapsed text from seconds; tabular, no units spelled out.
function elapsed(seconds) {
  var s = Math.max(0, Math.floor(Number(seconds) || 0))
  var m = Math.floor(s / 60)
  var r = s % 60
  if (m === 0) return s + "s"
  return m + "m " + (r < 10 ? "0" : "") + r + "s"
}
