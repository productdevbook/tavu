#!/usr/bin/env node
const fs = require("node:fs")
const bytes = fs.readFileSync(process.argv[2])
const moduleObject = new WebAssembly.Module(bytes)
const instance = new WebAssembly.Instance(moduleObject)
const iterations = Number(process.argv[3] ?? 1000000)
console.log(instance.exports.aggregate(iterations) >>> 0)
