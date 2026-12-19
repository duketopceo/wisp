.pragma library


function rateable(status, answer, result, errorCode) {
  if (status !== "done" || answer === "") return false
  if (errorCode !== "" && errorCode !== undefined) return false
  return !/^(CANCELLED|ERROR|INTERRUPTED|ABORTED)/i.test(String(result))
}


function cardRateable(status) {
  return status === "done"
}


function cutShort(result, errorCode) {
  if (errorCode === "cancelled") return true
  return /^(CANCELLED|ERROR|INTERRUPTED|ABORTED)/i.test(String(result))
}


function labelCommand(wispd, verdict, turn, note) {
  var cmd = [wispd, "label", "set", "--json"]
  if (turn) cmd = cmd.concat(["--turn", turn])
  if (note) cmd = cmd.concat(["--stdin"])
  return cmd.concat(["--", verdict])
}


function skipCommand(wispd) { return labelCommand(wispd, "skip", "", "") }


function receipt(last, turn, verdict, ui) {
  if (!last || last.verb !== "label" || last.turn !== turn)
    return { kind: "none", text: "" }
  if (last.pending || last.ok === true)
    return { kind: "receipt",
             text: ui(verdict === "incorrect" ? "ui.rate.wrong" : "ui.rate.good") }
  if (last.status === "not_found")
    return { kind: "muted", text: ui("ui.rate." + last.status) }
  if (last.status === "not_ratable")
    return { kind: "muted", text: ui("ui.rate.not_ratable") }
  return { kind: "muted", text: String(last.message || "") }
}
