pragma Singleton
import QtQuick
import Quickshell
import Quickshell.Io


QtObject {
  id: root

  readonly property string currentThemePath:
      Quickshell.env("HOME") + "/.local/state/omarchy/current/theme"

  
  property int foreground: 0
  property int background: 0
  property int accent: 0
  property int urgent: 0

  property FileView themeName: FileView {
    path: Quickshell.env("HOME") + "/.local/state/omarchy/current/theme.name"
    watchChanges: true
    printErrors: false
    onFileChanged: reload()
    onLoaded: root.bump()
  }

  function bump() {
    foreground += 1
    background += 1
    accent += 1
    urgent += 1
  }
}
