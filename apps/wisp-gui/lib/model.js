function s(value) {
  return value === null || value === undefined ? "" : String(value)
}

function oneLine(value) {
  return s(value).replace(/[\r\n]+/g, " ").trim()
}

function parseSpawn(result) {
  var text = s(result).trim()
  if (text.indexOf("SPAWNED ") !== 0) return ""
  var rest = text.slice(8).trim()
  var end = rest.search(/\s/)
  return end < 0 ? rest : rest.slice(0, end)
}

function taskStatus(info) {
  var status = s(info && info.status).toLowerCase()
  return status === "" ? "notDone" : status
}

var BADGE_KEYS = {
  done: "ui.badge.done",
  failed: "ui.badge.failed",
  blocked: "ui.badge.blocked",
  limit: "ui.badge.limit",
  running: "ui.badge.running",
  confirm: "ui.badge.confirm",
  unproven: "ui.badge.unproven",
  cancelled: "ui.badge.cancelled",
  notDone: "ui.badge.notDone"
}

function badgeLabelKey(state) {
  return BADGE_KEYS[state] || BADGE_KEYS.notDone
}

function badgeState(info) {
  var status = taskStatus(info)
  if (status === "done" || status === "completed") return "done"
  if (status === "running" || status === "queued" || status === "starting") return "running"
  if (status === "waiting" || status === "awaiting") return "confirm"
  if (status === "cancelled" || status === "canceled" || status === "interrupted") return "cancelled"
  if (status === "failed" || status === "error" || status === "timed_out" ||
      status === "skipped" || status === "refused") return "failed"
  return "notDone"
}

function receiptBadgeState(status) {
  var value = s(status).toLowerCase()
  if (value === "done") return "done"
  if (value === "failed" || value === "blocked" || value === "limit") return value
  if (value === "unproven") return "unproven"
  if (value === "cancelled" || value === "canceled" || value === "interrupted") return "cancelled"
  return "notDone"
}

function receiptStatusKey(status) {
  return badgeLabelKey(receiptBadgeState(status))
}

function proofBadgeState(status) {
  var value = s(status).toLowerCase()
  if (value === "proven") return "done"
  if (value === "unproven") return "unproven"
  return "notDone"
}

function proofKey(status) {
  var value = s(status).toLowerCase()
  if (value === "proven") return "ui.proof.proven"
  if (value === "unproven") return "ui.proof.unproven"
  return "ui.proof.none"
}

function receiptDetail(receipt, tr) {
  if (!receipt) return ""
  var t = typeof tr === "function" ? tr : function (k) { return k }
  var failing = oneLine(receipt.failing_check)
  if (failing !== "") return t("ui.receipts.detail.failing") + ": " + failing
  var evidence = oneLine(receipt.evidence_excerpt)
  if (evidence !== "") return t("ui.receipts.detail.evidence") + ": " + evidence
  return oneLine(receipt.summary)
}

function taskLine(info) {
  if (!info) return ""
  var line = oneLine(info.line)
  if (line !== "") return line
  line = oneLine(info.tail)
  if (line !== "") return line
  line = oneLine(info.error)
  if (line !== "") return line
  line = oneLine(info.learned)
  if (line !== "") return line
  return oneLine(info.task)
}

function taskTs(info) {
  var t = Date.parse(s(info && info.ts))
  return isFinite(t) ? t : 0
}

function orderedTaskNames(tasks) {
  var map = tasks && typeof tasks === "object" ? tasks : {}
  var names = Object.keys(map)
  names.sort(function (a, b) {
    var ar = taskStatus(map[a]) === "running" ? 0 : 1
    var br = taskStatus(map[b]) === "running" ? 0 : 1
    if (ar !== br) return ar - br
    var dt = taskTs(map[b]) - taskTs(map[a])
    if (dt !== 0) return dt
    return a < b ? -1 : (a > b ? 1 : 0)
  })
  return names
}

function flattenConfig(config) {
  var out = {}
  function walk(prefix, value) {
    if (value && typeof value === "object" && !Array.isArray(value)) {
      var keys = Object.keys(value)
      for (var i = 0; i < keys.length; i++) {
        var key = keys[i]
        walk(prefix === "" ? key : prefix + "." + key, value[key])
      }
      return
    }
    if (prefix === "") return
    out[prefix] = Array.isArray(value) ? value.join(",") : s(value)
  }
  walk("", config)
  return out
}

