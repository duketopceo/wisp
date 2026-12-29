import QtQuick
import "../components"
import "../theme"
import "../lib/model.js" as Model

Item {
  id: root

  property var service: null
  property string draft: ""
  signal submitted(string name)
  signal openTask(string name)

  readonly property bool canSubmit: service !== null && !service.submitting &&
    draft.trim().length > 0

  function submit() {
    if (!canSubmit) return
    service.submitTask(draft, function (ok, name) {
      if (!ok) return
      root.draft = ""
      taskField.text = ""
      root.submitted(name)
    })
  }

  Rectangle {
    anchors.fill: parent
    color: Theme.canvas

    Flickable {
      anchors.fill: parent
      anchors.margins: Theme.spaceXl
      contentWidth: width
      contentHeight: body.implicitHeight
      clip: true
      boundsBehavior: Flickable.StopAtBounds
      ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

      Column {
        id: body
        width: parent.width
        spacing: Theme.spaceLg

        Text {
          width: parent.width
          text: "Command"
          color: Theme.ink
          font.family: Theme.fontFamily
          font.pixelSize: Theme.fontXl
          font.weight: Theme.fontBold
        }

        Text {
          width: parent.width
          text: "Describe one task. Wisp runs it on this desktop and reports each step."
          color: Theme.inkMuted
          font.family: Theme.fontFamily
          font.pixelSize: Theme.fontMd
          wrapMode: Text.WordWrap
        }

        WCard {
          width: parent.width
          title: "New task"
          subtitle: "The task starts in the background. Watch it on the Run tab."

          WField {
            id: taskField
            width: parent.width
            label: "Task"
            placeholder: "Open Downloads and group screenshots by month"
            onTextChanged: root.draft = text
            onAccepted: root.submit()
          }

          Row {
            spacing: Theme.spaceSm

            WButton {
              text: root.service && root.service.submitting ? "Starting…" : "Run task"
              kind: "primary"
              enabled: root.canSubmit
              onClicked: root.submit()
            }

            WButton {
              text: "Clear"
              kind: "quiet"
              enabled: root.draft.length > 0
              onClicked: {
                root.draft = ""
                taskField.text = ""
              }
            }
          }

          Text {
            visible: root.service !== null && root.service.commandError.length > 0
            width: parent.width
            text: root.service !== null ? root.service.commandError : ""
            color: Theme.fail
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSm
            wrapMode: Text.WordWrap
            Accessible.role: Accessible.AlertMessage
            Accessible.name: text
          }
        }

        WCard {
          width: parent.width
          title: "Recent tasks"
          subtitle: root.service !== null && root.service.taskNames.length > 0
            ? "Select a task to follow it."
            : "No tasks yet. Start one above."

          Column {
            width: parent.width
            spacing: Theme.spaceXs

            Repeater {
              model: root.service !== null ? root.service.taskNames.slice(0, 6) : []

              Rectangle {
                id: row
                readonly property var info: root.service !== null
                  ? root.service.tasks[modelData] || null : null
                width: parent.width
                height: Math.max(52, rowText.implicitHeight + Theme.spaceMd * 2)
                radius: Theme.radiusMd
                color: rowMouse.containsMouse ? Theme.raised : "transparent"
                border.width: 1
                border.color: Theme.keyline
                activeFocusOnTab: true

                Accessible.role: Accessible.Button
                Accessible.name: Model.taskLine(info)
                Accessible.description: "Open task " + modelData
                Accessible.onPressAction: root.openTask(modelData)

                Keys.onReturnPressed: root.openTask(modelData)
                Keys.onSpacePressed: root.openTask(modelData)

                MouseArea {
                  id: rowMouse
                  anchors.fill: parent
                  hoverEnabled: true
                  cursorShape: Qt.PointingHandCursor
                  onPressed: row.forceActiveFocus()
                  onClicked: root.openTask(modelData)
                }

                Row {
                  anchors.fill: parent
                  anchors.leftMargin: Theme.spaceMd
                  anchors.rightMargin: Theme.spaceMd
                  spacing: Theme.spaceSm

                  Column {
                    id: rowText
                    anchors.verticalCenter: parent.verticalCenter
                    width: parent.width - rowBadge.width - Theme.spaceSm

                    Text {
                      width: parent.width
                      text: Model.taskLine(row.info)
                      color: Theme.ink
                      font.family: Theme.fontFamily
                      font.pixelSize: Theme.fontMd
                      elide: Text.ElideRight
                    }

                    Text {
                      width: parent.width
                      text: modelData
                      color: Theme.inkMuted
                      font.family: Theme.fontFamily
                      font.pixelSize: Theme.fontSm
                      elide: Text.ElideMiddle
                    }
                  }

                  WBadge {
                    service: root.service
                    id: rowBadge
                    anchors.verticalCenter: parent.verticalCenter
                    state: Model.badgeState(row.info)
                  }
                }

                Rectangle {
                  visible: row.activeFocus
                  anchors.fill: parent
                  color: "transparent"
                  radius: Theme.radiusMd
                  border.width: 2
                  border.color: Theme.focus
                }
              }
            }
          }
        }
      }
    }
  }
}
