import QtQuick
import "../theme"
import "../lib/model.js" as Model

Rectangle {
  id: root

  property var service: null
  property string state: "notDone"
  property string label: defaultLabel()

  readonly property color tone: state === "done" ? Theme.ok
      : state === "failed" ? Theme.fail
      : state === "blocked" ? Theme.fail
      : state === "limit" ? Theme.fail
      : state === "running" ? Theme.info
      : state === "confirm" ? Theme.warn
      : state === "unproven" ? Theme.warn
      : Theme.inkMuted

  function defaultLabel() {
    var key = Model.badgeLabelKey(state)
    return root.service !== null && root.service !== undefined
      ? root.service.ui(key) : key
  }

  implicitWidth: badgeRow.implicitWidth + Theme.spaceXs * 2
  implicitHeight: 22
  radius: 0
  color: "transparent"
  border.width: 0

  Accessible.role: Accessible.StaticText
  Accessible.name: root.label

  Row {
    id: badgeRow
    anchors.left: parent.left
    anchors.leftMargin: Theme.spaceXs
    anchors.verticalCenter: parent.verticalCenter
    spacing: Theme.spaceXs

    Rectangle {
      id: dot
      anchors.verticalCenter: parent.verticalCenter
      width: 7
      height: 7
      radius: Theme.radiusPill
      color: root.tone
    }

    Text {
      id: label
      anchors.verticalCenter: parent.verticalCenter
      textFormat: Text.PlainText
      text: root.label
      color: root.tone
      font.family: Theme.fontFamily
      font.pixelSize: Theme.fontSm
      font.weight: Theme.fontBold
    }
  }
}
