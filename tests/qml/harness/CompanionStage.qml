import QtQuick
import "../../../shell-plugin/components"


Item {
  id: root

  property var service: null
  property bool bubbleDismissed: false
  property real refreshHz: 60
  property var buddyView: null

  width: 1280
  height: 720

  OverlayLayer {
    anchors.fill: parent
    service: root.service
    refreshHz: root.refreshHz
    bubbleDismissed: root.bubbleDismissed
    buddyView: root.buddyView
    buddyWanted: root.buddyView !== null
  }
}
