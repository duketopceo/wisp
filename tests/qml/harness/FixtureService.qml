import QtQuick
import "../../../shell-plugin/lib/state.js" as Reader
import "../../../shell-plugin/lib/copy.js" as Copy
import "../../../shell-plugin/lib/status.js" as Status
import "../../../shell-plugin/lib/motion.js" as Motion
import "../../../shell-plugin/lib/run.js" as Run
import "../../../shell-plugin/lib/rate.js" as Rate
import "../../../shell-plugin/lib/dev.js" as Dev

// Stand-in for WispService in the snapshot harness: the same property and
// function names components read, filled from a lib/state.js view built from
// a fixture snapshot (tests/fixtures/states/*.json). No Quickshell, no
// sockets, no files. tests/test_components.py checks that every
// `service.X` a component uses exists here and on WispService.
Item {
  id: root

  property var view: Reader.initial()
  property var tokens: ({})
  property string fontFamily: "Liberation Mono"
  // the family above, vendored: CI's container has no system fonts, and
  // the 1em-wide placeholder glyphs it falls back to would make every
  // measured width (columns, wraps) differ from a real font. A local
  // file loads at once, before any test reads a width.
  FontLoader { source: "../fonts/LiberationMono-Regular.ttf" }
  FontLoader { source: "../fonts/LiberationMono-Bold.ttf" }
  property real textScale: 1
  property string themeMode: "dark"
  // snapshot mode: motion off, so no animation can change a frame
  property string motionConfig: "off"
  property bool animationsEnabled: false

  property string status: "offline"
  property string rawStatus: "offline"
  property string transcript: ""
  property string answer: ""
  property string result: ""
  property var choices: []
  property string promptId: ""
  property var confirm: null
  property var points: []
  property var drawings: []
  property var steps: []
  property var actions: []
  property var teach: null
  property var suggestion: null
  property var guide: null
  property var chips: null
  property var cuaTarget: null
  property var note: null
  property string goal: ""
  property string goalStatus: ""
  property real level: 0
  property var tasks: ({})
  property string error: ""
  property string errorCode: ""
  property var health: ({})
  property var spend: ({})
  property var ratePrompt: null
  // Dev tab (U5): the harness never runs the call; scenes pass the data
  // straight to the component
  property bool devPanel: false
  readonly property bool devOn: Dev.sessionOn(view.raw)
  readonly property int devRunsLeft: Dev.runsLeft(view.raw)
  readonly property bool devTab: devPanel || devOn
  property var devRuns: null
  property bool devRunsLoading: false
  property string devRunsError: ""
  property var devData: null
  property bool devLoading: false
  property string devError: ""
  // the prompted turn id, "" when none: surfaces react to this, not to the
  // object (normalize builds a fresh {turn} on every state message)
  readonly property string ratePromptTurn: ratePrompt ? String(ratePrompt.turn || "") : ""
  // the bar pill's done rating window (WispService.ratingWindowOpen); the
  // single-shot timer mirrors the real one. load() sets the window from the
  // fixture alone (mods.ratingWindow overrides), never from the previous case.
  property bool ratingWindowOpen: false
  property bool pillHover: false
  // the scribble grab (WispService.scribbleHeld); fixtures hold it while listening
  property bool scribbleHeld: true
  function scribbleTouch() {}
  property alias ratingTimer: ratingTimerItem
  Timer {
    id: ratingTimerItem
    interval: 8000
    repeat: false
    running: root.ratingWindowOpen && !root.pillHover
    onTriggered: root.ratingWindowOpen = false
  }
  // label() calls the harness received, for the pill's thumb tests
  property var labelCalls: []
  property string mic: ""
  property string turnId: ""
  property bool offline: true
  property bool stale: false
  property bool contractNewer: false
  readonly property bool busy: Status.BUSY.indexOf(status) >= 0
  // mirrors WispService.run (lib/run.js) — 0 as nowMs: the card's
  // duration then comes from entry timestamps alone, snapshot-stable
  readonly property var run: Run.card(actions, status, promptId, stale,
    goal !== "" ? goal : transcript, 0)
  // {verb, pending, ok, message, at} — mirrors WispService.lastAction;
  // the harness never runs actions, so null unless a scene sets it
  property var lastAction: null
  // B31: inert by default; recap scenes may opt in to an explicit card.
  // No local logs, processes or delivery state are touched by the harness.
  property var weeklyRecap: null
  property bool recapVisible: false

  readonly property string statusWord: Status.statusWord(status)
  readonly property string statusTone: Status.statusTone(status)
  readonly property var wordView: Status.wordView(status, result, errorCode, stale)
  readonly property var resultView: Copy.translateResult(result)
  readonly property string errorMessage: errorCode !== "" ? Copy.errorMessage(errorCode) : ""
  readonly property string errorHint: errorCode !== "" ? Copy.errorHint(errorCode) : ""
  readonly property string notice: offline ? Copy.string("state.offline")
    : contractNewer ? Copy.string("state.newer") : ""
  readonly property string motionMode: Motion.resolveMode(motionConfig, animationsEnabled)

  // the bar actions call these; the harness never talks to a daemon
  function trigger() {}
  function interrupt() {}
  function askAbout(text) { return false; }
  function startDaemon() {}
  function sendChoice(pick, pid) { return false; }
  function label(verdict, turn, note) {
    root.labelCalls = root.labelCalls.concat([{ verdict: verdict, turn: turn, note: note }]);
    return true;
  }
  function skipRatePrompt() { return false; }
  // config reads and writes the Panel Quick tab asked for, for its tests
  property int loadConfigCalls: 0
  property var configSetCalls: []
  function loadConfig() { root.loadConfigCalls += 1; }
  // settings window: the harness never writes or reads config; the
  // scenes pass the data straight to the component
  property var configValues: ({})
  property var configErrors: ({})
  property string configSaved: ""
  property var configState: ({})
  property var configQueue: []
  property bool configLoaded: true
  property string configReadError: ""
  property int statusCode: -1
  readonly property bool settingsOffline: statusCode === 3
  property var connectorList: []
  property string connectorState: "loading"
  property string connectorError: ""
  property string connectorRunning: ""
  property var connectorErrors: ({})
  function configSet(key, value) {
    root.configSetCalls = root.configSetCalls.concat([{ key: key, value: value }]);
  }
  function retrySettings() {}
  function loadConnectors() {}
  function connectAdd(alias) { return false; }
  function disableRecap() { root.weeklyRecap = null; return true; }
  function loadDev() {}

  function ui(key) { return Copy.string(key); }
  function pickLabel(pick) { return Copy.pickLabel(pick); }

  // snapshot: raw state.json object; mods: {offline, stale}
  function load(snapshot, mods) {
    root.weeklyRecap = mods && mods.weeklyRecap ? mods.weeklyRecap : null;
    // the config a Quick tab scene reads (values, the read, write states);
    // every load resets it so one scene never leaks into the next
    root.configValues = mods && mods.config ? mods.config : ({});
    root.configLoaded = !(mods && mods.configLoaded === false);
    root.configReadError = mods && mods.configReadError ? mods.configReadError : "";
    root.configState = mods && mods.configState ? mods.configState : ({});
    root.configErrors = mods && mods.configErrors ? mods.configErrors : ({});
    var v = Reader.initial();
    if (mods && mods.patch) {
      // a variant overrides raw snapshot fields (health, spend, tasks)
      var merged = {};
      for (var sk in snapshot) merged[sk] = snapshot[sk];
      for (var pk in mods.patch) merged[pk] = mods.patch[pk];
      snapshot = merged;
    }
    if (mods && mods.offline) {
      v = Reader.markOffline(v, 0);
    } else {
      v = Reader.applySnapshot(v, snapshot, 1000, "stream").view;
      // a cua.target stream event, through the real reducer
      if (mods && mods.target)
        v = Reader.applyEvent(v, { type: "event", name: "cua.target", data: mods.target }, 1001).view;
    }
    root.view = v;
    root.status = v.status;
    root.rawStatus = v.rawStatus;
    root.transcript = v.transcript;
    root.answer = v.answer;
    root.result = v.result;
    root.choices = v.choices;
    root.promptId = v.promptId;
    root.confirm = v.confirm;
    root.points = v.points;
    root.drawings = v.drawings;
    root.steps = v.steps;
    root.actions = v.actions;
    root.teach = v.teach;
    root.suggestion = v.suggestion;
    root.guide = v.guide;
    root.chips = v.chips;
    root.cuaTarget = v.cuaTarget;
    root.goal = v.goal;
    root.goalStatus = v.goalStatus;
    root.level = v.level;
    root.tasks = v.tasks;
    root.error = v.error;
    root.errorCode = v.errorCode;
    root.health = v.health;
    root.spend = v.spend;
    var rp = v.ratePrompt;
    var rpTurn = rp ? String(rp.turn || "") : "";
    if (rpTurn !== root.ratePromptTurn) root.ratePrompt = rp;
    root.mic = v.mic;
    root.turnId = v.turnId;
    root.offline = v.offline;
    root.contractNewer = v.contractNewer;
    root.stale = !!(mods && mods.stale);
    var win = mods && mods.ratingWindow !== undefined ? mods.ratingWindow
      : Rate.rateable(root.status, root.answer, root.result, root.errorCode);
    root.ratingWindowOpen = !!win && root.status === "done" && !root.offline
      && Rate.rateable(root.status, root.answer, root.result, root.errorCode);
    // a rated card's reply (verb label, turn, status), for receipt scenes
    root.lastAction = mods && mods.lastAction ? mods.lastAction : null;
  }
}
