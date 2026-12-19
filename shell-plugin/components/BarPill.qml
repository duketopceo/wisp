

import QtQuick
import QtQuick.Shapes
import "../lib/bar.js" as B
import "../lib/metrics.js" as M
import "../lib/motion.js" as Motion
import "../lib/rate.js" as Rate

Item {
  id: root

  property var service: null
  readonly property real ts: service ? service.textScale : 1

  readonly property var tk: service ? service.tokens : ({})
  readonly property string motionMode: service ? service.motionMode : "off"
  readonly property var info: B.pillState({
    status: service ? service.status : "offline",
    result: service ? service.result : "",
    errorCode: service ? service.errorCode : "",
    offline: service ? service.offline === true : true,
    confirm: service ? service.confirm !== null : false,
    windowOpen: service ? service.ratingWindowOpen === true : false,
    rateable: service ? Rate.rateable(service.status, service.answer,
      service.result, service.errorCode) : false,
    dev: service ? service.devOn === true : false,
    run: service ? service.run : null
  })
  readonly property real glyphSize: M.scale.icon - 2
  
  
  property real barHeight: M.controlHeight(true)
  readonly property int restHeight: M.controlHeight(true) - M.scale.space.sm
  readonly property int labelPx: M.fontSize("label", ts)
  readonly property real wantHeight: Math.ceil(labelPx * M.lineHeight) + M.scale.space.xs
  readonly property real pillHeight: Math.max(restHeight, Math.min(barHeight, wantHeight))
  readonly property int textPx: Math.min(labelPx,
    Math.floor((pillHeight - M.scale.space.xs) / M.lineHeight))
  readonly property int captionPx: Math.min(M.fontSize("caption", ts), textPx)
  
  property string tapped: ""
  property string tappedFor: ""
  readonly property bool rated: tapped !== "" && service !== null && tappedFor === service.turnId

  clip: true
  implicitWidth: info.visible ? pill.width + M.scale.space.sm : 0
  implicitHeight: pill.height
  opacity: info.visible ? 1 : 0
  Behavior on opacity {
    enabled: root.motionMode !== "off"
    NumberAnimation { duration: 140 }
  }

  
  HoverHandler {
    id: hover
    enabled: root.info.visible
  }
  
  
  Binding {
    target: root.service
    property: "pillHover"
    value: hover.hovered && root.info.visible
    when: root.service !== null
    restoreMode: Binding.RestoreBindingOrValue
  }

  Rectangle {
    id: pill
    objectName: "pill"
    x: M.scale.space.sm
    anchors.verticalCenter: parent.verticalCenter
    height: root.pillHeight
    width: row.implicitWidth + 2 * M.scale.space.sm
    radius: M.pillRadius(height, M.radius.chrome)
    color: "transparent"
    border.width: M.size.keyline
    border.color: root.tk[root.info.border] ? root.tk[root.info.border] : "transparent"

    Row {
      id: row
      anchors.centerIn: parent
      spacing: M.scale.space.sm

      
      Item {
        visible: root.info.glyph !== ""
        width: root.glyphSize
        height: root.glyphSize
        anchors.verticalCenter: parent.verticalCenter

        Row {
          id: waveform
          visible: root.info.glyph === "waveform"
          anchors.centerIn: parent
          spacing: 1
          Repeater {
            model: B.waveBars(root.service ? root.service.level : 0)
            delegate: Rectangle {
              required property var modelData
              required property int index
              objectName: "bar" + index
              width: 2
              height: modelData
              radius: 1
              anchors.verticalCenter: waveform.verticalCenter
              color: root.tk.ember
            }
          }
        }

        Item {
          id: arc
          visible: root.info.glyph === "arc"
          anchors.fill: parent
          
          RotationAnimator on rotation {
            from: 0
            to: 360
            duration: 1100
            loops: Animation.Infinite
            running: Motion.loops("thinking", root.motionMode) && root.info.kind === "thinking"
          }
          Shape {
            anchors.fill: parent
            preferredRendererType: Shape.CurveRenderer
            antialiasing: true
            ShapePath {
              fillColor: "transparent"
              strokeColor: root.tk.ember
              strokeWidth: 1.5
              capStyle: ShapePath.RoundCap
              PathAngleArc {
                centerX: root.glyphSize / 2
                centerY: root.glyphSize / 2
                radiusX: root.glyphSize / 2 - 1.5
                radiusY: root.glyphSize / 2 - 1.5
                startAngle: -90
                sweepAngle: 270
              }
            }
          }
        }

        Shape {
          visible: root.info.glyph === "triangle"
          anchors.fill: parent
          preferredRendererType: Shape.CurveRenderer
          antialiasing: true
          ShapePath {
            fillColor: root.tk.ember
            strokeColor: "transparent"
            startX: root.glyphSize / 2
            startY: 1
            PathLine { x: root.glyphSize - 1; y: root.glyphSize - 2 }
            PathLine { x: 1; y: root.glyphSize - 2 }
            PathLine { x: root.glyphSize / 2; y: 1 }
          }
        }

        Icon {
          visible: root.info.glyph !== "waveform" && root.info.glyph !== "arc"
            && root.info.glyph !== "triangle"
          anchors.centerIn: parent
          name: root.info.glyph
          size: root.glyphSize
          color: root.tk[root.info.token] ? root.tk[root.info.token] : "transparent"
        }
      }

      Text {
        textFormat: Text.PlainText
        objectName: "word"
        visible: text !== ""
        anchors.verticalCenter: parent.verticalCenter
        text: !root.service || !root.info.visible ? ""
          : root.info.thumbs && root.rated ? root.service.ui(root.tapped === "incorrect" ? "ui.rate.wrong" : "ui.rate.good")
          : root.service.ui(root.info.wordKey)
        color: root.tk[root.info.wordToken]
        font.family: root.service ? root.service.fontFamily : ""
        font.pixelSize: root.textPx
        font.weight: Font.DemiBold
      }

      
      Text {
        textFormat: Text.PlainText
        objectName: "step"
        visible: root.info.step !== ""
        anchors.verticalCenter: parent.verticalCenter
        text: root.info.step
        color: root.tk.inkMuted
        font.family: root.service ? root.service.fontFamily : ""
        font.pixelSize: root.textPx
      }

      
      Text {
        textFormat: Text.PlainText
        objectName: "cause"
        visible: root.info.cause !== ""
        anchors.verticalCenter: parent.verticalCenter
        text: root.info.cause
        color: root.tk.inkMuted
        font.family: root.service ? root.service.fontFamily : ""
        font.pixelSize: root.textPx
      }

      
      Row {
        visible: root.info.thumbs && !root.rated
        anchors.verticalCenter: parent.verticalCenter
        spacing: M.scale.space.xs

        Rectangle {
          id: thumbUp
          objectName: "thumbUp"
          
          width: root.restHeight
          height: width
          radius: M.radius.chip
          color: upArea.pressed ? root.tk.selection : "transparent"
          border.width: M.size.keyline
          border.color: upArea.containsMouse ? root.tk.keylineStrong : root.tk.keyline
          Accessible.role: Accessible.Button
          Accessible.name: root.service ? root.service.ui("ui.label.good") : ""
          function activate() { root.rate("correct"); }
          Icon {
            anchors.centerIn: parent
            name: "thumb-up"
            size: M.scale.icon - 2
            color: root.tk.ink
          }
          MouseArea {
            id: upArea
            anchors.fill: parent
            hoverEnabled: true
            onClicked: thumbUp.activate()
          }
        }

        Rectangle {
          id: thumbDown
          objectName: "thumbDown"
          width: thumbUp.width
          height: width
          radius: M.radius.chip
          color: downArea.pressed ? root.tk.selection : "transparent"
          border.width: M.size.keyline
          border.color: downArea.containsMouse ? root.tk.keylineStrong : root.tk.keyline
          Accessible.role: Accessible.Button
          Accessible.name: root.service ? root.service.ui("ui.label.wrong") : ""
          function activate() { root.rate("incorrect"); }
          Icon {
            anchors.centerIn: parent
            name: "thumb-down"
            size: M.scale.icon - 2
            color: root.tk.ink
          }
          MouseArea {
            id: downArea
            anchors.fill: parent
            hoverEnabled: true
            onClicked: thumbDown.activate()
          }
        }
      }
      
      Rectangle {
        id: devBadge
        objectName: "devBadge"
        visible: root.info.dev
        anchors.verticalCenter: parent.verticalCenter
        width: devWord.implicitWidth + 2 * M.scale.space.sm
        height: devWord.implicitHeight + M.scale.space.xs
        radius: M.radius.chip
        color: "transparent"
        border.width: M.size.keyline
        border.color: root.tk.needsYou
        Text {
          id: devWord
          textFormat: Text.PlainText
          anchors.centerIn: parent
          text: root.service ? root.service.ui("ui.bar.badge") : ""
          color: root.tk.needsYou
          font.family: root.service ? root.service.fontFamily : ""
          font.pixelSize: root.captionPx
          font.weight: Font.DemiBold
        }
      }
    }
  }

  function rate(verdict) {
    if (!root.service) return
    root.tapped = verdict
    root.tappedFor = root.service.turnId
    root.service.label(verdict, root.service.turnId, "")
  }
}
