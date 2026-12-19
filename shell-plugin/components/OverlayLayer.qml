

pragma ComponentBehavior: Bound
import QtQuick
import "../lib/metrics.js" as M
import "../lib/cursor.js" as Cursor
import "../lib/companion.js" as Companion
import "../lib/card.js" as CardLib
import "../lib/model3d.js" as ModelLib
import "../lib/scribble.js" as Scribble
import "../lib/chips.js" as ChipsLib
import "../lib/teach.js" as Teach

Item {
  id: root

  property var service: null
  readonly property var tk: service ? service.tokens : ({})
  
  property real barHeight: 28
  property real gap: 5
  property real refreshHz: 60
  property bool bubbleDismissed: false
  
  
  property var buddyView: null
  property bool buddyWanted: false
  signal choose(string pick, int index)
  signal confirmChosen(string pick, string promptId)
  
  signal confirmHold(string promptId, bool held)
  signal moreClicked()
  signal verdict(string verdict, string turn)
  
  signal scribbled(var payload)

  
  readonly property bool pillShown: service !== null && Companion.pillVisible(service.status) && service.confirm === null
  readonly property bool bubbleShown: service !== null && bubble.has && !bubbleDismissed
  readonly property bool bubbleHovered: bubbleHover.hovered
  readonly property bool buddyShown: buddyWanted || (buddyView !== null && buddyView.visible)
  
  readonly property real buddyPillWidth: buddy.pillWidth
  readonly property real buddyPillHeight: buddy.pillHeight
  readonly property var beacons: service ? Cursor.beacons(service.points) : []
  
  readonly property var cardImage: service ? CardLib.imageOf(service.note) : null
  readonly property bool cardShown: cardImage !== null && bubbleShown
  readonly property var cardSpot: CardLib.place(width, height, CardLib.cardSize(cardImage),
    CardLib.avoidRects(beacons, draw.shapes, service ? service.cuaTarget : null,
      bubbleShown ? { x: bubbleHost.x, y: bubbleHost.y, w: bubbleHost.width, h: bubbleHost.height } : null))
  
  
  readonly property var cardModel: service ? ModelLib.modelOf(service.note) : null
  readonly property bool modelShown: cardModel !== null && bubbleShown
  readonly property bool modelHovered: modelCard.hovered
  property alias modelItem: modelCard
  readonly property var modelSpot: CardLib.place(width, height, ModelLib.cardSize(),
    CardLib.avoidRects(beacons, draw.shapes, service ? service.cuaTarget : null,
      bubbleShown ? { x: bubbleHost.x, y: bubbleHost.y, w: bubbleHost.width, h: bubbleHost.height } : null)
      .concat(cardShown ? [CardLib.rect(cardSpot.x, cardSpot.y, CardLib.cardSize(cardImage).w, CardLib.cardSize(cardImage).h)] : []))
  
  
  readonly property bool scribbleActive: service !== null && Scribble.active(service.status) && service.scribbleHeld === true
  property alias scribbleItem: scribble
  
  readonly property bool chipsShown: service !== null && ChipsLib.quiet(service.status) && askChips.shown
  property alias askChipsItem: askChips
  
  
  readonly property var teachView: service ? Teach.view(service.teach, service.points, service.ui) : Teach.view(null, [], function (k) { return k; })
  readonly property bool shown: scribbleActive || pillShown || bubbleShown || buddyShown || beacons.length > 0 || draw.count > 0 || teachChip.shown || cardShown || modelShown || chipsShown
  property alias teachChipItem: teachChip
  property alias pill: pill
  
  readonly property bool confirmPillShown: service !== null && confirmPill.v.show
  property alias confirmPill: confirmPill
  
  property real clockMs: Date.now()
  property alias bubbleHost: bubbleHost

  Pill {
    id: pill
    service: root.service
    visible: root.pillShown
    refreshHz: root.refreshHz
    anchors.horizontalCenter: parent.horizontalCenter
    anchors.bottom: parent.bottom
    anchors.bottomMargin: 96
    onChoose: function (pick, index) { root.choose(pick, index); }
  }

  
  ConfirmPill {
    id: confirmPill
    objectName: "confirmPill"
    service: root.service
    card: root.service ? root.service.confirm : null
    nowMs: root.clockMs
    anchors.horizontalCenter: parent.horizontalCenter
    anchors.bottom: parent.bottom
    anchors.bottomMargin: 96
    onChoose: function (pick, promptId) { root.confirmChosen(pick, promptId); }
    onHold: function (promptId, held) { root.confirmHold(promptId, held); }
  }

  
  Item {
    id: bubbleHost
    visible: root.bubbleShown
    width: bubbleCol.implicitWidth
    height: bubbleCol.implicitHeight
    x: Math.round((root.width - width) / 2)
    y: root.gap + root.barHeight + M.scale.space.sm

    HoverHandler { id: bubbleHover }

    Column {
      id: bubbleCol
      spacing: M.scale.space.sm

      Bubble {
        id: bubble
        objectName: "bubble"
        service: root.service
        
        
        width: Math.min(implicitWidth, root.width - 2 * M.scale.space.xl)
        onMoreClicked: root.moreClicked()
        onConfirmChosen: function (pick, promptId) { root.confirmChosen(pick, promptId); }
      }

      
      RateRow {
        service: root.service
        allowed: root.service.confirm === null
        onRate: function (verdict, turn) { root.verdict(verdict, turn); }
      }
    }
  }

  
  ScribbleLayer {
    id: scribble
    objectName: "scribbleLayer"
    anchors.fill: parent
    service: root.service
    active: root.scribbleActive
    onScribbled: function (payload) { root.scribbled(payload); }
  }

  
  DrawLayer {
    id: draw
    objectName: "drawLayer"
    anchors.fill: parent
    service: root.service
    extra: root.teachView.marks
  }

  
  TeachChip {
    id: teachChip
    objectName: "teachCaption"
    service: root.service
    step: root.teachView
    anchors.horizontalCenter: parent.horizontalCenter
    anchors.bottom: parent.bottom
    anchors.bottomMargin: 96
  }

  
  AskChips {
    id: askChips
    objectName: "askChips"
    service: root.service
    chips: root.service ? root.service.chips : null
    anchors.horizontalCenter: parent.horizontalCenter
    anchors.bottom: parent.bottom
    anchors.bottomMargin: 96
    visible: root.chipsShown
  }

  
  Card {
    id: card
    objectName: "imageCard"
    service: root.service
    img: root.cardImage
    visible: root.cardShown
    x: root.cardSpot.x
    y: root.cardSpot.y
  }

  
  ModelCard {
    id: modelCard
    objectName: "modelCard"
    service: root.service
    model: root.cardModel
    visible: root.modelShown
    x: root.modelSpot.x
    y: root.modelSpot.y
  }

  
  ListModel { id: beaconModel }
  property var beaconsSynced: []
  
  
  function syncBeacons() {
    var plan = Cursor.beaconSync(beaconsSynced, beacons);
    if (plan.kind === "none") return;
    if (plan.kind === "reset") beaconModel.clear();
    for (var i = plan.from; i < beacons.length; i++) beaconModel.append({ bx: beacons[i].x, by: beacons[i].y, step: beacons[i].index });
    beaconsSynced = beacons;
  }
  onBeaconsChanged: syncBeacons()
  Component.onCompleted: syncBeacons()

  Repeater {
    objectName: "beaconRepeater"
    model: beaconModel
    delegate: Beacon {
      required property real bx
      required property real by
      required property int step
      service: root.service
      index: step
      x: bx - width / 2
      y: by - height
    }
  }

  Buddy {
    id: buddy
    anchors.fill: parent
    service: root.service
  }

  Binding {
    target: buddy
    property: "view"
    value: root.buddyView
    when: root.buddyView !== null
  }
}
