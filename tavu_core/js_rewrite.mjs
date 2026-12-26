// Parse the input without executing it. Only recognize an accumulator scoped to
// a single, small function, with no reads other than the update and the return.
import {readFileSync, writeFileSync} from "node:fs"
import {parse} from "./vendor/acorn.mjs"

const [input, output] = process.argv.slice(2)
const code = readFileSync(input, "utf8")
const options = {ecmaVersion: "latest", locations: true, allowHashBang: true}
let ast
try {
  ast = parse(code, {...options, sourceType: "module"})
} catch {
  ast = parse(code, {...options, sourceType: "script"})
}

function visit(node, fn) {
  if (!node?.type) return
  fn(node)
  for (const value of Object.values(node)) {
    if (Array.isArray(value)) {
      for (const child of value) visit(child, fn)
    } else if (value?.type) visit(value, fn)
  }
}

function simple(n) {
  if (!n) return false
  if (["Identifier", "Literal"].includes(n.type)) return true
  if (n.type === "UnaryExpression") return n.operator !== "delete" && simple(n.argument)
  if (["BinaryExpression", "LogicalExpression"].includes(n.type))
    return simple(n.left) && simple(n.right)
  if (n.type === "MemberExpression")
    return simple(n.object) && simple(n.property) && !n.optional
  if (n.type === "ObjectExpression")
    return n.properties.every(p=>p.type==="Property" && p.kind==="init" && !p.computed && simple(p.value))
  return false
}

function copiedAppend(update, id) {
  if (update?.type !== "AssignmentExpression" || update.operator !== "=" ||
      update.left.type !== "Identifier" || update.left.name !== id.name) return
  const rhs = update.right
  let read, item, rule
  if (rhs.type === "ArrayExpression" && rhs.elements.length === 2 &&
      rhs.elements[0]?.type === "SpreadElement") {
    read = rhs.elements[0].argument
    item = rhs.elements[1]
    rule = "array-spread-to-push"
  } else if (rhs.type === "CallExpression" && !rhs.optional &&
             rhs.callee.type === "MemberExpression" && !rhs.callee.optional && !rhs.callee.computed &&
             rhs.callee.property.name === "concat" && rhs.arguments.length === 1 &&
             rhs.arguments[0].type === "ArrayExpression" && rhs.arguments[0].elements.length === 1) {
    // concat([x]) adds one item even if x is itself an array. concat(x) may flatten x.
    read = rhs.callee.object
    item = rhs.arguments[0].elements[0]
    rule = "array-concat-to-push"
  } else return
  if (read.type !== "Identifier" || read.name !== id.name || !simple(item)) return
  return {rhs, read, item, rule}
}

function analyze(fn) {
  if (fn.async || fn.generator || fn.body.type !== "BlockStatement") return
  const body = fn.body.body
  if (body.length !== 3 || !fn.params.every(p=>p.type==="Identifier")) return
  const [init, loop, result] = body
  if (init.type !== "VariableDeclaration" || init.kind !== "let" || init.declarations.length !== 1) return
  const {id, init: value} = init.declarations[0]
  if (id.type !== "Identifier" || value?.type !== "ArrayExpression" || value.elements.length) return
  if (!["ForStatement","ForOfStatement"].includes(loop.type) || loop.await ||
      result.type !== "ReturnStatement" || result.argument?.name !== id.name) return
  const statements = loop.body.type === "BlockStatement" ? loop.body.body : [loop.body]
  if (statements.length !== 1 || statements[0].type !== "ExpressionStatement") return
  const update = statements[0].expression
  const append = copiedAppend(update, id)
  if (!append) return
  const {rhs, read, item, rule} = append
  let safe = true
  visit(loop, node => {
    if (node.type === "Identifier" && node.name === id.name &&
        node !== update.left && node !== read) safe = false
    if (node !== rhs && ["CallExpression", "NewExpression", "FunctionExpression",
         "ArrowFunctionExpression", "TaggedTemplateExpression", "ClassExpression"].includes(node.type))
      safe = false
  })
  if (!safe) return
  return {rule,start:update.start, end:update.end, line:update.loc.start.line,
    replacement:id.name + ".push(" + code.slice(item.start,item.end) + ")"}
}

function integerTerm(node, name) {
  if (node?.type === "Literal") return Number.isSafeInteger(node.value)
  if (node?.type === "Identifier") return node.name === name
  return node?.type === "BinaryExpression" && ["+","-","*","%","^","&","|"].includes(node.operator) &&
    integerTerm(node.left,name) && integerTerm(node.right,name)
}

