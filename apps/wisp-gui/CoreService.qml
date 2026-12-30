import QtQuick
import Quickshell
import Quickshell.Io
import "lib/model.js" as Model
import "lib/copy.js" as Copy

Item {
  id: root

  property string socketPath: {
    var override = Quickshell.env("WISP_SOCKET")
    if (override && override.length > 0) return override
    var runtime = Quickshell.env("XDG_RUNTIME_DIR")
    if (!runtime || runtime.length === 0) runtime = "/tmp"
    return runtime + "/wisp/wispd.sock"
  }

  property bool online: false
  property var state: ({})
  property var tasks: ({})
  property var config: ({})
  property string selectedTask: ""
  property string lastError: ""
  property string commandError: ""
  property string runError: ""
  property string configError: ""
  property string configSaving: ""
  property string configSaved: ""
  property bool submitting: false
  property bool configLoaded: false
  property var receipts: []
  property var receipt: null
  property string selectedReceipt: ""
  property string receiptsError: ""
  property string receiptError: ""
  property bool receiptsLoaded: false
  property bool receiptLoading: false
  property bool actionBusy: false
  property string actionError: ""
  property bool lastFailureTimedOut: false
  property var binds: ({})
  property bool bindsLoaded: false
  property bool bindsLoading: false
  property string bindsError: ""
  property int bindsSeq: 0

  readonly property var taskNames: Model.orderedTaskNames(tasks)
  readonly property var selectedTaskInfo: selectedTask.length > 0 ? tasks[selectedTask] || null : null
  readonly property bool hasRunningTask: Model.hasRunning(tasks)

  property var queue: []
  property var inflight: null
  property int requestSeq: 0
  property int receiptRequestSeq: 0

  function ui(key) { return Copy.string(key) }

  signal taskSubmitted(string name)
  signal configUpdated()

  function request(payload, callback) {
    if (!payload) return false
    var next = root.queue.slice()
    next.push({ id: root.requestSeq + 1, payload: payload, cb: callback || null })
    root.requestSeq = root.requestSeq + 1
    root.queue = next
    pumpTimer.restart()
    return true
  }

  function pump() {
    if (root.inflight !== null || root.queue.length === 0) return
    var next = root.queue.slice()
    root.inflight = next.shift()
    root.queue = next
    root.lastFailureTimedOut = false
    reqSock.connected = false
    reqSock.path = root.socketPath
    reqSock.connected = true
    reqTimer.restart()
  }

  function finish(reply, failed) {
    reqTimer.stop()
    reqSock.connected = false
    var item = root.inflight
    root.inflight = null
    if (item && item.cb) {
      try { item.cb(reply, failed) } catch (error) { console.log("wisp-gui callback: " + error) }
    }
    pumpTimer.restart()
  }

  function fail(message, timedOut) {
    if (root.inflight === null) return
    root.lastError = message
    root.lastFailureTimedOut = timedOut === true
    if (!root.lastFailureTimedOut) root.online = false
    root.finish(null, true)
  }

  function receive(line) {
    if (root.inflight === null) return
    var reply = null
    try { reply = JSON.parse(line) } catch (error) {
      root.fail(root.ui("ui.core.error.unreadable_reply"))
      return
    }
    if (!reply || typeof reply !== "object") {
      root.fail(root.ui("ui.core.error.empty_reply"))
      return
    }
    root.online = true
    root.lastError = ""
    root.finish(reply, false)
  }

  function refreshStatus() {
    return request(Model.requestStatus(), function (reply, failed) {
      if (failed) return
      if (!reply.ok) {
        root.lastError = String(reply.error || root.ui("ui.core.error.status_failed"))
        return
      }
      var snapshot = reply.state && typeof reply.state === "object" ? reply.state : {}
      var nextTasks = snapshot.tasks && typeof snapshot.tasks === "object" ? snapshot.tasks : {}
      root.state = snapshot
      root.tasks = nextTasks
      if (root.selectedTask.length === 0 || !nextTasks[root.selectedTask]) {
        var names = Model.orderedTaskNames(nextTasks)
        root.selectedTask = names.length > 0 ? names[0] : ""
      }
    })
  }

  function loadConfig() {
    return request(Model.requestConfig(), function (reply, failed) {
      if (failed) {
        root.configError = root.ui("ui.core.error.config_unreachable")
        return
      }
      if (!reply.ok) {
        root.configError = String(reply.error || root.ui("ui.core.error.config_read_failed"))
        return
      }
      root.configError = ""
      root.configLoaded = true
      root.config = Model.flattenConfig(reply.config)
      root.configUpdated()
    })
  }

  function loadReceipts(callback) {
    root.receiptsError = ""
    return request(Model.requestReceipts(), function (reply, failed) {
      root.receiptsLoaded = true
      if (failed) {
        root.receipts = []
        root.receiptsError = root.ui("ui.receipts.error.unreachable")
        if (callback) callback(false)
        return
      }
      if (!reply.ok) {
        root.receipts = []
        root.receiptsError = String(reply.error || root.ui("ui.receipts.error.list_read"))
        if (callback) callback(false)
        return
      }
      root.receipts = Array.isArray(reply.receipts) ? reply.receipts : []
      root.receiptsError = ""
      if (callback) callback(true)
    })
  }

  function openReceipt(turn, callback) {
    var id = Model.receiptTurn(turn)
    if (id.length === 0) {
      root.receiptError = root.ui("ui.receipts.error.no_turn")
      if (callback) callback(false)
      return false
    }
    var generation = root.receiptRequestSeq + 1
    root.receiptRequestSeq = generation
    root.selectedReceipt = id
    root.receipt = null
    root.receiptError = ""
    root.receiptLoading = true
    return request(Model.requestReceipt(id), function (reply, failed) {
      if (root.selectedReceipt !== id || root.receiptRequestSeq !== generation) return
      root.receiptLoading = false
      if (failed) {
        root.receiptError = root.ui("ui.receipts.error.unreachable")
        if (callback) callback(false)
        return
      }
      if (!reply.ok) {
        root.receiptError = String(reply.error || root.ui("ui.receipts.error.read"))
        if (callback) callback(false)
        return
      }
      if (!reply.receipt || typeof reply.receipt !== "object") {
        root.receiptError = root.ui("ui.receipts.error.no_receipt")
        if (callback) callback(false)
        return
      }
      root.receipt = reply.receipt
      if (callback) callback(true)
    })
  }

  function loadBinds() {
    var generation = root.bindsSeq + 1
    root.bindsSeq = generation
    root.bindsLoading = true
    root.bindsError = ""
    return request(Model.requestBinds(), function (reply, failed) {
      if (root.bindsSeq !== generation) return
      root.bindsLoading = false
      root.bindsLoaded = true
      if (failed) {
        root.binds = ({})
        root.bindsError = root.ui("ui.core.error.binds_unreachable")
        return
      }
      if (!reply.ok) {
        root.binds = ({})
        root.bindsError = String(reply.error || root.ui("ui.core.error.binds_read"))
        return
      }
      root.binds = reply
      root.bindsError = ""
    })
  }

  function act(kind, phase) {
    if (root.actionBusy) return false
    root.actionError = ""
    var payload = null
    if (kind === "listen") payload = Model.requestListen(phase)
    else if (kind === "interrupt") payload = Model.requestInterrupt()
    if (!payload) {
      root.actionError = root.ui("ui.core.error.control_unavailable")
      return false
    }
    root.actionBusy = true
    return request(payload, function (reply, failed) {
      root.actionBusy = false
      if (failed) {
        if (root.lastFailureTimedOut) {
          root.actionError = root.ui("ui.core.error.control_timeout")
          root.refreshStatus()
        } else {
          root.actionError = root.ui("ui.core.error.control_unreachable")
        }
        return
      }
      if (!reply.ok) {
        root.actionError = String(reply.error || root.ui("ui.core.error.control_rejected"))
        return
      }
      if (reply.state) root.state = reply.state
      root.refreshStatus()
    })
  }

  function startListening() { return act("listen", "start") }
  function finishListening() { return act("listen", "stop") }
  function cancelListening() { return act("listen", "cancel") }
  function stopWisp() { return act("interrupt", "") }

  function submitTask(text, callback) {
    root.commandError = ""
    var payload = Model.requestAgent(text)
    if (!payload) {
      root.commandError = root.ui("ui.core.error.task_required")
      if (callback) callback(false, "", root.commandError)
      return false
    }
    if (root.submitting) return false
    root.submitting = true
    return request(payload, function (reply, failed) {
      root.submitting = false
      if (failed) {
        root.commandError = root.ui("ui.core.error.start_unreachable")
        if (callback) callback(false, "", root.commandError)
        return
      }
      if (!reply.ok) {
        root.commandError = String(reply.error || root.ui("ui.core.error.task_not_started"))
        if (callback) callback(false, "", root.commandError)
        return
      }
      var result = String(reply.result || "")
      var name = Model.parseSpawn(result)
      if (name.length === 0) {
        root.commandError = result.length > 0 ? result : root.ui("ui.core.error.task_not_started")
        if (callback) callback(false, "", root.commandError)
        return
      }
      root.selectedTask = name
      root.taskSubmitted(name)
      if (callback) callback(true, name, "")
      root.refreshStatus()
    })
  }

  function cancelTask(name) {
    root.runError = ""
    var payload = Model.requestCancel(name)
    if (!payload) {
      root.runError = root.ui("ui.core.error.no_task")
      return false
    }
    return request(payload, function (reply, failed) {
      if (failed) {
        root.runError = root.ui("ui.core.error.unreachable")
        return
      }
      if (!reply.ok) {
        root.runError = String(reply.error || root.ui("ui.core.error.cancel_failed"))
        return
      }
      if (reply.state) root.state = reply.state
      root.refreshStatus()
    })
  }

  function setConfigs(patch, callback) {
    root.configError = ""
    root.configSaved = ""
    var payload = Model.requestConfigSetMany(patch)
    if (!payload) {
      root.configError = root.ui("ui.core.error.no_settings")
      if (callback) callback(false)
      return false
    }
    root.configSaving = "budget"
    return request(payload, function (reply, failed) {
      if (root.configSaving === "budget") root.configSaving = ""
      if (failed) {
        root.configError = root.lastFailureTimedOut
          ? root.ui("ui.core.error.budget_timeout")
          : root.ui("ui.core.error.unreachable")
        if (root.lastFailureTimedOut) root.refreshStatus()
        if (callback) callback(false)
        return
      }
      if (!reply.ok) {
        root.configError = String(reply.error || root.ui("ui.core.error.budget_failed"))
        if (callback) callback(false)
        return
      }
      var next = Model.flattenConfig(reply.config)
      if (Object.keys(next).length === 0) {
        for (var k in root.config) next[k] = root.config[k]
        var keys = Object.keys(patch)
        for (var i = 0; i < keys.length; i++) next[keys[i]] = String(patch[keys[i]])
      }
      root.config = next
      root.configSaved = "budget"
      root.configUpdated()
      root.refreshStatus()
      if (callback) callback(true)
    })
  }

  function setConfig(key, value) {
    root.configError = ""
    root.configSaved = ""
    var payload = Model.requestConfigSet(key, value)
    if (!payload) {
      root.configError = root.ui("ui.core.error.config_key_empty")
      return false
    }
    root.configSaving = key
    return request(payload, function (reply, failed) {
      if (root.configSaving === key) root.configSaving = ""
      if (failed) {
        root.configError = root.ui("ui.core.error.unreachable")
        return
      }
      if (!reply.ok) {
        root.configError = String(reply.error || root.ui("ui.core.error.config_save_failed"))
        return
      }
      var next = Model.flattenConfig(reply.config)
      if (Object.keys(next).length === 0) {
        for (var k in root.config) next[k] = root.config[k]
        next[key] = String(value)
      }
      root.config = next
      root.configSaved = key
      root.configUpdated()
    })
  }

  Socket {
    id: reqSock
    path: root.socketPath
    connected: false
    onConnectedChanged: {
      if (!connected || root.inflight === null) return
      write(JSON.stringify(root.inflight.payload) + "\n")
      flush()
    }
    onError: function (error) {
      if (root.inflight !== null) root.fail(root.ui("ui.core.error.unreachable"))
    }
    parser: SplitParser {
      onRead: function (line) { root.receive(line) }
    }
  }

  Timer {
    id: reqTimer
    interval: 5000
    repeat: false
    onTriggered: {
      if (root.inflight !== null) root.fail(root.ui("ui.core.error.request_timeout"), true)
    }
  }

  Timer {
    id: pumpTimer
    interval: 0
    repeat: false
    onTriggered: root.pump()
  }
}
