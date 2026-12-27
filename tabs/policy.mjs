export function originOf(value) {
  try {
    const url = new URL(value)
    return ["https:", "http:"].includes(url.protocol) ? url.origin : null
  } catch {
    return null
  }
}

export function patternFor(origin) {
  const url = new URL(origin)
  return url.protocol + "//" + url.hostname + "/*"
}

export function storedOrigins(values) {
  if (!Array.isArray(values)) return []
  return [...new Set(values.filter(value =>
    typeof value === "string" && originOf(value) === value))]
}

export function candidate(tab, enabled, now, delay) {
  return Number.isInteger(tab.id) && tab.id >= 0 && !tab.incognito &&
    enabled.has(originOf(tab.url)) && tab.status === "complete" &&
    tab.autoDiscardable === true && !tab.discarded && !tab.active &&
    !tab.highlighted && !tab.pinned && !tab.audible && !tab.pendingUrl &&
    Number.isFinite(tab.lastAccessed) && now - tab.lastAccessed >= delay
}

// A stable tie-breaker keeps the same window when tab query order changes.
function oldestFirst(a, b) {
  return a.lastAccessed - b.lastAccessed || a.id - b.id
}

export function select(tabs, enabled, now, delay, keep) {
  const background = tabs.filter(t => enabled.has(originOf(t.url)) &&
    !t.active && !t.incognito && !t.discarded && t.status === "complete" &&
    Number.isInteger(t.id) && t.id >= 0 && Number.isFinite(t.lastAccessed))
  // Reserve the newest pages before checking eligibility. A form or a
  // pinned page outside this window must not expose a newer page to discard.
  const excess = Math.max(0, background.length - keep)
  const ordered = excess ? background.sort(oldestFirst).slice(0, excess)
    .filter(t => candidate(t, enabled, now, delay)) : []
  return {limit: Math.min(4, excess), ordered}
}

export const inspectionBudget = 12

export function inspectWindow(ordered, cursor) {
  if (ordered.length <= inspectionBudget) return ordered
  const next = cursor ? ordered.findIndex(tab => oldestFirst(tab, cursor) > 0) : 0
  const start = next < 0 ? 0 : next
  return Array.from({length: inspectionBudget}, (_, i) => ordered[(start + i) % ordered.length])
}

// Executed in the extension's isolated world, without reading field values.
export function readOnlyDocument() {
  return document.visibilityState === "hidden" && document.readyState === "complete" &&
    document.designMode !== "on" && !document.pictureInPictureElement &&
    !document.fullscreenElement && !document.querySelector(
      "form,input,textarea,select,[contenteditable],iframe,frame,video,audio,canvas,embed,object")
}

