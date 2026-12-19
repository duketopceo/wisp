.pragma library


var TICK_MS = 250

var PAUSE_CAP_S = 30

function num(x) { var n = Number(x); return isFinite(n) ? n : 0 }


function view(card, nowMs, ui) {
  var none = { show: false, paused: false, remaining: 0, seconds: 0,
    elapsed: 0, name: "", prompt: "", word: "" }
  if (!card || card.kind !== "confirm") return none
  if (String(card.detail || "") !== "") return none
  if (card.middle && card.middle.length > 0) return none
  var total = num(card.timeoutS)
  var deadline = num(card.deadlineTs)
  if (total <= 0 || deadline <= 0) return none
  var paused = card.paused === true
  var remaining = paused ? num(card.remainingS) : deadline - num(nowMs) / 1000
  remaining = Math.max(0, Math.min(total, remaining))
  var secs = Math.ceil(remaining)
  var key = paused ? "ui.confirm.a11y.paused"
    : (secs === 1 ? "ui.confirm.a11y.one" : "ui.confirm.a11y")
  var prompt = String(card.prompt || "")
  return { show: true, paused: paused, remaining: remaining, seconds: secs,
    elapsed: Math.max(0, Math.min(1, 1 - remaining / total)),
    name: ui(key).replace("{prompt}", prompt).replace("{n}", String(secs)),
    prompt: prompt,
    word: paused ? ui("ui.confirm.paused") : secs + "s" }
}
