

pragma ComponentBehavior: Bound
import QtQuick
import "../lib/scribble.js" as S

Item {
  id: root

  property var service: null
  property bool active: false
  
  property var strokes: []
  
  property var live: []
  
  property bool sent: false

  readonly property var tk: service ? service.tokens : ({})
  readonly property color inkColor: tk.ember !== undefined ? tk.ember : "transparent"
  readonly property color edgeColor: tk.ink !== undefined ? tk.ink : "transparent"

  
  readonly property var all: live.length > 1 ? strokes.concat([live]) : strokes

  signal scribbled(var payload)

  function report() {
    var p = S.payload(strokes, width, height)
    if (p.strokes.length === 0 && !sent) return;
    sent = p.strokes.length > 0;
    root.scribbled(p);
  }

  
  property bool ready: false
  Component.onCompleted: ready = true

  onActiveChanged: {
    if (!ready) return;
    if (active) {
      
      strokes = [];
      live = [];
      if (sent) report();
    } else {
      
      strokes = [];
      live = [];
    }
  }
  onAllChanged: canvas.requestPaint()
  onInkColorChanged: canvas.requestPaint()

  Canvas {
    id: canvas
    anchors.fill: parent
    visible: root.active
    renderTarget: Canvas.Image
    renderStrategy: Canvas.Immediate

    onPaint: {
      var c = getContext("2d");
      c.reset();
      c.lineCap = "round";
      c.lineJoin = "round";
      var all = root.all;
      for (var pass = 0; pass < 2; pass++) {
        
        c.strokeStyle = pass === 0 ? root.edgeColor : root.inkColor;
        c.lineWidth = pass === 0 ? 8 : 4;
        for (var i = 0; i < all.length; i++) {
          var s = all[i];
          if (s.length === 0) continue;
          c.beginPath();
          c.moveTo(s[0].x, s[0].y);
          for (var j = 1; j < s.length; j++) c.lineTo(s[j].x, s[j].y);
          if (s.length === 1) c.lineTo(s[0].x + 0.1, s[0].y);
          c.stroke();
        }
      }
    }
  }

  MouseArea {
    id: pad
    objectName: "scribblePad"
    anchors.fill: parent
    enabled: root.active
    acceptedButtons: Qt.LeftButton
    cursorShape: Qt.CrossCursor
    onPressed: function (m) {
      root.live = S.begin(m.x, m.y);
      if (root.service) root.service.scribbleTouch();
    }
    onPositionChanged: function (m) {
      if (pressed) root.live = S.extend(root.live, m.x, m.y);
    }
    onReleased: {
      if (root.service) root.service.scribbleTouch();
      var next = S.commit(root.strokes, root.live);
      root.live = [];
      if (next === root.strokes) return;
      root.strokes = next;
      root.report();
    }
    onCanceled: root.live = []
  }
}
