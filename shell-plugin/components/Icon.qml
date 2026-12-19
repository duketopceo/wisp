import QtQuick
import QtQuick.Shapes
import "../lib/icons.js" as Icons


Item {
  id: root

  property string name: ""
  property color color: "transparent"
  property real size: 16

  readonly property var glyph: Icons.get(name)

  implicitWidth: size
  implicitHeight: size
  width: size
  height: size
  visible: glyph !== null

  Shape {
    width: 16
    height: 16
    scale: root.size / 16
    transformOrigin: Item.TopLeft
    preferredRendererType: Shape.CurveRenderer
    antialiasing: true

    ShapePath {
      fillColor: root.glyph && root.glyph.fill ? root.color : "transparent"
      strokeColor: root.glyph && root.glyph.stroke ? root.color : "transparent"
      strokeWidth: root.glyph && root.glyph.stroke ? root.glyph.width : 0
      capStyle: root.glyph && root.glyph.cap === "round" ? ShapePath.RoundCap
              : root.glyph && root.glyph.cap === "square" ? ShapePath.SquareCap
              : ShapePath.FlatCap
      joinStyle: root.glyph && root.glyph.join === "round" ? ShapePath.RoundJoin
               : ShapePath.MiterJoin
      strokeStyle: root.glyph && root.glyph.dash.length ? ShapePath.DashLine
                 : ShapePath.SolidLine
      
      dashPattern: root.glyph && root.glyph.dash.length
                   ? root.glyph.dash.map(function (v) { return v / root.glyph.width })
                   : [4, 2]
      PathSvg { path: root.glyph ? root.glyph.d : "" }
    }
  }
}
