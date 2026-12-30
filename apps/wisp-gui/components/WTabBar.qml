import QtQuick
import "../theme"

Rectangle {
  id: root

  property var service: null
  property var tabs: []
  property string current: ""
  signal selected(string tab)

  implicitWidth: row.implicitWidth
  implicitHeight: 44
  color: Theme.canvas
  border.width: 0
  border.color: Theme.keyline

  Row {
    id: row
    anchors.left: parent.left
    anchors.right: parent.right
    height: parent.height

    Repeater {
      model: root.tabs

      Rectangle {
        id: tab
        readonly property bool active: modelData === root.current
        width: Math.max(88, tabLabel.implicitWidth + Theme.spaceLg * 2)
        height: row.height
        color: tabMouse.containsMouse && !tab.active ? Theme.surface : "transparent"
        activeFocusOnTab: true

        Behavior on color { ColorAnimation { duration: Theme.motionFast } }

        Accessible.role: Accessible.PageTab
        Accessible.name: modelData
        Accessible.selected: tab.active
        Accessible.onPressAction: root.selected(modelData)

        Keys.onReturnPressed: root.selected(modelData)
        Keys.onSpacePressed: root.selected(modelData)

        MouseArea {
          id: tabMouse
          anchors.fill: parent
          hoverEnabled: true
          cursorShape: Qt.PointingHandCursor
          onPressed: tab.forceActiveFocus()
          onClicked: root.selected(modelData)
        }

        Text {
          id: tabLabel
          anchors.centerIn: parent
          text: modelData
          color: tab.active ? Theme.ink : Theme.inkMuted
          font.family: Theme.fontFamily
          font.pixelSize: Theme.fontMd
          font.weight: tab.active ? Theme.fontBold : Theme.fontRegular
        }

        Rectangle {
          visible: tab.active
          anchors.left: parent.left
          anchors.right: parent.right
          anchors.bottom: parent.bottom
          height: 2
          color: Theme.accent
        }

        Rectangle {
          visible: tab.activeFocus
          anchors.fill: parent
          anchors.margins: -2
          color: "transparent"
          border.width: 2
          border.color: Theme.focus
        }
      }
    }
  }
}
