function total(n) {
  let values = []
  for (let i = 0; i < n; ++i) {
    values = [...values, (i * 13) % 97]
  }
  return values.reduce((a, b) => a + b, 0)
}
console.log(total(Number(process.argv[2])))
