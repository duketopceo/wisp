.pragma library


var MAX_LINES = 3


function parse(stdout) {
  var o
  try { o = JSON.parse(stdout) } catch (e) { return null }
  var d = o && o.data ? o.data : o
  var c = d ? d.card : null
  if (!c || typeof c !== "object") return null
  var raw = c.lines
  var src = raw && typeof raw !== "string" && typeof raw.length === "number" ? raw : []
  var lines = []
  for (var i = 0; i < src.length && lines.length < MAX_LINES; i++) {
    var t = typeof src[i] === "string" ? src[i].replace(/\s+/g, " ").trim() : ""
    if (t !== "") lines.push(t)
  }
  if (lines.length === 0) return null
  return { title: String(c.title || c.version || ""), date: String(c.date || ""),
           lines: lines, more: typeof c.more === "number" && c.more > 0 ? c.more : 0,
           url: String(c.url || "") }
}

function visible(card) { return card !== null && card !== undefined }

function statusCommand(wispd) { return [wispd, "whatsnew", "--json"] }

function seenCommand(wispd) { return [wispd, "whatsnew", "--seen", "--json"] }


function linkCommand(url) {
  return /^https:\/\/github\.com\//.test(url || "") ? ["xdg-open", url] : []
}
