

import QtQuick

Column {
  id: root

  property var service: null
  property var cua: null
  property var spendModels: []
  property bool titled: true

  width: 560

  HealthSection {
    width: root.width
    service: root.service
    cua: root.cua
    spendModels: root.spendModels
    titled: root.titled
  }
}
