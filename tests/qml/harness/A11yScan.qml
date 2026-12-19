

import QtQuick

QtObject {
  readonly property var roles: [
    Accessible.Button, Accessible.CheckBox, Accessible.RadioButton,
    Accessible.ComboBox, Accessible.PageTab, Accessible.EditableText,
    Accessible.Slider, Accessible.SpinBox, Accessible.Link,
    Accessible.ListItem
  ]

  function editable(item) {
    return item.cursorPosition !== undefined && item.readOnly === false
  }

  function focusable(item) {
    return item.activeFocusOnTab === true || editable(item)
  }

  function interactive(item) {
    if (!item.visible || !item.enabled) return false
    return focusable(item) || roles.indexOf(item.Accessible.role) >= 0
  }

  function controls(root) {
    var out = []
    function walk(item) {
      if (!item || !item.visible) return
      if (item !== root && interactive(item)) out.push(item)
      var kids = item.children || []
      for (var i = 0; i < kids.length; i++) walk(kids[i])
    }
    walk(root)
    return out
  }

  function nameOf(item) {
    var n = item.Accessible.name
    return n === undefined || n === null ? "" : String(n).trim()
  }

  function describe(item) {
    var type = String(item).split("(")[0].split("_QML")[0]
    var where = item.parent
    while (where && !where.objectName) where = where.parent
    return (item.objectName || type) + " in "
        + (where ? where.objectName : "(root)")
  }

  
  function nameless(list) {
    var bad = []
    for (var i = 0; i < list.length; i++)
      if (nameOf(list[i]) === "") bad.push(describe(list[i]))
    return bad
  }

  function unnamed(root) { return nameless(controls(root)) }
}
