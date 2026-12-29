import QtQuick
import "../theme"

Rectangle {
  id: root

  property var service: null
  property string text: ""
  property string kind: "secondary"
  property string accessibleName: text
  signal clicked()

  readonly property color fill: kind === "primary" || kind === "danger"
      ? (kind === "danger" ? Theme.fail : Theme.accent)
      : (kind === "quiet" ? "transparent" : Theme.raised)
  readonly property color labelColor: kind === "primary" || kind === "danger"
      ? Theme.accentInk : Theme.ink
  readonly property color outline: kind === "quiet" ? "transparent"
      : (kind === "primary" ? Theme.accent
         : kind === "danger" ? Theme.fail : Theme.keyline)

  implicitWidth: Math.max(96, label.implicitWidth + Theme.spaceLg * 2)
  implicitHeight: 36
  radius: Theme.radiusMd
  color: fill
  border.width: kind === "quiet" ? 0 : 1
  border.color: outline
  opacity: enabled ? 1 : 0.45
  activeFocusOnTab: enabled

  Accessible.role: Accessible.Button
  Accessible.name: root.accessibleName
  Accessible.onPressAction: if (root.enabled) root.clicked()

  Keys.onReturnPressed: if (root.enabled) root.clicked()
  Keys.onSpacePressed: if (root.enabled) root.clicked()

  MouseArea {
    anchors.fill: parent
    enabled: root.enabled
    hoverEnabled: true
    cursorShape: Qt.PointingHandCursor
    onPressed: root.forceActiveFocus()
    onClicked: root.clicked()
  }

  Rectangle {
    anchors.fill: parent
    anchors.margins: -3
    visible: root.activeFocus
    color: "transparent"
    radius: Theme.radiusMd + 3
    border.width: 2
    border.color: Theme.focus
  }

  Text {
    id: label
    anchors.centerIn: parent
    text: root.text
    color: root.labelColor
    font.family: Theme.fontFamily
    font.pixelSize: Theme.fontMd
    font.weight: Theme.fontBold
    elide: Text.ElideRight
  }
}
