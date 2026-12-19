

import QtQuick
import "../lib/metrics.js" as M
import "../lib/cursor.js" as Cursor
import "../lib/confirm.js" as Confirm

Rectangle {
  id: root

  property var service: null
  readonly property real ts: service ? service.textScale : 1
  signal moreClicked()
  
  signal confirmChosen(string pick, string promptId)

  
  FontMetrics { id: fm; font.family: service.fontFamily; font.pixelSize: M.fontSize("answer", root.ts) }

  readonly property var tk: service ? service.tokens : ({})
  readonly property bool failed: service.status === "error"
  readonly property var card: service.confirm
  readonly property bool question: card !== null && card.kind === "question"
  
  
  readonly property bool pilled: Confirm.view(card, 0, function (k) { return k; }).show
  readonly property bool cardBody: card !== null && !pilled
  readonly property bool has: cardBody || (card === null && (failed || service.answer !== "" || service.resultView.text !== ""))
  readonly property bool attached: service.busy || service.status === "speaking"

  visible: has
  implicitWidth: Math.round(fm.averageCharacterWidth * Cursor.BUBBLE_COLS) + 2 * M.scale.space.md
  implicitHeight: has ? col.implicitHeight + 2 * M.scale.space.md : 0
  radius: M.radius.chrome
  color: tk.canvas
  border.width: M.size.keyline
  border.color: card !== null ? tk.needsYou : (attached ? tk.keylineStrong : tk.keyline)

  Column {
    id: col
    x: M.scale.space.md
    y: M.scale.space.md
    width: root.width - 2 * M.scale.space.md
    spacing: M.scale.space.sm

    Text {
      textFormat: Text.PlainText
      visible: root.cardBody
      width: parent.width
      text: root.question ? root.service.ui("ui.now.asks") : root.service.ui("ui.confirm.title")
      color: root.tk.needsYou
      font.family: root.service.fontFamily
      font.pixelSize: M.fontSize("label", root.ts)
      font.weight: Font.DemiBold
    }
    Text {
      textFormat: Text.PlainText
      visible: root.cardBody
      width: parent.width
      text: root.card ? root.card.prompt : ""
      wrapMode: Text.Wrap
      maximumLineCount: Cursor.BUBBLE_LINES
      elide: Text.ElideRight
      color: root.tk.ink
      font.family: root.service.fontFamily
      font.pixelSize: M.fontSize("answer", root.ts)
    }
    Text {
      textFormat: Text.PlainText
      
      
      visible: root.cardBody && root.card.detail !== ""
      width: parent.width
      text: root.card ? root.card.detail : ""
      wrapMode: Text.Wrap
      maximumLineCount: Cursor.BUBBLE_LINES - 4
      elide: Text.ElideRight
      color: root.tk.inkMuted
      font.family: root.service.fontFamily
      font.pixelSize: M.fontSize("caption", root.ts)
    }
    Row {
      visible: root.cardBody && !root.question
      spacing: M.scale.space.sm
      Chip {
        objectName: "allow"
        service: root.service
        
        label: root.card && root.card.kind === "handoff"
               ? root.service.ui("ui.confirm.done")
               : root.service.ui("ui.confirm.allow")
        onClicked: root.confirmChosen(root.card.allow, root.card.promptId)
      }
      Repeater {
        
        
        model: root.card ? root.card.middle : []
        delegate: Chip {
          service: root.service
          label: modelData
          onClicked: root.confirmChosen(modelData, root.card.promptId)
        }
      }
      Chip {
        objectName: "deny"
        service: root.service
        label: root.card && root.card.kind === "handoff"
               ? root.service.ui("ui.confirm.cancel")
               : root.service.ui("ui.confirm.deny")
        onClicked: root.confirmChosen(root.card.deny, root.card.promptId)
      }
    }
    
    Flow {
      visible: root.cardBody && root.question && root.card.options.length > 0
      width: parent.width
      spacing: M.scale.space.sm
      Repeater {
        model: root.question ? root.card.options : []
        delegate: Chip {
          required property var modelData
          service: root.service
          label: modelData
          onClicked: root.confirmChosen(modelData, root.card.promptId)
        }
      }
    }
    Text {
      textFormat: Text.PlainText
      visible: root.cardBody && (!root.question || root.card.options.length === 0)
      width: parent.width
      text: root.question ? root.service.ui("ui.question.hint") : root.service.ui("ui.confirm.hint")
      color: root.tk.inkMuted
      font.family: root.service.fontFamily
      font.pixelSize: M.fontSize("caption", root.ts)
    }

    Text {
      textFormat: Text.PlainText
      visible: root.failed && root.card === null
      width: parent.width
      text: root.service.errorMessage !== "" ? root.service.errorMessage : root.service.statusWord
      wrapMode: Text.Wrap
      color: root.tk.fail
      font.family: root.service.fontFamily
      font.pixelSize: M.fontSize("answer", root.ts)
      font.weight: Font.DemiBold
    }
    Text {
      textFormat: Text.PlainText
      visible: root.failed && root.card === null && root.service.errorHint !== ""
      width: parent.width
      text: root.service.errorHint
      wrapMode: Text.Wrap
      color: root.tk.inkMuted
      font.family: root.service.fontFamily
      font.pixelSize: M.fontSize("label", root.ts)
    }

    Answer {
      visible: !root.failed && root.card === null && has
      width: parent.width
      service: root.service
      maxLines: Cursor.BUBBLE_LINES
      onMoreClicked: root.moreClicked()
    }
  }
}
