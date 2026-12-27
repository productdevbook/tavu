import test from "node:test"
import assert from "node:assert/strict"
import {runInNewContext} from "node:vm"
import {setImmediate} from "node:timers/promises"

const site = "https://example.test"
const tab = id => ({
  id, url: site + "/" + id, status: "complete", autoDiscardable: true, lastAccessed: id
})

async function harness(t, amount) {
  const tabs = Array.from({length: amount}, (_, id) => tab(id))
  const state = {sites: [site], keep: 6, minutes: 1}
  const cache = {}
  const inspected = [], discarded = []
  const ignore = {addListener() {}}
  let alarm, changed, revoked
  globalThis.chrome = {
    storage: {
      onChanged: {addListener: listener => { changed = listener }},
      local: {get: async () => ({...state})},
      session: {
        get: async () => ({...cache}),
        set: async fields => Object.assign(cache, fields),
        remove: async key => { delete cache[key] }
      }
    },
    alarms: {get: async () => null, create: async () => {}, onAlarm: {addListener: listener => { alarm = listener }}},
    runtime: {onStartup: ignore, onInstalled: ignore},
    permissions: {onRemoved: {addListener: listener => { revoked = listener }}, contains: async () => true},
    tabs: {
      query: async () => tabs,
      get: async id => tabs[id],
      discard: async id => {
        discarded.push(id)
        return {discarded: true}
      }
    },
    scripting: {
      executeScript: async ({target}) => {
        inspected.push(target.tabId)
        return [{result: false}]
      }
    }
  }
  t.after(() => { delete globalThis.chrome })
  await import("../tabs/worker.js?" + encodeURIComponent(t.name))
  const run = async () => {
    alarm({name:"tavu.trim"})
    await setImmediate()
  }
  return {run, cache, state, inspected, discarded, changed, revoked}
}

test("the worker advances past protected tabs without storing URLs", async t => {
  const {run, cache, inspected, discarded} = await harness(t, 1000)
  await run()
  assert.deepEqual(cache, {scanCursor: {lastAccessed: 11, id: 11}})
  await run()
  assert.deepEqual(inspected, Array.from({length: 24}, (_, id) => id))
  assert.deepEqual(discarded, [])
  chrome.scripting.executeScript = async () => [{result: true}]
  await run()
  assert.deepEqual(discarded, [24, 25, 26, 27])
  assert.deepEqual(cache, {scanCursor: {lastAccessed: 27, id: 27}})
})

test("recheck eligibility after injecting into the original document", async t => {
  const {run, state, discarded} = await harness(t, 7)
  chrome.scripting.executeScript = async () => [{result: true}]
  for (const change of [
    {active: true}, {pinned: true}, {highlighted: true}, {url: site + "/new"},
    {lastAccessed: 1}, {pendingUrl: site}, {autoDiscardable: false}, {audible: true},
    {incognito: true}, {discarded: true}, {status: "loading"}
  ]) {
    chrome.tabs.get = async id => ({...tab(id), ...change})
    await run()
  }
  chrome.tabs.get = async id => tab(id)
  chrome.scripting.executeScript = async () => {
    state.sites = []
    return [{result: true}]
  }
  await run()
  assert.deepEqual(discarded, [])
  state.sites = [site]
  chrome.scripting.executeScript = async () => [{result: true}]
  await run()
  assert.deepEqual(discarded, [0])
})

test("the injected check rejects a different port before reading any document property", async t => {
  const {run, discarded} = await harness(t, 7)
  const origins = []
  let documentReads = 0
  let current = site + ":8080"
  chrome.scripting.executeScript = async ({func, args}) => {
    origins.push(args)
    const result = runInNewContext("("+func.toString()+")(...args)", {
      args,
      location: {origin: current},
      get document() {
        documentReads++
        return {visibilityState:"hidden", readyState:"complete", querySelector:()=>null}
      }
    })
    return [{result}]
  }
  await run()
  assert.deepEqual(origins, [[site]])
  assert.equal(documentReads, 0)
  assert.deepEqual(discarded, [])
  current = site
  await run()
  assert.ok(documentReads > 0)
  assert.deepEqual(discarded, [0])
})

test("ignore session changes, stop a stale scan when the local site list changes", async t => {
  const {run, changed, state, inspected, discarded} = await harness(t, 30)
  chrome.permissions.contains = async () => {
    changed({scanCursor:{}}, "session")
    return true
  }
  await run()
  assert.equal(inspected.length, 12)
  chrome.permissions.contains = async () => {
    state.sites = []
    changed({sites:{newValue:[]}}, "local")
    return true
  }
  await run()
  assert.equal(inspected.length, 12)
  assert.deepEqual(discarded, [])
})

test("a permission revocation during final tab lookup cancels discard", async t => {
  const {run, revoked, discarded} = await harness(t, 7)
  chrome.scripting.executeScript = async () => [{result:true}]
  chrome.tabs.get = async id => {
    await revoked()
    return tab(id)
  }
  await run()
  assert.deepEqual(discarded, [])
})

