import QtQuick
import QtTest
import "../../../shell-plugin/lib/confirm.js" as C

// Countdown confirm pill view logic (U9): the daemon's clock, drawn.
TestCase {
  name: "confirmPill"

  function ui(k) {
    var t = { "ui.confirm.a11y": "Confirm: {prompt}, {n} seconds",
      "ui.confirm.a11y.one": "Confirm: {prompt}, 1 second",
      "ui.confirm.a11y.paused": "Confirm: {prompt}, {n} seconds, paused",
      "ui.confirm.paused": "paused" }
    return t[k] || k
  }
  function card(o) {
    var c = { kind: "confirm", prompt: "send it?", timeoutS: 120,
      deadlineTs: 2000, paused: false, remainingS: 0 }
    for (var k in o) c[k] = o[k]
    return c
  }

  function test_start_is_zero_percent() {
    var v = C.view(card({}), (2000 - 120) * 1000, ui)
    verify(v.show)
    compare(v.elapsed, 0)
    compare(v.seconds, 120)
    compare(v.name, "Confirm: send it?, 120 seconds")
  }
  function test_half() {
    var v = C.view(card({}), (2000 - 60) * 1000, ui)
    compare(v.elapsed, 0.5)
    compare(v.word, "60s")
  }
  function test_paused_uses_the_frozen_remaining_time() {
    var v = C.view(card({ paused: true, remainingS: 45 }), 9999999, ui)
    verify(v.paused)
    compare(v.seconds, 45)
    compare(v.word, "paused")
    compare(v.name, "Confirm: send it?, 45 seconds, paused")
  }
  function test_one_second_and_past_deadline() {
    // ceil(remaining): half a second left reads as "1 second", not two.
    compare(C.view(card({}), (2000 - 0.5) * 1000, ui).name,
             "Confirm: send it?, 1 second")
    var v = C.view(card({}), 3000 * 1000, ui)
    compare(v.seconds, 0)
    compare(v.elapsed, 1)
  }
  function test_only_a_plain_confirm_with_a_deadline_shows() {
    verify(!C.view(null, 0, ui).show)
    verify(!C.view(card({ kind: "handoff" }), 0, ui).show)
    verify(!C.view(card({ kind: "question" }), 0, ui).show)
    verify(!C.view(card({ deadlineTs: 0 }), 0, ui).show)
    verify(!C.view(card({ timeoutS: 0 }), 0, ui).show)
  }
}
