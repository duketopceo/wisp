pragma ComponentBehavior: Bound
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Hyprland
import Quickshell.Wayland
import qs.Commons
import "components"
import "lib/buddy.js" as Buddy
import "lib/companion.js" as Co
import "lib/cursor.js" as Cursor
import "lib/chips.js" as ChipsLib
import "lib/confirm.js" as ConfirmLib


Item {
  id: root

  property var shell: null
  property var manifest: null
  
  property var service: null

  readonly property var svc: service ? service
    : (shell && manifest ? shell.serviceFor(manifest.id) : null)

  property bool bubbleDismissed: false

  
  function open(payload) {}
  function close() { root.bubbleDismissed = true; }
  function toggle() {}
  function dismiss() { root.bubbleDismissed = true; }

  
  function refreshOf(shellScreen) {
    if (typeof Application === "undefined" || !shellScreen) return 60;
    var list = Application.screens;
    for (var i = 0; i < list.length; i++) {
      var rate = list[i].refreshRate;
      if (list[i].name === shellScreen.name && typeof rate === "number" && isFinite(rate)) return rate;
    }
    return 60;
  }

  
  readonly property var focusScreen: {
    var mon = Hyprland.focusedMonitor;
    var list = Quickshell.screens;
    if (!mon || !list) return null;
    for (var i = 0; i < list.length; i++) {
      if (list[i].name === mon.name) return list[i];
    }
    return null;
  }

  
  property var screenRect: ({ x: 0, y: 0, w: 0, h: 0 })
  property var buddyModel: Buddy.init()
  
  property var buddyView: null
  property var pointerGlobal: null
  
  property var buddyPill: ({ w: 0, h: 0 })

  readonly property string buddyStatus: svc ? svc.status : "offline"
  readonly property string buddyMotion: svc ? svc.motionMode : "off"
  readonly property bool buddyLive: Buddy.LIVE.indexOf(buddyStatus) >= 0
  readonly property bool buddyWanted: buddyLive || buddyModel.phase !== "hidden"
  readonly property bool buddyFull: buddyMotion === "full"
  readonly property var pointerLayer: Buddy.layerPointer(pointerGlobal, screenRect)

  
  readonly property var buddyTarget: svc
    ? Co.buddyTarget(svc, { x: screenRect.x, y: screenRect.y },
        svc.ui("ui.target.click"), svc.ui("ui.target.unsure"))
    : null

  function advance(dt) {
    var m = Buddy.step(root.buddyModel, {
      pointer: root.pointerLayer, status: root.buddyStatus,
      level: root.svc ? root.svc.level : 0,
      target: root.buddyTarget, motion: root.buddyMotion }, Math.min(dt, 0.25));
    root.buddyModel = m;
    var v = Buddy.view(m, { screen: { w: root.screenRect.w, h: root.screenRect.h },
      motion: root.buddyMotion, pill: root.buddyPill.w > 0 ? root.buddyPill : undefined });
    
    if (Co.buddyOffScreen(m.phase, root.pointerLayer)) v.visible = false;
    root.buddyView = v;
  }

  FrameAnimation {
    running: root.buddyWanted && root.buddyFull
    onTriggered: root.advance(frameTime)
  }

  
  Timer {
    interval: 100
    repeat: true
    running: root.buddyWanted && !root.buddyFull
    onTriggered: root.advance(0.1)
  }

  
  Socket {
    id: ptrSock
    path: Quickshell.env("XDG_RUNTIME_DIR") + "/hypr/"
      + Quickshell.env("HYPRLAND_INSTANCE_SIGNATURE") + "/.socket.sock"
    onConnectedChanged: {
      if (!connected) return;
      write("j/cursorpos");
      flush();
    }
    parser: SplitParser {
      splitMarker: ""
      onRead: function (text) {
        ptrSock.connected = false;
        var p = Buddy.parsePointer(text);
        if (p === null) return;
        root.pointerGlobal = p;
        if (!root.buddyFull) root.advance(0);
      }
    }
  }

  
  readonly property int chipsSeq: svc && svc.chips ? svc.chips.seq : 0

  Timer {
    interval: 33
    repeat: true
    running: root.buddyLive
    
    onTriggered: ptrSock.connected = !ptrSock.connected
    onRunningChanged: {
      if (running) return;
      ptrSock.connected = false;
      root.pointerGlobal = null;
    }
  }

  Connections {
    target: root.svc
    function onTurnChanged() {
      root.bubbleDismissed = false;
    }
    function onConfirmChanged() {
      if (root.svc.confirm === null) return;
      root.bubbleDismissed = false;
    }
    function onAnswerChanged() {
      if (root.svc.answer === "") return;
      root.bubbleDismissed = false;
    }
  }

  LazyLoader {
    active: root.svc !== null

    PanelWindow {
      id: win
      visible: layer.shown
      color: "transparent"
      anchors { left: true; right: true; top: true; bottom: true }
      exclusionMode: ExclusionMode.Ignore
      
      mask: Region {
        
        Region { item: layer.scribbleActive ? layer.scribbleItem : null }
        Region { item: layer.pillShown ? layer.pill : null }
        Region { item: layer.confirmPillShown ? layer.confirmPill : null }
        Region { item: layer.bubbleShown ? layer.bubbleHost : null }
        
        Region { item: layer.modelShown ? layer.modelItem : null }
      }
      WlrLayershell.namespace: "wisp-points"
      WlrLayershell.layer: WlrLayer.Overlay
      WlrLayershell.keyboardFocus: WlrKeyboardFocus.None

      
      Timer {
        interval: Cursor.dwellMs(root.svc.answer)
        running: layer.bubbleShown && !layer.bubbleHovered && !layer.modelHovered && root.svc.confirm === null
        onTriggered: root.bubbleDismissed = true
      }

      
      Timer {
        interval: ConfirmLib.TICK_MS
        repeat: true
        running: layer.confirmPillShown
        triggeredOnStart: true
        onTriggered: layer.clockMs = Date.now()
      }

      Timer {
        id: chipsLeave
        interval: ChipsLib.SHOW_MS
        running: layer.chipsShown
        onTriggered: layer.askChipsItem.expired = true
      }
      Connections {
        target: root
        function onChipsSeqChanged() { chipsLeave.restart(); }
      }

      Binding {
        target: win
        property: "screen"
        value: root.focusScreen
        when: root.focusScreen !== null
      }

      
      Binding {
        target: root
        property: "screenRect"
        value: ({ x: win.screen.x, y: win.screen.y, w: win.screen.width, h: win.screen.height })
      }
      Binding {
        target: root
        property: "buddyPill"
        value: ({ w: layer.buddyPillWidth, h: layer.buddyPillHeight })
      }

      OverlayLayer {
        id: layer
        anchors.fill: parent
        service: root.svc
        barHeight: Style.bar.sizeVertical
        buddyView: root.buddyView
        buddyWanted: root.buddyWanted
        gap: Style.gapsOut
        refreshHz: root.refreshOf(win.screen)
        bubbleDismissed: root.bubbleDismissed
        onChoose: function (pick, index) { root.svc.sendChoice(pick, root.svc.promptId); }
        onConfirmChosen: function (pick, promptId) { root.svc.sendChoice(pick, promptId); }
        onConfirmHold: function (promptId, held) { root.svc.confirmHold(promptId, held); }
        onMoreClicked: root.bubbleDismissed = true
        onVerdict: function (verdict, turn) { root.svc.label(verdict, turn, ""); }
        onScribbled: function (payload) { root.svc.scribble(payload); }
      }

    }
  }

  
  property bool composerOpen: false
  Connections {
    target: root.svc
    function onComposerSeqChanged() { root.composerOpen = true; }
  }
  LazyLoader {
    active: root.svc !== null && root.composerOpen
    ComposerWindow {
      service: root.svc
      screen: root.focusScreen !== null ? root.focusScreen : Quickshell.screens[0]
      onClosed: root.composerOpen = false
    }
  }
}
