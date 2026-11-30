import QtQuick
import QtQuick.Window
import QtTest
import "../../../shell-plugin/lib/tokens.js" as Tokens
import "../../../shell-plugin/lib/metrics.js" as M
import "../../../shell-plugin/components"
import "../harness"

// One type scale in the settings window (one-surface U4): every word on
// the Spend, Audit and Binds pages follows the host text scale, from the
// same scene data the snapshot harness renders.
TestCase {
  id: tc
  name: "settings_scale"
  when: windowShown
  width: 720
  height: 600

  FixtureService { id: svc }
  Window { id: page; width: 720; height: 600; visible: true }
  Component { id: spendC; SpendView { width: 700 } }
  Component { id: auditC; AuditView { width: 700 } }
  Component { id: bindsC; BindsView { width: 700 } }

  function json(path) {
    var x = new XMLHttpRequest();
    x.open("GET", Qt.resolvedUrl(path), false);
    x.send();
    return JSON.parse(x.responseText);
  }

  function texts(item, out) {
    if (item.font !== undefined && item.text !== undefined && item.text !== "") out.push(item);
    for (var i = 0; i < item.children.length; i++) texts(item.children[i], out);
    return out;
  }

  function cleanup() { svc.textScale = 1; }

  // the scene's own props, without the harness-only keys
  function sceneProps(scene, variant) {
    var v = json("../harness/scenes.json")[scene].variants[variant];
    var raw = json("../../fixtures/states/" + (v._state || "idle") + ".json");
    var mods = raw._fixture || {};
    delete raw._fixture;
    var extra = v._fixture || {};
    for (var k in extra) mods[k] = extra[k];
    svc.tokens = Tokens.load("", "", "dark").tokens;
    svc.load(raw, mods);
    var props = { service: svc };
    for (var p in v) if (p.charAt(0) !== "_") props[p] = v[p];
    return props;
  }

  function check(comp, scene, variant) {
    svc.textScale = 1;
    var view = createTemporaryObject(comp, tc, sceneProps(scene, variant));
    verify(view !== null, scene);
    var t = texts(view, []);
    verify(t.length >= 4, scene + " words " + t.length);
    var before = t.map(function (x) { return x.font.pixelSize; });
    for (var i = 0; i < before.length; i++)
      verify(before[i] >= M.scale.minimum.secondary, scene + " " + t[i].text + " " + before[i]);
    svc.textScale = 1.5;
    for (var j = 0; j < t.length; j++)
      verify(t[j].font.pixelSize > before[j], scene + " " + t[j].text + " stayed " + before[j]);
  }

  // the settings window at its 720 px minimum: the sidebar, the page's
  // margins and its scroll bar leave this much for a page's content
  readonly property int pageWidth: 720 - 200 - 2 * M.scale.space.xl
    - (M.scale.space.sm + 2 * M.scale.focusRing)

  // at text scale 2 on the narrowest page no word elides, nothing runs past
  // the page, and each count or label cell (objectName `cell`) holds one line
  // `live`: the page opens at text scale 1 and the desktop text size
  // changes while it is open, so the columns must measure again
  // `extra`: props laid over the scene's, for data the scene does not carry
  function holds(comp, scene, variant, live, extra) {
    var props = sceneProps(scene, variant);
    for (var k in (extra || {})) props[k] = extra[k];
    svc.textScale = live ? 1 : 2;
    props.width = tc.pageWidth;
    props.titled = false;   // as ManagePage hosts it
    // a shown window, so `visible` tells the rows a page hides
    var view = createTemporaryObject(comp, page.contentItem, props);
    verify(view !== null, scene);
    if (live) {
      svc.textScale = 2;
      // positioners lay out again on the next frame
      waitForRendering(view);
    }
    compare(view.width, tc.pageWidth);
    var t = texts(view, []).filter(function (x) { return x.visible; });
    verify(t.length >= 4, scene + " words " + t.length);
    var cells = 0;
    for (var i = 0; i < t.length; i++) {
      verify(!t[i].truncated, scene + " elides '" + t[i].text + "' in " + t[i].width);
      var at = t[i].mapToItem(view, 0, 0);
      verify(at.x + Math.min(t[i].width, t[i].implicitWidth) <= view.width + 0.5,
        scene + " '" + t[i].text + "' runs to " + (at.x + t[i].width));
      if (t[i].objectName === "cell") {
        cells += 1;
        compare(t[i].lineCount, 1, scene + " '" + t[i].text + "' wraps");
      }
    }
    verify(cells >= 4, scene + " cells " + cells);
    return view;
  }

  function test_spend_holds_at_text_scale_2() { holds(spendC, "SpendView", "ok"); }
  function test_audit_holds_at_text_scale_2() { holds(auditC, "AuditView", "rows"); }
  function test_spend_holds_a_live_text_scale_change() { holds(spendC, "SpendView", "ok", true); }
  function test_audit_holds_a_live_text_scale_change() { holds(auditC, "AuditView", "rows", true); }

  // a heavy day: calls, tokens and cost no longer fit one line under the
  // model, so they wrap as whole cells and the cost keeps its width
  function test_spend_holds_large_totals_at_text_scale_2() {
    var view = holds(spendC, "SpendView", "ok", false, { models: [
      { model: "openrouter/llama-4-maverick", calls: 1200, "in": 2000000, out: 150000, usd: 12.34 },
      { model: "groq/whisper", calls: 54321, "in": 100000000, out: 100000000, usd: 1234.56 }] });
    verify(view.stacked);
    verify(!view.numbersFit);
  }

  // a row reflows only when the page cannot hold it: one line at text
  // scale 1 on the default 560 px view, two lines at text scale 2 on the
  // narrowest page
  function test_rows_reflow_only_when_short_of_room() {
    var pairs = [[auditC, "AuditView", "rows"], [spendC, "SpendView", "ok"]];
    for (var i = 0; i < pairs.length; i++) {
      var props = sceneProps(pairs[i][1], pairs[i][2]);
      svc.textScale = 1;
      props.width = 560;
      var view = createTemporaryObject(pairs[i][0], page.contentItem, props);
      verify(!view.stacked, pairs[i][1] + " stacks at text scale 1");
      svc.textScale = 2;
      view.width = tc.pageWidth;
      verify(view.stacked, pairs[i][1] + " holds one line at text scale 2 on " + tc.pageWidth);
    }
  }

  function test_spend_follows_text_scale() { check(spendC, "SpendView", "ok"); }
  function test_audit_follows_text_scale() { check(auditC, "AuditView", "rows"); }
  function test_binds_follows_text_scale() { check(bindsC, "BindsView", "submap"); }
}
