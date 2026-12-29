import QtQuick
import "../theme"

Rectangle {
  id: root

  property var service: null
  property string title: ""
  property string subtitle: ""
  default property alias contentData: body.data

  implicitWidth: 340
  implicitHeight: outer.implicitHeight + Theme.spaceLg * 2
  color: Theme.surface
  radius: Theme.radiusLg
  border.width: 1
  border.color: Theme.keyline

  Column {
    id: outer
    x: Theme.spaceLg
    y: Theme.spaceLg
    width: parent.width - Theme.spaceLg * 2
    spacing: Theme.spaceSm

    Text {
      visible: root.title.length > 0
      width: parent.width
      text: root.title
      color: Theme.ink
      font.family: Theme.fontFamily
      font.pixelSize: Theme.fontLg
      font.weight: Theme.fontBold
      wrapMode: Text.WordWrap
    }

    Text {
      visible: root.subtitle.length > 0
      width: parent.width
      text: root.subtitle
      color: Theme.inkMuted
      font.family: Theme.fontFamily
      font.pixelSize: Theme.fontSm
      wrapMode: Text.WordWrap
    }

    Column {
      id: body
      width: parent.width
      spacing: Theme.spaceSm
    }
  }
}
