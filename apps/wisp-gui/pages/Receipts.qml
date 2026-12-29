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

  function tr(key) {
    return root.service !== null ? root.service.ui(key) : key
  }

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
    var name = String(step.step || root.tr("ui.receipts.step"))
    var kind = String(step.kind || "")
    return String(index + 1) + ". " + (kind.length > 0 ? kind + " / " + name : name)
  }

  function stepMeta(step) {
    var parts = []
    if (step.ms !== undefined && step.ms !== null) {
      parts.push(String(step.ms) + " " + root.tr("ui.receipts.ms"))
    }
    if (step.snapshot_id) {
      parts.push(root.tr("ui.receipts.snapshot") + " " + String(step.snapshot_id))
    }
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
          textFormat: Text.PlainText
          width: parent.width
          text: root.tr("ui.receipts.title")
          color: Theme.ink
          font.family: Theme.fontFamily
          font.pixelSize: Theme.fontXl
          font.weight: Theme.fontBold
        }

        Text {
          textFormat: Text.PlainText
          width: parent.width
          text: root.tr("ui.receipts.subtitle")
          color: Theme.inkMuted
          font.family: Theme.fontFamily
          font.pixelSize: Theme.fontMd
          wrapMode: Text.WordWrap
        }

        WCard {
          width: parent.width
          title: root.tr("ui.receipts.past")
          subtitle: root.receipts.length > 0
            ? root.tr("ui.receipts.past.hint")
            : root.tr("ui.receipts.past.empty_hint")

          Row {
            width: parent.width
            spacing: Theme.spaceSm

            WButton {
              text: root.tr("ui.receipts.refresh")
              kind: "secondary"
              enabled: root.service !== null
              onClicked: if (root.service !== null) root.service.loadReceipts()
            }

            Text {
              textFormat: Text.PlainText
              visible: root.service !== null && root.receiptsLoaded &&
                root.listError.length === 0
              anchors.verticalCenter: parent.verticalCenter
              text: root.receipts.length === 1
                ? "1 " + root.tr("ui.receipts.turn_one")
                : String(root.receipts.length) + " " + root.tr("ui.receipts.turns")
              color: Theme.inkMuted
              font.family: Theme.fontFamily
              font.pixelSize: Theme.fontSm
            }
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
                  ? String(receiptInfo.task)
                  : root.tr("ui.receipts.turn") + " " + String(receiptInfo.turn_id || "")
                width: parent.width
                height: Math.max(64, rowBody.implicitHeight + Theme.spaceMd * 2)
                radius: Theme.radiusMd
                color: active ? Theme.selection
                  : (rowMouse.containsMouse ? Theme.raised : "transparent")
                border.width: 1
                border.color: active ? Theme.accent : Theme.keyline
                activeFocusOnTab: true

                Accessible.role: Accessible.Button
                Accessible.name: rowTask + ", " + root.tr(Model.receiptStatusKey(receiptInfo.status))
                Accessible.description: Model.receiptDetail(receiptInfo, root.tr)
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
                      textFormat: Text.PlainText
                      width: parent.width
                      text: receiptRow.rowTask
                      color: Theme.ink
                      font.family: Theme.fontFamily
                      font.pixelSize: Theme.fontMd
                      font.weight: Theme.fontBold
                      elide: Text.ElideRight
                    }

                    Text {
                      textFormat: Text.PlainText
                      width: parent.width
                      text: Model.receiptDetail(receiptRow.receiptInfo, root.tr)
                      color: root.receiptTone(receiptRow.receiptInfo)
                      font.family: Theme.fontFamily
                      font.pixelSize: Theme.fontSm
                      wrapMode: Text.WordWrap
                      maximumLineCount: 2
                      elide: Text.ElideRight
                    }

                    Text {
                      textFormat: Text.PlainText
                      width: parent.width
                      text: root.tr("ui.receipts.turn") + " "
                        + String(receiptRow.receiptInfo.turn_id || "") + " · "
                        + String(receiptRow.receiptInfo.step_count || 0) + " "
                        + root.tr(Number(receiptRow.receiptInfo.step_count) === 1
                          ? "ui.receipts.step" : "ui.receipts.steps")
                      color: Theme.inkMuted
                      font.family: Theme.fontFamily
                      font.pixelSize: Theme.fontXs
                      elide: Text.ElideMiddle
                    }
                  }

                  WBadge {
                    id: rowBadge
                    anchors.verticalCenter: parent.verticalCenter
                    service: root.service
                    state: Model.receiptBadgeState(receiptRow.receiptInfo.status)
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
          title: root.tr("ui.receipts.no_receipts")
          subtitle: root.tr("ui.receipts.no_receipts.hint")
        }

        WCard {
          width: parent.width
          visible: root.listError.length > 0
          title: root.tr("ui.receipts.unavailable")
          subtitle: root.tr("ui.receipts.unavailable.list_hint")

          Row {
            spacing: Theme.spaceSm

            WBadge {
              service: root.service
              state: "failed"
              label: root.tr("ui.receipts.not_available")
            }

            WButton {
              text: root.tr("ui.receipts.try_again")
              kind: "secondary"
              enabled: root.service !== null
              onClicked: if (root.service !== null) root.service.loadReceipts()
            }
          }

          Text {
            textFormat: Text.PlainText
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
          title: root.tr("ui.receipts.unavailable")
          subtitle: root.tr("ui.receipts.unavailable.detail_hint")

          Row {
            spacing: Theme.spaceSm

            WBadge {
              service: root.service
              state: "failed"
              label: root.tr("ui.receipts.not_available")
            }

            WButton {
              text: root.tr("ui.receipts.try_again")
              kind: "secondary"
              enabled: root.selectedId.length > 0
              onClicked: root.retryDetail()
            }
          }

          Text {
            textFormat: Text.PlainText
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
            : root.tr("ui.receipts.turn") + " " + root.selectedId
          subtitle: root.tr("ui.receipts.turn") + " " + String(root.currentReceipt !== null
            ? root.currentReceipt.turn_id || root.selectedId : root.selectedId)

          Row {
            spacing: Theme.spaceSm

            WBadge {
              visible: root.currentReceipt !== null
              service: root.service
              state: root.currentReceipt !== null
                ? Model.receiptBadgeState(root.currentReceipt.status) : "notDone"
            }

            WBadge {
              visible: root.currentReceipt !== null
              service: root.service
              state: root.currentReceipt !== null
                ? Model.proofBadgeState(root.currentReceipt.proof_status) : "notDone"
              label: root.tr(Model.proofKey(root.currentReceipt !== null
                ? root.currentReceipt.proof_status : ""))
            }
          }

          Text {
            textFormat: Text.PlainText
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
            textFormat: Text.PlainText
            visible: root.currentReceipt !== null &&
              String(root.currentReceipt.failing_check || "").length > 0
            width: parent.width
            text: root.tr("ui.receipts.failing_check")
            color: root.evidenceTone(root.currentReceipt)
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSm
            font.weight: Theme.fontBold
          }

          Text {
            textFormat: Text.PlainText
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
            textFormat: Text.PlainText
            visible: root.currentReceipt !== null &&
              String(root.currentReceipt.evidence_excerpt || "").length > 0
            width: parent.width
            text: root.tr("ui.receipts.evidence")
            color: root.evidenceTone(root.currentReceipt)
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSm
            font.weight: Theme.fontBold
          }

          Text {
            textFormat: Text.PlainText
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
            textFormat: Text.PlainText
            width: parent.width
            text: root.tr("ui.receipts.trace_steps")
            color: Theme.inkMuted
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSm
            font.weight: Theme.fontBold
          }

          Text {
            textFormat: Text.PlainText
            visible: root.currentReceipt !== null &&
              (!root.currentReceipt.steps || root.currentReceipt.steps.length === 0)
            width: parent.width
            text: root.tr("ui.receipts.no_steps")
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
                    textFormat: Text.PlainText
                    width: parent.width
                    text: root.stepTitle(modelData, index)
                    color: Theme.ink
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontSm
                    font.weight: Theme.fontBold
                    elide: Text.ElideRight
                  }

                  Text {
                    textFormat: Text.PlainText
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
                    textFormat: Text.PlainText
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
          title: root.tr("ui.receipts.select")
          subtitle: root.tr("ui.receipts.select.hint")
        }

        Text {
          textFormat: Text.PlainText
          visible: root.receiptLoading
          width: parent.width
          text: root.tr("ui.receipts.loading")
          color: Theme.inkMuted
          font.family: Theme.fontFamily
          font.pixelSize: Theme.fontSm
        }
      }
    }
  }
}
