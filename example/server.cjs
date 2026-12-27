const http = require("node:http")
const fs = require("node:fs")

function collect(n) {
  let records = []
  for (let i=0; i<n; i++) {
    records = [...records, i * 19 % 23]
  }
  return records
}

const server = http.createServer((req, res) => {
  const raw = req.url.slice(1)
  if (!/^[1-9]\d*$/.test(raw)) {
    res.writeHead(400).end()
    return
  }
  const size = Number(raw)
  if (size > 20000) {
    res.writeHead(400).end()
    return
  }
  const total = collect(size).reduce((sum, item) => sum + item, 0)
  res.end(String(total))
})
server.listen(0, "127.0.0.1", () => {
  const port = server.address().port
  if (process.env.TAVU_RUN_DIR) fs.writeFileSync(process.env.TAVU_RUN_DIR + "/port", String(port))
  else console.log("http://127.0.0.1:" + port + "/9000")
})

