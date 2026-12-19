

import QtQuick
import "../lib/metrics.js" as M
import "../lib/copy.js" as Copy
import "../lib/health.js" as H
import "../lib/manage.js" as Manage

Column {
  id: root

  property var service: null
  readonly property real ts: service ? service.textScale : 1
  
  
  property bool titled: true
  property var models: []

  readonly property var tk: service ? service.tokens : ({})
  readonly property var sp: H.spendView(service.spend)
  readonly property var rows: Manage.spendModels(models)
  readonly property bool dim: service.offline || service.stale
  
  
  readonly property int gap: M.scale.space.md
  function callsText(n) { return n + " " + root.service.ui("ui.manage.spend.calls") }
  readonly property int callsWidth: M.widest(fm, rows.map(function (r) { return callsText(r.calls) }), 96)
  readonly property int tokensWidth: M.widest(fm, rows.map(function (r) { return r.tokens }), 96)
  readonly property int usdWidth: M.widest(fm, rows.map(function (r) { return r.usd }), 96)
  readonly property int modelNeed: M.widest(fm, rows.map(function (r) { return r.model }), 0)
  readonly property real fixedWidth: callsWidth + tokensWidth + usdWidth + 3 * gap
  readonly property bool stacked: width - fixedWidth < modelNeed
  readonly property bool numbersFit: callsWidth + tokensWidth + usdWidth + 2 * gap <= width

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
      
      Cell { objectName: "model"; visible: root.stacked; width: root.width; text: modelData.model }
      
      
      Flow {
        width: root.width
        spacing: root.gap
        Cell { objectName: "model"; visible: !root.stacked; width: Math.floor(root.width - root.fixedWidth); text: modelData.model }
        Cell { width: Math.min(root.callsWidth, root.width); text: root.callsText(modelData.calls); color: root.tk.inkMuted }
        Cell { width: Math.min(root.tokensWidth, root.width); text: modelData.tokens; color: root.tk.inkMuted }
        Cell {
          width: !root.stacked ? root.usdWidth
            : root.numbersFit ? root.width - root.callsWidth - root.tokensWidth - 2 * root.gap
            : Math.min(root.usdWidth, root.width)
          text: modelData.usd
          horizontalAlignment: Text.AlignRight
        }
      }
    }
  }
}