function filterConfig(config, query) {
  var map = config && typeof config === "object" ? config : {}
  var needle = s(query).trim().toLowerCase()
  var keys = Object.keys(map)
  keys.sort(function (a, b) {
    var al = a.toLowerCase(), bl = b.toLowerCase()
    return al < bl ? -1 : (al > bl ? 1 : 0)
  })
  if (needle === "") return keys
  return keys.filter(function (key) {
    return key.toLowerCase().indexOf(needle) >= 0 ||
      s(map[key]).toLowerCase().indexOf(needle) >= 0
  })
}

function requestStatus() {
  return { cmd: "status" }
}

function requestConfig() {
  return { cmd: "config" }
}

function requestAgent(text) {
  var task = oneLine(text)
  if (task === "") return null
  return { cmd: "agent", task: task }
}

function requestCancel(name) {
  var task = s(name).trim()
  if (task === "") return null
  return { cmd: "task_cancel", name: task }
}

function requestReceipts() {
  return { cmd: "receipts" }
}

function receiptTurn(turn) {
  return s(turn).trim()
}

function requestReceipt(turn) {
  var id = receiptTurn(turn)
  if (id === "") return null
  return { cmd: "receipt", turn: id }
}

function requestConfigSet(key, value) {
  var name = s(key).trim()
  if (name === "") return null
  var patch = {}
  patch[name] = s(value)
  return { cmd: "config", set: patch }
}

function hasRunning(tasks) {
  var map = tasks && typeof tasks === "object" ? tasks : {}
  for (var key in map) {
    if (map[key] && map[key].status === "running") return true
  }
  return false
}

function requestBinds() {
  return { cmd: "binds" }
}

function requestListen(phase) {
  var value = s(phase).trim().toLowerCase()
  if (value !== "start" && value !== "stop" && value !== "cancel") return null
  return { cmd: "listen", phase: value, t0: Date.now() * 1000000 }
}

function requestInterrupt() {
  return { cmd: "interrupt" }
}

function requestConfigSetMany(patch) {
  if (!patch || typeof patch !== "object" || Array.isArray(patch)) return null
  var out = {}
  var keys = Object.keys(patch)
  for (var i = 0; i < keys.length; i++) {
    var key = s(keys[i]).trim()
    if (key.length === 0) return null
    out[key] = s(patch[key])
  }
  if (Object.keys(out).length === 0) return null
  return { cmd: "config", set: out }
}

function validUsd(value) {
  var text = s(value).trim()
  if (text === "") return true
  if (!/^\d+(\.\d+)?$/.test(text)) return false
  var number = Number(text)
  return isFinite(number) && number >= 0 && number <= 100000
}

function numberOr(value, fallback) {
  if (value === null || value === undefined || value === "") return fallback
  var number = Number(value)
  return isFinite(number) ? number : fallback
}

function money(value) {
  var number = numberOr(value, null)
  if (number === null) return ""
  var digits = number === 0 || Math.abs(number) >= 1 ? 2 : 4
  return "$" + number.toFixed(digits)
}

function spendSummary(state) {
  var sp = state && state.spend && typeof state.spend === "object" ? state.spend : {}
  var today = numberOr(sp.today_usd, 0)
  var month = numberOr(sp.month_usd, 0)
  var dailyCap = numberOr(sp.cap_usd, null)
  var monthlyCap = numberOr(sp.monthly_cap_usd, null)
  function percent(used, cap) {
    if (cap === null) return 0
    if (cap <= 0) return 100
    return Math.max(0, Math.min(100, used / cap * 100))
  }
  return {
    today: today,
    month: month,
    dailyCap: dailyCap,
    monthlyCap: monthlyCap,
    todayPercent: percent(today, dailyCap),
    monthPercent: percent(month, monthlyCap),
    todayText: dailyCap === null
      ? money(today) + " today · no daily cap"
      : money(today) + " of " + money(dailyCap) + " today",
    monthText: monthlyCap === null
      ? money(month) + " this month · no monthly cap"
      : money(month) + " of " + money(monthlyCap) + " this month",
    blocked: sp.blocked === true,
    nearCap: (dailyCap !== null && dailyCap > 0 && today / dailyCap >= 0.8) ||
      (monthlyCap !== null && monthlyCap > 0 && month / monthlyCap >= 0.8)
  }
}

