"""Reads Python with the parser that Python itself has. Nothing is imported or run."""

import ast
import copy
import io
import re
import tokenize
import warnings
from collections.abc import Iterator, Mapping

from forkodds.scan.code import (
    ALLOWED,
    KEYED,
    RETRIES,
    Again,
    Arm,
    Call,
    Excuse,
    File,
    Function,
    Given,
    Marked,
    Part,
    described,
    is_picky,
    leaves_doubt,
    repeats,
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
AGENTS = {"create_agent", "create_react_agent", "ToolNode", "bind_tools", "AgentExecutor"}
"""Functions that get a list of tools."""
TAKES = {
    "get_nowait", "pop", "popleft", "next", "receive", "receive_message", "receive_messages",
    "recv", "dequeue", "lpop", "rpop", "blpop", "brpop", "fetchone", "poll", "read", "readline",
    "input", "listen", "take", "lease", "consume",
}  # fmt: skip
"""Functions that give something else each time."""
LOGS = {
    "print", "debug", "info", "warning", "error", "exception", "log", "sleep",
}  # fmt: skip


def read_python(path: str, text: str) -> File:
    """Raises SyntaxError if it isn't valid Python."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # Such as a wrong "\d" in somebody else's code.
        module = ast.parse(text)
    file = File(path, "python", _fine(text))
    reader = _Reader(file)
    reader.read(module)
    return file


SPACE = {tokenize.NL, tokenize.INDENT, tokenize.DEDENT, tokenize.ENCODING}


def _fine(text: str) -> frozenset[int]:
    """The lines of a statement with a comment that says so, at its end or right above it."""
    if not ALLOWED.search(text):
        return frozenset()
    found: set[int] = set()
    start = above = last = 0
    """Where this statement starts, and the lines of the last two comments that say so."""
    try:
        for token in tokenize.generate_tokens(io.StringIO(text).readline):
            line = token.start[0]
            if token.type == tokenize.COMMENT:
                if ALLOWED.search(token.string):
                    found.add(line)
                    last = line
                    if not start:
                        above = line
                elif not start and above == line - 1:
                    above = line  # The reason goes on in the next line.
            elif token.type == tokenize.NEWLINE:
                if last == line or above == start - 1 > 0:
                    found |= set(range(start, line + 1))
                start = 0
            elif not start and token.type not in SPACE:
                start = line
    except (tokenize.TokenError, SyntaxError):
        pass  # What was found before is still right.
    return frozenset(found)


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


def _object(node: ast.AST | None) -> Given | None:
    """What is in a dict, if this is one."""
    found = Given()
    if isinstance(node, ast.Dict):
        for key, value in zip(node.keys, node.values, strict=True):
            if key is None:
                found.parts.append(Part("", ast.unparse(value)))
            elif isinstance(key, ast.Constant):
                _put(found, str(key.value), value)
        return found
    if isinstance(node, ast.Call) and _name(node.func) == "dict":
        for given in node.args:
            found.parts.append(Part("", ast.unparse(given)))
        for word in node.keywords:
            if word.arg:
                _put(found, word.arg, word.value)
            else:
                found.parts.append(Part("", ast.unparse(word.value)))
        return found
    return None


def _put(found: Given, name: str, value: ast.expr) -> None:
    found.values[name] = ast.unparse(value)
    if inside := _object(value):
        found.add(inside, name)


def _inputs(call: ast.Call) -> Given:
    found = Given()
    for number, value in enumerate(call.args):
        if isinstance(value, ast.Starred):
            found.parts.append(Part("*", ast.unparse(value.value)))
        elif inside := _object(value):
            found.add(inside, str(number))
        else:
            found.parts.append(Part(str(number), ast.unparse(value)))
    for word in call.keywords:
        if word.arg:
            _put(found, word.arg, word.value)
        elif inside := _object(word.value):
            found.add(inside)
        else:
            found.parts.append(Part("", ast.unparse(word.value)))
    return found


LOOPS = ast.For | ast.AsyncFor | ast.While


def _in_loop(nodes: list[ast.stmt]) -> Iterator[ast.AST]:
    """Everything in these lines, except what is in loops or functions of their own."""
    waiting: list[ast.AST] = list(nodes)
    while waiting:
        node = waiting.pop()
        yield node
        if not isinstance(node, Anything | ast.ClassDef | ast.Lambda | LOOPS):
            waiting.extend(ast.iter_child_nodes(node))


def _names(node: ast.AST) -> set[str]:
    return {part.id for part in ast.walk(node) if isinstance(part, ast.Name)}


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
        self.repeating: dict[int, Again] = {}
        """Each "try" that a loop runs again."""
        self.retries: dict[str, Again] = {}
        """Names of decorators that the project made, such as resilient = retry(...)."""

    def read(self, module: ast.Module) -> None:
        self.visit(module)
        self.file.functions.append(self.function)
        self.file.uses = frozenset(self.uses)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            library = alias.name.split(".")[0].lower()
            self.uses.add(library)
            self.file.owners[alias.asname or alias.name.split(".")[0]] = library

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        library = (node.module or "").split(".")[0].lower() if not node.level else ""
        if library:
            self.uses.add(library)
        for alias in node.names:
            name = alias.asname or alias.name
            if library or name[:1].isupper():  # Our own "client" may be anything.
                self.file.owners[name] = library or "ours"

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
        all_inputs = (*given.posonlyargs, *given.args, *given.kwonlyargs)
        inputs = [a.arg for a in all_inputs]
        inputs += [a.arg for a in (given.vararg, given.kwarg) if a]
        for a in all_inputs:
            self._owned(a.arg, a.annotation)
        short = copy.copy(node)
        if ast.get_docstring(node, clean=False) is not None:
            short.body = node.body[1:] or [ast.Pass()]
        bare = ast.Module([short], [])
        function = Function(
            node.name, self.file.path, node.lineno, ast.unparse(bare), tuple(inputs)
        )
        function.again = tuple(self._repeats(node))
        function.tool = self._tool(node)
        function.hints = self._hints(node)
        function.saved = any(_last(each) == "task" for each in node.decorator_list) and bool(
            {"langgraph"} & self.uses
        )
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
            sure = repeats(ast.unparse(decorator)) if RETRIES.match(last) else False
            if sure is not False:
                yield Again(f"@{name}", decorator.lineno, "decorator", sure is True)
            elif name in self.retries:
                yield self.retries[name]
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
            sure = repeats(ast.unparse(node.iter))
            if sure is not False:
                again = Again(
                    f"{name} from its library",
                    node.lineno,
                    "loop",
                    sure is True,
                    frozenset(_names(node.target)),
                )
                self._within((again,), node.body)
                return
        elif name in ("range", "count"):
            self._loop(node, node.body, _names(node.target))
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
        until = _names(node.test) if isinstance(node, ast.While) else set()
        inside = list(_in_loop(body))
        counted = {_name(n.target) for n in inside if isinstance(n, ast.AugAssign)}
        for part in inside:
            if not isinstance(part, ast.Try):
                continue
            after = body[body.index(part) + 1 :] if part in body else []
            if not _ends(part, after, until):
                continue
            stops = any(isinstance(line, ast.Return | ast.Raise | ast.Break) for line in after)
            goes_on = any(
                not isinstance(handler.body[-1], ast.Raise | ast.Return | ast.Break)
                and (isinstance(handler.body[-1], ast.Continue) or not stops)
                and leaves_doubt(ast.unparse(handler.type) if handler.type else "")
                and not is_picky(ast.unparse(handler))
                for handler in part.handlers
            )
            others = _other_each_time(inside, counter)
            if goes_on and not _used(part.body) & others:
                every = frozenset(counter | counted)
                self.repeating[id(part)] = Again("This loop", node.lineno, "loop", True, every)
        self.generic_visit(node)

    def visit_Try(self, node: ast.Try) -> None:
        for handler in node.handlers:
            self._read_handler(node, handler)
        again = self.repeating.get(id(node))
        self._arm(node, "body", (again,) if again else (), node.body, leaves=False)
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

    def visit_Return(self, node: ast.Return) -> None:
        if node.value:
            self.function.returns.append(ast.unparse(node.value))
        self.generic_visit(node)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        self._made(node.target, node.value)
        self.generic_visit(node)

    def _made(self, target: ast.expr, value: ast.expr) -> None:
        source = ast.unparse(value)
        if isinstance(target, ast.Subscript):  # Such as headers["Idempotency-Key"] = key.
            name = _last(target.value)
            if isinstance(target.slice, ast.Constant):
                _put(self._held(name), str(target.slice.value), value)
        elif name := _last(target):
            inside = _object(value)
            if inside:
                self._held(name).add(inside)
            elif isinstance(target, ast.Name | ast.Attribute):
                self._held(name).parts.append(Part("", source))
            if isinstance(value, ast.Call):
                self._owned(name, value.func)
                if RETRIES.match(_last(value)) and repeats(source) is not False:
                    sure = repeats(source) is True
                    self.retries[name] = Again(f"@{name}", value.lineno, "decorator", sure)
            if name.lower().endswith("tools"):
                self._mark_tools(value)
        if name:
            self.function.made.append((name, value.lineno, source))

    def _held(self, name: str) -> Given:
        return self.function.objects.setdefault(name, Given())

    def _owned(self, name: str, maker: ast.expr | None) -> None:
        """Remember what a name belongs to, such as client = StripeClient(key)."""
        made = _name(maker) if maker else ""
        last = made.rsplit(".", 1)[-1]
        if not last[:1].isupper():
            return
        if owner := self.file.owners.get(made.split(".")[0]):
            self.file.owners[name] = owner
        elif last in ("StripeClient", "Stripe"):
            self.file.owners[name] = "stripe"
        else:
            self.file.owners[name] = "ours"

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
        for key, value in parts.items():
            if isinstance(value, ast.Name | ast.Attribute):
                self.file.runs[key] = _last(value)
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
                name,
                node.lineno,
                ast.unparse(node),
                first,
                named,
                _inputs(node),
                self.again,
                self.arms,
                self.case,
            )
        )
        if last == "update" and isinstance(node.func, ast.Attribute):
            held = _last(node.func.value)  # Such as inputs.update(amount=5).
            if held in self.function.objects:
                self.function.objects[held].add(_inputs(node))
        for run in node.args[:2] if last in RUNS_IT else ():
            if other := _name(run):  # Such as to_thread(stripe.Refund.create, amount=5).
                self.function.calls.append(
                    Call(
                        other,
                        node.lineno,
                        ast.unparse(node),
                        "",
                        named,
                        _inputs(node),
                        self.again,
                        self.arms,
                        self.case,
                    )
                )
        sure = repeats(ast.unparse(node)) if RETRIES.match(last) else False
        before = self.again
        if sure is not False:
            self.again = (*before, Again(f"{name}()", node.lineno, "wrapper", sure is True))
            for given in node.args:
                if isinstance(given, ast.Name | ast.Attribute):
                    self.file.marked.append(Marked(_last(given), self.again[-1]))
        self.generic_visit(node)
        self.again = before

    def _mark_tools(self, tools: ast.expr | None) -> None:
        if isinstance(tools, ast.List | ast.Tuple):
            for item in tools.elts:
                if isinstance(item, ast.Name | ast.Attribute):
                    self.file.marked.append(Marked(_last(item)))

    def _mark(self, node: ast.Call, last: str) -> None:
        self._mark_tools(_keyword(node, "tools"))
        if last in AGENTS:
            for given in node.args[:2]:
                self._mark_tools(given)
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


def _ends(part: ast.Try, after: list[ast.stmt], until: set[str]) -> bool:
    """Whether the loop is over when the call in this "try" worked."""
    done = [*part.body, *part.orelse]
    calls = [
        node.lineno
        for node in _inside(done)
        if isinstance(node, ast.Call) and _last(node) not in LOGS | TAKES
    ]
    if not calls:
        return False
    first = min(calls)
    for node in _inside(done):
        if isinstance(node, ast.Return) and node.lineno >= first:
            return True
        if (
            isinstance(node, ast.Assign)
            and node.lineno >= first
            and until & {_name(target) for target in node.targets}
        ):
            return True  # Such as done = True, in "while not done".
    if any(isinstance(node, ast.Break) and node.lineno >= first for node in _in_loop(done)):
        return True
    return any(isinstance(node, ast.Return | ast.Break) for node in _in_loop(after))


def _other_each_time(inside: list[ast.AST], counter: set[str]) -> set[str]:
    """Names that mean something else in each round, such as job = queue.get()."""
    found = set(counter)
    made = [node for node in inside if isinstance(node, ast.Assign | ast.NamedExpr)]
    for node in sorted(made, key=lambda node: node.lineno):
        takes = any(
            isinstance(part, ast.Call)
            and (_last(part) in TAKES or (_last(part) == "get" and not part.args))
            for part in ast.walk(node.value)
        )
        if takes or _names(node.value) & found:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            found |= {
                name
                for target in targets
                if not KEYED.search(_name(target))
                for name in _names(target)
            }
    return found


def _used(body: list[ast.stmt]) -> set[str]:
    """Names that go into calls. Not those that are only in a key or in a message."""
    found: set[str] = set()
    waiting: list[ast.AST] = list(body)
    while waiting:
        node = waiting.pop()
        if isinstance(node, Anything | ast.ClassDef | ast.Lambda):
            continue
        if isinstance(node, ast.Call) and _last(node) in LOGS:
            continue
        if isinstance(node, ast.keyword) and node.arg and KEYED.search(node.arg):
            continue
        if isinstance(node, ast.Assign) and any(
            re.search(r"key|token", _last(target), re.IGNORECASE) for target in node.targets
        ):
            continue
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values, strict=True):
                if not (isinstance(key, ast.Constant) and KEYED.search(str(key.value))):
                    waiting.append(value)
            continue
        if isinstance(node, ast.Name):
            found.add(node.id)
        waiting.extend(ast.iter_child_nodes(node))
    return found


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
    return source != "None" and repeats(source) is not False
