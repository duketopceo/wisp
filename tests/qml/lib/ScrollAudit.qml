import QtQuick
import QtQuick.Controls


QtObject {
  function isFlickable(item) {
    return typeof item.contentHeight === "number"
      && typeof item.contentY === "number"
      && typeof item.flickableDirection === "number"
  }

  function hasBar(flick) {
    var bar = flick.ScrollBar.vertical
    return bar !== null && bar !== undefined
      && bar.policy !== ScrollBar.AlwaysOff && bar.size < 1
  }

  function label(item) {
    return item.objectName !== "" ? item.objectName : String(item)
  }

  function walk(item, viewport, out) {
    for (var i = 0; i < item.children.length; i++) {
      var c = item.children[i]
      if (isFlickable(c)) {
        if (c.contentHeight > c.height + 0.5 && !hasBar(c))
          out.push("flickable-no-bar:" + label(c))
        
        continue
      }
      if (c.visible && c.height > 0
          && c.mapToItem(viewport, 0, c.height).y > viewport.height + 0.5)
        out.push("clipped:" + label(c))
      walk(c, viewport, out)
    }
  }

  function audit(viewport) {
    var out = []
    walk(viewport, viewport, out)
    return out
  }
}
