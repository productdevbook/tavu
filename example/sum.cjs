function total(n) {
  const values = []
  for (let i=0; i<n; ++i) values.push((i*13)%97)
  return values.reduce((a,b) => a+b, 0)
}
console.log(total(Number(process.argv[2])))
