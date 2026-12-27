import test from "node:test"
import assert from "node:assert/strict"
import {originOf, patternFor, candidate, select, inspectWindow, inspectionBudget, readOnlyDocument, storedOrigins} from "../tabs/policy.mjs"

const site = "https://example.test"
const enabled = new Set([site])
const now = 1234567
const delay = 60000
const tab = {id: 5, url: site + "/notes", lastAccessed: now - delay, autoDiscardable: true, status: "complete"}

test("site permission is scoped to the exact origin", () => {
  assert.equal(originOf("chrome://settings/"), null)
  assert.equal(originOf("file:///example"), null)
  assert.equal(originOf("bad url"), null)
  assert.equal(originOf(site + ":8080/path"), site + ":8080")
  assert.equal(patternFor(site + ":8080"), site + "/*")
  assert.equal(candidate(tab, enabled, now, delay), true)
  for (const url of [site + ".net", "http://example.test/", site + ":8080", undefined]) {
    assert.equal(candidate({...tab, url}, enabled, now, delay), false)
  }
})

test("stored sites contain only unique canonical web origins", () => {
  assert.deepEqual(storedOrigins(null), [])
  assert.deepEqual(storedOrigins({0: site}), [])
  assert.deepEqual(storedOrigins([
    site, site, site + "/path", site + "/", site + ":8080",
    "http://example.test", "chrome://settings", "bad url", 42, null
  ]), [site, site + ":8080", "http://example.test"])
})

test("protect active, recent, private, playing, pinned and navigating tabs", () => {
  for (const fields of [
    {active:true}, {audible:true}, {pinned:true}, {highlighted:true},
    {incognito:true}, {autoDiscardable:false}, {discarded:true}, {status:"loading"},
    {lastAccessed:now-delay+1}, {lastAccessed:undefined}, {pendingUrl:site}, {id:-1}
  ]) {
    assert.equal(candidate({...tab, ...fields}, enabled, now, delay), false)
  }
})

test("preserve the six newest background pages and release at most four", () => {
  const tabs = Array.from({length: 1000}, (_, id) => ({...tab, id, lastAccessed: id})).reverse()
  for (const n of [0,1,6,7,9,10,500,1000]) {
    const {limit, ordered} = select(tabs.slice(0,n), enabled, now, delay, 6)
    assert.equal(limit, Math.min(4, Math.max(0, n-6)))
    assert.equal(ordered.length, Math.max(0, n-6))
    if (n > 6) assert.equal(ordered[0].id, tabs[n - 1].id)
  }
  const other = tabs.map(t=>({...t, url: "https://other.example"}))
  assert.equal(select([...other, ...tabs.slice(0,5)], enabled, now, delay, 6).limit, 0)
})

test("protected older tabs never expose the newest six, including tied access times", () => {
  const tabs = Array.from({length: 10}, (_, id) => ({...tab, id, lastAccessed: 10}))
  tabs[0].pinned = true
  tabs[1].audible = true
  tabs[2].highlighted = true
  tabs[3].autoDiscardable = false
  for (const input of [tabs, [...tabs].reverse()]) {
    assert.deepEqual(select(input, enabled, now, delay, 6).ordered, [])
  }
  // An old page containing a form can enter the read-only inspection step,
  // but skipping it there must leave no recent pages queued behind it.
  tabs[3].autoDiscardable = true
  assert.deepEqual(select(tabs, enabled, now, delay, 6).ordered.map(t=>t.id), [3])
  tabs.push({...tab, id: 11, lastAccessed: undefined})
  assert.deepEqual(select(tabs, enabled, now, delay, 6).ordered.map(t=>t.id), [3])
})

test("rotating inspections stay bounded and eventually visit every protected candidate", () => {
  const tabs = Array.from({length: 1006}, (_, id) => ({...tab, id, lastAccessed: 1}))
  const {ordered} = select(tabs.reverse(), enabled, now, delay, 6)
  const visited = new Set()
  let cursor
  for (let i=0; i<Math.ceil(1000/inspectionBudget); ++i) {
    const window = inspectWindow(ordered, cursor)
    assert.equal(window.length, 12)
    assert.equal(new Set(window).size, window.length)
    for (const {id} of window) visited.add(id)
    const {id, lastAccessed} = window.at(-1)
    cursor = {id, lastAccessed}
  }
  assert.equal(visited.size, 1000)
  assert.equal(Math.max(...visited), 999)
  assert.equal(inspectWindow(ordered, {id: 1004, lastAccessed: 1})[0].id, 0)
  assert.equal(inspectWindow(ordered.slice(4), ordered[3])[0].id, 4)
  assert.deepEqual(inspectWindow(ordered.slice(0, 3), cursor), ordered.slice(0, 3))
})


