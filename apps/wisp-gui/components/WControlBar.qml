import QtQuick
import "../theme"
import "../lib/model.js" as Model

Rectangle {
  id: root

  property var service: null
  signal openBudget()
  signal closeRequested()

  readonly property var state: service && service.state ? service.state : ({})
  readonly property string status: String(state.status || "idle").toLowerCase()
  readonly property string action: Model.statusAction(status)
  readonly property var hotkeys: Model.hotkeyInfo(service ? service.config : ({}))
  readonly property var spend: Model.spendSummary(state)
  readonly property string statusWord: service && service.online
    ? service.ui("status." + status) : service ? service.ui("status.offline") : "offline"
  readonly property color statusTone: !service || !service.online
    ? Theme.warn : status === "error" ? Theme.fail
    : status === "listening" ? Theme.accent
    : status === "acting" || status === "deciding" || status === "transcribing"
      ? Theme.info : Theme.ok
  readonly property string detailText: {
    if (service && String(service.actionError || "").length > 0) return String(service.actionError)
    var result = String(state.result || "").replace(/[\r\n]+/g, " ").trim()
    if (result.length > 0) return result
    var heard = String(state.transcript || "").replace(/[\r\n]+/g, " ").trim()
    if (heard.length > 0) return "Heard: " + heard
    var guidance = "ui.home." + status
    var text = service ? service.ui(guidance) : ""
    return text.indexOf("ui.home.") === 0 ? "" : text
  }
  function barMoney(value) {
    var number = Number(value)
    return isFinite(number) ? "$" + number.toFixed(2) : ""
  }
  function compactChord(chord) {
    return String(chord).replace(/\s*\+\s*/g, "+")
  }
  readonly property string budgetText: spend.blocked
    ? "Paused at cap"
    : (spend.dailyCap === null
       ? barMoney(spend.today) + " today"
       : barMoney(spend.today) + " / " + barMoney(spend.dailyCap))

  height: 96
  color: Theme.raised
  border.width: 0

  Rectangle {
    anchors.left: parent.left
    anchors.right: parent.right
    anchors.top: parent.top
    height: 2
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
    anchors.left: parent.left
    anchors.leftMargin: Theme.spaceXl
    anchors.verticalCenter: parent.verticalCenter
    width: 164
    spacing: Theme.spaceSm

    Rectangle {
      anchors.verticalCenter: parent.verticalCenter
      width: 10
      height: 10
      radius: Theme.radiusPill
      color: root.statusTone
      Accessible.role: Accessible.Graphic
      Accessible.name: "State: " + root.statusWord
    }

    Column {
      width: parent.width - 18
      spacing: 2

      Text {
        width: parent.width
        text: root.statusWord
        color: root.statusTone
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fontMd
        font.weight: Theme.fontBold
        elide: Text.ElideRight
      }

      Text {
        width: parent.width
        text: root.detailText
        color: root.service && String(root.service.actionError || "").length > 0
          ? Theme.fail : Theme.inkMuted
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fontXs
        wrapMode: Text.WordWrap
        maximumLineCount: 2
        visible: text.length > 0
      }
    }
  }

  Column {
    id: actionGroup
    anchors.left: parent.left
    anchors.leftMargin: 204
    anchors.verticalCenter: parent.verticalCenter
    width: Math.max(200, Math.min(360, root.width - 204 - 304))
    spacing: 5

    Row {
      anchors.horizontalCenter: parent.horizontalCenter
      spacing: Theme.spaceSm

      WButton {
        id: primary
        text: root.action === "finish" ? "Send & run"
          : root.action === "stop" ? "Stop Wisp"
          : "Talk"
        kind: root.action === "stop" ? "danger" : "primary"
        enabled: root.service !== null && root.service.online && !root.service.actionBusy
        accessibleName: text
        onClicked: {
          if (root.action === "finish") root.service.finishListening()
          else if (root.action === "stop") root.service.stopWisp()
          else root.service.startListening()
        }
      }

      WButton {
        visible: root.action === "finish"
        text: "Cancel"
        kind: "secondary"
        enabled: root.service !== null && root.service.online && !root.service.actionBusy
        accessibleName: "Cancel listening without sending"
        onClicked: root.service.cancelListening()
      }
    }

    Text {
      width: parent.width
      horizontalAlignment: Text.AlignHCenter
      text: root.width < 900
            ? root.compactChord(root.hotkeys.talk) + " talk\n"
              + root.compactChord(root.hotkeys.cancel) + " stop"
            : root.hotkeys.talk + " hold to talk  ·  " + root.hotkeys.cancel + " cancel"
      color: Theme.inkMuted
      font.family: Theme.fontFamily
      font.pixelSize: Theme.fontXs
      elide: Text.ElideRight
      Accessible.role: Accessible.StaticText
      Accessible.name: text
    }
  }

  Row {
    anchors.right: parent.right
    anchors.rightMargin: Theme.spaceXl
    anchors.verticalCenter: parent.verticalCenter
    spacing: Theme.spaceSm

    WButton {
      text: root.budgetText
      kind: "quiet"
      implicitWidth: 150
      accessibleName: "Today's spend: " + root.spend.todayText
        + (root.spend.blocked ? ". Paid calls are paused at the cap." : "")
        + ". Open budget controls."
      onClicked: root.openBudget()
    }

    WButton {
      text: "Close"
      kind: "quiet"
      accessibleName: "Close the Wisp window; Wisp keeps running"
      onClicked: root.closeRequested()
    }
  }
}
