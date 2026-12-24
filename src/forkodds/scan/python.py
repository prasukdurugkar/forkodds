"""Reads Python with the parser that Python itself has. Nothing is imported or run."""

import ast
import warnings
from collections.abc import Iterator, Mapping

from forkodds.scan.code import (
    RETRIES,
    Again,
    Arm,
    Call,
    Excuse,
    File,
    Function,
    Marked,
    described,
    is_picky,
    leaves_doubt,
)

Anything = ast.FunctionDef | ast.AsyncFunctionDef
RUNS_IT = {"to_thread", "run_in_executor", "run_sync", "run_in_threadpool", "partial"}
TOOL_MAKERS = {
    "tool",
    "tool_plain",
    "function_tool",
    "beta_tool",
    "beta_async_tool",
    "kernel_function",
    "ai_function",
    "register_tool",
}
WRAPS_A_TOOL = {
    "from_function",
    "from_defaults",
    "FunctionTool",
    "StructuredTool",
    "Tool",
    "tool",
    "function_tool",
    "add_tool",
    "LongRunningFunctionTool",
}
SCHEMAS = {"input_schema", "inputSchema", "parameters", "args_schema"}
RUNS = {"execute", "func", "function", "handler", "callable", "fn"}
POLICIES = {"retry", "retry_policy"}


def read_python(path: str, text: str) -> File:
    """Raises SyntaxError if it isn't valid Python."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # Such as a wrong "\d" in somebody else's code.
        module = ast.parse(text)
    file = File(path, "python", text.splitlines())
    reader = _Reader(file)
    reader.read(module)
    return file


def _name(node: ast.AST) -> str:
    """The dotted name of what is called. A call in the middle loses its brackets."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        before = _name(node.value)
        return f"{before}.{node.attr}" if before else node.attr
    if isinstance(node, ast.Call):
        return _name(node.func)
    if isinstance(node, ast.Await):
        return _name(node.value)
    return ""


def _last(node: ast.AST) -> str:
    return _name(node).rsplit(".", 1)[-1]


def _text(node: ast.AST) -> str:
    return " ".join(
        part.value
        for part in ast.walk(node)
        if isinstance(part, ast.Constant) and isinstance(part.value, str)
    )


def _keyword(call: ast.Call, *names: str) -> ast.expr | None:
    return next((word.value for word in call.keywords if word.arg in names), None)


def _inside(nodes: list[ast.stmt]) -> Iterator[ast.AST]:
    """Everything in these lines, except what is in functions of their own."""
    waiting: list[ast.AST] = list(nodes)
    while waiting:
        node = waiting.pop()
        yield node
        if not isinstance(node, Anything | ast.ClassDef | ast.Lambda):
            waiting.extend(ast.iter_child_nodes(node))


def _leaves(body: list[ast.stmt]) -> bool:
    return bool(body) and isinstance(body[-1], ast.Return | ast.Raise | ast.Continue | ast.Break)


