

import QtQuick
import "../lib/metrics.js" as M
import "../lib/manage.js" as Manage

Column {
  id: root

  property var service: null
  readonly property real ts: service ? service.textScale : 1
  
  
  property bool titled: true
  property string log: ""
  property int limit: 50

  readonly property var tk: service ? service.tokens : ({})
  readonly property var rows: Manage.auditRows(log, limit)
  
  
  readonly property int gap: M.scale.space.lg
  function decisionText(d) { return root.service.ui("ui.manage.audit." + d) }
  function msText(ms) { return ms + " ms" }
  function appText(app) { return app !== "" ? app : "-" }
  readonly property int timeWidth: M.widest(fm, rows.map(function (r) { return r.time }), 64)
  readonly property int decisionWidth: M.widest(fm, rows.map(function (r) { return decisionText(r.decision) }), 84)
  readonly property int toolWidth: M.widest(fm, rows.map(function (r) { return r.tool }), 90)
  readonly property int msWidth: M.widest(fm, rows.map(function (r) { return msText(r.ms) }), 60)
  readonly property int appNeed: M.widest(fm, rows.map(function (r) { return appText(r.app) }), 48)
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
          text: root.appText(modelData.app)
        }
        Cell { visible: !root.stacked; width: root.toolWidth; text: modelData.tool }
        Cell {
          width: root.stacked ? root.width - root.timeWidth - root.decisionWidth - 2 * root.gap : root.msWidth
          text: root.msText(modelData.ms)
          color: root.tk.inkMuted
          horizontalAlignment: Text.AlignRight
        }
      }
      
      Row {
        visible: root.stacked
        x: root.timeWidth + root.gap
        spacing: root.gap
        Cell { objectName: "app"; width: root.appWidth; text: root.appText(modelData.app) }
        Cell { width: root.toolWidth; text: modelData.tool }
      }
      Item { width: 1; height: M.scale.space.sm }
    }
  }
}
