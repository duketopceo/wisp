

import QtQuick
import "../lib/metrics.js" as M

Rectangle {
  id: root

  property var service: null
  readonly property real ts: service ? service.textScale : 1
  property bool open: false
  property alias text: field.text
  
  signal submitted(string text)
  signal dismissed()

  readonly property var tk: service ? service.tokens : ({})

  implicitWidth: 360
  implicitHeight: M.fitControl(field.implicitHeight)
  visible: open
  radius: Math.min(M.radius.chrome, M.radius.chip)
  color: tk.raised
  border.width: M.size.keyline
  border.color: field.activeFocus ? tk.accent : tk.keyline

  
  onOpenChanged: {
    if (open) { field.text = ""; field.forceActiveFocus() }
  }

  TextInput {
    id: field
    anchors.fill: parent
    anchors.leftMargin: M.scale.space.md
    anchors.rightMargin: M.scale.space.md
    verticalAlignment: TextInput.AlignVCenter
    clip: true
    maximumLength: 300
    color: root.tk.ink
    selectionColor: root.tk.selection
    font.family: root.service ? root.service.fontFamily : ""
    font.pixelSize: M.fontSize("label", root.ts)
    Accessible.name: root.service ? root.service.ui("ui.question.send") : ""
    Keys.onReturnPressed: root.finish()
    Keys.onEnterPressed: root.finish()
    Keys.onEscapePressed: root.close()
  }

  function close() {
    field.text = "";
    root.open = false;
    root.dismissed();
  }

  
  function finish() {
    var t = field.text.replace(/^\s+|\s+$/g, "");
    if (t === "") { root.close(); return; }
    field.text = "";
    root.open = false;
    if (root.service) root.service.askAbout(t);
    root.submitted(t);
  }
}
