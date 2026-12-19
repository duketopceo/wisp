

import QtQuick
import "../lib/metrics.js" as M
import "../lib/steps.js" as Steps

Column {
  id: root

  property var service: null
  readonly property real ts: service ? service.textScale : 1
  
  
  onVisibleChanged: { if (service) service.recapVisible = visible; }
  Component.onCompleted: { if (service) service.recapVisible = visible; }
  signal choose(string pick)
  signal stopClicked()
  signal labelClicked(string verdict)
  signal noteSaved(string text)
  signal noteSkipped()

  readonly property var tk: service ? service.tokens : ({})
  readonly property var run: service ? service.run : ({
    present: false, active: false, question: null, key: "" })
  
  
  property string dismissedRun: ""
  readonly property bool runShown: run.present
    && (run.active || dismissedRun !== run.key)
  readonly property bool asking: service.result.indexOf("ASK_USER") === 0
  readonly property bool idle: service.transcript === "" && service.answer === ""
    && service.result === "" && service.steps.length === 0
    && service.choices.length === 0 && service.error === ""
    && !(service.note && service.note.rendered)
    && !service.weeklyRecap
    && !runShown
  readonly property string noteBody: service.note && service.note.rendered
    ? service.note.rendered : ""
  
  
  readonly property var stepRows: service.actions.length > 0
    ? Steps.actionRows(service.actions, service.status, service.promptId)
    : Steps.rows(service.steps, service.busy)
  readonly property bool judgeable: !service.busy && service.status !== "offline"
    && (service.result !== "" || service.transcript !== "")
  
  
  readonly property var labelAck: service.lastAction
    && service.lastAction.verb === "label"
    && service.lastAction.at >= service.view.changedAtMs
    ? service.lastAction : null
  
  
  readonly property var actionNack: service.lastAction
    && service.lastAction.pending === false
    && service.lastAction.ok === false
    && service.lastAction.verb !== "label"
    && service.lastAction.at >= service.view.changedAtMs
    ? service.lastAction : null

  spacing: M.scale.space.md
  width: 340

  EmptyState {
    visible: root.idle
    service: root.service
    tab: "now"
    width: parent.width
  }

  RunCard {
    visible: root.runShown
    width: parent.width
    service: root.service
    onChoose: function (pick) { root.choose(pick) }
    onAnswer: function (text) { root.choose(text) }
    onStopClicked: root.stopClicked()
    onDismissed: root.dismissedRun = root.run.key
  }

  WeeklyRecapCard {
    visible: card !== null
    width: parent.width
    service: root.service
    card: root.service.weeklyRecap || null
    onDismiss: root.service.weeklyRecap = null
    onOffClicked: root.service.disableRecap()
  }

  Text {
    textFormat: Text.PlainText
    visible: root.service.goal !== ""
    width: parent.width
    text: root.service.ui("ui.goal") + ": " + root.service.goal
    wrapMode: Text.Wrap
    color: root.tk.ember
    font.family: root.service.fontFamily
    font.pixelSize: M.fontSize("body", root.ts)
  }

  Transcript {
    service: root.service
    width: parent.width
    maxLines: 3
  }

  Answer {
    service: root.service
    width: parent.width
    maxLines: 8
  }

  
  Text {
    textFormat: Text.PlainText
    visible: root.noteBody !== ""
    width: parent.width
    text: root.noteBody
    wrapMode: Text.Wrap
    color: root.tk.ink
    font.family: root.service.fontFamily
    font.pixelSize: M.fontSize("body", root.ts)
  }

  Text {
    textFormat: Text.PlainText
    visible: root.asking
    width: parent.width
    text: root.service.ui("ui.now.asks") + ": " + root.service.result.slice(9).replace(/^[:\s]+/, "")
    wrapMode: Text.Wrap
    color: root.tk.needsYou
    font.family: root.service.fontFamily
    font.pixelSize: M.fontSize("body", root.ts)
    font.weight: Font.DemiBold
  }

  Column {
    visible: root.stepRows.length > 0
    width: parent.width
    Repeater {
      model: root.stepRows
      delegate: StepRow {
        width: root.width
        service: root.service
        text: modelData.text
        state: modelData.state
        raw: modelData.raw
      }
    }
  }

  Flow {
    
    visible: root.service.choices.length > 0 && root.run.question === null
    width: parent.width
    spacing: M.scale.space.sm
    Repeater {
      model: root.service.choices
      delegate: Chip {
        service: root.service
        label: root.service.pickLabel(modelData)
        hint: String(index + 1)
        onClicked: root.choose(modelData)
      }
    }
  }

  Text {
    textFormat: Text.PlainText
    visible: root.actionNack !== null
    width: parent.width
    text: root.actionNack !== null && root.actionNack.message !== ""
      ? root.actionNack.message : root.service.ui("ui.err.unknown")
    wrapMode: Text.Wrap
    color: root.tk.fail
    font.family: root.service.fontFamily
    font.pixelSize: M.fontSize("label", root.ts)
  }

  Text {
    textFormat: Text.PlainText
    visible: root.service.error !== "" || root.service.status === "error"
    width: parent.width
    text: root.service.errorMessage + (root.service.errorHint !== "" ? ". " + root.service.errorHint : "")
    wrapMode: Text.Wrap
    color: root.tk.fail
    font.family: root.service.fontFamily
    font.pixelSize: M.fontSize("label", root.ts)
  }

  
  Item {
    width: parent.width
    visible: !root.run.active
    implicitHeight: stop.visible ? stop.implicitHeight : 0
    StopControl {
      id: stop
      service: root.service
      onClicked: root.stopClicked()
    }
  }

  Row {
    visible: root.judgeable && root.labelAck === null
    spacing: M.scale.space.sm
    Text {
      textFormat: Text.PlainText
      anchors.verticalCenter: parent.verticalCenter
      text: root.service.ui("ui.now.right")
      color: root.tk.inkMuted
      font.family: root.service.fontFamily
      font.pixelSize: M.fontSize("label", root.ts)
    }
    Chip {
      service: root.service
      label: root.service.ui("ui.now.yes")
      onClicked: root.labelClicked("correct")
    }
    Chip {
      service: root.service
      label: root.service.ui("ui.now.no")
      onClicked: root.labelClicked("incorrect")
    }
  }

  
  RateNote {
    visible: root.service.ratePrompt !== null
    width: parent.width
    service: root.service
    onSaved: function (text) { root.noteSaved(text); }
    onSkipped: root.noteSkipped()
  }

  Text {
    textFormat: Text.PlainText
    visible: root.labelAck !== null
    width: parent.width
    text: root.labelAck !== null && !root.labelAck.pending && root.labelAck.message !== ""
      ? root.labelAck.message : root.service.ui("ui.noted")
    wrapMode: Text.Wrap
    color: root.labelAck !== null && root.labelAck.ok === false ? root.tk.fail : root.tk.inkMuted
    font.family: root.service.fontFamily
    font.pixelSize: M.fontSize("label", root.ts)
  }
}
