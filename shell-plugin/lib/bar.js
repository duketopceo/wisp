.pragma library
.import "status.js" as Status


var LEFT = 1, RIGHT = 2, MIDDLE = 4


function actionFor(button, offline) {
  if (button === LEFT) return offline ? "start" : "talk"
  if (button === MIDDLE) return "stop"
  if (button === RIGHT) return "panel"
  return ""
}

var MAX_ROWS = 6

function isObj(x) { return x !== null && typeof x === "object" && !Array.isArray(x) }


function healthRows(health) {
  var down = [], up = []
  if (!isObj(health)) return []
  var names = Object.keys(health).sort()
  for (var i = 0; i < names.length; i++) {
    var e = health[names[i]]
    if (!isObj(e) || e.ok === undefined || e.ok === null) continue
    var row = { name: names[i], ok: !!e.ok,
      code: typeof e.code === "string" ? e.code : "" }
    if (row.ok) up.push(row); else down.push(row)
  }
  return down.concat(up)
}

function money(x) {
  var n = Number(x)
  if (!isFinite(n) || n < 0) return ""
  return "$" + n.toFixed(2)
}


function spendLine(spend, ui) {
  if (!isObj(spend)) return ""
  var today = money(spend.today_usd)
  if (today === "") return ""
  var line = ui("ui.bar.spend") + " " + today
  var n = Number(spend.turns_today)
  if (spend.turns_today !== undefined && spend.turns_today !== null && isFinite(n) && n >= 0) {
    n = Math.floor(n)
    line += " \u00b7 " + n + " " + ui(n === 1 ? "ui.bar.turn" : "ui.bar.turns")
  }
  return line
}


function tooltipLines(view, o) {
  var ui = o.ui
  var lines = ["wisp: " + o.word]
  if (o.notice) lines.push(o.notice)
  if (o.hint && !o.offline) lines.push(o.hint)
  if (!o.offline) {
    var rows = healthRows(view.health)
    var shown = Math.min(rows.length, MAX_ROWS)
    for (var i = 0; i < shown; i++) {
      var r = rows[i]
      lines.push(r.name + " " + (r.ok ? ui("ui.bar.ok")
        : ui("ui.bar.down") + (r.code ? " (" + r.code + ")" : "")))
    }
    if (rows.length > shown) lines.push("+" + (rows.length - shown) + " " + ui("ui.more"))
    var sp = spendLine(view.raw ? view.raw.spend : null, ui)
    if (sp) lines.push(sp)
    if (o.voice) lines.push(ui("ui.bar.voice") + " " + o.voice)
  }
  lines.push(ui(o.offline ? "ui.bar.hint.offline" : "ui.bar.hint"))
  return lines
}


function micOpen(mic, offline) { return mic === "open" && !offline }

function dimmed(offline, stale) { return !!offline || !!stale }


function badge(status, hasSuggestion) {
  return status === "suggestion" || !!hasSuggestion
}


var WINDOW_MS = 8000


var LIVE = { listening: true, transcribing: true, deciding: true,
  acting: true, speaking: true, awaiting_choice: true }


function windowAction(prevStatus, status, prevTurn, turn, offline, rateable, errorCode) {
  if (offline || status !== "done" || errorCode === "cancelled") return "close"
  if (prevStatus !== "done" && LIVE[prevStatus] === true && rateable) return "open"
  if (turn !== prevTurn) return "close"
  return "keep"
}

var HIDDEN = { kind: "idle", visible: false, glyph: "", token: "ink",
  wordToken: "ink", border: "keyline", wordKey: "", step: "", cause: "",
  thumbs: false, dev: false }

function view(kind, glyph, token, wordKey, extra) {
  var v = { kind: kind, visible: true, glyph: glyph, token: token,
    wordToken: "ink", border: "keyline", wordKey: wordKey, step: "",
    cause: "", thumbs: false, dev: false }
  for (var k in extra) v[k] = extra[k]
  return v
}


function pillState(o) {
  var v = _pillState(o)
  if (o.dev !== true || v.kind === "offline") return v
  var out = {}
  for (var k in v) out[k] = v[k]
  out.dev = true
  out.visible = true
  return out
}

function _pillState(o) {
  var key = Status.rowKey(o)
  if (key === "offline") {
    var off = view("offline", "", "inkMuted", "", {})
    off.visible = false
    return off
  }
  if (key === "") return HIDDEN
  var r = Status.ROWS[key], p = r.pill
  if (p === null) return HIDDEN
  if (p.when === "rated" && !(o.windowOpen === true && o.rateable === true)) return HIDDEN
  var extra = { border: p.border, wordToken: p.word_token }
  if (key === "error") extra.cause = Status.causeWord(String(o.errorCode || ""))
  if (key === "acting") {
    var run = o.run, step = ""
    if (run && Number(run.steps) > 0 && Number(run.stepAt) > 0)
      step = Math.min(Number(run.stepAt), Number(run.steps)) + "/" + Number(run.steps)
    extra.step = step
  }
  if (p.when === "rated") extra.thumbs = true
  return view(p.kind, p.glyph, p.token, r.short, extra)
}


var WAVE_WEIGHT = [0.45, 0.75, 1, 0.75, 0.45]
function waveBars(level) {
  var l = Number(level)
  if (!isFinite(l)) l = 0
  l = Math.max(0, Math.min(1, l))
  var out = []
  for (var i = 0; i < WAVE_WEIGHT.length; i++)
    out.push(3 + Math.round(9 * WAVE_WEIGHT[i] * l))
  return out
}
