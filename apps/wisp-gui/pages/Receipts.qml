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
  readonly property bool listLoading: service !== null && !receiptsLoaded &&
    listError.length === 0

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

  function stepTitle(step) {
    var name = String(step.step || root.tr("ui.receipts.step"))
    var kind = String(step.kind || "")
    return kind.length > 0 ? kind + " / " + name : name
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

    Column {
      id: pageHeader
      anchors.left: parent.left
      anchors.right: parent.right
      anchors.top: parent.top
      anchors.leftMargin: Theme.spaceXl
      anchors.rightMargin: Theme.spaceXl
      anchors.topMargin: Theme.spaceXl
      spacing: Theme.spaceXs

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

      readonly property real listWidth: Math.max(220, Math.min(280, width / 3))

      Item {
        id: listPane
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: workspace.listWidth

        Column {
          id: listHeader
          width: parent.width
          spacing: Theme.spaceXs

          Text {
            textFormat: Text.PlainText
            width: parent.width
            text: root.tr("ui.receipts.past")
            color: Theme.ink
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontLg
            font.weight: Theme.fontBold
            elide: Text.ElideRight
          }

          Text {
            textFormat: Text.PlainText
            width: parent.width
            text: root.receipts.length > 0
              ? root.tr("ui.receipts.past.hint")
              : root.tr("ui.receipts.past.empty_hint")
            color: Theme.inkMuted
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSm
            wrapMode: Text.WordWrap
          }

          Row {
            width: parent.width
            spacing: Theme.spaceSm

            WButton {
              id: refreshButton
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
              width: parent.width - refreshButton.width - Theme.spaceSm
              text: root.receipts.length === 1
                ? "1 " + root.tr("ui.receipts.turn_one")
                : String(root.receipts.length) + " " + root.tr("ui.receipts.turns")
              color: Theme.inkMuted
              font.family: Theme.fontFamily
              font.pixelSize: Theme.fontSm
              elide: Text.ElideRight
            }
          }
        }

        Rectangle {
          id: listRule
          anchors.left: parent.left
          anchors.right: parent.right
          anchors.top: listHeader.bottom
          anchors.topMargin: Theme.spaceSm
          height: 1
          color: Theme.keyline
        }

        Flickable {
          anchors.left: parent.left
          anchors.right: parent.right
          anchors.top: listRule.bottom
          anchors.bottom: parent.bottom
          anchors.topMargin: 1
          contentWidth: width
          contentHeight: listBody.implicitHeight
          clip: true
          boundsBehavior: Flickable.StopAtBounds
          ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

          Column {
            id: listBody
            width: parent.width
            spacing: Theme.spaceSm

            Text {
              textFormat: Text.PlainText
              visible: root.listLoading
              width: parent.width
              topPadding: Theme.spaceSm
              bottomPadding: Theme.spaceSm
              text: root.tr("ui.receipts.loading.list")
              color: Theme.inkMuted
              font.family: Theme.fontFamily
              font.pixelSize: Theme.fontSm
              wrapMode: Text.WordWrap
            }

            WCard {
              width: parent.width
              visible: root.listError.length > 0
              title: root.tr("ui.receipts.unavailable")
              subtitle: root.tr("ui.receipts.unavailable.list_hint")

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

              Text {
                textFormat: Text.PlainText
                width: parent.width
                text: root.listError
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
              visible: root.receiptsLoaded && root.listError.length === 0 &&
                root.receipts.length === 0
              title: root.tr("ui.receipts.no_receipts")
              subtitle: root.tr("ui.receipts.no_receipts.hint")
            }

            Column {
              id: receiptList
              visible: root.receipts.length > 0 && root.listError.length === 0
              width: parent.width

              Repeater {
                model: root.receipts.length > 0 ? root.receipts.slice(0, 100) : []

                Rectangle {
                  id: receiptRow
                  readonly property var receiptInfo: modelData
                  readonly property bool active: String(receiptInfo.turn_id || "") === root.selectedId
                  readonly property string rowTask: String(receiptInfo.task || "").length > 0
                    ? String(receiptInfo.task)
                    : root.tr("ui.receipts.turn") + " " + String(receiptInfo.turn_id || "")
                  width: receiptList.width
                  height: Math.max(76, rowBody.implicitHeight + Theme.spaceMd * 2)
                  color: active ? Theme.selection
                    : rowMouse.containsMouse ? Theme.raised : "transparent"
                  border.width: activeFocus ? 2 : 0
                  border.color: Theme.focus
                  activeFocusOnTab: true

                  Behavior on color { ColorAnimation { duration: Theme.motionFast } }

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

                  Rectangle {
                    visible: receiptRow.active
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
                    width: parent.width - Theme.spaceMd * 2
                    spacing: Theme.spaceXs

                    Text {
                      textFormat: Text.PlainText
                      width: parent.width
                      text: receiptRow.rowTask
                      color: Theme.ink
                      font.family: Theme.fontFamily
                      font.pixelSize: Theme.fontMd
                      font.weight: Theme.fontBold
                      wrapMode: Text.WordWrap
                      maximumLineCount: 2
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

                    Row {
                      width: parent.width
                      spacing: Theme.spaceSm

                      Text {
                        textFormat: Text.PlainText
                        width: parent.width - rowBadge.width - Theme.spaceSm
                        anchors.verticalCenter: parent.verticalCenter
                        text: root.tr("ui.receipts.turn") + " "
                          + String(receiptRow.receiptInfo.turn_id || "") + " · "
                          + String(receiptRow.receiptInfo.step_count || 0) + " "
                          + root.tr(Number(receiptRow.receiptInfo.step_count) === 1
                            ? "ui.receipts.step" : "ui.receipts.steps")
                        color: Theme.inkMuted
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fontXs
                        wrapMode: Text.WordWrap
                        maximumLineCount: 2
                      }

                      WBadge {
                        id: rowBadge
                        service: root.service
                        anchors.verticalCenter: parent.verticalCenter
                        state: Model.receiptBadgeState(receiptRow.receiptInfo.status)
                      }
                    }
                  }
                }
              }
            }
          }
        }
      }

      Rectangle {
        id: paneRule
        x: listPane.width + Theme.spaceLg / 2
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: 1
        color: Theme.keyline
      }

      Item {
        id: detailPane
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: workspace.width - workspace.listWidth - Theme.spaceLg

        Flickable {
          anchors.fill: parent
          contentWidth: width
          contentHeight: detailBody.implicitHeight
          clip: true
          boundsBehavior: Flickable.StopAtBounds
          ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

          Column {
            id: detailBody
            width: parent.width
            spacing: Theme.spaceMd

            WCard {
              width: parent.width
              visible: root.detailError.length > 0
              title: root.tr("ui.receipts.unavailable")
              subtitle: root.tr("ui.receipts.unavailable.detail_hint")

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

            Text {
              textFormat: Text.PlainText
              visible: root.detailError.length === 0 && root.receiptLoading
              width: parent.width
              text: root.tr("ui.receipts.loading")
              color: Theme.inkMuted
              font.family: Theme.fontFamily
              font.pixelSize: Theme.fontSm
            }

            Column {
              visible: root.detailError.length === 0 && !root.receiptLoading &&
                root.currentReceipt !== null
              width: parent.width
              spacing: Theme.spaceMd

              Column {
                width: parent.width
                spacing: Theme.spaceXs

                Text {
                  textFormat: Text.PlainText
                  width: parent.width
                  text: root.currentReceipt !== null &&
                    String(root.currentReceipt.task || "").length > 0
                    ? String(root.currentReceipt.task)
                    : root.tr("ui.receipts.turn") + " " + root.selectedId
                  color: Theme.ink
                  font.family: Theme.fontFamily
                  font.pixelSize: Theme.fontXl
                  font.weight: Theme.fontBold
                  wrapMode: Text.WordWrap
                }

                Text {
                  textFormat: Text.PlainText
                  width: parent.width
                  text: root.tr("ui.receipts.turn") + " " + String(
                    root.currentReceipt !== null
                      ? root.currentReceipt.turn_id || root.selectedId
                      : root.selectedId)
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
                text: root.currentReceipt !== null
                  ? String(root.currentReceipt.summary || "") : ""
                color: Theme.ink
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontMd
                wrapMode: Text.WordWrap
              }

              Rectangle {
                visible: root.currentReceipt !== null &&
                  String(root.currentReceipt.failing_check || "").length > 0
                width: parent.width
                height: visible ? failingBody.implicitHeight + Theme.spaceMd * 2 : 0
                color: Theme.surface
                radius: Theme.radiusMd
                border.width: 1
                border.color: root.evidenceTone(root.currentReceipt)

                Rectangle {
                  anchors.left: parent.left
                  anchors.top: parent.top
                  anchors.bottom: parent.bottom
                  anchors.topMargin: Theme.radiusMd
                  anchors.bottomMargin: Theme.radiusMd
                  width: 3
                  color: root.evidenceTone(root.currentReceipt)
                }

                Column {
                  id: failingBody
                  x: Theme.spaceLg
                  y: Theme.spaceMd
                  width: parent.width - Theme.spaceLg * 2
                  spacing: Theme.spaceXs

                  Text {
                    textFormat: Text.PlainText
                    width: parent.width
                    text: root.tr("ui.receipts.failing_check")
                    color: root.evidenceTone(root.currentReceipt)
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontSm
                    font.weight: Theme.fontBold
                  }

                  Text {
                    textFormat: Text.PlainText
                    width: parent.width
                    text: root.currentReceipt !== null
                      ? String(root.currentReceipt.failing_check || "") : ""
                    color: Theme.ink
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontMd
                    wrapMode: Text.WrapAnywhere
                    Accessible.role: Accessible.AlertMessage
                    Accessible.name: text
                  }
                }
              }

              Rectangle {
                visible: root.currentReceipt !== null &&
                  String(root.currentReceipt.evidence_excerpt || "").length > 0
                width: parent.width
                height: visible ? evidenceBody.implicitHeight + Theme.spaceMd * 2 : 0
                color: Theme.surface
                radius: Theme.radiusMd
                border.width: 1
                border.color: root.evidenceTone(root.currentReceipt)

                Rectangle {
                  anchors.left: parent.left
                  anchors.top: parent.top
                  anchors.bottom: parent.bottom
                  anchors.topMargin: Theme.radiusMd
                  anchors.bottomMargin: Theme.radiusMd
                  width: 3
                  color: root.evidenceTone(root.currentReceipt)
                }

                Column {
                  id: evidenceBody
                  x: Theme.spaceLg
                  y: Theme.spaceMd
                  width: parent.width - Theme.spaceLg * 2
                  spacing: Theme.spaceXs

                  Text {
                    textFormat: Text.PlainText
                    width: parent.width
                    text: root.tr("ui.receipts.evidence")
                    color: root.evidenceTone(root.currentReceipt)
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontSm
                    font.weight: Theme.fontBold
                  }

                  Text {
                    textFormat: Text.PlainText
                    width: parent.width
                    text: root.currentReceipt !== null
                      ? String(root.currentReceipt.evidence_excerpt || "") : ""
                    color: Theme.ink
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontMd
                    wrapMode: Text.WrapAnywhere
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                  }
                }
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
                id: stepsList
                width: parent.width

                Repeater {
                  model: root.currentReceipt !== null && root.currentReceipt.steps
                    ? root.currentReceipt.steps : []

                  Rectangle {
                    id: stepRow
                    readonly property var stepInfo: modelData
                    width: stepsList.width
                    height: Math.max(48, stepBody.implicitHeight + Theme.spaceMd * 2)
                    color: "transparent"

                    Rectangle {
                      anchors.left: parent.left
                      anchors.right: parent.right
                      anchors.bottom: parent.bottom
                      height: 1
                      color: Theme.keyline
                    }

                    Row {
                      anchors.left: parent.left
                      anchors.right: parent.right
                      anchors.top: parent.top
                      anchors.topMargin: Theme.spaceMd
                      spacing: Theme.spaceMd

                      Text {
                        textFormat: Text.PlainText
                        width: 24
                        text: String(index + 1)
                        horizontalAlignment: Text.AlignRight
                        color: Theme.inkMuted
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fontSm
                        font.weight: Theme.fontBold
                      }

                      Column {
                        id: stepBody
                        width: parent.width - 24 - Theme.spaceMd
                        spacing: Theme.spaceXs

                        Text {
                          textFormat: Text.PlainText
                          width: parent.width
                          text: root.stepTitle(stepRow.stepInfo)
                          color: Theme.ink
                          font.family: Theme.fontFamily
                          font.pixelSize: Theme.fontSm
                          font.weight: Theme.fontBold
                          wrapMode: Text.WordWrap
                        }

                        Text {
                          textFormat: Text.PlainText
                          width: parent.width
                          text: String(stepRow.stepInfo.detail || "")
                          color: Theme.ink
                          font.family: Theme.fontFamily
                          font.pixelSize: Theme.fontMd
                          wrapMode: Text.WrapAnywhere
                          Accessible.role: Accessible.StaticText
                          Accessible.name: text
                        }

                        Text {
                          textFormat: Text.PlainText
                          visible: root.stepMeta(stepRow.stepInfo).length > 0
                          width: parent.width
                          text: root.stepMeta(stepRow.stepInfo)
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
            }

            WCard {
              width: parent.width
              visible: root.receiptsLoaded && root.receipts.length > 0 &&
                root.currentReceipt === null && !root.receiptLoading &&
                root.detailError.length === 0 && root.listError.length === 0 &&
                root.selectedId.length === 0
              title: root.tr("ui.receipts.select")
              subtitle: root.tr("ui.receipts.select.hint")
            }
          }
        }
      }
    }
  }
}
