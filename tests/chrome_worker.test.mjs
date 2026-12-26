import test from "node:test"
import assert from "node:assert/strict"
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
  let alarm
  globalThis.chrome = {
    storage: {
      onChanged: ignore,
      local: {get: async () => ({...state})},
      session: {get: async () => ({...cache}), set: async fields => Object.assign(cache, fields)}
    },
    alarms: {onAlarm: {addListener: listener => { alarm = listener }}},
    runtime: {onStartup: ignore, onInstalled: ignore},
    permissions: {onRemoved: ignore, contains: async () => true},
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
  return {run, cache, state, inspected, discarded}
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
