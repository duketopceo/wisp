.pragma library
.import "cursor.js" as Cursor


var PILL_STATUSES = ["listening", "transcribing", "deciding", "acting", "awaiting_choice"]


function pillVisible(status) { return PILL_STATUSES.indexOf(status) >= 0 }


function buddyTarget(s, origin, clickLabel, unsureLabel) {
  if (!s) return null
  if (s.cuaTarget) {
    var v = Cursor.ghostView(s.cuaTarget, false, false, clickLabel, unsureLabel)
    v.x -= origin.x
    v.y -= origin.y
    return v
  }
  var g = s.guide
  if (g) {
    return Cursor.ghostView({ x: g.x, y: g.y, label: g.label ? String(g.label) : "",
      confidence: 1, phase: "aim" }, true, false, clickLabel, unsureLabel)
  }
  if (s.status === "speaking") {
    var pts = Cursor.beacons(s.points)
    if (pts.length > 0) {
      var p = pts[pts.length - 1]
      return { visible: true, state: "parked", x: p.x, y: p.y, label: p.label, unsure: false }
    }
  }
  return null
}


function buddyOffScreen(phase, pointer) { return phase === "follow" && pointer === null }
