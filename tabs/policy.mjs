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

export function candidate(tab, enabled, now, delay) {
  return Number.isInteger(tab.id) && tab.id >= 0 && !tab.incognito &&
    enabled.has(originOf(tab.url)) && tab.status === "complete" &&
    tab.autoDiscardable === true && !tab.discarded && !tab.active &&
    !tab.highlighted && !tab.pinned && !tab.audible && !tab.pendingUrl &&
    Number.isFinite(tab.lastAccessed) && now - tab.lastAccessed >= delay
}

export function select(tabs, enabled, now, delay, keep) {
  // Recently opened tabs still count towards the target. Exemptions apply
  // separately so an ineligible tab can never be selected just to hit a limit.
  const background = tabs.filter(t => enabled.has(originOf(t.url)) &&
    !t.active && !t.incognito && !t.discarded && t.status === "complete")
  return {
    limit: Math.min(4, Math.max(0, background.length - keep)),
    ordered: background.filter(t => candidate(t, enabled, now, delay))
      .sort((a, b) => a.lastAccessed - b.lastAccessed)
  }
}

// Executed in the extension's isolated world, without reading field values.
export function readOnlyDocument() {
  return document.visibilityState === "hidden" && document.readyState === "complete" &&
    document.designMode !== "on" && !document.pictureInPictureElement &&
    !document.fullscreenElement && !document.querySelector(
      "form,input,textarea,select,[contenteditable],iframe,frame,video,audio,canvas,embed,object")
}
