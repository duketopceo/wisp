import QtQuick
import QtQuick.Controls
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
  readonly property int recentCount: service !== null
    ? service.taskNames.length : 0
  readonly property string commandError: service !== null
    ? String(service.commandError || "") : ""

  function submit() {
    if (!canSubmit) return
    service.submitTask(draft, function (ok, name) {
      if (!ok) return
      root.draft = ""
      taskField.text = ""
      root.submitted(name)
    })
  }

  function clearDraft() {
    root.draft = ""
    taskField.text = ""
  }

  Rectangle {
    anchors.fill: parent
    color: Theme.canvas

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

        Column {
          width: parent.width
          spacing: Theme.spaceXs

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
        }

        Rectangle {
          id: commandBand
          width: parent.width
          height: bandBody.implicitHeight + Theme.spaceLg * 2
          color: Theme.surface
          radius: Theme.radiusMd
          border.width: 1
          border.color: Theme.keyline

          Rectangle {
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.topMargin: Theme.radiusMd
            anchors.bottomMargin: Theme.radiusMd
            width: 3
            color: Theme.accent
          }

          Column {
            id: bandBody
            x: Theme.spaceLg
            y: Theme.spaceLg
            width: parent.width - Theme.spaceLg * 2
            spacing: Theme.spaceMd

            WField {
              id: taskField
              width: parent.width
              label: "New task"
              text: root.draft
              placeholder: "Open Downloads and group screenshots by month"
              onTextChanged: {
                if (text !== root.draft) root.draft = text
              }
              onAccepted: root.submit()
            }

            Row {
              width: parent.width
              spacing: Theme.spaceSm

              WButton {
                id: runButton
                text: root.service !== null && root.service.submitting
                  ? "Starting…" : "Run task"
                kind: "primary"
                enabled: root.canSubmit
                onClicked: root.submit()
              }

              WButton {
                id: clearButton
                text: "Clear"
                kind: "quiet"
                enabled: root.draft.length > 0
                onClicked: root.clearDraft()
              }

              Text {
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - runButton.width
                  - clearButton.width - Theme.spaceSm * 2
                text: "The task starts in the background. Follow it on Run."
                color: Theme.inkMuted
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontSm
                elide: Text.ElideRight
              }
            }

            Rectangle {
              visible: root.commandError.length > 0
              width: parent.width
              height: visible ? errorRow.implicitHeight + Theme.spaceSm * 2 : 0
              color: Theme.canvas
              radius: Theme.radiusSm
              border.width: 1
              border.color: Theme.fail

              Row {
                id: errorRow
                x: Theme.spaceSm
                y: Theme.spaceSm
                width: parent.width - Theme.spaceSm * 2
                spacing: Theme.spaceSm

                Text {
                  width: parent.width
                  text: root.commandError
                  color: Theme.fail
                  font.family: Theme.fontFamily
                  font.pixelSize: Theme.fontSm
                  wrapMode: Text.WordWrap
                  Accessible.role: Accessible.AlertMessage
                  Accessible.name: text
                }
              }
            }
          }
        }

        Column {
          width: parent.width
          spacing: Theme.spaceSm

          Row {
            width: parent.width
            spacing: Theme.spaceMd

            Column {
              width: parent.width - taskCount.width - Theme.spaceMd
              spacing: 2

              Text {
                width: parent.width
                text: "Recent tasks"
                color: Theme.ink
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontLg
                font.weight: Theme.fontBold
              }

              Text {
                width: parent.width
                text: root.recentCount > 0
                  ? "Select a task to follow it."
                  : "No tasks yet. Start one above."
                color: Theme.inkMuted
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontSm
                elide: Text.ElideRight
              }
            }

            Text {
              id: taskCount
              anchors.verticalCenter: parent.verticalCenter
              text: root.recentCount + (root.recentCount === 1 ? " task" : " tasks")
              color: Theme.inkMuted
              font.family: Theme.fontFamily
              font.pixelSize: Theme.fontSm
            }
          }

          Rectangle {
            width: parent.width
            height: 1
            color: Theme.keyline
          }

          Column {
            id: recentList
            width: parent.width

            Repeater {
              model: root.service !== null
                ? root.service.taskNames.slice(0, 6) : []

              Rectangle {
                id: row
                readonly property var info: root.service !== null
                  ? root.service.tasks[modelData] || null : null
                readonly property bool selected: root.service !== null
                  && root.service.selectedTask === modelData
                width: recentList.width
                height: Math.max(60, rowText.implicitHeight + Theme.spaceMd * 2)
                color: rowMouse.containsMouse ? Theme.raised
                  : row.activeFocus ? Theme.selection : "transparent"
                border.width: row.activeFocus ? 2 : 0
                border.color: Theme.focus
                activeFocusOnTab: true

                Behavior on color { ColorAnimation { duration: Theme.motionFast } }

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

                Rectangle {
                  visible: row.selected
                  anchors.left: parent.left
                  anchors.top: parent.top
                  anchors.bottom: parent.bottom
                  width: 2
                  color: Theme.accent
                }

                Rectangle {
                  anchors.left: parent.left
                  anchors.right: parent.right
                  anchors.bottom: parent.bottom
                  height: 1
                  color: Theme.keyline
                }

                Row {
                  anchors.fill: parent
                  anchors.leftMargin: Theme.spaceMd
                  anchors.rightMargin: Theme.spaceMd
                  spacing: Theme.spaceSm

                  Column {
                    id: rowText
                    anchors.verticalCenter: parent.verticalCenter
                    width: row.width - Theme.spaceMd * 2 - rowBadge.width - Theme.spaceSm
                    spacing: 2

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
              }
            }

            Rectangle {
              visible: root.recentCount === 0
              width: parent.width
              height: visible ? emptyRow.implicitHeight + Theme.spaceLg * 2 : 0
              color: "transparent"

              Text {
                id: emptyRow
                x: Theme.spaceMd
                y: Theme.spaceLg
                width: parent.width - Theme.spaceMd * 2
                text: "No recent tasks. A finished or running task will appear here."
                color: Theme.inkMuted
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontSm
                wrapMode: Text.WordWrap
              }

              Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: 1
                color: Theme.keyline
              }
            }
          }
        }

        Item { width: 1; height: Theme.spaceSm }
      }
    }
  }
}
