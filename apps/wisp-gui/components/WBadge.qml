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

  implicitWidth: dot.width + label.implicitWidth + Theme.spaceSm * 2 + Theme.spaceXs
  implicitHeight: 24
  radius: Theme.radiusPill
  color: Theme.surface
  border.width: 1
  border.color: tone

  Accessible.role: Accessible.StaticText
  Accessible.name: root.label

  Rectangle {
    id: dot
    width: 6
    height: 6
    radius: Theme.radiusPill
    color: root.tone
    anchors.left: parent.left
    anchors.leftMargin: Theme.spaceSm
    anchors.verticalCenter: parent.verticalCenter
  }

  Text {
    id: label
    anchors.left: dot.right
    anchors.leftMargin: Theme.spaceXs
    anchors.verticalCenter: parent.verticalCenter
    text: root.label
    color: root.tone
    font.family: Theme.fontFamily
    font.pixelSize: Theme.fontSm
    font.weight: Theme.fontBold
  }
}
