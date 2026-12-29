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
  height: implicitHeight

  Text {
    id: caption
    visible: root.label.length > 0
    anchors.left: parent.left
    anchors.top: parent.top
    text: root.label
    color: Theme.inkMuted
    font.family: Theme.fontFamily
    font.pixelSize: Theme.fontSm
    font.weight: Theme.fontBold
  }

  Rectangle {
    id: frame
    anchors.left: parent.left
    anchors.right: parent.right
    anchors.top: caption.visible ? caption.bottom : parent.top
    anchors.topMargin: caption.visible ? gap : 0
    height: 38
    radius: Theme.radiusMd
    color: Theme.surface
    border.width: 1
    border.color: input.activeFocus ? Theme.focus : Theme.keyline

    Text {
      visible: input.text.length === 0 && root.placeholder.length > 0
      anchors.left: parent.left
      anchors.leftMargin: Theme.spaceSm
      anchors.verticalCenter: parent.verticalCenter
      text: root.placeholder
      color: Theme.inkMuted
      font.family: Theme.fontFamily
      font.pixelSize: Theme.fontMd
    }

    TextInput {
      id: input
      anchors.fill: parent
      anchors.leftMargin: Theme.spaceSm
      anchors.rightMargin: Theme.spaceSm
      verticalAlignment: TextInput.AlignVCenter
      text: root.text
      readOnly: root.readOnly
      activeFocusOnTab: !root.readOnly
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
