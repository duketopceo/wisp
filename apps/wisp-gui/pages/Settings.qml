import QtQuick
import QtQuick.Controls
import "../components"
import "../theme"
import "../lib/model.js" as Model

Item {
  id: root

  property var service: null
  property string query: ""
  property var drafts: ({})
  property var base: ({})
  property string budgetError: ""
  property string budgetNotice: ""
  property var budgetPending: ({})
  property var keyPending: ({})

  readonly property var spend: Model.spendSummary(
    service !== null && service.state ? service.state : ({}))
  readonly property var dailyCap: root.spend.dailyCap
  readonly property var monthlyCap: root.spend.monthlyCap
  readonly property bool budgetDirty: edited("budget.daily_usd") ||
    edited("budget.monthly_usd")

  onDailyCapChanged: root.syncDrafts()
  onMonthlyCapChanged: root.syncDrafts()
  readonly property bool gateOn: coreValue("budget.gate_primary").toLowerCase() === "true"

  readonly property var configMap: service !== null && service.config ? service.config : ({})
  readonly property var keys: Model.filterConfig(configMap, query)
  readonly property bool configLoaded: service !== null && service.configLoaded
  readonly property string configError: service !== null
    ? String(service.configError || "") : ""
  readonly property string configSaving: service !== null
    ? String(service.configSaving || "") : ""
  readonly property string configSaved: service !== null
    ? String(service.configSaved || "") : ""
  readonly property bool online: service !== null && service.online
  readonly property bool showLoading: service !== null && !configLoaded &&
    configError.length === 0
  readonly property bool showOffline: service !== null && !online && configLoaded
  readonly property bool showEmpty: service !== null && configLoaded &&
    configError.length === 0 && Object.keys(configMap).length === 0
  readonly property bool showNoMatch: service !== null && configLoaded &&
    configError.length === 0 && Object.keys(configMap).length > 0 &&
    keys.length === 0

  function tr(key) {
    return root.service !== null ? root.service.ui(key) : key
  }

  function sentence(key) {
    var value = root.tr(key)
    return value.length > 0 ? value.charAt(0).toUpperCase() + value.slice(1) : value
  }

  function activate() {
    if (root.service !== null) root.service.loadConfig()
  }

  function reload() {
    root.drafts = ({})
    root.base = ({})
    root.activate()
  }

  function coreValue(key) {
    if (root.configMap[key] !== undefined) return String(root.configMap[key])
    if (key === "budget.daily_usd") {
      if (root.configMap["brain.daily_cap_usd"] !== undefined)
        return String(root.configMap["brain.daily_cap_usd"])
      return root.spend.dailyCap === null || root.spend.dailyCap === undefined
        ? "" : String(root.spend.dailyCap)
    }
    if (key === "budget.monthly_usd") {
      return root.spend.monthlyCap === null || root.spend.monthlyCap === undefined
        ? "" : String(root.spend.monthlyCap)
    }
    return ""
  }

  function draftValue(key) {
    return root.drafts[key] === undefined ? "" : String(root.drafts[key])
  }

  function changed(key) {
    return root.draftValue(key) !== root.coreValue(key)
  }

  function edited(key) {
    return root.drafts[key] !== undefined &&
      root.draftValue(key) !== String(root.base[key] === undefined
        ? "" : root.base[key])
  }

  function syncDrafts() {
    var next = {}
    var baseNext = {}
    var capKeys = ["budget.daily_usd", "budget.monthly_usd"]
    var saved = root.service !== null
      ? String(root.service.configSaved || "") : ""
    var savedBatch = saved === "budget"
    var savedKey = !savedBatch && saved.length > 0 ? saved : ""
    var pending = root.budgetPending || {}
    var keyPending = root.keyPending || {}
    if (savedBatch && Object.keys(pending).length > 0)
      root.budgetPending = ({})
    var consumedKey = savedKey && keyPending[savedKey] !== undefined
    if (consumedKey) {
      var remaining = {}
      for (var pendingKey in keyPending) {
        if (pendingKey !== savedKey) remaining[pendingKey] = keyPending[pendingKey]
      }
      root.keyPending = remaining
    }
    function merge(key) {
      var core = root.coreValue(key)
      baseNext[key] = core
      var draft = root.drafts[key]
      var dirty = root.edited(key)
      var budgetAck = savedBatch && pending[key] !== undefined &&
        root.draftValue(key) === String(pending[key])
      var keyAck = savedKey === key && keyPending[key] !== undefined &&
        root.draftValue(key) === String(keyPending[key])
      if (budgetAck || keyAck) {
        next[key] = core
        return
      }
      next[key] = draft !== undefined && dirty ? root.draftValue(key) : core
    }
    for (var key in root.configMap) merge(key)
    for (var i = 0; i < capKeys.length; i++) merge(capKeys[i])
    root.base = baseNext
    root.drafts = next
  }

  function editDraft(key, value) {
    if (key === "budget.daily_usd" || key === "budget.monthly_usd") {
      root.budgetError = ""
      root.budgetNotice = ""
    }
    if (root.draftValue(key) === String(value)) return
    var next = {}
    for (var existing in root.drafts) next[existing] = root.drafts[existing]
    next[key] = String(value)
    root.drafts = next
  }

  function save(key) {
    if (root.service === null) return
    var pending = {}
    for (var existing in root.keyPending) pending[existing] = root.keyPending[existing]
    pending[key] = root.draftValue(key)
    root.keyPending = pending
    root.service.setConfig(key, root.draftValue(key))
  }

  function saveBudget() {
    if (root.service === null) return
    var daily = root.draftValue("budget.daily_usd").trim()
    var monthly = root.draftValue("budget.monthly_usd").trim()
    root.budgetNotice = ""
    if (!Model.validUsd(daily)) {
      root.budgetError = root.tr("ui.budget.error.daily")
      return
    }
    if (!Model.validUsd(monthly)) {
      root.budgetError = root.tr("ui.budget.error.monthly")
      return
    }
    var patch = {}
    if (root.edited("budget.daily_usd")) patch["budget.daily_usd"] = daily
    if (root.edited("budget.monthly_usd")) patch["budget.monthly_usd"] = monthly
    root.budgetError = ""
    if (Object.keys(patch).length === 0) {
      root.budgetNotice = root.tr("ui.budget.notice.none")
      return
    }
    root.budgetPending = patch
    var normalized = {}
    for (var existing in root.drafts) normalized[existing] = root.drafts[existing]
    for (var key in patch) normalized[key] = String(patch[key])
    root.drafts = normalized
    root.service.setConfigs(patch, function (ok) {
      root.budgetPending = ({})
      root.budgetNotice = ok ? root.tr("ui.budget.notice.saved") : ""
    })
  }

  function toggleGate() {
    if (root.service === null) return
    root.budgetNotice = ""
    root.service.setConfig("budget.gate_primary", root.gateOn ? "false" : "true")
  }

  Connections {
    target: root.service
    function onConfigUpdated() {
      root.syncDrafts()
    }
  }

  Component.onCompleted: root.syncDrafts()

  Rectangle {
    anchors.fill: parent
    color: Theme.canvas

    Column {
      id: fixedChrome
      anchors.left: parent.left
      anchors.right: parent.right
      anchors.top: parent.top
      anchors.leftMargin: Theme.spaceXl
      anchors.rightMargin: Theme.spaceXl
      anchors.topMargin: Theme.spaceXl
      spacing: Theme.spaceMd

      Column {
        width: parent.width
        spacing: Theme.spaceXs

        Text {
          width: parent.width
          text: "Settings"
          color: Theme.ink
          font.family: Theme.fontFamily
          font.pixelSize: Theme.fontXl
          font.weight: Theme.fontBold
        }

        Text {
          width: parent.width
          text: "Edit core settings here. Values are saved to the Wisp core."
          color: Theme.inkMuted
          font.family: Theme.fontFamily
          font.pixelSize: Theme.fontMd
          wrapMode: Text.WordWrap
        }
      }

      Row {
        width: parent.width
        spacing: Theme.spaceSm

        WField {
          id: searchField
          width: parent.width - reloadButton.width - summaryText.width - Theme.spaceSm * 2
          label: "Filter"
          text: root.query
          placeholder: "Type a key or value"
          onTextChanged: root.query = text
          onAccepted: root.query = text
        }

        WButton {
          id: reloadButton
          anchors.verticalCenter: parent.verticalCenter
          text: "Reload"
          kind: "secondary"
          onClicked: root.reload()
        }

        Text {
          id: summaryText
          anchors.verticalCenter: parent.verticalCenter
          width: 190
          text: root.configLoaded
            ? "Showing " + root.keys.length + " of "
              + Object.keys(root.configMap).length
              + (Object.keys(root.configMap).length === 1 ? " setting" : " settings")
            : root.sentence("ui.set.loading") + "…"
          color: Theme.inkMuted
          font.family: Theme.fontFamily
          font.pixelSize: Theme.fontSm
          horizontalAlignment: Text.AlignRight
          elide: Text.ElideRight
          Accessible.role: Accessible.StaticText
          Accessible.name: text
        }
      }

      Rectangle {
        width: parent.width
        height: 1
        color: Theme.keyline
      }

      Column {
        id: statusBands
        width: parent.width
        spacing: Theme.spaceXs

        Rectangle {
          visible: root.configError.length > 0
          width: parent.width
          height: visible ? errorBandText.implicitHeight + Theme.spaceSm * 2 : 0
          color: Theme.surface
          radius: Theme.radiusSm
          border.width: 1
          border.color: Theme.keyline

          Rectangle {
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.topMargin: Theme.radiusSm
            anchors.bottomMargin: Theme.radiusSm
            width: 3
            color: Theme.fail
          }

          Text {
            id: errorBandText
            x: Theme.spaceMd
            y: Theme.spaceSm
            width: parent.width - Theme.spaceMd * 2
            text: root.sentence("ui.gui.set.error") + ": " + root.configError
            color: Theme.fail
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSm
            wrapMode: Text.WordWrap
            Accessible.role: Accessible.AlertMessage
            Accessible.name: text
          }
        }

        Rectangle {
          visible: root.showLoading
          width: parent.width
          height: visible ? loadingBandText.implicitHeight + Theme.spaceSm * 2 : 0
          color: Theme.surface
          radius: Theme.radiusSm
          border.width: 1
          border.color: Theme.keyline

          Rectangle {
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.topMargin: Theme.radiusSm
            anchors.bottomMargin: Theme.radiusSm
            width: 3
            color: Theme.info
          }

          Text {
            id: loadingBandText
            x: Theme.spaceMd
            y: Theme.spaceSm
            width: parent.width - Theme.spaceMd * 2
            text: root.sentence("ui.set.loading") + "…"
            color: Theme.ink
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSm
            wrapMode: Text.WordWrap
            Accessible.role: Accessible.StaticText
            Accessible.name: text
          }
        }

        Rectangle {
          visible: root.showOffline
          width: parent.width
          height: visible ? offlineBandText.implicitHeight + Theme.spaceSm * 2 : 0
          color: Theme.surface
          radius: Theme.radiusSm
          border.width: 1
          border.color: Theme.keyline

          Rectangle {
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.topMargin: Theme.radiusSm
            anchors.bottomMargin: Theme.radiusSm
            width: 3
            color: Theme.warn
          }

          Text {
            id: offlineBandText
            x: Theme.spaceMd
            y: Theme.spaceSm
            width: parent.width - Theme.spaceMd * 2
            text: root.sentence("ui.gui.set.offline")
            color: Theme.warn
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSm
            wrapMode: Text.WordWrap
            Accessible.role: Accessible.AlertMessage
            Accessible.name: text
          }
        }

        Rectangle {
          visible: root.configSaving.length > 0
          width: parent.width
          height: visible ? savingBandText.implicitHeight + Theme.spaceSm * 2 : 0
          color: Theme.surface
          radius: Theme.radiusSm
          border.width: 1
          border.color: Theme.keyline

          Rectangle {
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.topMargin: Theme.radiusSm
            anchors.bottomMargin: Theme.radiusSm
            width: 3
            color: Theme.info
          }

          Text {
            id: savingBandText
            x: Theme.spaceMd
            y: Theme.spaceSm
            width: parent.width - Theme.spaceMd * 2
            text: root.sentence("ui.set.saving") + " " + root.configSaving + "…"
            color: Theme.ink
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSm
            wrapMode: Text.WrapAnywhere
          }
        }

        Rectangle {
          visible: root.configSaved.length > 0 && root.configSaving.length === 0 &&
            root.configError.length === 0
          width: parent.width
          height: visible ? savedBandText.implicitHeight + Theme.spaceSm * 2 : 0
          color: Theme.surface
          radius: Theme.radiusSm
          border.width: 1
          border.color: Theme.keyline

          Rectangle {
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.topMargin: Theme.radiusSm
            anchors.bottomMargin: Theme.radiusSm
            width: 3
            color: Theme.ok
          }

          Text {
            id: savedBandText
            x: Theme.spaceMd
            y: Theme.spaceSm
            width: parent.width - Theme.spaceMd * 2
            text: root.sentence("ui.set.saved") + " " + root.configSaved + "."
            color: Theme.ok
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSm
            wrapMode: Text.WrapAnywhere
          }
        }

        Text {
          visible: root.showEmpty
          width: parent.width
          text: root.sentence("ui.set.empty")
          color: Theme.inkMuted
          font.family: Theme.fontFamily
          font.pixelSize: Theme.fontSm
        }

        Text {
          visible: root.showNoMatch
          width: parent.width
          text: root.sentence("ui.set.search.empty")
          color: Theme.inkMuted
          font.family: Theme.fontFamily
          font.pixelSize: Theme.fontSm
        }
      }
    }

    Flickable {
      id: listScroller
      anchors.left: parent.left
      anchors.right: parent.right
      anchors.top: fixedChrome.bottom
      anchors.bottom: parent.bottom
      anchors.leftMargin: Theme.spaceXl
      anchors.rightMargin: Theme.spaceXl
      anchors.topMargin: Theme.spaceMd
      anchors.bottomMargin: Theme.spaceXl
      contentWidth: width
      contentHeight: settingsColumn.implicitHeight
      clip: true
      boundsBehavior: Flickable.StopAtBounds
      ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

      Column {
        id: settingsColumn
        width: listScroller.width
        spacing: Theme.spaceMd

        Rectangle {
          id: budgetCard
          width: settingsColumn.width
          height: budgetBody.implicitHeight + Theme.spaceLg * 2
          radius: Theme.radiusMd
          color: Theme.surface
          border.width: 1
          border.color: root.spend.blocked ? Theme.fail
            : root.spend.nearCap ? Theme.warn : Theme.keyline

          Rectangle {
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.topMargin: Theme.radiusMd
            anchors.bottomMargin: Theme.radiusMd
            width: 4
            color: root.spend.blocked ? Theme.fail
              : root.spend.nearCap ? Theme.warn : Theme.accent
          }

          Column {
            id: budgetBody
            x: Theme.spaceLg
            y: Theme.spaceLg
            width: parent.width - Theme.spaceLg * 2
            spacing: Theme.spaceMd

            Row {
              width: parent.width
              spacing: Theme.spaceMd

              Column {
                width: parent.width - spendState.width - Theme.spaceMd
                spacing: 2

                Text {
                  width: parent.width
                  text: root.tr("ui.budget.title")
                  color: Theme.ink
                  font.family: Theme.fontFamily
                  font.pixelSize: Theme.fontLg
                  font.weight: Theme.fontBold
                }

                Text {
                  width: parent.width
                  text: root.tr("ui.budget.intro")
                  color: Theme.inkMuted
                  font.family: Theme.fontFamily
                  font.pixelSize: Theme.fontSm
                  wrapMode: Text.WordWrap
                }
              }

              Rectangle {
                id: spendState
                anchors.verticalCenter: parent.verticalCenter
                width: spendStateText.implicitWidth + Theme.spaceMd * 2
                height: 28
                radius: Theme.radiusPill
                color: Theme.canvas
                border.width: 1
                border.color: root.spend.blocked ? Theme.fail
                  : root.spend.nearCap ? Theme.warn : Theme.ok

                Text {
                  id: spendStateText
                  anchors.centerIn: parent
                  text: root.spend.blocked ? root.tr("ui.budget.state.paused")
                    : root.spend.nearCap ? root.tr("ui.budget.state.near")
                    : root.tr("ui.budget.state.within")
                  color: root.spend.blocked ? Theme.fail
                    : root.spend.nearCap ? Theme.warn : Theme.ok
                  font.family: Theme.fontFamily
                  font.pixelSize: Theme.fontXs
                  font.weight: Theme.fontBold
                }
              }
            }

            Row {
              width: parent.width
              spacing: Theme.spaceLg

              Column {
                width: (parent.width - Theme.spaceLg) / 2
                spacing: Theme.spaceXs

                Text {
                  width: parent.width
                  text: root.spend.todayText
                  color: Theme.ink
                  font.family: Theme.fontFamily
                  font.pixelSize: Theme.fontMd
                  font.weight: Theme.fontBold
                  elide: Text.ElideRight
                }

                Rectangle {
                  width: parent.width
                  height: 8
                  radius: Theme.radiusPill
                  color: Theme.raised

                  Rectangle {
                    width: parent.width * root.spend.todayPercent / 100
                    height: parent.height
                    radius: Theme.radiusPill
                    color: root.spend.blocked ? Theme.fail
                      : root.spend.nearCap ? Theme.warn : Theme.accent
                  }
                }
              }

              Column {
                width: (parent.width - Theme.spaceLg) / 2
                spacing: Theme.spaceXs

                Text {
                  width: parent.width
                  text: root.spend.monthText
                  color: Theme.ink
                  font.family: Theme.fontFamily
                  font.pixelSize: Theme.fontMd
                  font.weight: Theme.fontBold
                  elide: Text.ElideRight
                }

                Rectangle {
                  width: parent.width
                  height: 8
                  radius: Theme.radiusPill
                  color: Theme.raised

                  Rectangle {
                    width: parent.width * root.spend.monthPercent / 100
                    height: parent.height
                    radius: Theme.radiusPill
                    color: root.spend.blocked ? Theme.fail
                      : root.spend.nearCap ? Theme.warn : Theme.info
                  }
                }
              }
            }

            Row {
              width: parent.width
              spacing: Theme.spaceMd

              WField {
                id: dailyField
                width: (parent.width - saveBudgetButton.width - Theme.spaceMd * 2) / 2
                label: root.tr("ui.budget.daily.label")
                text: root.draftValue("budget.daily_usd")
                placeholder: root.tr("ui.budget.no_cap")
                onTextChanged: root.editDraft("budget.daily_usd", text)
                onAccepted: root.saveBudget()
              }

              WField {
                id: monthlyField
                width: (parent.width - saveBudgetButton.width - Theme.spaceMd * 2) / 2
                label: root.tr("ui.budget.monthly.label")
                text: root.draftValue("budget.monthly_usd")
                placeholder: root.tr("ui.budget.no_cap")
                onTextChanged: root.editDraft("budget.monthly_usd", text)
                onAccepted: root.saveBudget()
              }

              WButton {
                id: saveBudgetButton
                anchors.verticalCenter: parent.verticalCenter
                text: root.configSaving === "budget" ? root.tr("ui.budget.saving")
                  : root.tr("ui.budget.save")
                kind: "primary"
                enabled: root.service !== null && root.online &&
                  root.budgetDirty && root.configSaving.length === 0
                onClicked: root.saveBudget()
              }
            }

            Row {
              width: parent.width
              spacing: Theme.spaceMd

              WButton {
                text: root.gateOn ? root.tr("ui.budget.gate.on")
                  : root.tr("ui.budget.gate.off")
                kind: root.gateOn ? "primary" : "secondary"
                enabled: root.service !== null && root.online &&
                  root.configSaving.length === 0
                accessibleName: root.gateOn
                  ? root.tr("ui.budget.gate.on_accessible")
                  : root.tr("ui.budget.gate.off_accessible")
                onClicked: root.toggleGate()
              }

              Text {
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - parent.children[0].width - Theme.spaceMd
                text: root.gateOn
                  ? root.tr("ui.budget.gate.on_detail")
                  : root.tr("ui.budget.gate.off_detail")
                color: Theme.inkMuted
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontSm
                wrapMode: Text.WordWrap
              }
            }

            Text {
              visible: root.budgetError.length > 0
              width: parent.width
              text: root.budgetError
              color: Theme.fail
              font.family: Theme.fontFamily
              font.pixelSize: Theme.fontSm
              wrapMode: Text.WordWrap
              Accessible.role: Accessible.AlertMessage
              Accessible.name: text
            }

            Text {
              visible: root.budgetNotice.length > 0
              width: parent.width
              text: root.budgetNotice
              color: Theme.ok
              font.family: Theme.fontFamily
              font.pixelSize: Theme.fontSm
            }
          }
        }

        Repeater {
          model: root.keys

          Rectangle {
            id: settingRow
            readonly property bool isChanged: root.changed(modelData)
            readonly property bool saving: root.configSaving === modelData
            width: settingsColumn.width
            height: Math.max(96, rowBody.implicitHeight + Theme.spaceMd * 2)
            color: settingRow.isChanged ? Theme.selection
              : rowHover.hovered ? Theme.raised : "transparent"

            Behavior on color { ColorAnimation { duration: Theme.motionFast } }

            HoverHandler { id: rowHover }

            Accessible.role: Accessible.Grouping
            Accessible.name: String(modelData)

            Rectangle {
              visible: settingRow.isChanged
              anchors.left: parent.left
              anchors.top: parent.top
              anchors.bottom: parent.bottom
              width: 2
              color: Theme.accent
            }

            Rectangle {
              anchors.left: parent.left
              anchors.right: parent.right
              anchors.bottom: parent.bottom
              height: 1
              color: Theme.keyline
            }

            Row {
              id: rowLayout
              x: Theme.spaceLg
              anchors.verticalCenter: parent.verticalCenter
              width: parent.width - Theme.spaceLg * 2
              spacing: Theme.spaceSm

              Column {
                id: rowBody
                width: parent.width - saveButton.width - Theme.spaceSm
                spacing: Theme.spaceXs

                WField {
                  id: valueField
                  width: parent.width
                  label: modelData
                  text: root.draftValue(modelData)
                  onTextChanged: root.editDraft(modelData, text)
                  onAccepted: root.save(modelData)
                }

                Text {
                  visible: settingRow.isChanged || settingRow.saving
                  width: parent.width
                  text: settingRow.saving
                    ? root.sentence("ui.set.saving") + "…"
                    : (settingRow.isChanged ? "Unsaved change" : "")
                  color: settingRow.saving ? Theme.info : Theme.warn
                  font.family: Theme.fontFamily
                  font.pixelSize: Theme.fontXs
                  elide: Text.ElideRight
                }
              }

              WButton {
                id: saveButton
                anchors.verticalCenter: parent.verticalCenter
                text: settingRow.saving ? "Saving…" : "Save"
                kind: "secondary"
                enabled: root.service !== null && root.online &&
                  !settingRow.saving && settingRow.isChanged
                onClicked: root.save(modelData)
              }
            }
          }
        }
      }
    }
  }
}
