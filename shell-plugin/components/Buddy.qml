

import QtQuick
import QtQuick.Shapes
import "../lib/metrics.js" as M

Item {
  id: root

  property var service: null
  readonly property real ts: service ? service.textScale : 1
  
  
  property var view: ({
    visible: false, phase: "hidden", x: 0, y: 0, rotation: -35, scale: 1,
    opacity: 0, mode: "hidden", clicking: false,
    label: { visible: false, text: "", x: 0, y: 0, scale: 1 },
    state: { text: "" },
    spinAngle: 0, bars: [3, 3, 3, 3, 3]
  })
  property string motion: ""

  readonly property var tk: service ? service.tokens : ({})
  readonly property string motionMode: motion !== "" ? motion : (service ? service.motionMode : "off")
  readonly property string mode: view.mode
  readonly property color glyph: mode === "triangleNeedsYou" ? tk.needsYou : tk.ember
  readonly property real pillWidth: labelText.implicitWidth + 2 * M.scale.space.sm
  readonly property real pillHeight: labelText.implicitHeight + 2 * M.scale.space.xs

  implicitWidth: 160
  implicitHeight: 100

  
  Item {
    id: body
    visible: root.view.visible
    opacity: root.view.opacity
    x: root.view.x
    y: root.view.y

    
    Shape {
      visible: root.mode === "triangle" || root.mode === "triangleNeedsYou"
      rotation: root.view.rotation
      scale: root.view.scale
      preferredRendererType: Shape.CurveRenderer
      antialiasing: true
      ShapePath {
        fillColor: root.glyph
        strokeColor: "transparent"
        startX: 0
        startY: -6.93
        PathLine { x: -6; y: 3.46 }
        PathLine { x: 6; y: 3.46 }
        PathLine { x: 0; y: -6.93 }
      }
    }

    
    Repeater {
      model: root.mode === "waveform" ? 5 : 0
      delegate: Rectangle {
        required property int index
        x: (index - 2) * 4 - 1
        y: -height / 2
        width: 2
        height: root.view.bars[index]
        radius: 1
        color: root.tk.ember
      }
    }

    
    Shape {
      visible: root.mode === "spinner"
      preferredRendererType: Shape.CurveRenderer
      antialiasing: true
      ShapePath {
        fillColor: "transparent"
        strokeColor: root.tk.ember
        strokeWidth: 2
        capStyle: ShapePath.RoundCap
        PathAngleArc {
          centerX: 0
          centerY: 0
          radiusX: 6
          radiusY: 6
          startAngle: root.view.spinAngle - 90
          sweepAngle: 252
        }
      }
    }
  }

  
  Text {
    id: stateText
    textFormat: Text.PlainText
    visible: root.view.visible && !pill.visible && text !== ""
    opacity: root.view.opacity
    x: root.view.x + 12
    y: root.view.y - height / 2
    text: root.view.state.text
    color: root.mode === "triangleNeedsYou" ? root.tk.needsYou : root.tk.inkMuted
    font.family: root.service ? root.service.fontFamily : ""
    font.pixelSize: M.fontSize("caption", root.ts)
  }

  
  Rectangle {
    id: pill
    visible: root.view.label.visible && root.view.label.text !== ""
    x: root.view.label.x
    y: root.view.label.y
    width: root.pillWidth
    height: root.pillHeight
    radius: 6
    color: root.tk.raised
    border.width: M.size.keyline
    border.color: root.tk.ember
    scale: root.view.label.scale

    Text {
      textFormat: Text.PlainText
      id: labelText
      anchors.centerIn: parent
      text: root.view.label.text
      color: root.tk.ink
      font.family: root.service ? root.service.fontFamily : ""
      font.pixelSize: M.fontSize("caption", root.ts)
    }
  }
}
