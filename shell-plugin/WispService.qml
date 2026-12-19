import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import "lib/state.js" as Reader
import "lib/copy.js" as Copy
import "lib/status.js" as Status
import "lib/tokens.js" as Tokens
import "lib/motion.js" as Motion
import "lib/settings.js" as Settings
import "lib/run.js" as Run
import "lib/rate.js" as Rate
import "lib/bar.js" as B
import "lib/scribble.js" as Scribble
import "lib/dev.js" as Dev
import "lib/metrics.js" as Metrics


Item {
  id: root

  property var shell: null
  property var manifest: null

  
  property int staleAfterMs: 20000  
  property bool streamEnabled: true
  
  
  property string motionConfig: ""
  property bool animationsEnabled: true

  
  property var view: Reader.initial()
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
  
  
  property var note: null
  
  
  property var cuaTarget: null
  
  
  property int composerSeq: 0
  property var windowFocus: ({})
  property string goal: ""
  property string goalStatus: ""
  property real level: 0.0
  property var tasks: ({})
  property string error: ""
  property string errorCode: ""
  property var health: ({})
  property var spend: ({})
  
  property var ratePrompt: null
  
  
  readonly property string ratePromptTurn: ratePrompt ? String(ratePrompt.turn || "") : ""
  
  
  property bool ratingWindowOpen: false
  property bool pillHover: false
  
  
  property bool scribbleHeld: false
  function scribbleTouch() { if (scribbleHeld) scribbleTimer.restart(); }
  property string mic: ""     
  property string turnId: ""
  property var seq: null
  property int contractVersion: 1
  
  property string connection: "none"
  property bool offline: true
  property bool stale: false
  property bool contractNewer: false
  readonly property bool busy: Status.BUSY.indexOf(status) >= 0
  
  
  readonly property var run: Run.card(actions, status, promptId, stale,
    goal !== "" ? goal : transcript, Date.now())
  
  
  property var lastAction: null

  
  readonly property string statusWord: Status.statusWord(status)
  readonly property string statusTone: Status.statusTone(status)
  
  
  readonly property var wordView: Status.wordView(status, result, errorCode, stale)
  readonly property var resultView: Copy.translateResult(result)
  readonly property string errorMessage: errorCode !== "" ? Copy.errorMessage(errorCode) : ""
  readonly property string errorHint: errorCode !== "" ? Copy.errorHint(errorCode) : ""
  
  
  readonly property string notice: offline ? Copy.string("state.offline")
    : contractNewer ? Copy.string("state.newer") : ""

  
  property var tokens: Tokens.load("", "", "dark").tokens
  property string tokenSource: "fallback"
  property string themeMode: "dark"
  
  readonly property string fontFamily: Style.fontFamily
  
  
  readonly property real textScale: Metrics.textScale(Quickshell.env("WISP_TEXT_SCALE"))
  readonly property string motionMode: Motion.resolveMode(motionConfig, animationsEnabled)

  
  property var cuaStatus: null       
  property var spendModels: []       
  property var configValues: ({})    
  property var configErrors: ({})    
  property string configSaved: ""    
  
  
  property var configState: ({})
  property var configQueue: []       
  
  
  property bool configLoaded: false
  property string configReadError: ""
  property bool configAgain: false   
  
  
  property int statusCode: -1
  readonly property bool settingsOffline: statusCode === 3
  
  
  property var connectorList: []
  property string connectorState: "loading"
  property string connectorError: ""
  property string connectorRunning: ""
  property var connectorErrors: ({})

  
  property var weeklyRecap: null
  property bool recapReadRequested: false
  property bool recapSuppressed: false
  property bool recapVisible: false
  onRecapVisibleChanged: { if (recapVisible) root.loadRecap(); }
  readonly property bool recapEnabled: configValues["growth.weekly_recap"] === "true"
  onRecapEnabledChanged: {
    if (!recapEnabled) weeklyRecap = null;
    else recapSuppressed = false;
  }

  
  readonly property bool devPanel: configValues["dev.panel"] === "true"
  
  
  readonly property bool devOn: Dev.sessionOn(view.raw)
  readonly property int devRunsLeft: Dev.runsLeft(view.raw)
  readonly property bool devTab: devPanel || devOn
  
  property var devRuns: null
  property bool devRunsLoading: false
  property string devRunsError: ""
  property var devData: null         
  property bool devLoading: false
  property string devError: ""       

  signal stateApplied(var view)
  signal turnChanged(string turnId)

  readonly property string runtimeDir: {
    var rd = Quickshell.env("XDG_RUNTIME_DIR");
    return (!rd || rd.length === 0) ? "/tmp" : rd;
  }
  readonly property string stateFile: runtimeDir + "/wisp/state.json"
  readonly property string socketPath: runtimeDir + "/wisp/wispd.sock"
  readonly property string wispd: Quickshell.env("HOME") + "/.local/bin/wispd"

  
  function ui(key) { return Copy.string(key); }
  function pickLabel(pick) { return Copy.pickLabel(pick); }

  
  function sendChoice(pick, pid) {
    if (!Reader.acceptChoice(root.view, pick, pid)) {
      root.lastAction = { verb: "choice", pending: false, ok: false,
        message: Copy.errorMessage("stale_prompt"), at: Date.now() };
      return false;
    }
    
    
    var cmd = [wispd, "choice", "--stdin"];
    if (pid) cmd = cmd.concat(["--prompt-id", pid]);
    return runAction(cmd.concat(["--json"]), "choice", null, String(pick));
  }
  
  
  function confirmHold(pid, held) {
    if (!pid || !root.confirm || root.confirm.promptId !== pid) return false;
    return runAction([wispd, "choice", held ? "--pause" : "--resume",
                      "--prompt-id", pid, "--json"], "confirm_hold");
  }
  
  function startDaemon() { return runAction(["systemctl", "--user", "start", "wispd.service"], "daemon"); }
  
  
  property bool stopPending: false
  function interrupt() {
    
    
    scribbleHeld = false;
    ratingWindowOpen = false;
    if (stopProc.running) return true;
    stopPending = true;
    stopProc.command = [wispd, "interrupt", "--json"];
    stopProc.running = true;
    return true;
  }
  function trigger() { return runAction([wispd, "trigger", "--json"], "trigger"); }
  
  function askAbout(text) { return runAction([wispd, "ask", "--stdin", "--json"], "ask", null, String(text)); }
  
  
  property var scribblePending: null
  function scribble(payload) {
    if (scribbleProc.running) { root.scribblePending = payload; return; }
    root.sendScribble(payload);
  }
  function sendScribble(p) {
    scribbleProc.command = p.strokes.length === 0
      ? [root.wispd, "scribble", "clear", "--json"]
      : [root.wispd, "scribble", "set", "--json", JSON.stringify(p)];
    scribbleProc.running = true;
  }
  
  
  function label(verdict, turn, note) {
    return runAction(Rate.labelCommand(wispd, verdict, turn || "", note || ""),
                     "label", { turn: turn || "", verdict: verdict },
                     note ? String(note) : null);
  }
  
  function skipRatePrompt() { return runAction(Rate.skipCommand(wispd), "label-skip"); }

  
  function loadSettings() {
    if (!cfgProc.running) cfgProc.running = true;
    if (!cuaProc.running) cuaProc.running = true;
    if (!spendProc.running) spendProc.running = true;
  }

  
  function retrySettings() {
    root.configLoaded = false;
    root.configReadError = "";
    root.statusCode = -1;
    readConfig();
    if (!statusProc.running) statusProc.running = true;
  }

  function readConfig() {
    if (cfgProc.running) root.configAgain = true;
    else cfgProc.running = true;
  }

  function loadConnectors() {
    root.connectorState = "loading";
    root.connectorError = "";
    if (!connListProc.running) connListProc.running = true;
  }

  
  function connectAdd(alias) {
    if (connAddProc.running || alias === "") return false;
    var errs = {};
    for (var k in root.connectorErrors) if (k !== alias) errs[k] = root.connectorErrors[k];
    root.connectorErrors = errs;
    root.connectorRunning = alias;
    connAddProc.command = [wispd, "connect", "add", alias];
    connAddProc.running = true;
    return true;
  }

  function finishConnect(code, stderr) {
    var alias = root.connectorRunning;
    if (alias === "") return;
    root.connectorRunning = "";
    if (code === 0) { loadConnectors(); return; }
    var errs = Settings.clone(root.connectorErrors);
    errs[alias] = Settings.errorText(stderr) || Copy.string("ui.err.unknown");
    root.connectorErrors = errs;
  }

  
  function loadConfig() {
    root.weeklyRecap = null;
    root.recapReadRequested = true;
    if (!cfgProc.running) cfgProc.running = true;
  }

  function loadRecap() {
    if (!root.recapVisible || !root.recapEnabled || root.recapSuppressed
        || root.weeklyRecap || recapProc.running) return;
    recapProc.running = true;
  }

  function finishRecap(code, text) {
    root.weeklyRecap = null;
    if (code !== 0 || !root.recapEnabled || root.recapSuppressed) return;
    try {
      var reply = JSON.parse(text);
      if (reply.ok && reply.data && reply.data.enabled)
        root.weeklyRecap = reply.data.card || null;
    } catch (e) {}
  }

  function disableRecap() {
    root.weeklyRecap = null;
    
    root.recapSuppressed = true;
    return runAction([root.wispd, "recap", "--off", "--json"], "recap-off");
  }

  
  function loadDev() {
    if (!devTab) return;
    if (!devProc.running) {
      devLoading = true;
      devError = "";
      devProc.command = Dev.command(wispd);
      devProc.running = true;
    }
    if (!devRunsProc.running) {
      devRunsLoading = true;
      devRunsError = "";
      devRunsProc.command = Dev.runsCommand(wispd);
      devRunsProc.running = true;
    }
  }

  
  function configSet(key, value) {
    var states = configState;
    if (states[key] === "queued" || states[key] === "saving") return;
    value = Settings.formatValue(key, value);
    var bad = Settings.validate(key, value);
    var errs = Settings.clone(configErrors);
    delete errs[key];
    configSaved = "";
    if (bad !== "") {
      errs[key] = Copy.string(bad);
      configErrors = errs;
      configState = Settings.finishWrite(states, key, false);
      return;
    }
    configErrors = errs;
    var q = Settings.enqueueWrite(configQueue, states, key, value);
    configQueue = q.queue;
    configState = q.states;
    pumpConfig();
  }

  
  function finishSet(code, stderr) {
    if (!setActive) return;
    setActive = false;
    var errs = Settings.clone(configErrors);
    var ok = code === 0;
    if (ok) {
      delete errs[setKey];
      var vals = Settings.clone(configValues);
      vals[setKey] = setValue;
      configValues = vals;
      configSaved = setKey;
    } else {
      errs[setKey] = Settings.errorText(stderr) || Copy.string("ui.err.unknown");
    }
    configErrors = errs;
    configState = Settings.finishWrite(configState, setKey, ok);
    if (ok) configDirty = true;
  }

  
  function settleSet() {
    if (setProc.running) return;
    if (setActive) finishSet(127, "");
    pumpConfig();
  }

  
  function pumpConfig() {
    if (setProc.running || setActive) return;
    var n = Settings.nextWrite(configQueue, configState);
    if (n.write === null) {
      if (configDirty) { configDirty = false; readConfig(); }
      return;
    }
    configQueue = n.queue;
    configState = n.states;
    setKey = n.write.key;
    setValue = n.write.value;
    setProc.command = Settings.setCommand(wispd, n.write.key, n.write.value);
    setActive = true;
    setProc.running = true;
  }

  
  function refresh() {
    if (connection === "stream") reconnect();
    else stateView.reload();
  }
  
  function reconnect() {
    attempt = 0;
    sock.connected = false;
    reconnectTimer.interval = 50;
    reconnectTimer.restart();
  }

  
  property int attempt: 0
  property bool refused: false
  
  
  property var actionQueue: []
  property string actionVerb: ""

  property var actionMeta: ({})
  
  
  property var actionStdin: null

  function _line(s) { return s === null || s === undefined ? null : String(s).replace(/[\r\n]+/g, " "); }

  function writeActionStdin() {
    if (root.actionStdin !== null) actionProc.write(root.actionStdin + "\n");
    root.actionStdin = null;
  }

  function _launch(cmd, verb, meta, stdin) {
    root.actionStdin = _line(stdin);
    root.actionVerb = verb || "";
    root.actionMeta = meta || {};
    
    if (verb !== "confirm_hold")
      root.lastAction = { verb: root.actionVerb, pending: true,
                          ok: false, message: "", at: Date.now(),
                          turn: root.actionMeta.turn || "", verdict: root.actionMeta.verdict || "" };
    actionProc.command = cmd;
    actionProc.running = true;
  }

  function runAction(cmd, verb, meta, stdin) {
    if (actionProc.running) {
      if (verb === "confirm_hold") {
        actionQueue = actionQueue.filter(function (e) {
          return e.verb !== "confirm_hold"; });
      }
      if (actionQueue.length >= 8) {
        if (verb === "confirm_hold") return false;
        root.lastAction = { verb: verb || "", pending: false, ok: false,
          message: Copy.errorMessage("busy"), at: Date.now() };
        return false;
      }
      actionQueue = actionQueue.concat([{ cmd: cmd, verb: verb || "", meta: meta || {}, stdin: stdin }]);
      return true;
    }
    _launch(cmd, verb, meta, stdin);
    return true;
  }

  function finishAction(code) {
    
    
    var hold = root.actionVerb === "confirm_hold";
    if (!hold && (!root.lastAction || root.lastAction.pending !== true)) return;
    if (!hold) {
    var r = Reader.actionResult(code, actionOut.text, actionErr.text);
    var msg = r.text;
    if (Reader.ERROR_CODES.indexOf(r.error) >= 0)
      msg = Copy.errorMessage(r.error);
    if (msg === "")
      msg = r.ok ? Copy.string("ui.noted") : Copy.errorMessage("internal");
    root.lastAction = { verb: root.actionVerb, pending: false,
                        ok: r.ok, message: msg, at: Date.now(), status: r.status || "",
                        turn: root.actionMeta.turn || "", verdict: root.actionMeta.verdict || "" };
    }
    if (root.actionQueue.length > 0) {
      var nxt = root.actionQueue[0];
      root.actionQueue = root.actionQueue.slice(1);
      _launch(nxt.cmd, nxt.verb, nxt.meta, nxt.stdin);
    }
  }

  function adopt(r) {
    if (r.refused) refused = true;
    var v = r.view;
    var prevTurn = root.turnId;
    var prevStatus = root.status;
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
    root.note = v.note;
    root.cuaTarget = v.cuaTarget;
    root.windowFocus = v.focus;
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
    root.seq = v.seq;
    root.contractVersion = v.contractVersion;
    root.connection = v.connection;
    root.offline = v.offline;
    root.contractNewer = v.contractNewer;
    root.stale = Reader.isStale(v, Date.now(), root.staleAfterMs);
    root.turnId = v.turnId;
    var win = B.windowAction(prevStatus, root.status, prevTurn, v.turnId, root.offline,
      Rate.rateable(root.status, root.answer, root.result, root.errorCode), root.errorCode);
    var hold = Scribble.holdAction(prevStatus, root.status, root.errorCode, prevTurn, v.turnId);
    if (hold === "grab") root.scribbleHeld = true;
    else if (hold === "release") root.scribbleHeld = false;
    if (win === "open") root.ratingWindowOpen = true;
    else if (win === "close") root.ratingWindowOpen = false;
    if (v.turnId !== prevTurn) root.turnChanged(v.turnId);
    root.stateApplied(v);
    if (r.resync && root.connection === "stream") root.reconnect();
  }

  
  function disconnected() {
    adopt({ view: Reader.markDisconnected(root.view), ok: true, resync: false, refused: false });
  }

  
  readonly property bool daemonDown: streamEnabled && !refused && attempt >= 2 && connection !== "stream"

  function goOffline() {
    adopt({ view: Reader.markOffline(root.view, Date.now()), ok: true, resync: false, refused: false });
  }

  
  Socket {
    id: sock
    path: root.socketPath
    connected: root.streamEnabled && !root.refused
    onConnectedChanged: {
      if (connected) {
        root.attempt = 0;
        write(JSON.stringify(Reader.subscribeRequest()) + "\n");
        flush();
      } else if (root.connection === "stream") {
        root.disconnected();
        stateView.reload();
      }
    }
    onError: function (err) {
      root.scheduleReconnect();
      if (root.daemonDown) root.goOffline();
    }
    parser: SplitParser {
      onRead: function (line) {
        if (line.indexOf("\"composer\"") >= 0) {
          try {
            var m = JSON.parse(line);
            if (m && m.type === "event" && m.name === "composer" && m.data && m.data.action === "open")
              root.composerSeq = root.composerSeq + 1;
          } catch (e) {}
        }
        root.adopt(Reader.applyMessage(root.view, line, Date.now(), "stream"));
      }
    }
  }

  function scheduleReconnect() {
    if (!streamEnabled) return;
    reconnectTimer.interval = Reader.backoffMs(attempt);
    attempt = attempt + 1;
    reconnectTimer.restart();
  }

  Timer {
    id: reconnectTimer
    repeat: false
    onTriggered: {
      sock.connected = false;
      sock.connected = Qt.binding(function () { return root.streamEnabled && !root.refused; });
    }
  }

  
  Timer {
    interval: 60000
    running: root.refused && root.streamEnabled
    repeat: true
    onTriggered: root.refused = false
  }

  
  FileView {
    id: stateView
    path: root.stateFile
    watchChanges: root.connection !== "stream"
    onFileChanged: if (root.connection !== "stream") reload()
    onLoadFailed: if (root.connection !== "stream") root.goOffline()
    onLoaded: {
      if (root.connection === "stream" || root.daemonDown) return;
      try {
        var snap = JSON.parse(stateView.text());
        root.adopt(Reader.applySnapshot(root.view, snap, Date.now(), "file"));
      } catch (e) {
        root.adopt({ view: Reader.applyMessage(root.view, "{bad", Date.now(), "file").view, ok: false, resync: false, refused: false });
      }
    }
  }

  
  Timer {
    interval: 2000
    running: root.connection !== "stream" && root.status !== "idle" && root.status !== "offline"
    repeat: true
    onTriggered: stateView.reload()
  }

  
  Timer {
    id: ratingTimer
    interval: B.WINDOW_MS
    repeat: false
    running: root.ratingWindowOpen && !root.pillHover
    onTriggered: root.ratingWindowOpen = false
  }

  
  Timer {
    id: scribbleTimer
    interval: Scribble.HOLD_MS
    repeat: false
    running: root.scribbleHeld
    onTriggered: root.scribbleHeld = false
  }

  
  Timer {
    interval: 1000
    running: root.busy
    repeat: true
    onTriggered: root.stale = Reader.isStale(root.view, Date.now(), root.staleAfterMs)
  }

  
  readonly property string themeDir: Commons.Color.currentThemePath

  function loadTokens() {
    var colors = "", shellToml = "";
    try { colors = colorsView.text(); } catch (e) {}
    try { shellToml = shellView.text(); } catch (e) {}
    var t = Tokens.load(colors, shellToml, "dark");
    root.tokens = t.tokens;
    root.tokenSource = t.source;
    root.themeMode = t.mode;
  }

  FileView {
    id: colorsView
    path: root.themeDir + "/colors.toml"
    watchChanges: true
    onFileChanged: reload()
    onLoaded: root.loadTokens()
    onLoadFailed: root.loadTokens()
  }

  FileView {
    id: shellView
    path: root.themeDir + "/shell.toml"
    watchChanges: true
    onFileChanged: reload()
    onLoaded: root.loadTokens()
  }

  
  Connections {
    target: Commons.Color
    function onAccentChanged() { colorsView.reload(); }
    function onBackgroundChanged() { colorsView.reload(); }
    function onForegroundChanged() { colorsView.reload(); }
    function onUrgentChanged() { colorsView.reload(); }
  }

  property string setKey: ""
  property string setValue: ""
  
  property bool setActive: false
  
  property bool configDirty: false

  Process {
    id: setProc
    stderr: StdioCollector { id: setErr }
    onExited: function (code, status) { root.finishSet(code, setErr.text); }
    
    
    onRunningChanged: { if (!setProc.running) Qt.callLater(root.settleSet); }
  }

  Process {
    id: scribbleProc
    onRunningChanged: {
      if (scribbleProc.running || root.scribblePending === null) return;
      var next = root.scribblePending;
      root.scribblePending = null;
      root.sendScribble(next);
    }
  }

  Process {
    id: cfgProc
    command: [root.wispd, "config", "show", "--json"]
    stdout: StdioCollector { id: cfgOut }
    stderr: StdioCollector { id: cfgErr }
    onExited: function (code) {
      root.configLoaded = true;
      if (code !== 0) {
        root.configReadError = Settings.errorText(cfgErr.text) || Copy.string("ui.err.unknown");
        root.recapReadRequested = false;
      } else {
        root.configReadError = "";
        try { root.configValues = Settings.flatten(JSON.parse(cfgOut.text)); } catch (e) {}
        if (root.recapReadRequested) {
          root.recapReadRequested = false;
          root.loadRecap();
        }
      }
      if (root.configAgain) {
        root.configAgain = false;
        cfgProc.running = true;
      }
    }
  }

  
  Process {
    id: statusProc
    command: [root.wispd, "status", "--json"]
    onExited: function (code) { root.statusCode = code; }
  }

  Process {
    id: connListProc
    command: [root.wispd, "connect", "list", "--json"]
    stdout: StdioCollector { id: connListOut }
    stderr: StdioCollector { id: connListErr }
    onExited: function (code) {
      var list = null;
      if (code === 0) {
        try {
          var doc = JSON.parse(connListOut.text);
          if (doc && doc.data && Array.isArray(doc.data.connectors)) list = doc.data.connectors;
        } catch (e) {}
      }
      if (list === null) {
        root.connectorError = code === 0 ? Copy.string("ui.err.unknown")
          : (Settings.errorText(connListErr.text) || Copy.string("ui.err.unknown"));
        root.connectorState = "failed";
        return;
      }
      root.connectorList = list;
      root.connectorError = "";
      root.connectorState = "ready";
    }
  }

  Process {
    id: connAddProc
    stderr: StdioCollector { id: connAddErr }
    onExited: function (code) { root.finishConnect(code, connAddErr.text); }
    
    onRunningChanged: {
      if (!connAddProc.running) Qt.callLater(function () {
        if (!connAddProc.running) root.finishConnect(127, "");
      });
    }
  }

  Process {
    id: recapProc
    command: [root.wispd, "recap", "--claim", "--json"]
    stdout: StdioCollector { id: recapOut }
    onExited: function (code) { root.finishRecap(code, recapOut.text); }
  }

  Process {
    id: cuaProc
    command: [root.wispd, "cua", "status", "--json"]
    stdout: StdioCollector { id: cuaOut }
    onExited: function (code) {
      
      try { root.cuaStatus = JSON.parse(cuaOut.text).data || null; } catch (e) { root.cuaStatus = null; }
    }
  }

  Process {
    id: spendProc
    command: [root.wispd, "spend", "--json"]
    stdout: StdioCollector { id: spendOut }
    onExited: function (code) {
      if (code !== 0) return;
      try { root.spendModels = JSON.parse(spendOut.text).data.models || []; } catch (e) {}
    }
  }

  Process {
    id: devProc
    command: [root.wispd, "dev", "turns", "--json"]
    stdout: StdioCollector { id: devOut }
    onExited: function (code) {
      var r = Dev.parse(devOut.text);
      root.devLoading = false;
      if (r.ok) { root.devData = r.data; root.devError = ""; }
      else root.devError = r.error || "error";
    }
    
    onRunningChanged: {
      if (!devProc.running && root.devLoading) {
        root.devLoading = false;
        root.devError = "spawn";
      }
    }
  }

  Process {
    id: devRunsProc
    command: [root.wispd, "dev", "runs", "--json"]
    stdout: StdioCollector { id: devRunsOut }
    onExited: function (code) {
      var r = Dev.parseRuns(devRunsOut.text);
      root.devRunsLoading = false;
      if (r.ok) { root.devRuns = r.data; root.devRunsError = ""; }
      else root.devRunsError = r.error || "error";
    }
    onRunningChanged: {
      if (!devRunsProc.running && root.devRunsLoading) {
        root.devRunsLoading = false;
        root.devRunsError = "spawn";
      }
    }
  }

  
  Process {
    id: actionProc
    command: [root.wispd, "status"]
    
    
    stdinEnabled: true
    onStarted: root.writeActionStdin()
    stdout: StdioCollector { id: actionOut }
    stderr: StdioCollector { id: actionErr }
    onExited: function (code, status) { root.finishAction(code); }
    
    
    onRunningChanged: {
      if (!actionProc.running) root.finishAction(127);
    }
  }

  
  Process {
    id: stopProc
    command: [root.wispd, "interrupt", "--json"]
    stdout: StdioCollector { id: stopOut }
    stderr: StdioCollector { id: stopErr }
    onExited: function (code) {
      root.stopPending = false;
      var r = Reader.actionResult(code, stopOut.text, stopErr.text);
      var msg = r.text;
      if (Reader.ERROR_CODES.indexOf(r.error) >= 0)
        msg = Copy.errorMessage(r.error);
      root.lastAction = { verb: "interrupt", pending: false,
                          ok: r.ok, message: msg ||
                          (r.ok ? Copy.string("ui.noted")
                           : Copy.errorMessage("internal")),
                          at: Date.now() };
    }
    
    onRunningChanged: {
      if (!stopProc.running && root.stopPending) {
        root.stopPending = false;
        root.lastAction = { verb: "interrupt", pending: false, ok: false,
                            message: Copy.errorMessage("internal"), at: Date.now() };
      }
    }
  }

  Component.onCompleted: stateView.reload()
}
