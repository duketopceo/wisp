.pragma library

// Countdown confirm pill (U9, R12): pure view logic. The daemon owns the
// clock: it publishes `deadline_ts` (wall-clock epoch seconds) and
// `paused`, plus `remaining_s` (frozen while paused). The pill only draws
// them, so a shell that stalls can never extend or shorten the deadline.
// Only a plain "confirm" card gets the pill; a handoff or a question keeps
// the bubble card without a countdown. So does a confirm the pill cannot
// answer in full: one with a detail to read first (approving blind is no
// approval) or an extra pick such as "always". Bubble.qml hides its own
// card exactly when this says show, so the two never both appear.

var TICK_MS = 250
// the daemon caps the total hold; the pill says so while held
var PAUSE_CAP_S = 30

function num(x) { var n = Number(x); return isFinite(n) ? n : 0 }

// card: service.confirm; nowMs: Date.now(); ui: copy lookup
// -> { show, paused, remaining, seconds, elapsed, name, prompt, word }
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
