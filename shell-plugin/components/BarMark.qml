

import QtQuick
import "../lib/bar.js" as B
import "../lib/creature.js" as C
import "../lib/metrics.js" as M

Item {
  id: root

  property var service: null
  property real size: M.size.creatureBar
  readonly property var tk: service ? service.tokens : ({})
  readonly property string creatureState: C.stateFor(service ? service.status : "offline", "", false)
  readonly property bool dim: B.dimmed(service ? service.offline : true,
                                       service ? service.stale : false)
  readonly property bool badged: service ? B.badge(service.status, service.suggestion !== null) : false
  readonly property real dot: 6
  
  readonly property bool micOpen: service ? B.micOpen(service.mic, service.offline) : false

  implicitWidth: size + M.scale.space.xs
  implicitHeight: size + M.scale.space.xs

  Mark {
    id: mark
    anchors.centerIn: parent
    service: root.service
    size: root.size
    opacity: root.dim ? 0.5 : 1
  }

  
  Rectangle {
    visible: root.badged && !root.dim
    x: parent.width - width
    y: 0
    width: root.dot
    height: root.dot
    radius: root.dot / 2
    color: root.tk[C.toneToken("awaiting_choice")]
  }

  
  Rectangle {
    id: micDot
    visible: root.micOpen
    x: parent.width - width
    y: parent.height - height
    width: root.dot
    height: root.dot
    radius: root.dot / 2
    color: root.tk.fail
  }

  
  Rectangle {
    visible: root.service ? root.service.stale && !root.service.offline : false
    x: parent.width - width
    y: 0
    width: root.dot
    height: root.dot
    radius: root.dot / 2
    color: "transparent"
    border.width: M.size.keyline
    border.color: root.tk.inkMuted
  }
}
