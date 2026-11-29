// Audit page of the settings window: the cua audit log, read only. `log` is
// the raw cua.jsonl text (wisp/cua_safety.audit_default_path()); the view
// shows time, decision, app, tool and duration per guarded call and nothing
// else. Typed text is never in the log, and coordinates and keys stay out of
// the view too.
import QtQuick
import "../lib/metrics.js" as M
import "../lib/manage.js" as Manage

Column {
  id: root

  property var service: null
  readonly property real ts: service ? service.textScale : 1
  // the title and its line; a settings-window page hides them and
  // shows its own heading
  property bool titled: true
  property string log: ""
  property int limit: 50

  readonly property var tk: service ? service.tokens : ({})
  readonly property var rows: Manage.auditRows(log, limit)
  // the columns size from the words at the text scale: time, decision,
  // tool and duration take their widest entry (never under the text scale
  // 1 widths), the app column takes what is left. When the app column
  // cannot hold its widest entry, a row reflows to two lines: time,
  // decision and duration, then app and tool under the decision.
  readonly property int gap: M.scale.space.lg
  function widest(texts, floor) {
    var w = floor
    for (var i = 0; i < texts.length; i++) w = Math.max(w, Math.ceil(fm.advanceWidth(texts[i])))
    return w
  }
  function decisionText(d) { return root.service.ui("ui.manage.audit." + d) }
  function msText(ms) { return ms + " ms" }
  readonly property int timeWidth: widest(rows.map(function (r) { return r.time }), 64)
  readonly property int decisionWidth: widest(rows.map(function (r) { return decisionText(r.decision) }), 84)
  readonly property int toolWidth: widest(rows.map(function (r) { return r.tool }), 90)
  readonly property int msWidth: widest(rows.map(function (r) { return msText(r.ms) }), 60)
  readonly property int appNeed: widest(rows.map(function (r) { return r.app !== "" ? r.app : "-" }), 48)
  readonly property real fixedWidth: timeWidth + decisionWidth + toolWidth + msWidth + 4 * gap
  readonly property bool stacked: width - fixedWidth < appNeed
  readonly property real appWidth: stacked
    ? Math.max(0, width - timeWidth - toolWidth - 2 * gap)
    : width - fixedWidth

  width: 560
  spacing: M.scale.space.sm

  FontMetrics {
    id: fm
    font.family: root.service.fontFamily
    font.pixelSize: M.fontSize("label", root.ts)
  }

  // a cell never elides: the column is sized to hold it, and the app
  // column wraps an entry longer than the line
  component Cell: Text {
    objectName: "cell"
    textFormat: Text.PlainText
    wrapMode: Text.Wrap
    color: root.tk.ink
    font.family: root.service.fontFamily
    font.pixelSize: M.fontSize("label", root.ts)
  }

  Text {
    textFormat: Text.PlainText
    visible: root.titled
    text: root.service.ui("ui.manage.audit")
    color: root.tk.ink
    font.family: root.service.fontFamily
    font.pixelSize: M.fontSize("title", root.ts)
    font.weight: Font.DemiBold
  }
  Text {
    textFormat: Text.PlainText
    visible: root.titled
    text: root.service.ui("ui.manage.audit.sub")
    color: root.tk.inkMuted
    font.family: root.service.fontFamily
    font.pixelSize: M.fontSize("caption", root.ts)
    bottomPadding: M.scale.space.sm
  }
  Cell {
    objectName: "line"
    visible: root.rows.length === 0
    width: root.width
    text: root.service.ui("ui.manage.audit.none")
    color: root.tk.inkMuted
  }
  Repeater {
    model: root.rows
    delegate: Column {
      width: root.width
      Rectangle { width: parent.width; height: M.size.keyline; color: root.tk.keyline }
      Item { width: 1; height: M.scale.space.sm }
      Row {
        spacing: root.gap
        Cell { width: root.timeWidth; text: modelData.time; color: root.tk.inkMuted }
        Cell {
          width: root.decisionWidth
          text: root.decisionText(modelData.decision)
          color: root.tk[Manage.TONE_KEY[Manage.decisionTone(modelData.decision)]]
        }
        Cell {
          objectName: "app"
          visible: !root.stacked
          width: root.appWidth
          text: modelData.app !== "" ? modelData.app : "-"
        }
        Cell { visible: !root.stacked; width: root.toolWidth; text: modelData.tool }
        Cell {
          width: root.stacked ? root.width - root.timeWidth - root.decisionWidth - 2 * root.gap : root.msWidth
          text: root.msText(modelData.ms)
          color: root.tk.inkMuted
          horizontalAlignment: Text.AlignRight
        }
      }
      // the reflowed second line: app and tool, under the decision
      Row {
        visible: root.stacked
        x: root.timeWidth + root.gap
        spacing: root.gap
        Cell { objectName: "app"; width: root.appWidth; text: modelData.app !== "" ? modelData.app : "-" }
        Cell { width: root.toolWidth; text: modelData.tool }
      }
      Item { width: 1; height: M.scale.space.sm }
    }
  }
}