class _Reader(ast.NodeVisitor):
    def __init__(self, file: File) -> None:
        self.file = file
        self.uses: set[str] = set()
        self.function = Function("", file.path, 1)
        """Where the reader is. At first, in no function at all."""
        self.again: tuple[Again, ...] = ()
        self.arms: tuple[Arm, ...] = ()
        self.owner: ast.ClassDef | None = None
        self.case = ""
        self.repeating: dict[int, int] = {}
        """Each "try" that a loop runs again, with the line of the loop."""

    def read(self, module: ast.Module) -> None:
        self.visit(module)
        self.file.functions.append(self.function)
        self.file.uses = frozenset(self.uses)

    def visit_Import(self, node: ast.Import) -> None:
        self.uses |= {alias.name.split(".")[0].lower() for alias in node.names}

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module and not node.level:
            self.uses.add(node.module.split(".")[0].lower())

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        before, self.owner = self.owner, node
        self.generic_visit(node)
        self.owner = before

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._read_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._read_function(node)

    def _read_function(self, node: Anything) -> None:
        for decorator in node.decorator_list:
            self.visit(decorator)
        given = node.args
        inputs = [a.arg for a in (*given.posonlyargs, *given.args, *given.kwonlyargs)]
        bare = ast.Module([node], [])
        function = Function(
            node.name, self.file.path, node.lineno, ast.unparse(bare), tuple(inputs)
        )
        function.again = tuple(self._repeats(node))
        function.tool = self._tool(node)
        function.hints = self._hints(node)
        before = (self.function, self.again, self.arms, self.owner, self.case)
        self.function, self.again, self.arms, self.owner, self.case = function, (), (), None, ""
        for line in node.body:
            self.visit(line)
        self.function, self.again, self.arms, self.owner, self.case = before
        self.file.functions.append(function)

    def _repeats(self, node: Anything) -> Iterator[Again]:
        for decorator in node.decorator_list:
            name = _name(decorator)
            last = name.rsplit(".", 1)[-1]
            if RETRIES.match(last) and leaves_doubt(ast.unparse(decorator)):
                yield Again(f"@{name}", decorator.lineno, "decorator")
            elif (
                isinstance(decorator, ast.Call)
                and last in ("task", "entrypoint")
                and (policy := _keyword(decorator, *POLICIES))
                and _is_on(policy)
            ):
                yield Again(f"The retry policy of @{name}", decorator.lineno, "policy")

    def _tool(self, node: Anything) -> str:
        """The name of the tool, if this function is one."""
        for decorator in node.decorator_list:
            if _last(decorator) in TOOL_MAKERS:
                return _given_name(decorator) or node.name
        owner = self.owner
        if owner is None or node.name not in ("_run", "_arun", "forward"):
            return ""
        if not any(_last(base).endswith("Tool") for base in owner.bases):
            return ""
        for line in owner.body:
            targets = line.targets if isinstance(line, ast.Assign) else []
            targets = [line.target] if isinstance(line, ast.AnnAssign) else targets
            if any(_name(target) == "name" for target in targets):
                assert isinstance(line, ast.Assign | ast.AnnAssign)
                return (_text(line.value) if line.value else "") or owner.name
        return owner.name

    def _hints(self, node: Anything) -> Mapping[str, int]:
        found = {}
        for decorator in node.decorator_list:
            for part in ast.walk(decorator):
                pairs: list[tuple[str | None, ast.expr | None]] = []
                if isinstance(part, ast.keyword):
                    pairs = [(part.arg, part.value)]
                elif isinstance(part, ast.Dict):
                    pairs = [
                        (key.value, value)
                        for key, value in zip(part.keys, part.values, strict=True)
                        if isinstance(key, ast.Constant) and isinstance(key.value, str)
                    ]
                for name, value in pairs:
                    if isinstance(value, ast.Constant) and value.value is True and name:
                        if name in ("idempotentHint", "readOnlyHint"):
                            found[name] = value.lineno
                        elif name in ("idempotent_hint", "read_only_hint"):
                            short = "idempotentHint" if "idem" in name else "readOnlyHint"
                            found[short] = value.lineno
        return found

    def visit_For(self, node: ast.For | ast.AsyncFor) -> None:
        name = _last(node.iter) if isinstance(node.iter, ast.Call) else ""
        if name in ("Retrying", "AsyncRetrying", "retry_context"):
            if leaves_doubt(ast.unparse(node.iter)):
                self._within((Again(f"{name} from its library", node.lineno, "loop"),), node.body)
                return
        elif name in ("range", "count"):
            counter = {part.id for part in ast.walk(node.target) if isinstance(part, ast.Name)}
            self._loop(node, node.body, counter)
            return
        self.generic_visit(node)

    def visit_AsyncFor(self, node: ast.AsyncFor) -> None:
        self.visit_For(node)

    def visit_While(self, node: ast.While) -> None:
        self._loop(node, node.body, set())

    def _within(self, again: tuple[Again, ...], body: list[ast.stmt]) -> None:
        before = self.again
        self.again += again
        for line in body:
            self.visit(line)
        self.again = before

    def _loop(self, node: ast.stmt, body: list[ast.stmt], counter: set[str]) -> None:
        """A loop tries again if it ends when a call worked, and goes on when it didn't."""
        for part in _inside(body):
            if not isinstance(part, ast.Try):
                continue
            done = [*part.body, *part.orelse]
            ends = any(isinstance(inner, ast.Return | ast.Break) for inner in _inside(done))
            goes_on = any(
                not (handler.body and isinstance(handler.body[-1], ast.Raise | ast.Return))
                and not isinstance(handler.body[-1], ast.Break)
                and leaves_doubt(ast.unparse(handler.type) if handler.type else "")
                and not is_picky(ast.unparse(handler))
                for handler in part.handlers
            )
            used = {n.id for n in _inside(part.body) if isinstance(n, ast.Name)}
            if ends and goes_on and not (used & counter - _logged(part.body)):
                self.repeating[id(part)] = node.lineno
        self.generic_visit(node)

    def visit_Try(self, node: ast.Try) -> None:
        for handler in node.handlers:
            self._read_handler(node, handler)
        line = self.repeating.get(id(node), 0)
        again = (Again("This loop", line, "loop"),) if line else ()
        self._arm(node, "body", again, node.body, leaves=False)
        for number, handler in enumerate(node.handlers):
            self._arm(node, f"handler {number}", (), handler.body, leaves=_leaves(handler.body))
        for part in (*node.orelse, *node.finalbody):
            self.visit(part)

    def _arm(
        self,
        node: ast.stmt,
        side: str,
        again: tuple[Again, ...],
        body: list[ast.stmt],
        leaves: bool,
    ) -> None:
        before = self.arms
        self.arms = (*before, (id(node), side, leaves))
        self._within(again, body)
        self.arms = before

    def visit_If(self, node: ast.If) -> None:
        self.visit(node.test)
        before, self.case = self.case, _compared(node.test) or self.case
        self._arm(node, "then", (), node.body, leaves=_leaves(node.body))
        self.case = before
        self._arm(node, "else", (), node.orelse, leaves=_leaves(node.orelse))

    def visit_Match(self, node: ast.Match) -> None:
        self.visit(node.subject)
        before = self.case
        for number, choice in enumerate(node.cases):
            wanted = choice.pattern
            if isinstance(wanted, ast.MatchValue):
                self.case = _text(wanted.value) or before
            self._arm(node, f"case {number}", (), choice.body, leaves=_leaves(choice.body))
            self.case = before

    def _read_handler(self, node: ast.Try, handler: ast.ExceptHandler) -> None:
        caught = ast.unparse(handler.type) if handler.type else ""
        said = [
            _text(part.value)
            for part in _inside(handler.body)
            if isinstance(part, ast.Return) and part.value
        ]
        text = " ".join(part for part in said if part)
        if text:
            first, last = node.body[0].lineno, node.body[-1].end_lineno or node.body[-1].lineno
            self.function.excuses.append(Excuse(handler.lineno, caught, text, first, last))

    def visit_Assign(self, node: ast.Assign) -> None:
        for target in node.targets:
            self._made(target, node.value)
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if node.value:
            self._made(node.target, node.value)
        self.generic_visit(node)

    def _made(self, target: ast.expr, value: ast.expr) -> None:
        if isinstance(target, ast.Subscript):
            target = target.value  # Such as headers["Idempotency-Key"] = key.
        if name := _last(target):
            self.function.made.append((name, value.lineno, ast.unparse(value)))

    def visit_Dict(self, node: ast.Dict) -> None:
        """A tool that is only described, with its function somewhere else."""
        parts = {
            key.value: value
            for key, value in zip(node.keys, node.values, strict=True)
            if isinstance(key, ast.Constant) and isinstance(key.value, str)
        }
        name = parts.get("name")
        if SCHEMAS & parts.keys():
            for said in (name, parts.get("method")):
                if isinstance(said, ast.Constant):
                    self.file.marked.append(Marked(str(said.value)))
        said, where = parts.get("name"), parts.get("url") or parts.get("path")
        if where and _text(parts.get("method", node)).upper() == "POST" and said and _text(said):
            self.file.functions.append(
                described(
                    self.file.path, node.lineno, _text(said), ast.unparse(where), ast.unparse(node)
                )
            )
        if "description" in parts:
            for key in RUNS & parts.keys():
                if isinstance(parts[key], ast.Name | ast.Attribute):
                    self.file.marked.append(Marked(_last(parts[key])))
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        name = _name(node.func)
        last = name.rsplit(".", 1)[-1]
        named = {word.arg or "**": ast.unparse(word.value) for word in node.keywords}
        first = ast.unparse(node.args[0]) if node.args else ""
        self._mark(node, last)
        self.function.calls.append(
            Call(
                name, node.lineno, ast.unparse(node), first, named, self.again, self.arms, self.case
            )
        )
        for run in node.args[:2] if last in RUNS_IT else ():
            if other := _name(run):  # Such as to_thread(stripe.Refund.create, amount=5).
                self.function.calls.append(
                    Call(
                        other,
                        node.lineno,
                        ast.unparse(node),
                        "",
                        named,
                        self.again,
                        self.arms,
                        self.case,
                    )
                )
        wraps = RETRIES.match(last) and leaves_doubt(ast.unparse(node))
        before = self.again
        if wraps:
            self.again = (*before, Again(f"{name}()", node.lineno, "wrapper"))
            for given in node.args:
                if isinstance(given, ast.Name | ast.Attribute):
                    self.file.marked.append(Marked(_last(given), self.again[-1]))
        self.generic_visit(node)
        self.again = before

    def _mark(self, node: ast.Call, last: str) -> None:
        tools = _keyword(node, "tools")
        if isinstance(tools, ast.List | ast.Tuple):
            for item in tools.elts:
                if isinstance(item, ast.Name | ast.Attribute):
                    self.file.marked.append(Marked(_last(item)))
        if last in WRAPS_A_TOOL:
            for run in (*node.args[:1], _keyword(node, "func", "coroutine", "fn")):
                if isinstance(run, ast.Name | ast.Attribute):
                    self.file.marked.append(Marked(_last(run)))
        policy = _keyword(node, *POLICIES)
        if last == "add_node" and policy and _is_on(policy):
            again = Again("LangGraph's retry policy", node.lineno, "policy")
            for item in node.args[:2]:
                if isinstance(item, ast.Name | ast.Attribute):
                    self.file.marked.append(Marked(_last(item), again))


