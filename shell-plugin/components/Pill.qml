

import QtQuick
import "../lib/metrics.js" as M
import "../lib/companion.js" as Companion

Rectangle {
  id: root

  property var service: null
  readonly property real ts: service ? service.textScale : 1
  signal choose(string pick, int index)

  readonly property var tk: service ? service.tokens : ({})
  readonly property bool listening: service.status === "listening"
  
  readonly property var picks: service.confirm ? [] : service.choices.slice(0, 5)
  
  property real refreshHz: 60
  readonly property bool wanted: Companion.pillVisible(service.status)

  implicitWidth: 380
  implicitHeight: col.implicitHeight + 2 * M.scale.space.md
  radius: M.pillRadius(Math.min(height, M.size.control + 2 * M.scale.space.xs), M.radius.chrome)
  color: tk.canvas
  border.width: M.size.keyline
  border.color: listening ? Qt.alpha(tk.ember, 0.35 + 0.4 * service.level) : tk.keyline

  Column {
    id: col
    anchors.fill: parent
    anchors.margins: M.scale.space.md
    spacing: M.scale.space.sm

    Row {
      spacing: M.scale.space.sm
      width: parent.width

      Creature {
        anchors.verticalCenter: parent.verticalCenter
        service: root.service
        size: M.size.creaturePill
        refreshHz: root.refreshHz
      }
      Text {
        textFormat: Text.PlainText
        anchors.verticalCenter: parent.verticalCenter
        objectName: "word"
        text: root.service.wordView.word
        color: root.tk[M.toneToken(root.service.wordView.tone)]
        font.family: root.service.fontFamily
        font.pixelSize: M.fontSize("body", root.ts)
        font.weight: Font.DemiBold
      }
      Icon {
        id: mic
        anchors.verticalCenter: parent.verticalCenter
        visible: root.service.transcript !== ""
        name: "mic"
        size: M.scale.icon
        color: root.tk.inkMuted
      }
      Text {
        textFormat: Text.PlainText
        anchors.verticalCenter: parent.verticalCenter
        width: parent.width - x
        visible: root.service.transcript !== ""
        text: root.service.transcript
        elide: Text.ElideLeft
        color: root.tk.inkMuted
        font.family: root.service.fontFamily
        font.pixelSize: M.fontSize("label", root.ts)
        font.italic: false
      }
    }

    Row {
      visible: root.picks.length > 0
      spacing: M.scale.space.sm

      Repeater {
        model: root.picks
        delegate: Chip {
          required property string modelData
          required property int index
          service: root.service
          label: root.service.pickLabel(modelData)
          hint: index < 3 ? String(index + 1) : ""
          onClicked: root.choose(modelData, index)
        }
      }
    }
  }
}
