import QtQuick
import QtQuick.Controls
import "../components"
import "../theme"
import "../lib/model.js" as Model

Item {
  id: root

  property var service: null

  readonly property var receipts: service !== null && service.receipts
    ? service.receipts : []
  readonly property var currentReceipt: service !== null ? service.receipt : null
  readonly property string selectedId: service !== null
    ? String(service.selectedReceipt || "") : ""
  readonly property string listError: service !== null
    ? String(service.receiptsError || "") : ""
  readonly property string detailError: service !== null
    ? String(service.receiptError || "") : ""
  readonly property bool receiptsLoaded: service !== null && service.receiptsLoaded
  readonly property bool receiptLoading: service !== null && service.receiptLoading

  function activate() {
    if (root.service === null) return
    root.service.loadReceipts()
    if (root.selectedId.length > 0) root.service.openReceipt(root.selectedId)
  }

  function selectTurn(turn) {
    if (root.service === null) return
    root.service.openReceipt(turn)
  }

  function retryDetail() {
    if (root.service === null || root.selectedId.length === 0) return
    root.service.openReceipt(root.selectedId)
  }

  function receiptTone(receipt) {
    if (!receipt) return Theme.inkMuted
    var status = String(receipt.status || "").toLowerCase()
    if (status === "failed" || status === "limit") return Theme.fail
    if (status === "unproven" || status === "blocked") return Theme.warn
    return Theme.inkMuted
  }

  function evidenceTone(receipt) {
    if (!receipt) return Theme.inkMuted
    var status = String(receipt.status || "").toLowerCase()
    var proof = String(receipt.proof_status || "").toLowerCase()
    if (status === "failed" || status === "limit") return Theme.fail
    if (status === "blocked" || status === "unproven") return Theme.warn
    if (status === "done" && proof === "proven") return Theme.ok
    return Theme.warn
  }

  function stepTitle(step, index) {
    var name = String(step.step || "step")
    var kind = String(step.kind || "")
    return String(index + 1) + ". " + (kind.length > 0 ? kind + " / " + name : name)
  }

  function stepMeta(step) {
    var parts = []
    if (step.ms !== undefined && step.ms !== null) parts.push(String(step.ms) + " ms")
    if (step.snapshot_id) parts.push("snapshot " + String(step.snapshot_id))
    if (step.ts) parts.push(String(step.ts))
    return parts.join(" · ")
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
          text: "Receipts"
          color: Theme.ink
          font.family: Theme.fontFamily
          font.pixelSize: Theme.fontXl
          font.weight: Theme.fontBold
        }

        Text {
          width: parent.width
          text: "See why each turn counts as done. Every result names its proof or failing check."
          color: Theme.inkMuted
          font.family: Theme.fontFamily
          font.pixelSize: Theme.fontMd
          wrapMode: Text.WordWrap
        }

        WCard {
          width: parent.width
          title: "Past turns"
          subtitle: root.receipts.length > 0
            ? "Select a turn to see its ordered trace steps."
            : "Finished turns appear here with proof evidence."

          Row {
            width: parent.width
            spacing: Theme.spaceSm

            WButton {
              text: "Refresh"
              kind: "secondary"
              enabled: root.service !== null
              onClicked: if (root.service !== null) root.service.loadReceipts()
            }

            Text {
              visible: root.service !== null && root.receiptsLoaded
              anchors.verticalCenter: parent.verticalCenter
              text: root.receipts.length === 1
                ? "1 turn" : String(root.receipts.length) + " turns"
              color: Theme.inkMuted
              font.family: Theme.fontFamily
              font.pixelSize: Theme.fontSm
            }
          }

          Text {
            visible: root.listError.length > 0
            width: parent.width
            text: root.listError
            color: Theme.fail
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSm
            wrapMode: Text.WordWrap
            Accessible.role: Accessible.AlertMessage
            Accessible.name: text
          }

          Column {
            visible: root.receipts.length > 0
            width: parent.width
            spacing: Theme.spaceXs

            Repeater {
              model: root.receipts.length > 0 ? root.receipts.slice(0, 100) : []

              Rectangle {
                id: receiptRow
                readonly property var receiptInfo: modelData
                readonly property bool active: String(receiptInfo.turn_id || "") === root.selectedId
                readonly property string rowTask: String(receiptInfo.task || "").length > 0
                  ? String(receiptInfo.task) : "Turn " + String(receiptInfo.turn_id || "")
                width: parent.width
                height: Math.max(64, rowBody.implicitHeight + Theme.spaceMd * 2)
                radius: Theme.radiusMd
                color: active ? Theme.selection
                  : (rowMouse.containsMouse ? Theme.raised : "transparent")
                border.width: 1
                border.color: active ? Theme.accent : Theme.keyline
                activeFocusOnTab: true

                Accessible.role: Accessible.Button
                Accessible.name: rowTask + ", " + Model.receiptStatusLabel(receiptInfo.status)
                Accessible.description: Model.receiptDetail(receiptInfo)
                Accessible.selected: active
                Accessible.onPressAction: root.selectTurn(receiptInfo.turn_id)

                Keys.onReturnPressed: root.selectTurn(receiptRow.receiptInfo.turn_id)
                Keys.onSpacePressed: root.selectTurn(receiptRow.receiptInfo.turn_id)

                MouseArea {
                  id: rowMouse
                  anchors.fill: parent
                  hoverEnabled: true
                  cursorShape: Qt.PointingHandCursor
                  onPressed: receiptRow.forceActiveFocus()
                  onClicked: root.selectTurn(receiptRow.receiptInfo.turn_id)
                }

                Row {
                  anchors.fill: parent
                  anchors.leftMargin: Theme.spaceMd
                  anchors.rightMargin: Theme.spaceMd
                  spacing: Theme.spaceSm

                  Column {
                    id: rowBody
                    anchors.verticalCenter: parent.verticalCenter
                    width: parent.width - rowBadge.width - Theme.spaceSm
                    spacing: Theme.spaceXs

                    Text {
                      width: parent.width
                      text: receiptRow.rowTask
                      color: Theme.ink
                      font.family: Theme.fontFamily
                      font.pixelSize: Theme.fontMd
                      font.weight: Theme.fontBold
                      elide: Text.ElideRight
                    }

                    Text {
                      width: parent.width
                      text: Model.receiptDetail(receiptRow.receiptInfo)
                      color: root.receiptTone(receiptRow.receiptInfo)
                      font.family: Theme.fontFamily
                      font.pixelSize: Theme.fontSm
                      wrapMode: Text.WordWrap
                      maximumLineCount: 2
                      elide: Text.ElideRight
                    }

                    Text {
                      width: parent.width
                      text: "Turn " + String(receiptRow.receiptInfo.turn_id || "")
                        + " · " + String(receiptRow.receiptInfo.step_count || 0) + " steps"
                      color: Theme.inkMuted
                      font.family: Theme.fontFamily
                      font.pixelSize: Theme.fontXs
                      elide: Text.ElideMiddle
                    }
                  }

                  WBadge {
                    id: rowBadge
                    anchors.verticalCenter: parent.verticalCenter
                    state: Model.receiptBadgeState(receiptRow.receiptInfo.status)
                    label: Model.receiptStatusLabel(receiptRow.receiptInfo.status)
                  }
                }

                Rectangle {
                  visible: receiptRow.activeFocus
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

        WCard {
          width: parent.width
          visible: root.receiptsLoaded && root.listError.length === 0 &&
            root.receipts.length === 0
          title: "No receipts yet"
          subtitle: "Finish a task and its proof or failing check will appear here."
        }

        WCard {
          width: parent.width
          visible: root.listError.length > 0
          title: "Trace unavailable"
          subtitle: "The core could not read the trace file."

          Row {
            spacing: Theme.spaceSm

            WBadge {
              state: "failed"
              label: "Not available"
            }

            WButton {
              text: "Try again"
              kind: "secondary"
              enabled: root.service !== null
              onClicked: if (root.service !== null) root.service.loadReceipts()
            }
          }

          Text {
            width: parent.width
            text: root.listError
            color: Theme.fail
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontMd
            wrapMode: Text.WordWrap
            Accessible.role: Accessible.AlertMessage
            Accessible.name: text
          }
        }

        WCard {
          width: parent.width
          visible: root.detailError.length > 0
          title: "Trace unavailable"
          subtitle: "This turn could not be opened."

          Row {
            spacing: Theme.spaceSm

            WBadge {
              state: "failed"
              label: "Not available"
            }

            WButton {
              text: "Try again"
              kind: "secondary"
              enabled: root.selectedId.length > 0
              onClicked: root.retryDetail()
            }
          }

          Text {
            width: parent.width
            text: root.detailError
            color: Theme.fail
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontMd
            wrapMode: Text.WordWrap
            Accessible.role: Accessible.AlertMessage
            Accessible.name: text
          }
        }

        WCard {
          width: parent.width
          visible: root.detailError.length === 0 && root.currentReceipt !== null
          title: root.currentReceipt !== null && String(root.currentReceipt.task || "").length > 0
            ? String(root.currentReceipt.task)
            : "Turn " + root.selectedId
          subtitle: "Turn " + String(root.currentReceipt !== null
            ? root.currentReceipt.turn_id || root.selectedId : root.selectedId)

          Row {
            spacing: Theme.spaceSm

            WBadge {
              visible: root.currentReceipt !== null
              state: root.currentReceipt !== null
                ? Model.receiptBadgeState(root.currentReceipt.status) : "notDone"
              label: root.currentReceipt !== null
                ? Model.receiptStatusLabel(root.currentReceipt.status) : "Not done"
            }

            WBadge {
              visible: root.currentReceipt !== null
              state: root.currentReceipt !== null
                ? Model.proofBadgeState(root.currentReceipt.proof_status) : "notDone"
              label: root.currentReceipt !== null
                ? Model.proofLabel(root.currentReceipt.proof_status) : "No proof"
            }
          }

          Text {
            visible: root.currentReceipt !== null &&
              String(root.currentReceipt.summary || "").length > 0
            width: parent.width
            text: root.currentReceipt !== null ? String(root.currentReceipt.summary || "") : ""
            color: Theme.ink
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontMd
            wrapMode: Text.WordWrap
          }

          Text {
            visible: root.currentReceipt !== null &&
              String(root.currentReceipt.failing_check || "").length > 0
            width: parent.width
            text: "Failing check"
            color: root.evidenceTone(root.currentReceipt)
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSm
            font.weight: Theme.fontBold
          }

          Text {
            visible: root.currentReceipt !== null &&
              String(root.currentReceipt.failing_check || "").length > 0
            width: parent.width
            text: root.currentReceipt !== null
              ? String(root.currentReceipt.failing_check || "") : ""
            color: root.evidenceTone(root.currentReceipt)
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontMd
            wrapMode: Text.WrapAnywhere
            Accessible.role: Accessible.StaticText
            Accessible.name: text
          }

          Text {
            visible: root.currentReceipt !== null &&
              String(root.currentReceipt.evidence_excerpt || "").length > 0
            width: parent.width
            text: "Proof evidence"
            color: root.evidenceTone(root.currentReceipt)
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSm
            font.weight: Theme.fontBold
          }

          Text {
            visible: root.currentReceipt !== null &&
              String(root.currentReceipt.evidence_excerpt || "").length > 0
            width: parent.width
            text: root.currentReceipt !== null
              ? String(root.currentReceipt.evidence_excerpt || "") : ""
            color: root.evidenceTone(root.currentReceipt)
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontMd
            wrapMode: Text.WrapAnywhere
            Accessible.role: Accessible.StaticText
            Accessible.name: text
          }

          Rectangle {
            width: parent.width
            height: 1
            color: Theme.keyline
          }

          Text {
            width: parent.width
            text: "Trace steps"
            color: Theme.inkMuted
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSm
            font.weight: Theme.fontBold
          }

          Text {
            visible: root.currentReceipt !== null &&
              (!root.currentReceipt.steps || root.currentReceipt.steps.length === 0)
            width: parent.width
            text: "No trace steps were recorded."
            color: Theme.inkMuted
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontMd
          }

          Column {
            width: parent.width
            spacing: Theme.spaceSm

            Repeater {
              model: root.currentReceipt !== null && root.currentReceipt.steps
                ? root.currentReceipt.steps : []

              Rectangle {
                width: parent.width
                height: stepBody.implicitHeight + Theme.spaceMd * 2
                radius: Theme.radiusMd
                color: "transparent"
                border.width: 1
                border.color: Theme.keyline

                Column {
                  id: stepBody
                  x: Theme.spaceMd
                  y: Theme.spaceMd
                  width: parent.width - Theme.spaceMd * 2
                  spacing: Theme.spaceXs

                  Text {
                    width: parent.width
                    text: root.stepTitle(modelData, index)
                    color: Theme.ink
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontSm
                    font.weight: Theme.fontBold
                    elide: Text.ElideRight
                  }

                  Text {
                    width: parent.width
                    text: String(modelData.detail || "")
                    color: Theme.ink
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontMd
                    wrapMode: Text.WrapAnywhere
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                  }

                  Text {
                    visible: root.stepMeta(modelData).length > 0
                    width: parent.width
                    text: root.stepMeta(modelData)
                    color: Theme.inkMuted
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontXs
                    elide: Text.ElideMiddle
                  }
                }
              }
            }
          }
        }

        WCard {
          width: parent.width
          visible: root.currentReceipt === null && root.detailError.length === 0 &&
            root.listError.length === 0 && root.receipts.length > 0 &&
            root.selectedId.length === 0
          title: "Select a turn"
          subtitle: "Open a past turn to see its proof and ordered trace steps."
        }

        Text {
          visible: root.receiptLoading
          width: parent.width
          text: "Loading receipt…"
          color: Theme.inkMuted
          font.family: Theme.fontFamily
          font.pixelSize: Theme.fontSm
        }
      }
    }
  }
}
