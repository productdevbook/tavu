"""Small, conservative, opt-out rewrites on standalone scripts. Never edit inputs."""

import ast
import json
import subprocess
import sys
import tokenize
from pathlib import Path


def is_name(node, name):
    return isinstance(node, ast.Name) and node.id == name


def candidate_loop(function):
    if (
        len(function.body) != 3
        or function.decorator_list
        or function.args.vararg
        or function.args.kwarg
    ):
        return None
    init, loop, result = function.body
    if not (
        isinstance(init, ast.Assign)
        and len(init.targets) == 1
        and isinstance(init.targets[0], ast.Name)
        and isinstance(init.value, ast.List)
        and not init.value.elts
    ):
        return None
    name = init.targets[0].id
    if not (
        isinstance(loop, ast.For)
        and not loop.orelse
        and len(loop.body) == 1
        and isinstance(result, ast.Return)
        and is_name(result.value, name)
    ):
        return None
    update = loop.body[0]
    if not (
        isinstance(update, ast.Assign)
        and len(update.targets) == 1
        and is_name(update.targets[0], name)
        and update.lineno == update.end_lineno
    ):
        return None
    value = update.value
    if (
        isinstance(value, ast.BinOp)
        and isinstance(value.op, ast.Add)
        and is_name(value.left, name)
        and isinstance(value.right, ast.List)
        and len(value.right.elts) == 1
    ):
        item = value.right.elts[0]
    elif (
        isinstance(value, ast.List)
        and len(value.elts) == 2
        and isinstance(value.elts[0], ast.Starred)
        and is_name(value.elts[0].value, name)
    ):
        item = value.elts[1]
    else:
        return None
    if sum(is_name(n, name) for n in ast.walk(loop)) != 2:
        return None
    if any(
        isinstance(
            n,
            (
                ast.Starred,
                ast.Yield,
                ast.YieldFrom,
                ast.Lambda,
                ast.Call,
                ast.NamedExpr,
                ast.Await,
                ast.comprehension,
            ),
        )
        for n in ast.walk(item)
    ):
        return None
    if any(isinstance(n, ast.Call) and not is_name(n.func, "range") for n in ast.walk(loop)):
        return None
    return update, name, item


def sum_argument(fn):
    if fn.decorator_list or len(fn.body) != 1 or not isinstance(fn.body[0], ast.Return):
        return None
    call = fn.body[0].value
    if not (
        isinstance(call, ast.Call)
        and is_name(call.func, "sum")
        and len(call.args) == 1
        and not call.keywords
    ):
        return None
    return call.args[0]


def copied_range(seq):
    """Match only a direct list/tuple copy of the built-in integer range."""
    if not (
        isinstance(seq, ast.Call)
        and isinstance(seq.func, ast.Name)
        and seq.func.id in ("list", "tuple")
        and len(seq.args) == 1
        and not seq.keywords
        and seq.lineno == seq.end_lineno
    ):
        return None
    inner = seq.args[0]
    if not (
        isinstance(inner, ast.Call)
        and is_name(inner.func, "range")
        and 1 <= len(inner.args) <= 3
        and not inner.keywords
    ):
        return None
    for part in inner.args:
        if isinstance(part, ast.UnaryOp) and isinstance(part.op, (ast.USub, ast.UAdd)):
            part = part.operand
        if not (
            isinstance(part, ast.Name)
            or (isinstance(part, ast.Constant) and type(part.value) is int)
        ):
            return None
    return inner


def bound_name(node):
    """Conservatively detect bindings anywhere in the input, including pattern captures."""
    if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
        return node.id
    if isinstance(node, ast.arg):
        return node.arg
    if isinstance(
        node,
        (
            ast.FunctionDef,
            ast.AsyncFunctionDef,
            ast.ClassDef,
            ast.ExceptHandler,
            ast.MatchAs,
            ast.MatchStar,
        ),
    ):
        return node.name
    if isinstance(node, ast.MatchMapping):
        return node.rest
    if isinstance(node, ast.alias):
        return node.asname or node.name.split(".")[0]
    if isinstance(node, ast.Attribute) and not isinstance(node.ctx, ast.Load):
        return node.attr
    return None


