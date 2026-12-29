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

function receiptStatusLabel(status) {
  var value = s(status).toLowerCase()
  if (value === "done") return "Done"
  if (value === "failed") return "Failed"
  if (value === "unproven") return "Not proven"
  if (value === "blocked") return "Blocked"
  if (value === "limit") return "Limit reached"
  if (value === "cancelled" || value === "canceled" || value === "interrupted") return "Cancelled"
  return "Not done"
}

function proofBadgeState(status) {
  var value = s(status).toLowerCase()
  if (value === "proven") return "done"
  if (value === "unproven") return "unproven"
  return "notDone"
}

function proofLabel(status) {
  var value = s(status).toLowerCase()
  if (value === "proven") return "Proof passed"
  if (value === "unproven") return "Proof failed"
  return "No proof"
}

function receiptDetail(receipt) {
  if (!receipt) return ""
  var failing = oneLine(receipt.failing_check)
  if (failing !== "") return "Failing check: " + failing
  var evidence = oneLine(receipt.evidence_excerpt)
  if (evidence !== "") return "Evidence: " + evidence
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

if (typeof module !== "undefined" && module.exports) {
  module.exports = {
    parseSpawn: parseSpawn,
    taskStatus: taskStatus,
    badgeState: badgeState,
    receiptBadgeState: receiptBadgeState,
    receiptStatusLabel: receiptStatusLabel,
    proofBadgeState: proofBadgeState,
    proofLabel: proofLabel,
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
    hasRunning: hasRunning
  }
}
