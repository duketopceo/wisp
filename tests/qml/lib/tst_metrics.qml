import QtQuick
import QtQuick.Controls
import QtTest
import "../../../shell-plugin/lib/metrics.js" as M

// Type and spacing scale (metrics.js) and the
// scroll audit helper that later settings pages rely on.
TestCase {
  id: tc
  name: "metrics"
  width: 400
  height: 300
  visible: true
  when: windowShown

  ScrollAudit { id: audit }

  function test_font_scale_meets_the_minimums() {
    var f = M.scale.font
    for (var k in f) verify(f[k] >= M.scale.minimum.secondary, k)
    verify(f.body >= M.scale.minimum.body)
    verify(f.answer >= f.body && f.title > f.answer && f.heading > f.title)
  }

  function test_space_scale_is_four_pixel_steps() {
    var s = M.scale.space
    for (var k in s) compare(s[k] % 4, 0, k)
    compare(s.xs, 4)
    verify(s.sm < s.md && s.md < s.lg && s.lg < s.xl && s.xl < s.xxl && s.xxl < s.huge)
  }

  function test_old_blocks_are_gone() {
    // asked by name, so the static guard (test_components) still flags
    // any real read of the old blocks
    verify(!("font" in M))
    verify(!("spacing" in M))
    compare(M.size.control, 28)
  }

  function test_glyph_step_is_fixed() {
    // glyphs sit beside text but are not text: one fixed step, never scaled
    compare(M.scale.icon, 14)
  }

  function test_text_scale_grows_text_and_keeps_the_hit_target() {
    compare(M.fontSize("body", 1), 14)
    compare(M.fontSize("body", 1.25), 18)
    compare(M.fontSize("caption", 1.25), 15)
    compare(M.controlHeight(false), 32)
    compare(M.controlHeight(true), 28)
  }

  function test_fit_control_floors_at_the_hit_target_and_grows_with_text() {
    compare(M.fitControl(10), M.controlHeight(true))
    compare(M.fitControl(30), 30 + 2 * M.scale.space.xs)
  }

  function test_text_scale_never_goes_under_the_minimums() {
    compare(M.textScale(0.5), 1)
    compare(M.fontSize("caption", 0.5), 12)
    compare(M.textScale(9), 2)
    compare(M.textScale("junk"), 1)
    compare(M.textScale(undefined), 1)
    compare(M.textScale(""), 1)
    compare(M.textScale("1.5"), 1.5)
  }

  Component {
    id: tallPage
    Item {
      width: 400
      height: 300
      Flickable {
        id: flick
        objectName: "page"
        anchors.fill: parent
        contentWidth: width
        contentHeight: 900
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
      }
    }
  }

  Component {
    id: tallNoBar
    Item {
      width: 400
      height: 300
      Flickable {
        objectName: "nobar"
        anchors.fill: parent
        contentWidth: width
        contentHeight: 900
      }
    }
  }

  Component {
    id: tallNoFlickable
    Item {
      width: 400
      height: 300
      Column {
        objectName: "column"
        Rectangle { width: 400; height: 900 }
      }
    }
  }

  Component {
    id: shortPage
    Item {
      width: 400
      height: 300
      Column {
        objectName: "short"
        Rectangle { width: 400; height: 100 }
      }
    }
  }

  function test_audit_passes_a_scrollable_page() {
    var page = createTemporaryObject(tallPage, tc)
    verify(page)
    compare(audit.audit(page), [])
  }

  function test_audit_fails_a_flickable_without_a_scrollbar() {
    var page = createTemporaryObject(tallNoBar, tc)
    compare(audit.audit(page), ["flickable-no-bar:nobar"])
  }

  function test_audit_fails_tall_content_outside_any_flickable() {
    var page = createTemporaryObject(tallNoFlickable, tc)
    var out = audit.audit(page)
    compare(out[0], "clipped:column")   // the outermost clipped item is named first
  }

  function test_audit_passes_content_that_fits() {
    var page = createTemporaryObject(shortPage, tc)
    compare(audit.audit(page), [])
  }
}
