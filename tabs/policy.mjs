function webSite(url) {
  // URL accepts "*" as a host, but Chrome reads it as a grant to many hosts.
  return (url.protocol === "https:" || url.protocol === "http:") && !url.hostname.includes("*")
}

export function originOf(value) {
  // tabs.query omits the URL for sites without host access.
  if (typeof value !== "string" || !value) return null
  try {
    const url = new URL(value)
    return webSite(url) ? url.origin : null
  } catch {
    return null
  }
}

export function patternFor(origin) {
  const url = new URL(origin)
  if (!webSite(url) || url.origin !== origin) throw new TypeError("Expected an exact web origin")
  return url.protocol + "//" + url.hostname + "/*"
}

export function storedOrigins(values) {
  if (!Array.isArray(values)) return []
  return [...new Set(values.filter(value =>
    typeof value === "string" && originOf(value) === value))]
}

function listedBackground(tab, enabled) {
  return Number.isInteger(tab.id) && tab.id >= 0 && !tab.incognito &&
    !tab.active && !tab.discarded && tab.status === "complete" &&
    Number.isFinite(tab.lastAccessed) && enabled.has(originOf(tab.url))
}

function eligible(tab, now, delay) {
  return tab.autoDiscardable === true && !tab.highlighted && !tab.pinned &&
    !tab.audible && !tab.pendingUrl && now - tab.lastAccessed >= delay
}

export function candidate(tab, enabled, now, delay) {
  return listedBackground(tab, enabled) && eligible(tab, now, delay)
}

// A stable tie-breaker keeps the same window when tab query order changes.
function oldestFirst(a, b) {
  return a.lastAccessed - b.lastAccessed || a.id - b.id
}

export function select(tabs, enabled, now, delay, keep) {
  const background = tabs.filter(t => listedBackground(t, enabled))
  // Reserve the newest pages before checking eligibility. A form or a
  // pinned page outside this window must not expose a newer page to discard.
  const excess = Math.max(0, background.length - keep)
  const ordered = excess ? background.sort(oldestFirst).slice(0, excess)
    .filter(t => eligible(t, now, delay)) : []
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
export function readOnlyDocument(expectedOrigin) {
  // The host permission spans ports. Navigation can happen after tabs.query.
  if (!expectedOrigin || location.origin !== expectedOrigin) return false
  return document.visibilityState === "hidden" && document.readyState === "complete" &&
    document.designMode !== "on" && !document.pictureInPictureElement &&
    !document.fullscreenElement && !document.querySelector(
      "form,input,textarea,select,[contenteditable]," +
      "[role~=textbox i],[role~=searchbox i],[role~=combobox i]," +
      "[role~=spinbutton i],[role~=slider i]," +
      "iframe,frame,video,audio,canvas,embed,object")
}