def _given_name(decorator: ast.expr) -> str:
    """The name in @tool("refund") or @tool(name="refund")."""
    if not isinstance(decorator, ast.Call):
        return ""
    said = _keyword(decorator, "name", "name_override")
    if isinstance(said, ast.Constant) and isinstance(said.value, str):
        return said.value
    first = _text(decorator.args[0]) if decorator.args else ""
    return first if first.isidentifier() else ""


def _compared(test: ast.expr) -> str:
    """The text in a question such as: name == "refund"."""
    if isinstance(test, ast.Compare) and isinstance(test.ops[0], ast.Eq):
        for side in (test.left, test.comparators[0]):
            if isinstance(side, ast.Constant) and isinstance(side.value, str):
                return side.value
    return ""


def _is_on(policy: ast.expr) -> bool:
    source = ast.unparse(policy)
    return source != "None" and "max_attempts=1)" not in source and leaves_doubt(source)


def _logged(body: list[ast.stmt]) -> set[str]:
    """Names that only appear in messages, such as "attempt 2 of 3"."""
    shown: set[str] = set()
    elsewhere: set[str] = set()
    for node in _inside(body):
        if isinstance(node, ast.Call) and _last(node) in (
            "print", "debug", "info", "warning", "error", "exception", "log", "sleep",
        ):  # fmt: skip
            shown |= {part.id for part in ast.walk(node) if isinstance(part, ast.Name)}
        elif isinstance(node, ast.Call):
            for part in (*node.args, *(word.value for word in node.keywords)):
                elsewhere |= {n.id for n in ast.walk(part) if isinstance(n, ast.Name)}
    return shown - elsewhere
