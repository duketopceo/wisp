import QtQuick
import QtTest
import "../../../shell-plugin/components"
import "../harness"

// The real DrawLayer's pen: only full motion animates, and a turn that stops
// speaking finishes every mark at once.
TestCase {
  id: tc
  name: "drawPen"
  when: windowShown
  width: 400
  height: 300

  property var svc: null
  property var pen: null

  Component { id: svcC; FixtureService {} }
  Component { id: layerC; DrawLayer { width: 400; height: 300 } }

  function tokens() {
    var x = new XMLHttpRequest()
    x.open("GET", Qt.resolvedUrl("../../fixtures/themes/vantablack/expected.json"), false)
    x.send()
    return JSON.parse(x.responseText).tokens
  }

  function make(motion, ms) {
    svc = createTemporaryObject(svcC, tc)
    svc.tokens = tokens()
    svc.status = "speaking"
    svc.drawings = [{ kind: "ring", x: 60, y: 60, r: 20, ms: ms || 1500 },
      { kind: "arrow", x1: 10, y1: 10, x2: 200, y2: 100, ms: 1500 }]
    pen = createTemporaryObject(layerC, tc, { service: svc, motion: motion })
    wait(30)
  }

  function cleanup() {
    if (pen) pen.destroy()
    if (svc) svc.destroy()
    wait(0)
    pen = null
    svc = null
  }

  function repeater() {
    for (var i = 0; i < pen.data.length; i++)
      if (pen.data[i].objectName === "drawRepeater") return pen.data[i]
    return null
  }

  function test_full_motion_draws_with_the_pen() {
    make("full")
    compare(repeater().count, 2)
    compare(pen.animating, 2)
    verify(repeater().itemAt(0).p < 1)
  }

  function test_reduced_motion_has_zero_animation_frames() {
    make("reduced")
    compare(repeater().count, 2)
    compare(pen.animating, 0)
    compare(repeater().itemAt(0).p, 1)
    compare(repeater().itemAt(1).p, 1)
  }

  function test_off_motion_is_static_too() {
    make("off")
    compare(pen.animating, 0)
    compare(repeater().itemAt(0).p, 1)
  }

  function test_stopping_speech_finishes_every_mark_in_one_frame() {
    make("full", 60000)
    verify(repeater().itemAt(0).p < 1)
    svc.status = "done"
    wait(20)
    compare(repeater().itemAt(0).p, 1)
    compare(repeater().itemAt(1).p, 1)
    compare(pen.animating, 0)
  }

  function test_an_unknown_mark_draws_nothing() {
    svc = createTemporaryObject(svcC, tc)
    svc.tokens = tokens()
    svc.drawings = [{ kind: "squiggle", x: 5, y: 5 }]
    pen = createTemporaryObject(layerC, tc, { service: svc, motion: "off" })
    wait(20)
    compare(repeater().count, 0)
  }

  // an arrow spanning the whole coordinate range would need a 65k canvas:
  // it keeps its head and gets a canvas no larger than the cap
  function test_a_huge_mark_gets_a_canvas_no_larger_than_the_cap() {
    svc = createTemporaryObject(svcC, tc)
    svc.tokens = tokens()
    pen = createTemporaryObject(layerC, tc, { service: svc, motion: "off",
      extra: [{ kind: "arrow", x1: -30000, y1: -30000, x2: 30000, y2: 30000 }] })
    wait(20)
    compare(repeater().count, 1)
    var c = repeater().itemAt(0)
    verify(c.width <= 4096)
    verify(c.height <= 4096)
    compare(c.box.w, c.width)
    verify(c.box.x + c.box.w >= 30000)
    verify(c.box.y + c.box.h >= 30000)
  }

  function test_an_on_screen_mark_keeps_its_canvas_size() {
    make("off")
    var c = repeater().itemAt(0)
    compare(c.width, Math.max(1, c.box.w))
    compare(c.height, Math.max(1, c.box.h))
    verify(c.width < 100)
  }
}
