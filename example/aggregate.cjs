// Fixed-seed, in-memory JSON processing and grouping. No external dependencies.
const count = Number(process.argv[2] || 250000)
const totals = new Map()
const batch = 2048
let state = 17
for (let start = 0; start < count; start += batch) {
  const values = []
  for (let i = start; i < Math.min(start + batch, count); i++) {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0
    values.push({id: i, category: "group-" + ((state >>> 9) % 512), cost: state % 10000})
  }
  const records = JSON.parse(JSON.stringify(values))
  for (const row of records) {
    totals.set(row.category, (totals.get(row.category) ?? 0) + row.cost)
  }
}
console.log(JSON.stringify(Array.from(totals.entries()).sort()))