function arraySum(fn) {
  if (fn.async || fn.generator || fn.body.type !== "BlockStatement" || fn.body.body.length !== 3) return
  const [init, loop, last] = fn.body.body
  if (init.type !== "VariableDeclaration" || init.declarations.length !== 1 ||
      !["let","const"].includes(init.kind)) return
  const {id, init:value} = init.declarations[0]
  if (id.type !== "Identifier" || value?.type !== "ArrayExpression" || value.elements.length) return
  if (loop.type !== "ForStatement" || loop.init?.type !== "VariableDeclaration" ||
      loop.init.kind !== "let" || loop.init.declarations.length !== 1) return
  const counter = loop.init.declarations[0]
  if (counter.id.type !== "Identifier" || counter.init?.value !== 0 ||
      counter.id.name === id.name) return
  const index = counter.id.name
  if (loop.update?.operator !== "++" || loop.update.argument.name !== index ||
      loop.test?.operator !== "<" || loop.test.left.name !== index ||
      loop.test.right.type !== "Identifier" || !fn.params.some(p=>p.name===loop.test.right.name)) return
  const body = loop.body.type === "BlockStatement" ? loop.body.body : [loop.body]
  if (body.length !== 1) return
  const push = body[0].expression
  const reduce = last.argument
  function method(n, key) {
    return n?.type === "CallExpression" && !n.optional && n.callee.type === "MemberExpression" &&
      !n.callee.computed && !n.callee.optional && n.callee.object.name === id.name &&
      n.callee.property.name === key
  }
  // An assignment to a const must still throw, so only fuse copies for let.
  const append = init.kind === "let" ? copiedAppend(push, id) : undefined
  const term = append?.item ?? (method(push, "push") && push.arguments.length === 1
    ? push.arguments[0] : undefined)
  if (!integerTerm(term, index)) return
  if (last.type !== "ReturnStatement" || !method(reduce,"reduce") ||
      reduce.arguments.length !== 2 || reduce.arguments[1].value !== 0) return
  const reducer = reduce.arguments[0]
  if (reducer.type !== "ArrowFunctionExpression" || reducer.async ||
      reducer.params.length !== 2 || !reducer.params.every(p=>p.type==="Identifier") ||
      reducer.body.type !== "BinaryExpression" || reducer.body.operator !== "+" ||
      reducer.body.left.name !== reducer.params[0].name ||
      reducer.body.right.name !== reducer.params[1].name) return
  const replacement = "let " + id.name + " = 0;" + code.slice(init.end,push.start) +
    id.name + " += (" + code.slice(term.start,term.end) + ")" +
    code.slice(push.end, last.start) + "return " + id.name + ";"
  return {start:init.start,end:last.end,line:init.loc.start.line,replacement,rule:append ? "copy-sum" : "stream-sum"}
}

const edits = []
let skip = false
visit(ast, node => {
  if (["FunctionDeclaration", "FunctionExpression", "ArrowFunctionExpression"].includes(node.type)) {
    const change = analyze(node) ?? arraySum(node)
    if (change) edits.push(change)
  }
  // Moving a module into the output directory changes relative resolution.
  if (["ImportExpression", "MetaProperty"].includes(node.type)) skip = true
  if (node.type === "Identifier" && ["__filename","__dirname","eval"].includes(node.name)) skip = true
  if (node.type === "CallExpression" && node.callee.name === "require" &&
      !node.arguments[0]?.value?.startsWith?.("node:")) skip = true
  if (node.source && ["ImportDeclaration","ExportAllDeclaration","ExportNamedDeclaration"].includes(node.type)
      && !node.source.value.startsWith("node:")) skip = true
})
if (skip) edits.length = 0
// Never combine overlapping replacements.
if (edits.some((a,i)=>edits.some((b,j)=>i!==j && a.start<b.end && b.start<a.end))) edits.length = 0
let text = code
for (const e of edits.sort((a,b)=>b.start-a.start))
  text = text.slice(0,e.start) + e.replacement + text.slice(e.end)
if (edits.length) {
  parse(text, {...options, sourceType:ast.sourceType})
  writeFileSync(output, text, {flag: "wx"})
}
console.log(JSON.stringify({lines:edits.map(e=>e.line), rules:edits.map(e=>e.rule), skip, type:ast.sourceType}))
