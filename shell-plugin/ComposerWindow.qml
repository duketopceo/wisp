import QtQuick
import Quickshell
import Quickshell.Wayland
import qs.Commons
import "components"


PanelWindow {
  id: win

  property var service: null
  
  
  color: "transparent"
  anchors { top: true }
  margins.top: Style.gapsOut + Style.bar.sizeVertical + 16
  implicitWidth: composer.implicitWidth
  implicitHeight: composer.implicitHeight
  exclusionMode: ExclusionMode.Ignore
  WlrLayershell.namespace: "wisp-composer"
  WlrLayershell.layer: WlrLayer.Overlay
  WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive

  Composer {
    id: composer
    anchors.fill: parent
    service: win.service
    
    onSubmitted: Qt.callLater(win.closed)
    onDismissed: Qt.callLater(win.closed)
  }

  
  Component.onCompleted: composer.open = true
}
