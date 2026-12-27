import {candidate, inspectionBudget, inspectWindow, originOf, patternFor, readOnlyDocument, select, storedOrigins} from "./policy.mjs"

const alarmName = "tavu.trim"
let busy = false
let revision = 0

async function settings() {
  const {sites = [], keep = 6, minutes = 5} = await chrome.storage.local.get(
    ["sites", "keep", "minutes"])
  return {
    enabled: new Set(storedOrigins(sites)),
    keep: Number.isInteger(keep) && keep >= 1 && keep <= 100 ? keep : 6,
    delay: Number.isInteger(minutes) && minutes >= 1 && minutes <= 1440 ?
      minutes * 60000 : 300000
  }
}

async function schedule() {
  const config = await settings()
  const current = await chrome.alarms.get(alarmName)
  if (config.enabled.size && !current) {
    await chrome.alarms.create(alarmName, {periodInMinutes: 0.5})
  } else if (!config.enabled.size && current) {
    await chrome.alarms.clear(alarmName)
  }
}

export async function trim() {
  if (busy) return
  const scanRevision = revision
  busy = true
  try {
    const {enabled, keep, delay} = await settings()
    if (!enabled.size) return
    // Avoid transferring unloaded tabs. Keep pinned and audible pages in
    // the query because they still count towards the newest-page reserve.
    const tabs = await chrome.tabs.query({active: false, discarded: false, status: "complete"})
    const {limit, ordered} = select(tabs, enabled, Date.now(), delay, keep)
    const rotate = ordered.length > inspectionBudget
    const cursor = rotate ? (await chrome.storage.session.get("scanCursor")).scanCursor : null
    let removed = 0
    let last
    for (const tab of inspectWindow(ordered, cursor)) {
      if (revision !== scanRevision) return
      if (removed >= limit) break
      last = tab
      try {
        const origin = originOf(tab.url)
        const permission = {origins: [patternFor(origin)]}
        if (!await chrome.permissions.contains(permission)) continue
        if (revision !== scanRevision) return
        const results = await chrome.scripting.executeScript({
          target: {tabId: tab.id}, func: readOnlyDocument, args: [origin]
        })
        if (results.length !== 1 || results[0].result !== true) continue
        const fresh = await settings()
        if (fresh.keep !== keep || fresh.delay !== delay) return
        const current = await chrome.tabs.get(tab.id)
        if (revision !== scanRevision) return
        if (current.url !== tab.url || current.lastAccessed !== tab.lastAccessed ||
            !candidate(current, fresh.enabled, Date.now(), delay)) continue
        if ((await chrome.tabs.discard(tab.id))?.discarded) removed++
      } catch {
        // Navigation, closure, permission changes and browser vetoes are normal.
      }
    }
    // MV3 workers can sleep between alarms. Keep only a numeric ordering key
    // for this browser session, never the URLs or any page contents.
    if (rotate && last && revision === scanRevision) {
      await chrome.storage.session.set({scanCursor: {lastAccessed: last.lastAccessed, id: last.id}})
      // A settings event can arrive while the asynchronous write is pending.
      if (revision !== scanRevision) await chrome.storage.session.remove("scanCursor")
    }
  } finally {
    busy = false
  }
}

chrome.alarms.onAlarm.addListener(alarm => {
  if (alarm.name === alarmName) void trim()
})
chrome.runtime.onInstalled.addListener(schedule)
chrome.runtime.onStartup.addListener(schedule)
chrome.storage.onChanged.addListener((changes, area) => {
  if (area !== "local") return
  if (changes.sites || changes.keep || changes.minutes) {
    revision++
    void chrome.storage.session.remove("scanCursor")
  }
  if (changes.sites) void schedule()
})
chrome.permissions.onRemoved.addListener(async () => {
  const cleanupRevision = ++revision
  await chrome.storage.session.remove("scanCursor")
  const {enabled} = await settings()
  const sites = []
  for (const site of enabled) {
    if (await chrome.permissions.contains({origins: [patternFor(site)]})) sites.push(site)
    // Never restore a removed origin from an older settings snapshot.
    if (cleanupRevision !== revision) return
  }
  if (sites.length !== enabled.size) await chrome.storage.local.set({sites})
})


