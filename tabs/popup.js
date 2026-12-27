import {originOf, patternFor, storedOrigins} from "./policy.mjs"

const el = id => document.getElementById(id)
const [tab] = await chrome.tabs.query({active: true, currentWindow: true})
const origin = tab && !tab.incognito ? originOf(tab.url) : null
const {keep = 6, minutes = 5} = await chrome.storage.local.get(["keep", "minutes"])
el("keep").value = keep
el("minutes").value = minutes
el("site").textContent = origin || "Bu sekme için destek yok"
const toggle = el("toggle")

async function remove(site) {
  const {sites: stored = []} = await chrome.storage.local.get("sites")
  const remaining = storedOrigins(stored).filter(s => s !== site)
  await chrome.storage.local.set({sites: remaining})
  if (!remaining.some(s => patternFor(s) === patternFor(site))) {
    await chrome.permissions.remove({origins: [patternFor(site)]})
  }
  await render()
}

async function render() {
  const {sites: stored = []} = await chrome.storage.local.get("sites")
  const sites = storedOrigins(stored)
  if (!Array.isArray(stored) || stored.length !== sites.length ||
      stored.some((value, index) => value !== sites[index])) {
    await chrome.storage.local.set({sites})
  }
  toggle.disabled = !origin
  const allowed = sites.includes(origin)
  toggle.textContent = allowed ? "Bu siteyi listeden çıkar" : "Bu siteye izin ver"
  toggle.onclick = async () => {
    if (allowed) return remove(origin)
    const granted = await chrome.permissions.request({origins: [patternFor(origin)]})
    if (!granted) {
      el("status").textContent = "İzin verilmedi."
      return
    }
    const {sites: current = []} = await chrome.storage.local.get("sites")
    await chrome.storage.local.set({sites: [...new Set([...storedOrigins(current), origin])]})
    await render()
  }
  el("sites").replaceChildren()
  if (!sites.length) el("sites").textContent = "Henüz site eklenmedi."
  for (const site of sites) {
    const item = document.createElement("li")
    item.textContent = site
    const button = document.createElement("button")
    button.textContent = "Kaldır"
    button.onclick = () => remove(site)
    item.append(button)
    el("sites").append(item)
  }
}

document.querySelector("form").onsubmit = async event => {
  event.preventDefault()
  await chrome.storage.local.set({keep: el("keep").valueAsNumber,
    minutes: el("minutes").valueAsNumber})
  el("status").textContent = "Ayarlar kaydedildi."
}

await render()

