import QtQuick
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

  Rectangle {
    anchors.fill: parent
    color: Theme.canvas

    Flickable {
      anchors.fill: parent
      anchors.margins: Theme.spaceXl
      contentWidth: width
      contentHeight: body.implicitHeight
      clip: true
      boundsBehavior: Flickable.StopAtBounds
      ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

      Column {
        id: body
        width: parent.width
        spacing: Theme.spaceLg

        Row {
          width: parent.width
          spacing: Theme.spaceMd

          Text {
            text: "Settings"
            color: Theme.ink
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontXl
            font.weight: Theme.fontBold
          }
        }

        Text {
          width: parent.width
          text: "Edit core settings here. Values are saved to the Wisp core."
          color: Theme.inkMuted
          font.family: Theme.fontFamily
          font.pixelSize: Theme.fontMd
          wrapMode: Text.WordWrap
        }

        WCard {
          width: parent.width
          title: "Core settings"
          subtitle: root.service !== null && root.service.configLoaded
            ? "Showing " + root.keys.length + " matching settings."
            : "Loading settings from the core."

          Row {
            width: parent.width
            spacing: Theme.spaceSm

            WField {
              id: searchField
              width: parent.width - reloadButton.width - Theme.spaceSm
              label: "Filter"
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
          }

          Text {
            visible: root.service !== null && root.service.configError.length > 0
            width: parent.width
            text: root.service !== null ? root.service.configError : ""
            color: Theme.fail
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSm
            wrapMode: Text.WordWrap
            Accessible.role: Accessible.AlertMessage
            Accessible.name: text
          }

          Text {
            visible: root.service !== null && root.service.configSaving.length > 0
            width: parent.width
            text: root.service !== null
              ? "Saving " + root.service.configSaving + "…" : ""
            color: Theme.inkMuted
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSm
          }

          Text {
            visible: root.service !== null && root.service.configSaved.length > 0 &&
              root.service.configSaving.length === 0 &&
              root.service.configError.length === 0
            width: parent.width
            text: root.service !== null
              ? "Saved " + root.service.configSaved + "." : ""
            color: Theme.ok
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSm
          }

          Text {
            visible: root.service !== null && !root.service.online && root.service.configLoaded
            width: parent.width
            text: "Core offline. Changes cannot be saved until wispd is running."
            color: Theme.warn
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSm
            wrapMode: Text.WordWrap
          }

          Text {
            visible: root.service !== null && root.service.configLoaded &&
              root.keys.length === 0
            width: parent.width
            text: "No settings match this filter."
            color: Theme.inkMuted
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontMd
          }

          Column {
            width: parent.width
            spacing: Theme.spaceMd

            Repeater {
              model: root.keys

              Rectangle {
                id: settingRow
                readonly property bool isChanged: root.changed(modelData)
                readonly property bool saving: root.service !== null &&
                  root.service.configSaving === modelData
                width: parent.width
                height: rowBody.implicitHeight + Theme.spaceSm * 2
                radius: Theme.radiusMd
                color: isChanged ? Theme.selection : "transparent"
                border.width: 1
                border.color: Theme.keyline

                Column {
                  id: rowBody
                  x: Theme.spaceSm
                  y: Theme.spaceSm
                  width: parent.width - Theme.spaceSm * 2
                  spacing: Theme.spaceXs

                  Row {
                    width: parent.width
                    spacing: Theme.spaceSm

                    WField {
                      id: valueField
                      width: parent.width - saveButton.width - Theme.spaceSm
                      label: modelData
                      text: root.draftValue(modelData)
                      onTextChanged: root.editDraft(modelData, text)
                      onAccepted: root.save(modelData)
                    }

                    WButton {
                      id: saveButton
                      anchors.verticalCenter: parent.verticalCenter
                      text: settingRow.saving ? "Saving…" : "Save"
                      kind: "secondary"
                      enabled: root.service !== null && root.service.online &&
                        !settingRow.saving && settingRow.isChanged
                      onClicked: root.save(modelData)
                    }
                  }

                  Text {
                    visible: settingRow.isChanged
                    text: "Unsaved change"
                    color: Theme.warn
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontXs
                  }
                }
              }
            }
          }
        }
      }
    }
  }
}