test("host wildcards never become permission grants or saved sites", () => {
  const wildcard = ["https://*", "https://*.example.test", "https://%2a.example.test", "http://a*b.test:8000"]
  for (const host of wildcard) {
    assert.equal(originOf(host), null)
    assert.throws(() => patternFor(host), TypeError)
  }
  const exact = ["https://[::1]:8080", "https://xn--e1afmkfd.xn--p1ai"]
  assert.deepEqual(storedOrigins([...wildcard,...exact]), exact)
  assert.equal(patternFor(exact[0]), "https://[::1]/*")
  assert.equal(originOf(site+"/path/*"), site)
  assert.equal(originOf({toString(){throw Error("should not coerce")}}), null)
})

test("selection parses a visible URL once and skips inaccessible or private tabs", () => {
  let reads=0
  const tracked = Array.from({length: 100}, (_,id)=>({...tab, id,
    get url() { reads++; return site }
  }))
  const privateTab = {...tab, incognito:true, get url(){throw Error("private tab accessed")}}
  const {ordered} = select([...tracked, privateTab, {...tab,url:undefined}], enabled, now, delay, 6)
  assert.equal(reads, 100)
  assert.equal(ordered.length, 94)
})

test("read-only inspection protects custom ARIA inputs and busy updates", () => {
  const previousLocation = globalThis.location
  const previousDocument = globalThis.document
  globalThis.location = {origin: site}
  const page = {
    visibilityState: "hidden", readyState: "complete", designMode: "off",
    pictureInPictureElement: null, fullscreenElement: null,
    querySelector: () => null
  }
  try {
    globalThis.document = page
    assert.equal(readOnlyDocument(site), true)
    assert.equal(readOnlyDocument("https://other.example"), false)
    for (const role of [
      "textbox", "searchbox", "combobox", "listbox", "spinbutton", "slider",
      "checkbox", "radio", "switch"
    ]) {
      page.querySelector = selector => selector.includes("role~=" + role) ? {} : null
      assert.equal(readOnlyDocument(site), false, role)
    }
    page.querySelector = selector => selector.includes("aria-busy=true") ? {} : null
    assert.equal(readOnlyDocument(site), false, "busy update")
  } finally {
    if (previousLocation === undefined) delete globalThis.location
    else globalThis.location = previousLocation
    if (previousDocument === undefined) delete globalThis.document
    else globalThis.document = previousDocument
  }
})


test("late cursors in a large sorted queue require logarithmic lookup and wrap correctly", () => {
  let reads = 0
  const ordered = Array.from({length: 10000}, (_, id) => ({
    id, get lastAccessed() { reads++; return 1 }
  }))
  const window = inspectWindow(ordered, {lastAccessed: 1, id: 9997})
  assert.deepEqual(window.map(t => t.id), [9998,9999,0,1,2,3,4,5,6,7,8,9])
  assert.ok(reads <= Math.ceil(Math.log2(ordered.length + 1)), String(reads))
})

test("candidate compaction preserves caller order and matches a full sort with mixed protections", () => {
  const tabs = Object.freeze(Array.from({length: 10000}, (_, id) => Object.freeze({
    ...tab, id, lastAccessed: id % 17, pinned: id % 2 === 0, audible: id % 7 === 0,
    highlighted: id % 11 === 0, autoDiscardable: id % 13 !== 0
  })).reverse())
  const sorted = [...tabs].sort((a,b) => a.lastAccessed - b.lastAccessed || a.id - b.id)
  for (const keep of [1,6,100]) {
    const expected = sorted.slice(0, -keep).filter(t => candidate(t, enabled, now, delay))
    assert.deepEqual(select(tabs, enabled, now, delay, keep).ordered, expected)
  }
})
