import QtQuick
import "../theme"

Item {
  id: root

  property var service: null
  property string label: ""
  property string text: ""
  property string placeholder: ""
  property bool readOnly: false
  signal accepted()

  readonly property int gap: Theme.spaceXs
  implicitWidth: 320
  implicitHeight: caption.visible
      ? caption.implicitHeight + gap + frame.height : frame.height

  HoverHandler { id: fieldHover }

  Text {
    id: caption
    visible: root.label.length > 0
    anchors.left: parent.left
    anchors.right: parent.right
    anchors.top: parent.top
    text: root.label
    color: Theme.inkMuted
    font.family: Theme.fontFamily
    font.pixelSize: Theme.fontSm
    font.weight: Theme.fontRegular
    wrapMode: Text.WordWrap
    maximumLineCount: 2
    elide: Text.ElideRight
  }

  Rectangle {
    id: frame
    anchors.left: parent.left
    anchors.right: parent.right
    anchors.top: caption.visible ? caption.bottom : parent.top
    anchors.topMargin: caption.visible ? gap : 0
    height: 44
    radius: Theme.radiusMd
    color: input.activeFocus ? Theme.surface
      : fieldHover.hovered ? Theme.raised : Theme.surface
    border.width: input.activeFocus ? 2 : 1
    border.color: input.activeFocus ? Theme.focus
      : fieldHover.hovered ? Theme.accent : Theme.keyline

    Behavior on color { ColorAnimation { duration: Theme.motionFast } }
    Behavior on border.color { ColorAnimation { duration: Theme.motionFast } }

    Text {
      visible: input.text.length === 0 && root.placeholder.length > 0
      anchors.left: parent.left
      anchors.leftMargin: Theme.spaceMd
      anchors.right: parent.right
      anchors.rightMargin: Theme.spaceMd
      anchors.verticalCenter: parent.verticalCenter
      text: root.placeholder
      color: Theme.inkMuted
      font.family: Theme.fontFamily
      font.pixelSize: Theme.fontMd
      elide: Text.ElideRight
    }

    TextInput {
      id: input
      anchors.fill: parent
      anchors.leftMargin: Theme.spaceMd
      anchors.rightMargin: Theme.spaceMd
      verticalAlignment: TextInput.AlignVCenter
      text: root.text
      readOnly: root.readOnly
      activeFocusOnTab: !root.readOnly
      selectByMouse: true
      color: Theme.ink
      selectionColor: Theme.accent
      selectedTextColor: Theme.accentInk
      font.family: Theme.fontFamily
      font.pixelSize: Theme.fontMd
      onTextEdited: root.text = text
      onAccepted: root.accepted()

      Accessible.role: Accessible.EditableText
      Accessible.name: root.label.length > 0 ? root.label : root.placeholder
      Accessible.description: root.placeholder
      Accessible.onPressAction: input.forceActiveFocus()
    }
  }
}
