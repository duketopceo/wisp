

import QtQuick
import "../lib/bar.js" as B

QtObject {
  id: root

  property var service: null

  signal panelRequested()

  function press(button) {
    var a = B.actionFor(button, root.service ? root.service.offline === true : false)
    if (a === "panel") { root.panelRequested(); return a }
    if (!root.service) return ""
    if (a === "talk") root.service.trigger()
    else if (a === "start") root.service.startDaemon()
    else if (a === "stop") root.service.interrupt()
    return a
  }
}
