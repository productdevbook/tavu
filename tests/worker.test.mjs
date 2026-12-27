import test from "node:test"
import assert from "node:assert/strict"

const site = "https://example.test"
const listeners = {}
const calls = {discard: [], remove: [], set: []}
const tabs = Array.from({length: 20}, (_, id) => ({
  id, url: site + "/" + id, lastAccessed: id,
  autoDiscardable: true, status: "complete", active: false,
  incognito: false, discarded: false, highlighted: false,
  pinned: false, audible: false
}))

globalThis.chrome = {
  storage: {
    local: {get: async () => ({sites: [site], keep: 6, minutes: 1})},
    session: {
      get: async () => ({}),
      remove: async key => calls.remove.push(key),
      set: async value => {
        calls.set.push(value)
        listeners.changed({keep: {oldValue: 6, newValue: 7}}, "local")
      }
    },
    onChanged: {addListener: fn => { listeners.changed = fn }}
  },
  alarms: {
    get: async () => null, create: async () => {}, clear: async () => {},
    onAlarm: {addListener: fn => { listeners.alarm = fn }}
  },
  runtime: {
    onInstalled: {addListener: fn => { listeners.installed = fn }},
    onStartup: {addListener: fn => { listeners.startup = fn }}
  },
  permissions: {
    contains: async () => true,
    onRemoved: {addListener: fn => { listeners.permissionRemoved = fn }}
  },
  scripting: {executeScript: async () => [{result: true}]},
  tabs: {
    query: async () => tabs,
    get: async id => tabs[id],
    discard: async id => {
      calls.discard.push(id)
      return {...tabs[id], discarded: true}
    }
  }
}

const {trim} = await import("../tabs/worker.js")

test("settings changes reset the rotating inspection cursor", async () => {
  listeners.changed({minutes: {oldValue: 5, newValue: 10}}, "local")
  await Promise.resolve()
  assert.deepEqual(calls.remove, ["scanCursor"])
})

test("permission changes reset the rotating inspection cursor", async () => {
  calls.remove.length = 0
  await listeners.permissionRemoved()
  assert.deepEqual(calls.remove, ["scanCursor"])
})

test("a settings change racing the cursor write removes the stale cursor", async () => {
  calls.remove.length = 0
  await trim()
  assert.equal(calls.discard.length, 4)
  assert.equal(calls.set.length, 1)
  assert.ok(calls.remove.length >= 2)
  assert.ok(calls.remove.every(key => key === "scanCursor"))
})