def materialized_sum(seq, available):
    outer = seq
    if (
        isinstance(seq, ast.Call)
        and isinstance(seq.func, ast.Name)
        and seq.func.id in ("list", "tuple")
        and seq.func.id in available
        and len(seq.args) == 1
        and not seq.keywords
        and isinstance(seq.args[0], ast.GeneratorExp)
    ):
        seq = seq.args[0]
    if not (
        isinstance(seq, (ast.ListComp, ast.GeneratorExp))
        and len(seq.generators) == 1
        and outer.lineno == outer.end_lineno
    ):
        return None
    gen = seq.generators[0]
    if (
        gen.is_async
        or gen.ifs
        or not isinstance(gen.target, ast.Name)
        or not isinstance(gen.iter, ast.Call)
        or not is_name(gen.iter.func, "range")
        or gen.iter.keywords
        or not 1 <= len(gen.iter.args) <= 3
    ):
        return None
    for part in ast.walk(seq.elt):
        if isinstance(part, ast.Name) and part.id == gen.target.id:
            continue
        if isinstance(part, ast.Constant) and type(part.value) is int:
            continue
        if not isinstance(
            part,
            (
                ast.BinOp,
                ast.Load,
                ast.Add,
                ast.Sub,
                ast.Mult,
                ast.Mod,
                ast.BitXor,
                ast.BitAnd,
                ast.BitOr,
            ),
        ):
            return None
    return outer, seq


def python_copy(source, output):
    with tokenize.open(source) as stream:
        encoding = stream.encoding
        code = stream.read()
    tree = ast.parse(code)
    available = {"sum", "range", "list", "tuple"}
    for node in ast.walk(tree):
        binding = bound_name(node)
        if binding == "*":
            available.clear()
        else:
            available.discard(binding)
        if isinstance(node, ast.Name) and node.id in (
            "__file__",
            "eval",
            "exec",
            "globals",
            "locals",
        ):
            return {"skip": True, "lines": []}
        if isinstance(node, ast.ImportFrom) and (
            node.level or (node.module or "").split(".")[0] not in sys.stdlib_module_names
        ):
            return {"skip": True, "lines": []}
        if isinstance(node, ast.Import) and any(
            n.name.split(".")[0] not in sys.stdlib_module_names for n in node.names
        ):
            return {"skip": True, "lines": []}
    lines = code.splitlines(keepends=True)
    changes, rules = [], []
    shadow = not {"sum", "range"}.issubset(available)
    for fn in tree.body:
        if not isinstance(fn, ast.FunctionDef):
            continue
        change = candidate_loop(fn)
        if change:
            update, name, item = change
            # CPython AST uses UTF-8 byte offsets, including non-ASCII identifiers.
            i = update.lineno - 1
            before = lines[i].encode("utf-8")
            expr = ast.get_source_segment(code, item)
            replacement = f"{name}.append({expr})".encode()
            lines[i] = (
                before[: update.col_offset] + replacement + before[update.end_col_offset :]
            ).decode()
            changes.append(update.lineno)
            rules.append("list-copy-to-append")
        if shadow:
            continue
        argument = sum_argument(fn)
        if (inner := copied_range(argument)) and argument.func.id in available:
            i = argument.lineno - 1
            before = lines[i].encode("utf-8")
            lines[i] = (
                before[: argument.col_offset]
                + before[inner.col_offset : inner.end_col_offset]
                + before[argument.end_col_offset :]
            ).decode()
            changes.append(argument.lineno)
            rules.append("sum-range")
        elif materialized := materialized_sum(argument, available):
            outer, seq = materialized
            i = outer.lineno - 1
            before = lines[i].encode("utf-8")
            lines[i] = (
                before[: outer.col_offset]
                + b"("
                + before[seq.col_offset + 1 : seq.end_col_offset - 1]
                + b")"
                + before[outer.end_col_offset :]
            ).decode()
            changes.append(outer.lineno)
            rules.append("stream-sum")
    if changes:
        text = "".join(lines)
        compile(text, str(output), "exec")
        with output.open("x", encoding=encoding) as stream:
            stream.write(text)
    return dict(lines=changes, rules=rules, skip=False)


JS_RUNTIMES = ("node", "bun")


def script_offset(kind, args):
    return int(kind == "bun" and args[:1] == ["run"])


def source_copy(kind, program, args, folder, *, include_control=False):
    offset = script_offset(kind, args)
    args = args[offset:]
    if not args or args[0].startswith("-") or kind not in (*JS_RUNTIMES, "python"):
        return None, {}
    source = Path(args[0])
    if not source.is_file() or source.stat().st_size > 4 * 1024**2:
        return None, {}
    output = folder / ("optimized" + source.suffix)
    if kind in JS_RUNTIMES and source.suffix in (".js", ".cjs", ".mjs"):
        script = Path(__file__).with_name("js_rewrite.mjs")
        command = [program, script, source.absolute(), output]
        if include_control:
            command.extend(["--with-control", output.with_stem("full-table")])
        result = subprocess.run(
            command,
            capture_output=True,
            timeout=30,
            check=True,
            text=True,
        )
        detail = json.loads(result.stdout)
    elif kind == "python" and source.suffix == ".py":
        detail = python_copy(source, output)
    else:
        return None, {}
    return (output if detail["lines"] else None), detail
