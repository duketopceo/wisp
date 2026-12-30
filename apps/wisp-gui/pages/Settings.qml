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
    return root.configMap[key] === undefined ? "" : String(root.configMap[key])
  }

  function draftValue(key) {
    return root.drafts[key] === undefined ? "" : String(root.drafts[key])
  }

  function changed(key) {
    return root.draftValue(key) !== root.coreValue(key)
  }

  function syncDrafts() {
    var next = {}
    var baseNext = {}
    for (var key in root.configMap) {
      var core = root.coreValue(key)
      baseNext[key] = core
      var dirty = root.drafts[key] !== undefined &&
        root.base[key] !== undefined &&
        root.draftValue(key) !== String(root.base[key])
      next[key] = dirty ? root.draftValue(key) : core
    }
    if (root.service !== null && root.service.configSaved.length > 0) {
      next[root.service.configSaved] = root.coreValue(root.service.configSaved)
    }
    root.base = baseNext
    root.drafts = next
  }

  function editDraft(key, value) {
    if (root.draftValue(key) === String(value)) return
    var next = {}
    for (var existing in root.drafts) next[existing] = root.drafts[existing]
    next[key] = String(value)
    root.drafts = next
  }

  function save(key) {
    if (root.service === null) return
    root.service.setConfig(key, root.draftValue(key))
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
