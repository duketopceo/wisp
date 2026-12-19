// Countdown confirm pill (U9): the ask, a draining bar and two controls.
// Now picks the first option, Cancel picks no; no answer means no, and the
// daemon's own clock decides when (this only draws card.deadlineTs).
// The host window ticks `nowMs` (Confirm.TICK_MS) while the pill shows.
// Hover or keyboard focus on the pill asks the daemon to hold the clock;
// the daemon caps the total hold, so a parked pointer cannot keep a risky
// step waiting for ever. Colors and copy come from the service.
import QtQuick
import "../lib/metrics.js" as M
import "../lib/confirm.js" as Confirm

Rectangle {
  id: root

  property var service: null
  readonly property real ts: service ? service.textScale : 1
  // state.confirm (lib/state.js): the host passes service.confirm
  property var card: null
  // wall clock in ms, ticked by the host window (a component runs no
  // timers); fixtures pin it
  property real nowMs: Date.now()
  // fixtures and tests pin this
  property string motion: service ? service.motionMode : "off"

  // the answer: a pick and the prompt id it answers
  signal choose(string pick, string promptId)
  // hover or focus holds the daemon's clock (held true), release resumes
  signal hold(string promptId, bool held)

  readonly property var tk: service ? service.tokens : ({})
  readonly property var v: Confirm.view(card, nowMs, service ? service.ui : function (k) { return k; })
  readonly property bool held: hover.hovered || nowChip.activeFocus || cancelChip.activeFocus
  readonly property string promptId: card ? card.promptId : ""

  visible: v.show
  implicitWidth: 380
  implicitHeight: col.implicitHeight + 2 * M.scale.space.md
  radius: M.pillRadius(Math.min(height, M.size.control + 2 * M.scale.space.xs), M.radius.chrome)
  color: tk.canvas
  border.width: M.size.keyline
  border.color: v.paused ? tk.keylineStrong : tk.keyline
  Accessible.role: Accessible.Grouping
  Accessible.name: v.name

  HoverHandler { id: hover }
  onHeldChanged: if (v.show) hold(promptId, held)

  Column {
    id: col
    anchors.fill: parent
    anchors.margins: M.scale.space.md
    spacing: M.scale.space.sm

    Row {
      spacing: M.scale.space.sm
      width: parent.width

      Text {
        textFormat: Text.PlainText
        objectName: "confirmPrompt"
        anchors.verticalCenter: parent.verticalCenter
        width: parent.width - wordText.implicitWidth - nowChip.width - cancelChip.width - 3 * parent.spacing
        text: root.v.prompt
        elide: Text.ElideRight
        color: root.tk.ink
        font.family: root.service ? root.service.fontFamily : ""
        font.pixelSize: M.fontSize("label", root.ts)
      }
      Text {
        id: wordText
        textFormat: Text.PlainText
        objectName: "confirmWord"
        anchors.verticalCenter: parent.verticalCenter
        text: root.v.word
        color: root.v.paused ? root.tk.inkMuted : root.tk.ink
        font.family: root.service ? root.service.fontFamily : ""
        font.pixelSize: M.fontSize("caption", root.ts)
      }
      Chip {
        id: nowChip
        objectName: "confirmNow"
        anchors.verticalCenter: parent.verticalCenter
        service: root.service
        focusable: true
        label: root.service ? root.service.ui("ui.confirm.now") : ""
        Accessible.name: label
        onClicked: root.choose(root.card.allow, root.card.promptId)
      }
      Chip {
        id: cancelChip
        objectName: "confirmCancel"
        anchors.verticalCenter: parent.verticalCenter
        service: root.service
        focusable: true
        label: root.service ? root.service.ui("ui.confirm.cancel") : ""
        Accessible.name: label
        onClicked: root.choose(root.card.deny, root.card.promptId)
      }
    }

    // time left drains toward the right edge; no animation, so reduced
    // motion needs no special case
    Rectangle {
      objectName: "confirmTrack"
      width: parent.width
      height: M.scale.space.xs
      radius: height / 2
      color: root.tk.raised
      Rectangle {
        objectName: "confirmFill"
        width: parent.width * (1 - root.v.elapsed)
        height: parent.height
        radius: parent.radius
        color: root.v.paused ? root.tk.inkMuted : root.tk.accent
      }
    }
  }
}
