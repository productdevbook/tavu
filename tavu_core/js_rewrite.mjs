// Parse the input without executing it. Only recognize an accumulator scoped to
// a single, small function, with no reads other than the update and the return.
import {readFileSync, writeFileSync} from "node:fs"
import {parse} from "./vendor/acorn.mjs"

const [input, output, mode, controlPath] = process.argv.slice(2)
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

// Specialize a closed numeric table queried by strict equality. Only the JSON
// string is shared. Never cache misses, arbitrary request fields or large bodies.
// Rows whose category is index % stride can be constructed in original order
// on a cache miss. Don't retain a second copy of every record in the server.
function strideFactory(make, fields, column, size, refs) {
  const index = make.params[1].name
  const keys = fields.filter(p => p.key.name === column)
  if (keys.length !== 1 || refs.has("__tavuKey") || refs.has("__tavuRows")) return
  const term = keys[0].value
  if (term.type !== "BinaryExpression" || term.operator !== "%" ||
      term.left.type !== "Identifier" || term.left.name !== index ||
      term.right.type !== "Literal") return
  const stride = term.right.value
  if (!Number.isSafeInteger(stride) || stride < 1 || stride > 64) return
  // Keep strict equality for non-numbers, including objects with coercion hooks.
  // Adding zero normalizes -0 to the table's first index (+0).
  return `__tavuKey => {
  const __tavuRows = []
  if (typeof __tavuKey === "number" && __tavuKey >= 0 &&
      __tavuKey < ${stride} && __tavuKey % 1 === 0) {
    for (let ${index} = __tavuKey + 0; ${index} < ${size}; ${index} += ${stride})
      __tavuRows.push(${code.slice(make.body.start, make.body.end)})
  }
  return __tavuRows
}`
}

