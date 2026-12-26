const http = require("node:http")
const fs = require("node:fs")

const products = Array.from({ length: 256 }, (_, id) => ({
  id, category: id % 8, price: (id * 37 + 19) % 10000
}))

const server = http.createServer((req, res) => {
  const match = /^\/products\/([0-7])$/.exec(req.url)
  if (req.method !== "GET" || !match) {
    res.writeHead(404).end()
    return
  }
  const category = Number(match[1])
  const items = products.filter(item => item.category === category)
  const total = items.reduce((sum, item) => sum + item.price, 0)
  const body = JSON.stringify({ items, total })
  res.writeHead(200, {
    "Content-Type": "application/json",
    "Content-Length": Buffer.byteLength(body)
  })
  res.end(body)
})

const dir = process.env.TAVU_RUN_DIR
server.listen(dir ? 0 : Number(process.env.PORT ?? 3000), "127.0.0.1", () => {
  const port = server.address().port
  if (dir) fs.writeFileSync(dir + "/port", String(port))
  else console.log("http://127.0.0.1:" + port + "/products/0")
})
