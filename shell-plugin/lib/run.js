.pragma library


var BOUNDARY = { route: true, act: true }
var OPEN = { queued: true, in_flight: true, awaiting: true }
var SETTLED = { idle: true, done: true, error: true, offline: true }


var STEPLIKE = { route: true, act: true, tool: true, question: true,
  confirm: true, handoff: true, clarify: true }


var PROMPT = { confirm: true, handoff: true, question: true,
  clarify: true, choice: true, suggestion: true }

function empty() {
  return { present: false, active: false, intent: "", key: "",
    steps: 0, stepAt: 0, current: "", outcome: "", durationS: 0,
    mutations: 0, undoRefs: [], question: null }
}

function s(x) { return typeof x === "string" ? x : "" }

function ms(at) {
  var t = Date.parse(String(at === undefined || at === null ? "" : at))
  return isFinite(t) ? t : -1
}

function join(label, target) {
  label = s(label); target = s(target)
  return target !== "" ? label + " " + target : label
}


function card(actions, status, promptId, stale, intent, nowMs) {
  var list = Array.isArray(actions) ? actions : []
  var bi = -1
  for (var i = list.length - 1; i >= 0; i--) {
    if (BOUNDARY[list[i] && list[i].kind]) { bi = i; break }
  }
  var start = bi < 0 ? 0 : bi
  var boundary = bi < 0 ? null : list[bi]
  var settled = stale === true || SETTLED[String(status)] === true
  var open = false, steps = 0, resolved = 0, current = ""
  var failed = false, cancelled = false, steplike = false
  var mutations = 0, undoRefs = [], question = null
  var firstMs = -1, lastMs = -1
  for (i = start; i < list.length; i++) {
    var a = list[i] || {}
    var st = a.status
    if (OPEN[st]) {
      if (settled) st = "cancelled"
      else open = true
    }
    if (STEPLIKE[a.kind]) steplike = true
    if (i > start || bi < 0) {
      if (a.kind === "tool") {
        steps += 1
        if (!OPEN[st]) resolved += 1
      }
      if (st === "in_flight" && !PROMPT[a.kind])
        current = join(a.label, a.target)
      
      
      if (a.kind === "tool" && st === "done"
          && a.undoRef !== undefined && a.undoRef !== null) {
        mutations += 1
        if (undoRefs.indexOf(a.undoRef) < 0)
          undoRefs.push(a.undoRef)
      }
      if (a.kind === "question" && a.status === "awaiting" && !settled
          && a.promptId && a.promptId === promptId)
        question = { promptId: a.promptId, text: s(a.label),
                     options: a.options || [] }
    }
    if (st === "failed") failed = true
    if (st === "cancelled") cancelled = true
    var t = ms(a.at)
    if (t >= 0) { if (firstMs < 0) firstMs = t; lastMs = t }
  }
  
  
  var actBoundary = boundary !== null
    && (boundary.kind === "act" || s(boundary.label) === "act")
  var present = boundary !== null
    ? actBoundary || steps > 0 || question !== null
    : steplike
  if (!present) return empty()
  var text = ""
  if (boundary) {
    if (boundary.kind === "act") {
      text = s(boundary.label).replace(/^run:\s*/, "") || s(boundary.target)
    } else {
      text = s(boundary.target) || s(intent)
        || s(boundary.label)
    }
  } else {
    text = s(intent)
  }
  var outcome = ""
  if (!open) {
    var bs = boundary ? s(boundary.status) : ""
    if (OPEN[bs]) bs = "cancelled"   
    outcome = (bs === "done" || bs === "failed" || bs === "cancelled") ? bs
      : (failed ? "failed" : (cancelled ? "cancelled" : "done"))
  }
  var span = lastMs >= 0 && firstMs >= 0 ? lastMs - firstMs : 0
  if (open && firstMs >= 0 && isFinite(Number(nowMs)))
    span = Math.max(span, Number(nowMs) - firstMs)
  return {
    present: true, active: open, intent: text,
    key: boundary ? s(boundary.id)
      : (list.length > 0 ? s(list[list.length - 1].id) : ""),
    steps: steps,
    
    
    stepAt: steps > 0 ? Math.min(resolved + 1, steps) : 0,
    current: current, outcome: outcome,
    durationS: Math.max(0, Math.round(span / 1000)),
    mutations: mutations, undoRefs: undoRefs.slice(0, 2),
    question: question
  }
}