function staticJson() {
  if (!code.includes("stringify") || !code.includes("filter") || !code.includes("reduce")) return
  const refs = new Map()
  const cache = "__tavuStaticJson"
  let unsafe = false
  visit(ast, n => {
    if (n.type === "Identifier") {
      if (!refs.has(n.name)) refs.set(n.name, new Set())
      refs.get(n.name).add(n.start)
      if (["Map", cache, "prototype", "__proto__", "toJSON", "globalThis", "global"].includes(n.name))
        unsafe = true
    }
    if (n.type === "WithStatement") unsafe = true
  })
  if (unsafe || refs.get("JSON")?.size !== 1 || refs.get("Array")?.size !== 1) return
  function declaration(stmt) {
    if (stmt?.type === "VariableDeclaration" && stmt.kind === "const" &&
        stmt.declarations.length === 1 && stmt.declarations[0].id.type === "Identifier")
      return stmt.declarations[0]
  }
  function field(n, obj) {
    if (n?.type === "MemberExpression" && !n.optional && !n.computed &&
        n.object.type === "Identifier" && n.object.name === obj && n.property.type === "Identifier")
      return n.property.name
  }
  function call(n, obj, method, count) {
    return n?.type === "CallExpression" && !n.optional && n.arguments.length === count &&
      field(n.callee, obj) === method
  }
  function arrow(n, arity) {
    return n?.type === "ArrowFunctionExpression" && !n.async && n.params.length === arity &&
      n.params.every(p => p.type === "Identifier")
  }
  function properties(n) {
    return n?.type === "ObjectExpression" && n.properties.every(p =>
      p.type === "Property" && p.kind === "init" && p.key.type === "Identifier" &&
      !p.computed && !p.method)
  }
  const stmt = ast.body.find(s => call(declaration(s)?.init,"Array","from",2))
  if (!stmt) return
  const table = declaration(stmt)
  const [shape, make] = table.init.arguments
  if (refs.get(table.id.name).size !== 2 || !properties(shape) || shape.properties.length !== 1 ||
      shape.properties[0].key.name !== "length" || !arrow(make,2) || !properties(make.body)) return
  const size = shape.properties[0].value.value
  const fields = make.body.properties
  if (!Number.isSafeInteger(size) || size < 1 || size > 4096 || fields.length > 16 ||
      !fields.every(p => integerTerm(p.value, make.params[1].name))) return
  const columns = new Set(fields.map(p => p.key.name))
  let match
  visit(ast, block => {
    if (block.type !== "BlockStatement" || block.start < stmt.end) return
    const statements = block.body
    for (let i=1; i+2<statements.length; i++) {
      const key = declaration(statements[i-1])
      const rows = declaration(statements[i])
      const total = declaration(statements[i+1])
      const json = declaration(statements[i+2])
      if (!key || !rows || !total || !json || !call(rows.init,table.id.name,"filter",1) ||
          !call(total.init,rows.id.name,"reduce",2) || !call(json.init,"JSON","stringify",1)) continue
      const filter = rows.init.arguments[0]
      const [reduce, zero] = total.init.arguments
      const body = json.init.arguments[0]
      if (!arrow(filter,1) || filter.params[0].name === key.id.name ||
          filter.body.type !== "BinaryExpression" || filter.body.operator !== "===" ||
          !columns.has(field(filter.body.left,filter.params[0].name)) ||
          filter.body.right.type !== "Identifier" || filter.body.right.name !== key.id.name ||
          !arrow(reduce,2) || zero.value !== 0 || reduce.body.type !== "BinaryExpression" ||
          reduce.body.operator !== "+" || reduce.body.left.type !== "Identifier" ||
          reduce.body.left.name !== reduce.params[0].name ||
          !columns.has(field(reduce.body.right,reduce.params[1].name)) ||
          !properties(body) || body.properties.length !== 2 ||
          !body.properties.every(p=>p.shorthand) ||
          body.properties[0].value.name !== rows.id.name ||
          body.properties[1].value.name !== total.id.name ||
          refs.get(rows.id.name).size !== 3 || refs.get(total.id.name).size !== 2) continue
      const cut = n => code.slice(n.start,n.end)
      const value = json.id.name
      const arg = key.id.name
      const factory = mode === "--keep-table" ? undefined : strideFactory(make, fields, filter.body.left.property.name, size, refs)
      const select = factory ? `const ${rows.id.name} = ${table.id.name}(${arg});` : cut(statements[i])
      const render = selection => `const ${value} = ${cache}.get(${arg}) ?? (() => {
    ${selection}
    ${cut(statements[i+1])}
    ${cut(statements[i+2])}
    if (${rows.id.name}.length && ${cache}.size < 64 && ${value}.length <= 32768)
      ${cache}.set(${arg}, ${value})
    return ${value}
  })();`
      match = {start:statements[i].start,end:statements[i+2].end,replacement:render(select),
        control:factory && mode === "--with-control" ? render(cut(statements[i])) : undefined,
        line:statements[i].loc.start.line,rule:"static-table-json",factory}
    }
  })
  if (match) {
    const edits = [match,{start:stmt.end,end:stmt.end,replacement:";\nconst "+cache+" = new Map();"}]
    if (match.factory)
      edits.push({start:table.init.start,end:table.init.end,replacement:match.factory, strideOnly:true})
    return edits
  }
}

