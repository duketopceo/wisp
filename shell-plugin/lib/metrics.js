.pragma library
.import "status.js" as Status


var radius = { chrome: 8, chip: 4 }
var size = {
  control: 28,          
  creatureRest: 28, creatureListening: 40, creaturePill: 20, creatureBar: 14,
  cursorHeight: 22, beacon: 20, tabUnderline: 2, tick: 2, keyline: 1
}
var lineHeight = 1.35


var scale = {
  font: { caption: 12, label: 13, body: 14, answer: 15, title: 17, heading: 20 },
  space: { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32, huge: 48 },
  control: { window: 32, compact: 28 },
  minimum: { body: 14, secondary: 12, control: 28, windowControl: 32 },
  icon: 14,
  
  
  focusRing: 2,
  toggle: { width: 40, height: 22 },
  field: { number: 140, text: 320 },
  rowStack: 560,
  textScaleRange: { min: 1, max: 2 }
}


function textScale(value) {
  var n = Number(value)
  if (!isFinite(n) || n <= 0) return 1
  return Math.max(scale.textScaleRange.min, Math.min(scale.textScaleRange.max, n))
}


function fontSize(name, ts) {
  var base = scale.font.hasOwnProperty(name) ? scale.font[name] : scale.font.body
  return Math.round(base * textScale(ts))
}


function controlHeight(compact) {
  return compact ? scale.control.compact : scale.control.window
}


function fitControl(contentHeight) {
  return Math.max(scale.control.compact, contentHeight + 2 * scale.space.xs)
}


function widest(fm, texts, floor) {
  var w = floor
  if (!fm || !fm.font || !(fm.height > 0)) return w
  for (var i = 0; i < texts.length; i++) w = Math.max(w, Math.ceil(fm.advanceWidth(texts[i])))
  return w
}


function pillRadius(height, chromeRadius) {
  return chromeRadius === 0 ? 0 : height / 2
}


var TONE_TOKEN = { ember: "ember", needsYou: "needsYou", fail: "fail",
  ok: "ok", muted: "inkMuted" }
function toneToken(tone) { return TONE_TOKEN.hasOwnProperty(tone) ? TONE_TOKEN[tone] : "inkMuted" }


function markIcon(status) { return Status.markIcon(status) }
function markToken(status) { return Status.markToken(status) }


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


function elapsed(seconds) {
  var s = Math.max(0, Math.floor(Number(seconds) || 0))
  var m = Math.floor(s / 60)
  var r = s % 60
  if (m === 0) return s + "s"
  return m + "m " + (r < 10 ? "0" : "") + r + "s"
}
