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
  if (!excess) return {limit: 0, ordered: []}
  background.sort(oldestFirst)
  // Compact the private filter result. Never mutate the caller's tab list.
  let count = 0
  for (let i = 0; i < excess; i++) {
    const tab = background[i]
    if (eligible(tab, now, delay)) background[count++] = tab
  }
  background.length = count
  return {limit: Math.min(4, excess), ordered: background}
}

export const inspectionBudget = 12

export function inspectWindow(ordered, cursor) {
  if (ordered.length <= inspectionBudget) return ordered
  // Find the first key strictly after the cursor, even if its tab closed.
  let start = 0
  if (cursor) {
    let end = ordered.length
    while (start < end) {
      const mid = Math.floor((start + end) / 2)
      if (oldestFirst(ordered[mid], cursor) > 0) end = mid
      else start = mid + 1
    }
  }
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
      "[role~=listbox i],[role~=spinbutton i],[role~=slider i],[role~=checkbox i]," +
      "[role~=radio i],[role~=switch i]," +
      "[aria-busy=true i],iframe,frame,video,audio,canvas,embed,object")
}


