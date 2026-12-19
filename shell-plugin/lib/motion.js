.pragma library


var spring = {
  spatialFast: { spring: 6.0, damping: 0.45 },     
  spatialDefault: { spring: 4.0, damping: 0.35 },  
  spatialSlow: { spring: 2.5, damping: 0.3 }       
}

var duration = {
  instant: 90,
  quick: 140,          
  state: 220,
  effectsFast: 90,     
  effectsDefault: 160,
  effectsSlow: 280
}

var MODES = ["full", "reduced", "off"]


function resolveMode(configValue, animationsEnabled) {
  if (MODES.indexOf(configValue) >= 0) return configValue
  return animationsEnabled === false ? "reduced" : "full"
}


function exitMs(enterMs) { return Math.round(enterMs * 0.7) }


var LOOPING = ["listening", "deciding", "thinking", "speaking"]
function loops(status, mode) {
  return mode === "full" && LOOPING.indexOf(status) >= 0
}
