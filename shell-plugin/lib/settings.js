.pragma library


.import "settings_schema.js" as Schema
.import "copy.js" as Copy

var FIELDS = Schema.FIELDS
var KEYS = Schema.KEYS

function field(key) { return Schema.field(key) }

var CATEGORIES = Schema.CATEGORIES


var PAGES = Schema.PAGES
var MANAGE_PAGES = Schema.MANAGE_PAGES
var STATUS_PAGES = Schema.STATUS_PAGES
var SIDEBAR = Schema.SIDEBAR
function isPage(name) { return PAGES.indexOf(name) >= 0 }


function startPage(name) { return SIDEBAR.indexOf(name) >= 0 ? name : SIDEBAR[0] }


function group(name) {
  return FIELDS.filter(function (f) { return f.group === name && f.quick })
}

function trim(s) { return Schema.trim(s) }


function validate(key, raw) { return Schema.validate(key, raw) }


function setCommand(wispd, key, raw) {
  return [wispd, "config", "set", key, trim(raw)]
}


function flatten(cfg) {
  var out = {}
  var c = cfg && cfg.data && cfg.data.config ? cfg.data.config : (cfg && cfg.config ? cfg.config : cfg)
  if (!c || typeof c !== "object") return out
  for (var s in c) {
    var sec = c[s]
    if (!sec || typeof sec !== "object" || Array.isArray(sec)) continue
    for (var k in sec) {
      var val = sec[k]
      if (typeof val === "object") continue
      out[s + "." + k] = formatValue(s + "." + k, String(val))
    }
  }
  return out
}


function errorText(stderr) {
  var lines = String(stderr || "").split("\n")
  for (var i = 0; i < lines.length; i++) {
    var m = lines[i].match(/^E_[A-Z_]+:\s*(.*)$/)
    if (m) return trim(m[1])
  }
  return trim(lines[0])
}


function formatValue(key, raw) {
  var v = trim(raw)
  var f = field(key)
  if (f === null) return v
  if (f.kind === "usd") {
    var m = v.match(/^(\d+)(?:\.(\d{1,2}))?$/)
    if (!m) return v
    return m[1] + "." + ((m[2] || "") + "00").slice(0, 2)
  }
  if (f.kind === "int") return /^[+-]?\d+$/.test(v) ? String(parseInt(v, 10)) : v
  if (f.kind === "bool") {
    var b = v.toLowerCase()
    return b === "true" || b === "false" ? b : v
  }
  return v
}


function byCategory() {
  if (_byCategory !== null) return _byCategory
  var out = {}
  for (var i = 0; i < CATEGORIES.length; i++) out[CATEGORIES[i]] = []
  for (var j = 0; j < FIELDS.length; j++) {
    var c = FIELDS[j].category
    if (!out[c]) out[c] = []
    out[c].push(FIELDS[j])
  }
  _byCategory = out
  return out
}

var _byCategory = null

function categoryFields(name) { return byCategory()[name] || [] }


function search(query) {
  var words = trim(query).toLowerCase().split(/\s+/).filter(function (w) { return w !== "" })
  if (words.length === 0) return []
  if (_haystacks === null) {
    _haystacks = FIELDS.map(function (f) {
      return [Copy.string(f.label), f.help ? Copy.string(f.help) : "", f.key].join("\n").toLowerCase()
    })
  }
  var out = []
  for (var i = 0; i < FIELDS.length; i++) {
    var f = FIELDS[i]
    var hay = _haystacks[i]
    var all = true
    for (var w = 0; w < words.length; w++) {
      if (hay.indexOf(words[w]) < 0) { all = false; break }
    }
    if (all) out.push({ key: f.key, category: f.category, def: f })
  }
  return out
}


var _haystacks = null

function clone(o) {
  var out = {}
  for (var k in o) out[k] = o[k]
  return out
}


function enqueue(queue, key, value) {
  var out = []
  var found = false
  for (var i = 0; i < queue.length; i++) {
    if (queue[i].key === key) { out.push({ key: key, value: value }); found = true }
    else out.push(queue[i])
  }
  if (!found) out.push({ key: key, value: value })
  return out
}


function enqueueWrite(queue, states, key, value) {
  if (states[key] === "queued" || states[key] === "saving")
    return { accepted: false, queue: queue, states: states }
  var next = {}
  for (var k in states) if (states[k] !== "saved") next[k] = states[k]
  next[key] = "queued"
  return { accepted: true, queue: enqueue(queue, key, value), states: next }
}


function nextWrite(queue, states) {
  if (queue.length === 0) return { write: null, queue: queue, states: states }
  var next = clone(states)
  next[queue[0].key] = "saving"
  return { write: queue[0], queue: queue.slice(1), states: next }
}

function finishWrite(states, key, ok) {
  var next = clone(states)
  next[key] = ok ? "saved" : "error"
  return next
}
