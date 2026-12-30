import QtQuick
import QtQuick.Controls
import "../components"
import "../theme"
import "../lib/model.js" as Model

Item {
  id: root

  property var service: null

  readonly property var info: service !== null ? service.selectedTaskInfo : null
  readonly property string taskName: service !== null
    ? String(service.selectedTask || "") : ""
  readonly property bool running: info !== null && info.status === "running"
  readonly property string runError: service !== null
    ? String(service.runError || "") : ""
  readonly property string taskTitle: info !== null &&
    String(info.task || "").length > 0 ? String(info.task) : root.taskName
  readonly property bool hasElapsed: info !== null &&
    info.seconds !== undefined && info.seconds !== null &&
    String(info.seconds).length > 0
  readonly property string elapsedText: hasElapsed
    ? String(info.seconds) + "s elapsed" : ""

  function selectTask(name) {
    if (root.service !== null) root.service.selectedTask = name
  }

  Rectangle {
    anchors.fill: parent
    color: Theme.canvas

    Column {
      id: pageHeader
      anchors.left: parent.left
      anchors.right: parent.right
      anchors.top: parent.top
      anchors.leftMargin: Theme.spaceXl
      anchors.rightMargin: Theme.spaceXl
      anchors.topMargin: Theme.spaceXl
      spacing: Theme.spaceXs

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

      Text {
        width: parent.width
        text: "Inspect the selected task and switch between tracked tasks."
        color: Theme.inkMuted
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fontMd
        elide: Text.ElideRight
      }
    }

    Item {
      id: workspace
      anchors.left: parent.left
      anchors.right: parent.right
      anchors.top: pageHeader.bottom
      anchors.bottom: parent.bottom
      anchors.leftMargin: Theme.spaceXl
      anchors.rightMargin: Theme.spaceXl
      anchors.topMargin: Theme.spaceLg
      anchors.bottomMargin: Theme.spaceLg

      readonly property real ledgerWidth: Math.max(220, Math.min(280, width / 3))

      Item {
        id: inspectorPane
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: parent.width - workspace.ledgerWidth - Theme.spaceLg

        Flickable {
          anchors.fill: parent
          contentWidth: width
          contentHeight: inspectorBody.implicitHeight
          clip: true
          boundsBehavior: Flickable.StopAtBounds
          ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

          Column {
            id: inspectorBody
            width: parent.width
            spacing: Theme.spaceLg

            WCard {
              width: parent.width
              visible: root.info === null
              title: "No task selected"
              subtitle: "Start a task on Command, then follow its steps here."
            }

            Column {
              visible: root.info !== null
              width: parent.width
              spacing: Theme.spaceMd

              Column {
                width: parent.width
                spacing: Theme.spaceXs

                Text {
                  width: parent.width
                  text: root.taskTitle
                  color: Theme.ink
                  font.family: Theme.fontFamily
                  font.pixelSize: Theme.fontXl
                  font.weight: Theme.fontBold
                  wrapMode: Text.Wrap
                }

                Text {
                  width: parent.width
                  text: "Task " + root.taskName
                  color: Theme.inkMuted
                  font.family: Theme.fontFamily
                  font.pixelSize: Theme.fontSm
                  elide: Text.ElideMiddle
                  Accessible.role: Accessible.StaticText
                  Accessible.name: text
                }
              }

              Row {
                width: parent.width
                spacing: Theme.spaceMd

                WBadge {
                  service: root.service
                  state: Model.badgeState(root.info)
                }

                Text {
                  visible: root.hasElapsed
                  anchors.verticalCenter: parent.verticalCenter
                  text: root.elapsedText
                  color: Theme.inkMuted
                  font.family: Theme.fontFamily
                  font.pixelSize: Theme.fontSm
                  font.weight: Theme.fontBold
                }
              }

              Rectangle {
                visible: root.info !== null && root.info.waiting === true
                width: parent.width
                height: visible ? waitingRow.implicitHeight + Theme.spaceSm * 2 : 0
                color: Theme.surface
                radius: Theme.radiusSm
                border.width: 1
                border.color: Theme.warn

                Rectangle {
                  anchors.left: parent.left
                  anchors.top: parent.top
                  anchors.bottom: parent.bottom
                  width: 3
                  color: Theme.warn
                }

                Row {
                  id: waitingRow
                  x: Theme.spaceMd
                  y: Theme.spaceSm
                  width: parent.width - Theme.spaceMd * 2
                  spacing: Theme.spaceSm

                  Rectangle {
                    anchors.verticalCenter: parent.verticalCenter
                    width: 8
                    height: 8
                    radius: Theme.radiusPill
                    color: Theme.warn
                  }

                  Text {
                    width: parent.width - 8 - Theme.spaceSm
                    text: "Waiting for input"
                    color: Theme.warn
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontSm
                    font.weight: Theme.fontBold
                    wrapMode: Text.WordWrap
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                  }
                }
              }

              Rectangle {
                width: parent.width
                height: outputBody.implicitHeight + Theme.spaceLg * 2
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
                  color: root.running ? Theme.info
                    : root.info && root.info.waiting === true ? Theme.warn : Theme.keyline
                }

                Column {
                  id: outputBody
                  x: Theme.spaceLg
                  y: Theme.spaceLg
                  width: parent.width - Theme.spaceLg * 2
                  spacing: Theme.spaceSm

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
                }
              }

              Row {
                spacing: Theme.spaceSm

                WButton {
                  text: "Stop task"
                  kind: "danger"
                  enabled: root.running
                  onClicked: {
                    if (root.service !== null) root.service.cancelTask(root.taskName)
                  }
                }

                WButton {
                  text: "Refresh"
                  kind: "secondary"
                  enabled: root.service !== null
                  onClicked: if (root.service !== null) root.service.refreshStatus()
                }
              }

              Rectangle {
                visible: root.runError.length > 0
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

                  Text {
                    width: parent.width
                    text: root.runError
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
        }
      }

      Rectangle {
        id: paneRule
        x: inspectorPane.width + (workspace.width - inspectorPane.width - workspace.ledgerWidth) / 2
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: 1
        color: Theme.keyline
      }

      Item {
        id: ledgerPane
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: workspace.ledgerWidth

        Column {
          id: ledgerHeader
          width: parent.width
          spacing: Theme.spaceXs

          Row {
            width: parent.width
            spacing: Theme.spaceSm

            Text {
              width: parent.width - taskTotal.width - Theme.spaceSm
              text: "All tasks"
              color: Theme.ink
              font.family: Theme.fontFamily
              font.pixelSize: Theme.fontLg
              font.weight: Theme.fontBold
              elide: Text.ElideRight
            }

            Text {
              id: taskTotal
              anchors.bottom: parent.bottom
              text: root.service !== null ? String(root.service.taskNames.length) : "0"
              color: Theme.inkMuted
              font.family: Theme.fontFamily
              font.pixelSize: Theme.fontSm
            }
          }

          Text {
            width: parent.width
            text: root.service !== null && root.service.taskNames.length > 0
              ? "Select any task to view its latest step."
              : "Tasks appear here after they start."
            color: Theme.inkMuted
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSm
            wrapMode: Text.WordWrap
          }
        }

        Rectangle {
          id: ledgerRule
          anchors.left: parent.left
          anchors.right: parent.right
          anchors.top: ledgerHeader.bottom
          anchors.topMargin: Theme.spaceSm
          height: 1
          color: Theme.keyline
        }

        Flickable {
          anchors.left: parent.left
          anchors.right: parent.right
          anchors.top: ledgerRule.bottom
          anchors.bottom: parent.bottom
          anchors.topMargin: 1
          contentWidth: width
          contentHeight: taskList.implicitHeight
          clip: true
          boundsBehavior: Flickable.StopAtBounds
          ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

          Column {
            id: taskList
            width: parent.width

            Repeater {
              model: root.service !== null ? root.service.taskNames : []

              Rectangle {
                id: taskRow
                readonly property var rowInfo: root.service !== null
                  ? root.service.tasks[modelData] || null : null
                readonly property bool active: modelData === root.taskName
                width: taskList.width
                height: Math.max(64, rowBody.implicitHeight + Theme.spaceMd * 2)
                color: taskRow.active ? Theme.selection
                  : rowMouse.containsMouse ? Theme.raised : "transparent"
                border.width: taskRow.activeFocus ? 2 : 0
                border.color: Theme.focus
                activeFocusOnTab: true

                Behavior on color { ColorAnimation { duration: Theme.motionFast } }

                Accessible.role: Accessible.Button
                Accessible.name: Model.taskLine(taskRow.rowInfo)
                Accessible.selected: taskRow.active
                Accessible.onPressAction: root.selectTask(modelData)

                Keys.onReturnPressed: root.selectTask(modelData)
                Keys.onSpacePressed: root.selectTask(modelData)

                MouseArea {
                  id: rowMouse
                  anchors.fill: parent
                  hoverEnabled: true
                  cursorShape: Qt.PointingHandCursor
                  onPressed: taskRow.forceActiveFocus()
                  onClicked: root.selectTask(modelData)
                }

                Rectangle {
                  visible: taskRow.active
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

                Column {
                  id: rowBody
                  x: Theme.spaceMd
                  anchors.verticalCenter: parent.verticalCenter
                  width: taskRow.width - Theme.spaceMd * 2
                  spacing: Theme.spaceXs

                  Text {
                    width: parent.width
                    text: Model.taskLine(taskRow.rowInfo)
                    color: Theme.ink
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontMd
                    wrapMode: Text.WordWrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                  }

                  Row {
                    width: parent.width
                    spacing: Theme.spaceSm

                    Text {
                      width: parent.width - rowState.width - Theme.spaceSm
                      anchors.verticalCenter: parent.verticalCenter
                      text: modelData
                      color: Theme.inkMuted
                      font.family: Theme.fontFamily
                      font.pixelSize: Theme.fontSm
                      elide: Text.ElideMiddle
                    }

                    WBadge {
                      service: root.service
                      id: rowState
                      anchors.verticalCenter: parent.verticalCenter
                      state: Model.badgeState(taskRow.rowInfo)
                    }
                  }
                }
              }
            }

            Rectangle {
              visible: root.service === null || root.service.taskNames.length === 0
              width: parent.width
              height: visible ? emptyLedger.implicitHeight + Theme.spaceLg * 2 : 0
              color: "transparent"

              Text {
                id: emptyLedger
                x: Theme.spaceSm
                y: Theme.spaceLg
                width: parent.width - Theme.spaceSm * 2
                text: "Tasks appear here after they start."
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
      }
    }
  }
}
