.pragma library


function isObj(x) { return x !== null && typeof x === "object" && !Array.isArray(x) }
function pad2(n) { return (n < 10 ? "0" : "") + n }


function clock(ts) {
  var n = Number(ts)
  if (!isFinite(n) || n <= 0) return ""
  var d = new Date(n * 1000)
  return pad2(d.getHours()) + ":" + pad2(d.getMinutes()) + ":" + pad2(d.getSeconds())
}

var DECISION_TONE = { allow: "ok", dry_run: "muted", cancelled: "needsYou", deny: "fail" }
function decisionTone(d) { return DECISION_TONE.hasOwnProperty(d) ? DECISION_TONE[d] : "muted" }


function auditRows(text, limit) {
  var max = limit > 0 ? limit : 50
  var lines = String(text || "").split("\n")
  var out = []
  for (var i = lines.length - 1; i >= 0 && out.length < max; i--) {
    var l = lines[i].replace(/^\s+|\s+$/g, "")
    if (!l) continue
    var r
    try { r = JSON.parse(l) } catch (e) { continue }
    if (!isObj(r) || typeof r.tool !== "string") continue
    out.push({
      time: clock(r.ts), tool: r.tool, app: typeof r.app === "string" ? r.app : "",
      decision: typeof r.decision === "string" ? r.decision : "",
      result: typeof r.result === "string" ? r.result : "",
      ms: Number(r.ms) >= 0 ? Math.round(Number(r.ms)) : 0,
      dryRun: r.dry_run === true
    })
  }
  return out
}

var MODS = [[64, "SUPER"], [4, "CTRL"], [8, "ALT"], [1, "SHIFT"]]


function chord(mask, key) {
  var m = Number(mask) || 0
  var parts = []
  for (var i = 0; i < MODS.length; i++) if (m & MODS[i][0]) parts.push(MODS[i][1])
  if (key) parts.push(String(key))
  return parts.join("+")
}


function bindsView(data) {
  var d = isObj(data) ? data : {}
  var hk = isObj(d.hotkey) ? d.hotkey : {}
  var out = { hotkey: hk.chord ? String(hk.chord) : "", hyprland: d.hyprland === true,
    global: [], submaps: [], hasSubmap: false }
  var list = d.binds && typeof d.binds.length === "number" ? d.binds : []
  for (var i = 0; i < list.length; i++) {
    var b = list[i]
    if (!isObj(b)) continue
    var row = { chord: chord(b.modmask, b.key), arg: String(b.arg || ""), submap: String(b.submap || "") }
    if (row.submap !== "") out.submaps.push(row)
    else out.global.push(row)
  }
  out.hasSubmap = out.submaps.length > 0
  return out
}


function spendModels(models) {
  var out = []
  var list = models && typeof models.length === "number" ? models : []
  for (var i = 0; i < list.length; i++) {
    var m = list[i]
    if (!isObj(m)) continue
    var n = Number(m.usd)
    out.push({ model: String(m.model || ""), calls: Number(m.calls) || 0,
      usd: isFinite(n) ? "$" + n.toFixed(2) : "",
      tokens: (Number(m["in"]) || 0) + "/" + (Number(m.out) || 0) })
  }
  return out
}


var TONE_KEY = { ok: "ok", fail: "fail", needsYou: "needsYou", muted: "inkMuted" }


function pageState(heard, offline, stale, error) {
  if (!heard) return "loading"
  if (error) return "error"
  if (offline) return "offline"
  if (stale) return "stale"
  return "ready"
}
function showsContent(state) { return state !== "loading" && state !== "error" }

function _jsonLines(text) {
  var out = []
  var lines = String(text || "").split("\n")
  for (var i = 0; i < lines.length; i++) {
    var l = lines[i].trim()
    if (!l) continue
    try { out.push(JSON.parse(l)) } catch (e) {}
  }
  return out
}


function turnRows(text, limit) {
  var n = limit || 30
  var lines = String(text || "").split("\n")
  var rows = []
  for (var i = lines.length - 1; i >= 0 && rows.length < n; i--) {
    var l = lines[i].trim()
    if (!l) continue
    try {
      var d = JSON.parse(l)
      if (isObj(d)) rows.push(d)
    } catch (e) {}
  }
  return rows.map(function (d) {
    var route = isObj(d.answers) && isObj(d.answers.route) ? d.answers.route.choice : ""
    var ms = isObj(d.timing_ms) ? Number(d.timing_ms.act_ms) || 0 : 0
    return { time: String(d.ts || "").slice(11, 19), route: String(route || ""), ms: ms,
             you: String(d.transcript || ""), wisp: String(d.reply || d.result || "") }
  })
}


function correctionLines(text, limit) {
  var lines = String(text || "").split("\n").filter(function (l) { return l.trim() !== "" })
  return lines.slice(-(limit || 6)).reverse()
}


function openSuggestions(text) {
  var latest = {}
  var order = []
  var recs = _jsonLines(text)
  for (var i = 0; i < recs.length; i++) {
    var r = recs[i]
    if (!isObj(r) || !r.key) continue
    if (!latest.hasOwnProperty(r.key)) { latest[r.key] = {}; order.push(r.key) }
    for (var k in r) latest[r.key][k] = r[k]
  }
  return order.filter(function (k) { return latest[k].status === "new" })
    .map(function (k) { return latest[k] }).reverse()
}


function taskOf(t) {
  if (t === null || t === undefined) return { status: "", task: "" }
  return typeof t === "string" ? { status: t, task: "" } : t
}


function taskHintKey(t) {
  if (t.status === "interrupted") return "ui.tasks.interrupted"
  if (t.waiting) return "ui.tasks.waiting"
  return ""
}


function bindsRead(code, text) {
  if (code !== 0) return { data: null, error: "exit" }
  try {
    var doc = JSON.parse(text)
    return { data: isObj(doc) ? doc.data : null, error: "" }
  } catch (e) {
    return { data: null, error: "parse" }
  }
}


function utf8Base64(text, btoa) {
  var s = String(text || "")
  var bytes = ""
  for (var i = 0; i < s.length; i++) {
    var c = s.charCodeAt(i)
    if (c >= 0xd800 && c <= 0xdfff) {
      
      
      var d = i + 1 < s.length ? s.charCodeAt(i + 1) : 0
      if (c <= 0xdbff && d >= 0xdc00 && d <= 0xdfff) {
        c = 0x10000 + ((c - 0xd800) << 10) + (d - 0xdc00)
        i++
      } else {
        c = 0xfffd
      }
    }
    if (c < 0x80) bytes += String.fromCharCode(c)
    else if (c < 0x800) bytes += String.fromCharCode(0xc0 | (c >> 6), 0x80 | (c & 63))
    else if (c < 0x10000) bytes += String.fromCharCode(0xe0 | (c >> 12), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63))
    else bytes += String.fromCharCode(0xf0 | (c >> 18), 0x80 | ((c >> 12) & 63),
                                      0x80 | ((c >> 6) & 63), 0x80 | (c & 63))
  }
  return btoa(bytes)
}
