import QtQuick
import QtTest
import "../../../shell-plugin/lib/cursor.js" as Cur
import "../../../shell-plugin/lib/companion.js" as Co
import "../../../shell-plugin/lib/ink.js" as Ink

// Cursor target, beacon, bubble geometry and companion surface rules.
TestCase {
  name: "cursor"

  function target(over) {
    var t = { x: 640, y: 360, window: "Settings", label: "night light", confidence: 0.9, phase: "aim" }
    for (var k in over) t[k] = over[k]
    return t
  }

  function test_absent_target_renders_nothing() {
    verify(!Cur.ghostView(null, false, true, "click", "not sure").visible)
  }

  function test_phases_map_to_states() {
    compare(Cur.ghostView(target({}), false, false, "click", "x").state, "traveling")
    compare(Cur.ghostView(target({}), false, true, "click", "x").state, "parked")
    compare(Cur.ghostView(target({}), true, false, "click", "x").state, "parked")
    compare(Cur.ghostView(target({ phase: "click" }), false, false, "click", "x").state, "clicking")
    compare(Cur.ghostView(target({ phase: "done" }), false, true, "click", "x").state, "returning")
  }

  function test_label_chip_and_low_confidence() {
    compare(Cur.ghostView(target({ label: "Settings" }), true, true, "click", "not sure").label, "click Settings")
    var u = Cur.ghostView(target({ label: "", confidence: 0.3 }), false, true, "click", "not sure")
    verify(u.unsure)
    compare(u.label, "not sure")
  }

  function test_beacon_sync_appends_an_extension() {
    var a = { x: 1, y: 2, label: "a", index: 1 }
    var b = { x: 3, y: 4, label: "b", index: 2 }
    var plan = Cur.beaconSync([a], [a, b])
    compare(plan.kind, "append")
    compare(plan.from, 1)
    compare(Cur.beaconSync([], [a]).kind, "append")
    compare(Cur.beaconSync([], [a]).from, 0)
  }

  function test_beacon_sync_resets_when_not_an_extension() {
    var a = { x: 1, y: 2, label: "a", index: 1 }
    var c = { x: 9, y: 9, label: "c", index: 1 }
    compare(Cur.beaconSync([a], [c]).kind, "reset")
    compare(Cur.beaconSync([a], [c, a]).kind, "reset")
    compare(Cur.beaconSync([a, c], [a]).kind, "reset")
  }

  function test_beacon_sync_clears_when_emptied_and_idles_when_same() {
    var a = { x: 1, y: 2, label: "a", index: 1 }
    compare(Cur.beaconSync([a], []).kind, "reset")
    compare(Cur.beaconSync([], []).kind, "none")
    compare(Cur.beaconSync([a], [{ x: 1, y: 2, label: "a", index: 1 }]).kind, "none")
  }

  function test_beacons_from_points() {
    var b = Cur.beacons([{ x: 1, y: 2, label: "a", step: 2 }, { x: 3, y: 4 }, null, { x: "z", y: 1 },
      { x: 5, y: 6, step: 3 }])
    compare(b.length, 3)
    compare(b[0].index, 2)
    compare(b[1].index, 2)
    compare(b[2].index, 3)
    compare(Cur.beacons(undefined).length, 0)
    compare(Cur.BEACON_HOLD_MS, 8000)
  }

  function test_dwell_and_answer_limits() {
    compare(Cur.dwellMs("one two three"), 9120)
    compare(Cur.dwellMs(""), 9000)
    compare(Cur.BUBBLE_COLS, 60)
    compare(Cur.BUBBLE_LINES, 12)
  }

  function test_pill_visibility() {
    compare(Co.pillVisible("awaiting_choice"), true)
    compare(Co.pillVisible("listening"), true)
    compare(Co.pillVisible("transcribing"), true)
    compare(Co.pillVisible("deciding"), true)
    compare(Co.pillVisible("acting"), true)
    compare(Co.pillVisible("idle"), false)
  }

  // buddy target precedence: cua.target (global, shifted by the screen
  // origin) over a guide step (already layer coords) over the newest point
  // while speaking
  function test_buddy_target_shifts_cua_by_origin() {
    var t = Co.buddyTarget({ cuaTarget: { x: 2000, y: 500, label: "Save", confidence: 1, phase: "aim" },
      guide: { x: 10, y: 10, label: "g" }, status: "acting", points: [] },
      { x: 1728, y: 0 }, "click", "unsure")
    compare(t.x, 272)
    compare(t.y, 500)
    compare(t.visible, true)
  }

  function test_buddy_target_guide_is_not_shifted() {
    var t = Co.buddyTarget({ cuaTarget: null, guide: { x: 40, y: 60, label: "next" },
      status: "awaiting_choice", points: [] }, { x: 1728, y: 0 }, "click", "unsure")
    compare(t.x, 40)
    compare(t.y, 60)
  }

  function test_buddy_target_newest_point_only_while_speaking() {
    var pts = [{ x: 1, y: 2, label: "a", step: 1 }, { x: 30, y: 40, label: "b", step: 2 }]
    var t = Co.buddyTarget({ cuaTarget: null, guide: null, status: "speaking", points: pts },
      { x: 0, y: 0 }, "click", "unsure")
    compare(t.x, 30)
    compare(t.label, "b")
    compare(Co.buddyTarget({ cuaTarget: null, guide: null, status: "deciding", points: pts },
      { x: 0, y: 0 }, "click", "unsure"), null)
    compare(Co.buddyTarget(null, { x: 0, y: 0 }, "click", "unsure"), null)
  }

  // a following buddy hides while the pointer is on another screen; flight,
  // hold and the tail do not depend on the pointer
  function test_buddy_hidden_off_screen_only_while_following() {
    compare(Co.buddyOffScreen("follow", null), true)
    compare(Co.buddyOffScreen("follow", { x: 1, y: 1 }), false)
    compare(Co.buddyOffScreen("held", null), false)
  }

  function ring(x) { return { kind: "ring", x: x, y: 2, r: 5 } }
  function full(o) {
    var r = { kind: "", x: 0, y: 0, r: 0, w: 0, h: 0, x1: 0, y1: 0, x2: 0, y2: 0 }
    for (var k in o) r[k] = o[k]
    return r
  }

  function test_drawings_normalize_and_drop_malformed() {
    var d = Cur.drawings([ring(1), { kind: "arrow", x1: 1, y1: 2, x2: 3, y2: 4 },
      { kind: "hl", x: 1, y: 2, w: 30, h: 40 }, { kind: "ring", x: 1, y: 2, r: 0 },
      { kind: "hl", x: 1, y: 2, w: -3, h: 4 }, { kind: "blob", x: 1 }, null,
      { kind: "ring", x: "z", y: 1, r: 3 }, { kind: "arrow", x1: 1 }])
    compare(d.length, 3)
    compare(d[0].kind, "ring")
    compare(d[1].x2, 3)
    compare(d[2].w, 30)
    compare(d[0].w, 0)
    compare(Cur.drawings(undefined).length, 0)
    compare(Cur.drawings([ring(1), ring(2), ring(3)], 2).length, 2)
  }

  function test_draw_sync_appends_only_the_new_shape() {
    var a = full(ring(1))
    var b = full(ring(2))
    compare(Cur.drawSync([], [a]).kind, "append")
    compare(Cur.drawSync([], [a]).from, 0)
    var plan = Cur.drawSync([a], [a, b])
    compare(plan.kind, "append")
    compare(plan.from, 1)
  }

  function test_draw_sync_clears_resets_and_idles() {
    var a = full(ring(1))
    var b = full(ring(2))
    compare(Cur.drawSync([a, b], []).kind, "reset")
    compare(Cur.drawSync([a], [b]).kind, "reset")
    compare(Cur.drawSync([a], [b, a]).kind, "reset")
    compare(Cur.drawSync([], []).kind, "none")
    compare(Cur.drawSync([a], [full(ring(1))]).kind, "none")
  }

  // ---- fixed safety ceilings (the plugin cannot know the layout) ----

  function inkBox(d) {
    var rec = Cur.drawings([d])[0]
    var seeds = [0, 1, 2, 3, 5, 8, 13, 21, 34, 55]
    var worst = 0
    for (var i = 0; i < seeds.length; i++) {
      var m = { kind: rec.kind, x: rec.x, y: rec.y, r: rec.r, w: rec.w, h: rec.h,
        x1: rec.x1, y1: rec.y1, x2: rec.x2, y2: rec.y2, seed: seeds[i] }
      var b = Ink.bounds(Ink.strokesFor(m), 12)
      worst = Math.max(worst, b.w, b.h)
    }
    return worst
  }

  function test_a_huge_highlight_is_capped_under_the_canvas() {
    var d = Cur.drawings([{ kind: "hl", x: 0, y: 0, w: 1e12, h: 1 }])
    compare(d.length, 1)
    verify(d[0].w <= 4096 - 24)
    verify(d[0].w > 1000)
    verify(inkBox({ kind: "hl", x: 0, y: 0, w: 1e12, h: 1e12 }) <= 4096)
    verify(inkBox({ kind: "region", x: 0, y: 0, w: 1e12, h: 1e12 }) <= 4096)
  }

  function test_huge_radii_and_coordinates_hit_their_ceilings() {
    var r = Cur.drawings([{ kind: "ring", x: 5, y: 5, r: 1e9 }])[0]
    verify(r.r <= 2048 - 12)
    verify(r.r > 100)
    var dr = Cur.drawings([{ kind: "dring", x: -1e9, y: 1e9, r: 10 }])[0]
    compare(dr.x, -32768)
    compare(dr.y, 32768)
    var a = Cur.drawings([{ kind: "arrow", x1: -1e9, y1: 0, x2: 1e9, y2: 1e9 }])[0]
    compare(a.x2, 32768)
    compare(a.y2, 32768)
    verify(a.x1 >= -32768)
  }

  function test_a_max_radius_mark_fits_the_canvas_cap() {
    verify(inkBox({ kind: "ring", x: 0, y: 0, r: 1e9 }) <= 4096)
    verify(inkBox({ kind: "dring", x: 0, y: 0, r: 1e9 }) <= 4096)
    verify(inkBox({ kind: "handle", x: 0, y: 0, r: 1e9 }) <= 4096)
  }

  function test_a_mark_on_a_second_monitor_keeps_its_coordinates() {
    var h = Cur.drawings([{ kind: "hl", x: 2600, y: 40, w: 300, h: 80 }])[0]
    compare(h.x, 2600)
    compare(h.y, 40)
    compare(h.w, 300)
    compare(h.h, 80)
    var r = Cur.drawings([{ kind: "ring", x: -1200, y: 500, r: 60 }])[0]
    compare(r.x, -1200)
    compare(r.r, 60)
  }

  function test_on_screen_shapes_are_unchanged() {
    var d = Cur.drawings([{ kind: "ring", x: 960, y: 540, r: 300 },
      { kind: "region", x: 100, y: 200, w: 1920, h: 1080 },
      { kind: "arrow", x1: 1, y1: 2, x2: 1900, y2: 1000 }])
    compare(d[0].x, 960); compare(d[0].y, 540); compare(d[0].r, 300)
    compare(d[1].w, 1920); compare(d[1].h, 1080)
    compare(d[2].x2, 1900); compare(d[2].y2, 1000)
  }

  // a cross-monitor arrow keeps its head; its tail is pulled in until the
  // ink fits the canvas cap, and an on-screen 4K diagonal is untouched
  function test_a_long_arrow_keeps_its_head_and_fits_the_canvas() {
    var a = Cur.drawings([{ kind: "arrow", x1: 100, y1: 500, x2: 5200, y2: 700 }])[0]
    compare(a.x2, 5200); compare(a.y2, 700)
    verify(a.x1 > 100)
    fuzzyCompare((a.y2 - a.y1) / (a.x2 - a.x1), 200 / 5100, 1e-9)
    verify(inkBox({ kind: "arrow", x1: 100, y1: 500, x2: 5200, y2: 700 }) <= 4096)
    verify(inkBox({ kind: "curve", x1: 0, y1: 0, x2: 9000, y2: 9000 }) <= 4096)
    var k = Cur.drawings([{ kind: "arrow", x1: 0, y1: 0, x2: 3840, y2: 2160 }])[0]
    compare(k.x1, 0); compare(k.y1, 0)
  }
}
