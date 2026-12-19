

import QtQuick
import "../lib/metrics.js" as M
import "../lib/manage.js" as Manage

Column {
  id: root

  property var service: null
  readonly property var names: Object.keys(service.tasks)

  width: 340

  function stateOf(t) {
    return t.status || "queued"
  }

  function lineOf(t) {
    var hint = Manage.taskHintKey(t)
    return hint !== "" ? root.service.ui(hint) : (t.line || t.task || "")
  }

  EmptyState {
    visible: root.names.length === 0
    service: root.service
    tab: "agents"
    width: parent.width
  }

  Repeater {
    model: root.names
    delegate: AgentRow {
      width: root.width
      service: root.service
      name: modelData
      state: root.stateOf(root.service.tasks[modelData])
      seconds: Number(root.service.tasks[modelData].seconds) || 0
      line: root.lineOf(root.service.tasks[modelData])
      unread: Boolean(root.service.tasks[modelData].unread)
    }
  }
}
