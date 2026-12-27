// Standalone example of repeated full-array copies inside a loop.
function collect(n) {
  let records = []
  for (let i = 0; i < n; ++i) {
    records = [...records, {id: i, value: (i * 13) % 97}]
  }
  return records
}
const records = collect(Number(process.argv[2] || 14000))
console.log(records.length, records.reduce((sum, item) => sum + item.value, 0))
