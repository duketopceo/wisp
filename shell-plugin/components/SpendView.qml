// Spend page of the settings window: today and month against the caps, the
// paid-calls-paused state, and the per model table. `service.spend` is the
// state field (W14); `models` is `wispd spend --json` data.models, passed in
// by the app after a one-shot read.
import QtQuick
import "../lib/metrics.js" as M
import "../lib/copy.js" as Copy
import "../lib/health.js" as H
import "../lib/manage.js" as Manage

Column {
  id: root

  property var service: null
  readonly property real ts: service ? service.textScale : 1
  // the title and its line; a settings-window page hides them and
  // shows its own heading
  property bool titled: true
  property var models: []

  readonly property var tk: service ? service.tokens : ({})
  readonly property var sp: H.spendView(service.spend)
  readonly property var rows: Manage.spendModels(models)
  readonly property bool dim: service.offline || service.stale
  // the per model table sizes from the words at the text scale: calls,
  // tokens and cost take their widest entry (never under the text scale 1
  // width), the model column takes what is left. When the model column
  // cannot hold its widest name, a row reflows to two lines: the model,
  // then calls, tokens and cost.
  readonly property int gap: M.scale.space.md
  function widest(texts, floor) {
    var w = floor
    for (var i = 0; i < texts.length; i++) w = Math.max(w, Math.ceil(fm.advanceWidth(texts[i])))
    return w
  }
  function callsText(n) { return n + " " + root.service.ui("ui.manage.spend.calls") }
  readonly property int callsWidth: widest(rows.map(function (r) { return callsText(r.calls) }), 96)
  readonly property int tokensWidth: widest(rows.map(function (r) { return r.tokens }), 96)
  readonly property int usdWidth: widest(rows.map(function (r) { return r.usd }), 96)
  readonly property int modelNeed: widest(rows.map(function (r) { return r.model }), 0)
  readonly property real fixedWidth: callsWidth + tokensWidth + usdWidth + 3 * gap
  readonly property bool stacked: width - fixedWidth < modelNeed

  width: 560
  spacing: M.scale.space.sm

  FontMetrics {
    id: fm
    font.family: root.service.fontFamily
    font.pixelSize: M.fontSize("label", root.ts)
  }

  // a cell never elides: a table column is sized to hold it, and a line
  // longer than the page wraps
  component Cell: Text {
    objectName: "cell"
    textFormat: Text.PlainText
    wrapMode: Text.Wrap
    color: root.dim ? root.tk.inkMuted : root.tk.ink
    font.family: root.service.fontFamily
    font.pixelSize: M.fontSize("label", root.ts)
  }

  Text {
    textFormat: Text.PlainText
    visible: root.titled
    text: root.service.ui("ui.manage.spend")
    color: root.tk.ink
    font.family: root.service.fontFamily
    font.pixelSize: M.fontSize("title", root.ts)
    font.weight: Font.DemiBold
  }
  Text {
    textFormat: Text.PlainText
    visible: root.titled
    text: root.service.ui("ui.manage.spend.sub")
    color: root.tk.inkMuted
    font.family: root.service.fontFamily
    font.pixelSize: M.fontSize("caption", root.ts)
    bottomPadding: M.scale.space.sm
  }
  Text {
    textFormat: Text.PlainText
    // W25 moved "out of date" off service.notice (a stale turn reads
    // reconnecting in the status line); settings views still say it.
    readonly property string line: root.service.notice !== "" ? root.service.notice
      : root.service.stale ? Copy.string("state.stale") : ""
    visible: line !== ""
    text: line
    color: root.tk.needsYou
    font.family: root.service.fontFamily
    font.pixelSize: M.fontSize("label", root.ts)
  }

  Cell {
    objectName: "line"
    visible: root.sp.has
    width: root.width
    text: root.service.ui("ui.spend.today") + " " + root.sp.today + " / "
      + (root.sp.cap !== "" ? root.sp.cap : root.service.ui("ui.spend.no_cap"))
  }
  Rectangle {
    visible: root.sp.has && root.sp.cap !== ""
    width: root.width
    height: M.size.tick * 2
    color: root.tk.keyline
    Rectangle {
      width: parent.width * root.sp.ratio
      height: parent.height
      color: root.sp.blocked ? root.tk.fail : root.tk.ember
    }
  }
  Cell {
    objectName: "line"
    visible: root.sp.blocked
    width: root.width
    text: root.service.ui("ui.spend.blocked")
    color: root.tk.fail
  }
  Cell {
    objectName: "line"
    visible: root.sp.has
    width: root.width
    text: root.service.ui("ui.spend.month") + " " + root.sp.month + " / "
      + (root.sp.monthCap !== "" ? root.sp.monthCap : root.service.ui("ui.spend.no_cap"))
    color: root.tk.inkMuted
  }

  Text {
    textFormat: Text.PlainText
    text: root.service.ui("ui.health.models")
    color: root.tk.inkMuted
    font.family: root.service.fontFamily
    font.pixelSize: M.fontSize("caption", root.ts)
    topPadding: M.scale.space.lg
  }
  Cell {
    objectName: "line"
    visible: root.rows.length === 0
    width: root.width
    text: root.service.ui("ui.manage.spend.none")
    color: root.tk.inkMuted
  }
  Repeater {
    model: root.rows
    delegate: Column {
      width: root.width
      // the reflowed first line: the model on its own
      Cell { objectName: "model"; visible: root.stacked; width: root.width; text: modelData.model }
      Row {
        spacing: root.gap
        Cell { objectName: "model"; visible: !root.stacked; width: root.width - root.fixedWidth; text: modelData.model }
        Cell { width: root.callsWidth; text: root.callsText(modelData.calls); color: root.tk.inkMuted }
        Cell { width: root.tokensWidth; text: modelData.tokens; color: root.tk.inkMuted }
        Cell {
          width: root.stacked ? root.width - root.callsWidth - root.tokensWidth - 2 * root.gap : root.usdWidth
          text: modelData.usd
          horizontalAlignment: Text.AlignRight
        }
      }
    }
  }
}
