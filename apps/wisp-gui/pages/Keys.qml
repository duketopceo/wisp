import QtQuick
import QtQuick.Controls
import "../components"
import "../theme"
import "../lib/model.js" as Model

Item {
  id: root

  property var service: null
  signal openSettings()

  readonly property var info: service && service.binds ? service.binds : ({})
  readonly property var actions: info.actions && Array.isArray(info.actions) ? info.actions : []
  readonly property bool reachable: info.hyprland === true
  readonly property string loadError: service ? String(service.bindsError || "") : ""

  function activate() {
    if (service !== null) service.loadBinds()
  }

  function stateLabel(value) {
    if (value === "ready") return "Registered"
    if (value === "partial") return "Partly registered"
    if (value === "not_installed") return "Not registered"
    if (value === "unavailable") return "Not verified"
    if (value === "disabled") return "Off"
    return "While working"
  }

  function stateTone(value) {
    if (value === "ready") return Theme.ok
    if (value === "partial" || value === "unavailable") return Theme.warn
    if (value === "not_installed") return Theme.fail
    if (value === "disabled") return Theme.inkMuted
    return Theme.info
  }

  Rectangle {
    anchors.fill: parent
    color: Theme.canvas
  }

  Flickable {
    id: scroller
    anchors.fill: parent
    anchors.leftMargin: Theme.spaceXl
    anchors.rightMargin: Theme.spaceXl
    anchors.topMargin: Theme.spaceXl
    anchors.bottomMargin: Theme.spaceMd
    contentWidth: width
    contentHeight: body.implicitHeight
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

    Column {
      id: body
      width: scroller.width
      spacing: Theme.spaceLg

      Row {
        width: parent.width
        spacing: Theme.spaceMd

        Column {
          width: parent.width - refresh.width - Theme.spaceMd
          spacing: Theme.spaceXs

          Text {
            width: parent.width
            text: "Keys"
            color: Theme.ink
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontXl
            font.weight: Theme.fontBold
          }

          Text {
            width: parent.width
            text: "Every key Wisp listens for, what it does, and whether Hyprland has it registered right now."
            color: Theme.inkMuted
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontMd
            wrapMode: Text.WordWrap
          }
        }

        WButton {
          id: refresh
          anchors.verticalCenter: parent.verticalCenter
          text: service !== null && service.bindsLoading ? "Checking…" : "Refresh status"
          kind: "secondary"
          enabled: service !== null && !service.bindsLoading
          onClicked: root.activate()
        }
      }

      Rectangle {
        width: parent.width
        height: 48
        radius: Theme.radiusMd
        color: Theme.surface
        border.width: 1
        border.color: root.loadError.length > 0 ? Theme.fail
          : !root.reachable ? Theme.warn : Theme.keyline

        Text {
          anchors.left: parent.left
          anchors.right: parent.right
          anchors.leftMargin: Theme.spaceLg
          anchors.rightMargin: Theme.spaceLg
          anchors.verticalCenter: parent.verticalCenter
          text: root.loadError.length > 0 ? root.loadError
            : !service || !service.bindsLoaded ? "Checking Hyprland registrations…"
            : !root.reachable ? "Hyprland is not reachable. Global keys cannot be verified in this session."
            : "Hyprland reachable. Green means the bind is registered now."
          color: root.loadError.length > 0 ? Theme.fail
            : !root.reachable ? Theme.warn : Theme.inkMuted
          font.family: Theme.fontFamily
          font.pixelSize: Theme.fontSm
          elide: Text.ElideRight
          Accessible.role: Accessible.StaticText
          Accessible.name: text
        }
      }

      Column {
        width: parent.width
        spacing: Theme.spaceSm

        Repeater {
          model: root.actions

          delegate: Rectangle {
            required property var modelData
            width: body.width
            height: cardColumn.implicitHeight + Theme.spaceLg * 2
            radius: Theme.radiusMd
            color: Theme.surface
            border.width: 1
            border.color: Theme.keyline

            Rectangle {
              anchors.left: parent.left
              anchors.top: parent.top
              anchors.bottom: parent.bottom
              anchors.topMargin: Theme.radiusMd
              anchors.bottomMargin: Theme.radiusMd
              width: 3
              color: root.stateTone(String(modelData.state || ""))
            }

            Column {
              id: cardColumn
              x: Theme.spaceLg
              y: Theme.spaceLg
              width: parent.width - Theme.spaceLg * 2
              spacing: Theme.spaceSm

              Row {
                width: parent.width
                spacing: Theme.spaceMd

                Rectangle {
                  id: keyBox
                  width: Math.min(300, Math.max(150, keyText.implicitWidth + Theme.spaceLg * 2))
                  height: 38
                  radius: Theme.radiusSm
                  color: Theme.canvas
                  border.width: 1
                  border.color: Theme.keyline

                  Text {
                    id: keyText
                    anchors.centerIn: parent
                    width: parent.width - Theme.spaceMd * 2
                    text: String(modelData.keys || "")
                    color: Theme.ink
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontMd
                    font.weight: Theme.fontBold
                    horizontalAlignment: Text.AlignHCenter
                    elide: Text.ElideRight
                  }
                }

                Column {
                  width: parent.width - keyBox.width - badge.width
                    - Theme.spaceMd * 2
                  spacing: 2

                  Text {
                    width: parent.width
                    text: String(modelData.title || "")
                    color: Theme.ink
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontMd
                    font.weight: Theme.fontBold
                    elide: Text.ElideRight
                  }

                  Text {
                    width: parent.width
                    text: String(modelData.description || "")
                    color: Theme.inkMuted
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontSm
                    wrapMode: Text.WordWrap
                  }
                }

                Rectangle {
                  id: badge
                  anchors.verticalCenter: parent.verticalCenter
                  width: badgeLabel.implicitWidth + Theme.spaceSm * 2
                  height: 24
                  radius: Theme.radiusPill
                  color: Theme.canvas
                  border.width: 1
                  border.color: root.stateTone(String(modelData.state || ""))

                  Text {
                    id: badgeLabel
                    anchors.centerIn: parent
                    text: root.stateLabel(String(modelData.state || ""))
                    color: root.stateTone(String(modelData.state || ""))
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontXs
                    font.weight: Theme.fontBold
                  }
                }
              }

              Text {
                width: parent.width
                text: String(modelData.detail || "")
                  + (modelData.fallback ? "  ·  Fallback: " + String(modelData.fallback) : "")
                color: Theme.inkMuted
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontSm
                wrapMode: Text.WordWrap
              }
            }
          }
        }
      }

      Row {
        width: parent.width
        spacing: Theme.spaceSm

        WButton {
          id: changeButton
          text: "Change shortcuts"
          kind: "secondary"
          onClicked: root.openSettings()
        }

        Text {
          anchors.verticalCenter: parent.verticalCenter
          width: parent.width - changeButton.width - Theme.spaceSm
          text: "Edit hotkey settings, then run wispd install and restart wispd. Keys shown as While working are active while Wisp is working or asking."
          color: Theme.inkMuted
          font.family: Theme.fontFamily
          font.pixelSize: Theme.fontSm
          wrapMode: Text.WordWrap
        }
      }
    }
  }
}