// The array and each record are freshly allocated and have no other observers.
// Keep the original operation for values JSON might normalize or omit.
function ownedJson() {
  if (!code.includes("stringify") || !code.includes("parse") || !code.includes("push")) return
  const refs = new Map()
  const local = "__tavuRecord"
  let unsafe = false
  visit(ast, n => {
    if (n.type === "WithStatement") unsafe = true
    if (n.type !== "Identifier") return
    if ([local, "prototype", "__proto__", "toJSON", "globalThis", "global"].includes(n.name))
      unsafe = true
    if (!refs.has(n.name)) refs.set(n.name, new Set())
    refs.get(n.name).add(n.start)
  })
  if (unsafe) return
  function method(n, obj, key) {
    return n?.type === "CallExpression" && !n.optional && n.arguments.length === 1 &&
      n.callee.type === "MemberExpression" && !n.callee.optional && !n.callee.computed &&
      n.callee.object.type === "Identifier" && n.callee.object.name === obj &&
      n.callee.property.name === key
  }
  function declaration(n) {
    if (n.type === "VariableDeclaration" && n.kind === "const" && n.declarations.length === 1 &&
        n.declarations[0].id.type === "Identifier") return n.declarations[0]
  }
  let edit
  visit(ast, block => {
    if (edit || !["Program","BlockStatement"].includes(block.type)) return
    for (let i=0; i+2<block.body.length; i++) {
      const init = declaration(block.body[i])
      const loop = block.body[i+1]
      const clone = declaration(block.body[i+2])?.init
      if (init?.init?.type !== "ArrayExpression" || init.init.elements.length ||
          !["ForStatement","ForOfStatement"].includes(loop.type) || loop.await ||
          !method(clone, "JSON", "parse") || !method(clone.arguments[0], "JSON", "stringify")) continue
      const array = init.id.name
      const input = clone.arguments[0].arguments[0]
      const body = loop.body.type === "BlockStatement" ? loop.body.body : [loop.body]
      const last = body.at(-1)
      const push = last?.expression
      if (input.type !== "Identifier" || input.name !== array || refs.get(array).size !== 3 ||
          last?.type !== "ExpressionStatement" || !method(push,array,"push")) continue
      const row = push.arguments[0]
      if (row.type !== "ObjectExpression" || !row.properties.length || row.properties.length > 12 ||
          !row.properties.every(p=>p.type === "Property" && p.kind === "init" && !p.computed &&
              !p.method && p.key.type === "Identifier")) continue
      const keys = new Set(row.properties.map(p=>p.key.name))
      if (keys.size !== row.properties.length) continue
      // Only accept direct uses of the standard JSON methods, never a local binding.
      const methods = new Set()
      visit(ast, n => {
        if (n.type === "CallExpression" && n.callee.type === "MemberExpression" &&
            n.callee.object.name === "JSON" && !n.callee.computed &&
            ["parse","stringify"].includes(n.callee.property.name))
          methods.add(n.callee.object.start)
      })
      if (methods.size !== refs.get("JSON").size) continue
      const checks = [...keys].map(key => {
        const x = local + "." + key
        // Strict bounds exclude infinities and NaN. Only positive zero round-trips.
        return '(' + x + ' === null || typeof ' + x + ' === "string" || typeof ' + x +
          ' === "boolean" || (typeof ' + x + ' === "number" && ' + x + ' > -1/0 && ' +
          x + ' < 1/0 && (' + x + ' !== 0 || 1/' + x + ' > 0)))'
      })
      const original = code.slice(clone.start,clone.end)
      const replacement = '(' + array + '.every(' + local + ' => ' + checks.join(" && ") +
        ') ? ' + array + ' : ' + original + ')'
      edit = {start:clone.start,end:clone.end,replacement,line:clone.loc.start.line,rule:"owned-json"}
      return
    }
  })
  if (edit) return [edit]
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
else if (!edits.length) edits.push(...(staticJson() ?? ownedJson() ?? []))
// Never combine overlapping replacements.
if (edits.some((a,i)=>edits.some((b,j)=>i!==j && a.start<b.end && b.start<a.end))) edits.length = 0
edits.sort((a,b)=>b.start-a.start)
function writeCopy(path, control = false) {
  let text = code
  for (const edit of edits) {
    if (control && edit.strideOnly) continue
    const replacement = control ? edit.control ?? edit.replacement : edit.replacement
    text = text.slice(0,edit.start) + replacement + text.slice(edit.end)
  }
  parse(text, {...options, sourceType:ast.sourceType})
  writeFileSync(path, text, {flag: "wx"})
}

const changes = edits.filter(e=>e.rule)
const strategy = changes.some(e=>e.factory) ? "stride" : undefined
const result = {lines:changes.map(e=>e.line), rules:changes.map(e=>e.rule), strategy, skip, type:ast.sourceType}
if (edits.length) writeCopy(output)
if (strategy && mode === "--with-control") {
  try {
    writeCopy(controlPath, true)
    result.control = true
  } catch (error) {
    result.control_error = error.code ?? error.message
  }
}
console.log(JSON.stringify(result))