function chordId(combo) {
  var bits = { SHIFT: 1, CAPS: 2, CTRL: 4, CONTROL: 4, ALT: 8, MOD1: 8,
    MOD2: 16, MOD3: 32, SUPER: 64, WIN: 64, MOD4: 64, LOGO: 64,
    MOD5: 128, SHIFT_L: 1, SHIFT_R: 1, CTRL_L: 4, CTRL_R: 4,
    CONTROL_L: 4, CONTROL_R: 4, ALT_L: 8, ALT_R: 8,
    SUPER_L: 64, SUPER_R: 64, WIN_L: 64, WIN_R: 64,
    MOD4_L: 64, MOD4_R: 64, LOGO_L: 64, LOGO_R: 64 }
  var sides = { SHIFT_L: "SHIFT_L", SHIFT_R: "SHIFT_R",
    CTRL_L: "CTRL_L", CONTROL_L: "CTRL_L", CTRL_R: "CTRL_R",
    CONTROL_R: "CTRL_R", ALT_L: "ALT_L", ALT_R: "ALT_R",
    SUPER_L: "SUPER_L", WIN_L: "SUPER_L", MOD4_L: "SUPER_L",
    LOGO_L: "SUPER_L", SUPER_R: "SUPER_R", WIN_R: "SUPER_R",
    MOD4_R: "SUPER_R", LOGO_R: "SUPER_R" }
  var parts = s(combo).split("+")
  var clean = []
  for (var i = 0; i < parts.length; i++) {
    var part = parts[i].trim().toUpperCase()
    if (part.length > 0) clean.push(part)
  }
  if (clean.length === 0) return ""
  var mask = 0
  var extras = []
  for (var m = 0; m < clean.length - 1; m++) {
    var token = clean[m]
    mask |= bits[token] || 0
    if (sides[token]) extras.push(sides[token])
  }
  extras.sort()
  var id = mask + ":" + clean[clean.length - 1]
  return extras.length > 0 ? id + ":" + extras.join(",") : id
}

function modHasAlt(mod) {
  var parts = s(mod).split("+")
  for (var i = 0; i < parts.length; i++) {
    var token = parts[i].trim().toUpperCase()
    if (token === "ALT" || token === "MOD1" ||
        token === "ALT_L" || token === "ALT_R") return true
  }
  return false
}

function hotkeyInfo(config) {
  var map = config && typeof config === "object" ? config : {}
  var mod = s(map["hotkey.mod"] || "SUPER").trim().toUpperCase() || "SUPER"
  var key = s(map["hotkey.key"] || "D").trim().toUpperCase() || "D"
  var cancelKey = s(map["hotkey.cancel_key"] || "C").trim().toUpperCase() || "C"
  var extra = modHasAlt(mod) ? "CTRL" : "ALT"
  var rawFallback = map["composer.fallback_chord"]
  var fallback = rawFallback === undefined || rawFallback === null
    ? "SUPER + ALT + X" : s(rawFallback).trim()
  var fallbackKey = chordId(fallback)
  var rateKey = chordId(mod + " + " + extra + " + " + key)
  function usable(candidate) {
    var chord = chordId(mod + " + " + extra + " + " + candidate)
    return (fallbackKey === "" || chord !== fallbackKey) && chord !== rateKey
  }
  if (!usable(cancelKey)) {
    var choices = ["C", "X", "V", "B", "N"]
    for (var i = 0; i < choices.length; i++) {
      if (usable(choices[i])) {
        cancelKey = choices[i]
        break
      }
    }
  }
  return {
    talk: mod + " + " + key,
    cancel: mod + " + " + extra + " + " + cancelKey,
    rate: mod + " + " + extra + " + " + key,
    fallback: fallback
  }
}

function statusAction(status) {
  var value = s(status).toLowerCase()
  if (value === "listening") return "finish"
  if (value === "transcribing" || value === "deciding" || value === "acting" ||
      value === "awaiting_choice" || value === "speaking") return "stop"
  return "talk"
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = {
    parseSpawn: parseSpawn,
    taskStatus: taskStatus,
    badgeState: badgeState,
    badgeLabelKey: badgeLabelKey,
    receiptBadgeState: receiptBadgeState,
    receiptStatusKey: receiptStatusKey,
    proofBadgeState: proofBadgeState,
    proofKey: proofKey,
    receiptDetail: receiptDetail,
    taskLine: taskLine,
    orderedTaskNames: orderedTaskNames,
    flattenConfig: flattenConfig,
    filterConfig: filterConfig,
    requestStatus: requestStatus,
    requestConfig: requestConfig,
    requestReceipts: requestReceipts,
    receiptTurn: receiptTurn,
    requestReceipt: requestReceipt,
    requestAgent: requestAgent,
    requestCancel: requestCancel,
    requestConfigSet: requestConfigSet,
    requestConfigSetMany: requestConfigSetMany,
    requestBinds: requestBinds,
    requestListen: requestListen,
    requestInterrupt: requestInterrupt,
    validUsd: validUsd,
    money: money,
    spendSummary: spendSummary,
    hotkeyInfo: hotkeyInfo,
    statusAction: statusAction,
    hasRunning: hasRunning
  }
}
