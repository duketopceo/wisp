

import QtQuick
import "../lib/metrics.js" as M

Row {
  id: root

  property var service: null
  readonly property real ts: service ? service.textScale : 1
  readonly property var tk: service ? service.tokens : ({})
  readonly property var wv: service.wordView
  readonly property bool active: service && (service.busy || service.status === "speaking")
  
  property real maxWidth: 0

  spacing: M.scale.space.sm

  Mark {
    id: mark
    anchors.verticalCenter: parent.verticalCenter
    service: root.service
  }

  Text {
    id: word
    textFormat: Text.PlainText
    anchors.verticalCenter: parent.verticalCenter
    text: root.wv.word
    color: root.tk[M.toneToken(root.wv.tone)]
    font.family: root.service.fontFamily
    font.pixelSize: M.fontSize("body", root.ts)
    font.weight: Font.DemiBold
  }

  Text {
    textFormat: Text.PlainText
    anchors.verticalCenter: parent.verticalCenter
    visible: root.service.notice !== ""
    text: root.service.notice
    width: root.maxWidth > 0
      ? Math.max(0, Math.min(implicitWidth, root.maxWidth - mark.width - word.width
          - (action.visible ? action.width + root.spacing : 0) - 2 * root.spacing))
      : implicitWidth
    elide: Text.ElideRight
    color: root.tk.inkMuted
    font.family: root.service.fontFamily
    font.pixelSize: M.fontSize("caption", root.ts)
  }

  Chip {
    id: action
    objectName: "headerAction"
    visible: root.service !== null && !root.service.offline
    anchors.verticalCenter: parent.verticalCenter
    service: root.service
    label: root.active ? root.service.ui("ui.stop") : root.service.ui("ui.talk")
    onClicked: {
      if (root.active) root.service.interrupt()
      else root.service.trigger()
    }
  }
}
