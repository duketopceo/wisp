import QtQuick
import "../components"
import "../theme"
import "../lib/model.js" as Model

Item {
  id: root

  property var service: null

  readonly property var info: service !== null ? service.selectedTaskInfo : null
  readonly property string taskName: service !== null ? service.selectedTask : ""
  readonly property bool running: info !== null && info.status === "running"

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

        Row {
          width: parent.width
          spacing: Theme.spaceMd

          Text {
            text: "Run"
            color: Theme.ink
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontXl
            font.weight: Theme.fontBold
          }

          WBadge {
            service: root.service
            anchors.verticalCenter: parent.verticalCenter
            state: Model.badgeState(root.info)
            visible: root.info !== null
          }
        }

        WCard {
          width: parent.width
          visible: root.info === null
          title: "No task selected"
          subtitle: "Start a task on Command, then follow its steps here."
        }

        WCard {
          width: parent.width
          visible: root.info !== null
          title: root.info !== null && String(root.info.task || "").length > 0
            ? String(root.info.task) : root.taskName
          subtitle: "Task " + root.taskName

          Row {
            spacing: Theme.spaceMd

            Text {
              text: root.running
                ? "Running" + (root.info && root.info.seconds !== undefined
                    ? " · " + String(root.info.seconds) + "s" : "")
                : (root.info && root.info.status ? String(root.info.status) : "Not done")
              color: root.running ? Theme.info : Theme.inkMuted
              font.family: Theme.fontFamily
              font.pixelSize: Theme.fontSm
              font.weight: Theme.fontBold
            }

            Text {
              visible: root.info !== null && root.info.waiting === true
              text: "Waiting for input"
              color: Theme.warn
              font.family: Theme.fontFamily
              font.pixelSize: Theme.fontSm
            }
          }

          Rectangle {
            width: parent.width
            height: 2
            radius: Theme.radiusPill
            color: Theme.raised

            Rectangle {
              width: root.running ? parent.width * 0.38 : parent.width
              height: parent.height
              radius: Theme.radiusPill
              color: root.running ? Theme.info : Theme.keyline
            }
          }

          Text {
            width: parent.width
            text: root.running ? "Current step" : "Latest output"
            color: Theme.inkMuted
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSm
            font.weight: Theme.fontBold
          }

          Text {
            width: parent.width
            text: {
              if (root.info === null) return ""
              var line = Model.taskLine(root.info)
              if (line.length > 0) return line
              return root.running ? "Waiting for output…" : "No output was recorded."
            }
            color: Theme.ink
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontMd
            wrapMode: Text.WrapAnywhere
            Accessible.role: Accessible.StaticText
            Accessible.name: text
          }

          Row {
            spacing: Theme.spaceSm

            WButton {
              text: "Stop task"
              kind: "danger"
              enabled: root.running
              onClicked: if (root.service !== null) root.service.cancelTask(root.taskName)
            }

            WButton {
              text: "Refresh"
              kind: "secondary"
              onClicked: if (root.service !== null) root.service.refreshStatus()
            }
          }

          Text {
            visible: root.service !== null && root.service.runError.length > 0
            width: parent.width
            text: root.service !== null ? root.service.runError : ""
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
          title: "All tasks"
          subtitle: root.service !== null && root.service.taskNames.length > 0
            ? "Select any task to view its latest step."
            : "Tasks appear here after they start."

          Column {
            width: parent.width
            spacing: Theme.spaceXs

            Repeater {
              model: root.service !== null ? root.service.taskNames : []

              Rectangle {
                id: taskRow
                readonly property var rowInfo: root.service !== null
                  ? root.service.tasks[modelData] || null : null
                readonly property bool active: modelData === root.taskName
                width: parent.width
                height: Math.max(48, rowBody.implicitHeight + Theme.spaceMd * 2)
                radius: Theme.radiusMd
                color: active ? Theme.selection : (rowMouse.containsMouse ? Theme.raised : "transparent")
                border.width: 1
                border.color: active ? Theme.accent : Theme.keyline
                activeFocusOnTab: true

                Accessible.role: Accessible.Button
                Accessible.name: Model.taskLine(rowInfo)
                Accessible.selected: active
                Accessible.onPressAction: if (root.service !== null) root.service.selectedTask = modelData

                Keys.onReturnPressed: if (root.service !== null) root.service.selectedTask = modelData
                Keys.onSpacePressed: if (root.service !== null) root.service.selectedTask = modelData

                MouseArea {
                  id: rowMouse
                  anchors.fill: parent
                  hoverEnabled: true
                  cursorShape: Qt.PointingHandCursor
                  onPressed: taskRow.forceActiveFocus()
                  onClicked: if (root.service !== null) root.service.selectedTask = modelData
                }

                Row {
                  anchors.fill: parent
                  anchors.leftMargin: Theme.spaceMd
                  anchors.rightMargin: Theme.spaceMd
                  spacing: Theme.spaceSm

                  Column {
                    id: rowBody
                    anchors.verticalCenter: parent.verticalCenter
                    width: parent.width - rowState.width - Theme.spaceSm

                    Text {
                      width: parent.width
                      text: Model.taskLine(taskRow.rowInfo)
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
                    id: rowState
                    anchors.verticalCenter: parent.verticalCenter
                    state: Model.badgeState(taskRow.rowInfo)
                  }
                }

                Rectangle {
                  visible: taskRow.activeFocus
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
