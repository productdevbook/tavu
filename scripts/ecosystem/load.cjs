const [name, scale, offset] = process.argv.slice(2)
const run = require(process.cwd())
const equal = name === 'fast-deep-equal'
const encode = equal ? null : run({
  type: 'object',
  properties: { id: { type: 'integer' }, title: { type: 'string' }, active: { type: 'boolean' } }
})
const row = i => ({ id: i, title: 'Book "' + i + '"', active: i % 2 === 0 })
const rows = Array.from({ length: 100 }, (_, i) => row(i + Number(offset)))
const copy = JSON.parse(JSON.stringify(rows))
for (let i = 0; i < scale * (equal ? 8000 : 3000); i++) {
  if (equal) {
    copy[0].active = i % 2 === 0
    console.log(run(rows, copy))
  } else {
    console.log(rows.map(r => encode(r)).join('\n'))
  }
}
