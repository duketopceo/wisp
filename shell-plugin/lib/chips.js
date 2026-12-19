.pragma library


var MAX = 3
var SHOW_MS = 9000          
var TITLE = "Try saying"


function view(chips) {
  var asks = []
  
  var raw = chips ? chips.asks : null
  var src = raw && typeof raw !== "string" && typeof raw.length === "number" ? raw : []
  for (var i = 0; i < src.length && asks.length < MAX; i++) {
    var t = typeof src[i] === "string" ? src[i].replace(/\s+/g, " ").trim() : ""
    if (t !== "" && asks.indexOf(t) < 0) asks.push(t.length > 70 ? t.slice(0, 69) + "…" : t)
  }
  return { show: asks.length > 0, title: TITLE, asks: asks,
           seq: chips && typeof chips.seq === "number" ? chips.seq : 0 }
}


function fadeMs(motion) { return motion === "full" ? 160 : 0 }


function quiet(status) { return status === "done" || status === "idle" }
