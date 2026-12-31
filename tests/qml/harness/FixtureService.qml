import QtQuick
import "../../../shell-plugin/lib/state.js" as Reader
import "../../../apps/wisp-gui/lib/copy.js" as Copy
import "../../../shell-plugin/lib/status.js" as Status
import "../../../shell-plugin/lib/motion.js" as Motion
import "../../../shell-plugin/lib/run.js" as Run
import "../../../shell-plugin/lib/rate.js" as Rate
import "../../../shell-plugin/lib/dev.js" as Dev
import "../../../apps/wisp-gui/lib/model.js" as AppModel


Item {
  id: root

  property var view: Reader.initial()
  property var tokens: ({})
  property string fontFamily: "Liberation Mono"
  
  
  FontLoader { source: "../fonts/LiberationMono-Regular.ttf" }
  FontLoader { source: "../fonts/LiberationMono-Bold.ttf" }
  property real textScale: 1
  property string themeMode: "dark"
  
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
  property var receipts: []
  property var receipt: null
  property string selectedReceipt: ""
  property string receiptsError: ""
  property string receiptError: ""
  property bool receiptsLoaded: false
  property bool receiptLoading: false
  property int loadReceiptsCalls: 0
  property var receiptRequests: []
  
  
  readonly property var state: ({
    status: root.status,
    result: root.result,
    transcript: root.transcript,
    spend: root.spend,
    tasks: root.tasks
  })
  readonly property string ratePromptTurn: ratePrompt ? String(ratePrompt.turn || "") : ""
  
  
  property bool ratingWindowOpen: false
  property bool pillHover: false
  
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
  
  property var labelCalls: []
  property string mic: ""
  property string turnId: ""
  property bool offline: true
  property bool online: true
  property bool submitting: false
  property string commandError: ""
  property string runError: ""
  property string selectedTask: ""
  property var config: ({})
  property string actionError: ""
  property bool actionBusy: false
  property var binds: ({})
  property bool bindsLoaded: false
  property bool bindsLoading: false
  property string bindsError: ""
  property string configError: ""
  property string configSaving: ""
  property var submitRequests: []
  property var cancelRequests: []
  property int refreshCalls: 0
  readonly property var taskNames: AppModel.orderedTaskNames(tasks)
  readonly property var selectedTaskInfo: selectedTask.length > 0 && tasks && tasks[selectedTask]
    ? tasks[selectedTask] : null
  readonly property bool hasRunningTask: AppModel.hasRunning(tasks)
  property bool stale: false
  property bool contractNewer: false
  readonly property bool busy: Status.BUSY.indexOf(status) >= 0
  
  
  readonly property var run: Run.card(actions, status, promptId, stale,
    goal !== "" ? goal : transcript, 0)
  
  
  property var lastAction: null
  
  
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
  
  signal configUpdated()
  property int loadConfigCalls: 0
  property var configSetCalls: []
  property var configSetManyCalls: []
  property var configSetManyImpl: null
  function loadConfig() { root.loadConfigCalls += 1; }
  function submitTask(text, callback) {
    var value = String(text || "").trim();
    root.submitRequests = root.submitRequests.concat([value]);
    if (callback) callback(true, root.selectedTask || "task-fixture");
  }
  function cancelTask(name) {
    root.cancelRequests = root.cancelRequests.concat([String(name || "")]);
  }
  function refreshStatus() { root.refreshCalls += 1; }
  function loadReceipts() { root.loadReceiptsCalls += 1; }
  function openReceipt(turn) {
    root.receiptRequests = root.receiptRequests.concat([String(turn || "")]);
    return true;
  }
  
  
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
  function setConfig(key, value) {
    root.configSetCalls = root.configSetCalls.concat([{ key: String(key), value: String(value) }]);
  }
  function setConfigs(patch, callback) {
    root.configSetManyCalls = root.configSetManyCalls.concat([patch]);
    if (root.configSetManyImpl) {
      root.configSetManyImpl(patch, callback);
      return true;
    }
    var next = {};
    for (var k in root.config) next[k] = root.config[k];
    for (var key in patch) next[key] = String(patch[key]);
    root.config = next;
    root.configValues = next;
    root.configSaved = "budget";
    root.configUpdated();
    if (callback) callback(true);
    return true;
  }
  function retrySettings() {}
  function loadConnectors() {}
  function connectAdd(alias) { return false; }
  function disableRecap() { root.weeklyRecap = null; return true; }
  function loadDev() {}
  function loadBinds() {}

  function ui(key) { return Copy.string(key); }
  function pickLabel(pick) { return Copy.pickLabel(pick); }

  
  function load(snapshot, mods) {
    root.receipts = mods && Array.isArray(mods.receipts) ? mods.receipts : [];
    root.receipt = mods && mods.receipt ? mods.receipt : null;
    root.selectedReceipt = mods && mods.selectedReceipt ? String(mods.selectedReceipt) : "";
    root.receiptsError = mods && mods.receiptsError ? String(mods.receiptsError) : "";
    root.receiptError = mods && mods.receiptError ? String(mods.receiptError) : "";
    root.receiptsLoaded = mods ? mods.receiptsLoaded !== false : false;
    root.receiptLoading = mods ? mods.receiptLoading === true : false;
    root.weeklyRecap = mods && mods.weeklyRecap ? mods.weeklyRecap : null;
    root.online = mods && mods.online !== undefined ? mods.online === true
      : !(mods && mods.offline === true);
    root.submitting = mods ? mods.submitting === true : false;
    root.commandError = mods && mods.commandError ? String(mods.commandError) : "";
    root.runError = mods && mods.runError ? String(mods.runError) : "";
    root.selectedTask = mods && mods.selectedTask ? String(mods.selectedTask) : "";
    root.config = mods && mods.config ? mods.config : ({});
    root.binds = mods && mods.binds ? mods.binds : ({});
    root.bindsLoaded = mods ? mods.bindsLoaded === true : false;
    root.bindsLoading = mods ? mods.bindsLoading === true : false;
    root.bindsError = mods && mods.bindsError ? String(mods.bindsError) : "";
    root.configValues = root.config;
    root.configLoaded = !(mods && mods.configLoaded === false);
    root.configError = mods && mods.configError ? String(mods.configError)
      : (mods && mods.configReadError ? String(mods.configReadError) : "");
    root.configSaving = mods && mods.configSaving ? String(mods.configSaving) : "";
    root.configSaved = mods && mods.configSaved ? String(mods.configSaved) : "";
    root.configReadError = mods && mods.configReadError ? mods.configReadError : "";
    root.configState = mods && mods.configState ? mods.configState : ({});
    root.configErrors = mods && mods.configErrors ? mods.configErrors : ({});
    var v = Reader.initial();
    if (mods && mods.patch) {
      
      var merged = {};
      for (var sk in snapshot) merged[sk] = snapshot[sk];
      for (var pk in mods.patch) merged[pk] = mods.patch[pk];
      snapshot = merged;
    }
    if (mods && mods.offline) {
      v = Reader.markOffline(v, 0);
    } else {
      v = Reader.applySnapshot(v, snapshot, 1000, "stream").view;
      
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
    
    root.lastAction = mods && mods.lastAction ? mods.lastAction : null;
  }
}