test("permission cleanup does not write back a superseded site list", async t => {
  const {state, changed, revoked, cache} = await harness(t, 7)
  cache.scanCursor = {id: 5, lastAccessed: 5}
  state.sites = [site, "https://other.example.test"]
  const written = []
  chrome.storage.local.set = async value => written.push(value)
  chrome.permissions.contains = async ({origins}) => {
    if (origins[0] === site + "/*") return true
    state.sites = []
    changed({sites:{newValue:[]}}, "local")
    return false
  }
  await revoked()
  assert.deepEqual(written, [])
  assert.deepEqual(cache, {})
})

test("the browser query excludes unloaded tabs but retains protected pages in the reserve", async t => {
  const {run, inspected} = await harness(t, 0)
  const tabs = Array.from({length: 10000}, (_, id) => ({
    ...tab(id), active: id === 9999, discarded: id < 9000,
    status: id >= 9010 && id < 9999 ? "loading" : "complete",
    pinned: id === 9008, audible: id === 9009
  }))
  let returned
  chrome.tabs.query = async filter => {
    const entries = Object.entries(filter)
    const result = tabs.filter(tab => entries.every(([key, value]) => tab[key] === value))
    returned = result.length
    return result
  }
  await run()
  assert.equal(returned, 10)
  assert.deepEqual(inspected, [9000, 9001, 9002, 9003])
})

test("one permission lookup per alarm still checks each document and revalidates each discard", async t => {
  const {run, state, discarded} = await harness(t, 24)
  let lookups = 0, settings = 0, current = 0
  const checked = []
  chrome.permissions.contains = async () => { lookups++; return true }
  chrome.storage.local.get = async () => { settings++; return {...state} }
  chrome.tabs.get = async id => { current++; return tab(id) }
  chrome.scripting.executeScript = async ({target}) => {
    checked.push(target.tabId)
    return [{result: target.tabId % 2 === 1}]
  }
  await run()
  assert.equal(lookups, 1)
  assert.deepEqual(checked, [0,1,2,3,4,5,6,7])
  assert.deepEqual(discarded, [1,3,5,7])
  assert.equal(current, 4)
  assert.equal(settings, 5)
  await run()
  assert.equal(lookups, 2)
  assert.deepEqual(checked.slice(8), [8,9,10,11,12,13,14,15])
  assert.deepEqual(discarded.slice(4), [9,11,13,15])
  assert.equal(current, 8)
  assert.equal(settings, 10)
})

test("permission results are scoped to exact origins and expire even when denied", async t => {
  const {run, state, inspected} = await harness(t, 0)
  const origins = [site, site + ":8000", "http://example.test"]
  state.sites = origins
  chrome.tabs.query = async () => Array.from({length:18}, (_, id) => ({
    ...tab(id), url: origins[id % 3] + "/" + id
  }))
  const patterns = []
  chrome.permissions.contains = async ({origins}) => {
    patterns.push(origins[0])
    return patterns.length === 1
  }
  await run()
  assert.deepEqual(patterns, [site + "/*", site + "/*", "http://example.test/*"])
  assert.deepEqual(inspected, [0,3,6,9])
  chrome.permissions.contains = async () => true
  await run()
  assert.deepEqual(inspected.slice(4), Array.from({length:12}, (_, id) => id))
})

test("permission removal during document inspection stops all remaining work for the scan", async t => {
  const {run, revoked, discarded, cache} = await harness(t, 24)
  let checked = 0, finalLookups = 0
  chrome.scripting.executeScript = async () => {
    checked++
    if (checked === 1) return [{result:false}]
    await revoked()
    return [{result:true}]
  }
  chrome.tabs.get = async id => { finalLookups++; return tab(id) }
  await run()
  assert.equal(checked, 2)
  assert.equal(finalLookups, 0)
  assert.deepEqual(discarded, [])
  assert.deepEqual(cache, {})
})

test("failed permission calls never authorize a page or poison later lookups", async t => {
  const {run, inspected, discarded} = await harness(t, 18)
  let lookups = 0
  chrome.permissions.contains = async () => {
    if (++lookups === 1) throw Error("permission lookup interrupted")
    return true
  }
  await run()
  assert.equal(lookups, 2)
  assert.deepEqual(inspected, Array.from({length:11}, (_,i) => i + 1))
  assert.deepEqual(discarded, [])
})

test("a settings change during the initial read avoids even the tab query", async t => {
  const {run, changed, state, inspected} = await harness(t, 24)
  let queries = 0
  chrome.storage.local.get = async () => {
    changed({keep:{newValue:9}}, "local")
    return {...state}
  }
  chrome.tabs.query = async () => { queries++; return [] }
  await run()
  assert.equal(queries, 0)
  assert.deepEqual(inspected, [])
})
