import QtQuick
import Quickshell
import Quickshell.Io
import "./components"
import "./pages"
import "./theme"

FloatingWindow {
  id: win

  title: "Wisp"
  implicitWidth: 980
  implicitHeight: 720
  minimumSize: Qt.size(720, 520)
  color: Theme.canvas

  property string tab: "Command"
  readonly property string coreStatusWord: core.online
    ? (core.hasRunningTask ? "Running" : "Online")
    : (core.lastError.length > 0 ? "Offline" : "Connecting")
  readonly property color coreStatusTone: core.online
    ? (core.hasRunningTask ? Theme.info : Theme.ok)
    : (core.lastError.length > 0 ? Theme.fail : Theme.warn)
  readonly property color offlineTone: core.lastError.length > 0
    ? Theme.fail : Theme.warn

  CoreService { id: core }

  function wakeCore() {
    core.refreshStatus()
    if (!core.configLoaded) core.loadConfig()
    if (!core.bindsLoaded) core.loadBinds()
    if (win.tab === "Receipts") receiptsPage.activate()
    if (win.tab === "Keys") keysPage.activate()
    if (win.tab === "Settings") settingsPage.activate()
  }

  function openTab(name) {
    win.tab = name
    if (name === "Settings") settingsPage.activate()
    if (name === "Receipts") receiptsPage.activate()
    if (name === "Keys") keysPage.activate()
  }

  function showPage(name) {
    var page = String(name || "").toLowerCase()
    if (page === "settings") win.openTab("Settings")
    else if (page === "keys") win.openTab("Keys")
    else if (page === "receipts") win.openTab("Receipts")
    else if (page === "run") win.openTab("Run")
    else win.openTab("Command")
    win.visible = true
  }

  IpcHandler {
    target: "wisp"
    function page(name: string): void { win.showPage(name) }
  }

  Connections {
    target: core
    function onConfigUpdated() {
      var mode = String(core.config["ui.theme"] || "dark").toLowerCase()
      Theme.mode = mode === "light" ? "light" : "dark"
    }
  }

  onClosed: Qt.quit()

  Component.onCompleted: {
    var initial = String(Quickshell.env("WISP_GUI_PAGE") || "")
    if (initial === "settings") win.tab = "Settings"
    else if (initial === "keys") win.tab = "Keys"
    core.refreshStatus()
    core.loadConfig()
    core.loadBinds()
    if (win.tab === "Settings") settingsPage.activate()
    if (win.tab === "Keys") keysPage.activate()
  }

  Shortcut {
    sequences: ["Ctrl+Q", "Ctrl+W"]
    onActivated: win.close()
  }

  Timer {
    interval: core.hasRunningTask ? 1000 : 2500
    repeat: true
    running: win.visible
    onTriggered: {
      if (core.inflight === null && core.queue.length === 0) core.refreshStatus()
    }
  }

  Column {
    anchors.fill: parent

    Rectangle {
      id: masthead
      width: parent.width
      height: 56
      color: Theme.surface

      Rectangle {
        anchors.left: parent.left
        anchors.top: parent.top
        width: 5
        height: parent.height
        color: Theme.accent
      }

      Row {
        anchors.left: parent.left
        anchors.leftMargin: Theme.spaceXl
        anchors.verticalCenter: parent.verticalCenter
        spacing: Theme.spaceSm

        Rectangle {
          anchors.verticalCenter: parent.verticalCenter
          width: 5
          height: 20
          radius: 1
          color: Theme.accent
          Accessible.role: Accessible.Graphic
          Accessible.name: "Wisp"
        }

        Text {
          anchors.verticalCenter: parent.verticalCenter
          text: "WISP"
          color: Theme.ink
          font.family: Theme.fontFamily
          font.pixelSize: Theme.fontMd
          font.weight: Theme.fontBold
          font.letterSpacing: 2
        }
      }

      WTabBar {
        id: tabs
        anchors.left: parent.left
        anchors.leftMargin: 112
        anchors.verticalCenter: parent.verticalCenter
        height: masthead.height
        tabs: ["Command", "Run", "Receipts", "Keys", "Settings"]
        current: win.tab
        onSelected: function (name) { win.openTab(name) }
      }

      Row {
        anchors.right: parent.right
        anchors.rightMargin: Theme.spaceXl
        anchors.verticalCenter: parent.verticalCenter
        spacing: Theme.spaceSm

        Rectangle {
          anchors.verticalCenter: parent.verticalCenter
          width: 8
          height: 8
          radius: Theme.radiusPill
          color: win.coreStatusTone
        }

        Text {
          anchors.verticalCenter: parent.verticalCenter
          text: win.coreStatusWord
          color: win.coreStatusTone
          font.family: Theme.fontFamily
          font.pixelSize: Theme.fontSm
          font.weight: Theme.fontBold
          Accessible.role: Accessible.StaticText
          Accessible.name: "Core status: " + text
        }
      }
    }

    Rectangle {
      id: mastheadRule
      width: parent.width
      height: 1
      color: Theme.keyline
    }

    Rectangle {
      id: banner
      visible: !core.online
      width: parent.width
      height: visible ? 48 : 0
      color: Theme.surface

      Rectangle {
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: 3
        color: win.offlineTone
      }

      Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 1
        color: Theme.keyline
      }

      Row {
        anchors.fill: parent
        anchors.leftMargin: Theme.spaceXl
        anchors.rightMargin: Theme.spaceMd
        spacing: Theme.spaceSm

        Text {
          anchors.verticalCenter: parent.verticalCenter
          width: parent.width - retryButton.width - Theme.spaceSm
          text: core.lastError.length > 0
            ? "Core offline. Start wispd, then retry."
            : "Connecting to the Wisp core…"
          color: core.lastError.length > 0 ? Theme.ink : Theme.inkMuted
          font.family: Theme.fontFamily
          font.pixelSize: Theme.fontSm
          elide: Text.ElideRight
          Accessible.role: Accessible.AlertMessage
          Accessible.name: text
        }

        WButton {
          id: retryButton
          anchors.verticalCenter: parent.verticalCenter
          text: "Retry"
          kind: "secondary"
          onClicked: win.wakeCore()
        }
      }
    }

    Item {
      id: pageHost
      width: parent.width
      height: win.height - masthead.height - mastheadRule.height - banner.height
        - controlBar.height

      Command {
        anchors.fill: parent
        visible: win.tab === "Command"
        service: core
        onSubmitted: function (name) { win.openTab("Run") }
        onOpenTask: function (name) {
          core.selectedTask = name
          win.openTab("Run")
        }
      }

      Run {
        anchors.fill: parent
        visible: win.tab === "Run"
        service: core
      }

      Receipts {
        id: receiptsPage
        anchors.fill: parent
        visible: win.tab === "Receipts"
        service: core
      }

      Keys {
        id: keysPage
        anchors.fill: parent
        visible: win.tab === "Keys"
        service: core
        onOpenSettings: win.openTab("Settings")
      }

      Settings {
        id: settingsPage
        anchors.fill: parent
        visible: win.tab === "Settings"
        service: core
      }
    }

    WControlBar {
      id: controlBar
      width: parent.width
      service: core
      onOpenBudget: win.openTab("Settings")
      onCloseRequested: win.close()
    }
  }
}
