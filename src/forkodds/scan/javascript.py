"""Reads JavaScript and TypeScript, also with JSX. Nothing is run."""

import re
from collections.abc import Iterator, Mapping, Sequence

import tree_sitter_typescript
from tree_sitter import Language, Node, Parser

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
    repeats,
)

PLAIN = Language(tree_sitter_typescript.language_typescript())
WITH_JSX = Language(tree_sitter_typescript.language_tsx())
FUNCTIONS = {
    "arrow_function",
    "function_expression",
    "function_declaration",
    "generator_function",
    "generator_function_declaration",
    "method_definition",
}
LOOPS = {"for_statement", "while_statement", "do_statement"}
ANY_LOOP = {*LOOPS, "for_in_statement"}
AROUND = {
    "as_expression", "satisfies_expression", "parenthesized_expression", "non_null_expression",
}  # fmt: skip
"""What can be around a value without changing it."""
TAKES = re.compile(
    r"(?:^|\.)(?:shift|pop|next|take|poll|read|receive\w*|dequeue|[lrb]+pop|question|"
    r"getNext\w*|fetchNext\w*|consume)$"
)
"""Functions that give something else each time."""
LOGS = re.compile(r"^console\b|\blog(?:ger)?\b|sleep$|setTimeout$|delay$")
LEAVING = {"return_statement", "throw_statement", "break_statement", "continue_statement"}
BLOCKS = {"statement_block", "else_clause", "catch_clause"}
RUNS = {"execute", "func", "handler", "run", "invoke", "callback"}
"""What tool makers call the function of a tool."""
ON_A_SERVER = {"tool", "registertool", "addtool"}
TOOL_MAKERS = {
    "tool",
    "createtool",
    "definetool",
    "betazodtool",
    "betatool",
    "dynamictool",
    "dynamicstructuredtool",
    "functiontool",
    "functiontool.from",
    *ON_A_SERVER,
}
SCHEMAS = {"parameters", "inputSchema", "input_schema", "schema"}


def read_javascript(path: str, text: str) -> File:
    language = PLAIN if path.lower().endswith((".ts", ".mts", ".cts")) else WITH_JSX
    code = text.encode()
    root = Parser(language).parse(code).root_node
    comments = list(_find(root, {"comment"})) if b"//" in code or b"/*" in code else []
    file = File(path, "javascript", _fine(code, comments), broken=root.has_error)
    if comments:  # Read it again without them, so that they are in nobody's code.
        root = Parser(language).parse(_blank(code, comments)).root_node
    reader = _Reader(file)
    reader.read(root)
    return file


def _blank(code: bytes, comments: Sequence[Node]) -> bytes:
    """Spaces instead of comments, so that everything stays in its line."""
    pieces, end = [], 0
    for comment in comments:
        inside = code[comment.start_byte : comment.end_byte]
        pieces += [code[end : comment.start_byte], re.sub(rb"[^\r\n]", b" ", inside)]
        end = comment.end_byte
    return b"".join([*pieces, code[end:]])


def _fine(code: bytes, comments: Sequence[Node]) -> frozenset[int]:
    """The lines of a statement with a comment that says so, at its end or right above it."""
    found = set()
    for comment in comments:
        if ALLOWED.search(_source(comment)):
            first, last = _line(comment), int(comment.end_point[0]) + 1
            found |= {first, last}
            before = code[: comment.start_byte].rsplit(b"\n", 1)[-1]
            if not before.strip(b" \t{"):
                found |= {last + 1, *_all_of(_next(comment), last + 1)}
            else:
                found |= _all_of(comment.prev_named_sibling, first)
    return frozenset(found)


def _next(comment: Node) -> Node | None:
    after = comment.next_named_sibling
    while after is not None and after.type == "comment":  # The reason goes on below.
        after = after.next_named_sibling
    return after


def _all_of(node: Node | None, line: int) -> set[int]:
    """All lines of a short statement that touches this line. Not what a function does."""
    if node is None or any(_find(node, {"statement_block"})):
        return set()
    lines = set(range(_line(node), int(node.end_point[0]) + 2))
    return lines if line in lines else set()


def _source(node: Node | None) -> str:
    if node is None or node.text is None:
        return ""
    return node.text.decode(errors="replace")


def _find(
    node: Node, kinds: set[str], into_functions: bool = True, into_loops: bool = True
) -> Iterator[Node]:
    waiting = list(reversed(node.named_children))
    while waiting:
        child = waiting.pop()
        if child.type in kinds:
            yield child
        closed = (not into_functions and child.type in FUNCTIONS) or (
            not into_loops and child.type in ANY_LOOP
        )
        if not closed and child.named_child_count:
            waiting.extend(reversed(child.named_children))


def _line(node: Node) -> int:
    return int(node.start_point[0]) + 1


def _name(node: Node | None) -> str:
    """The dotted name of what is called. A call in the middle loses its brackets."""
    if node is None:
        return ""
    if node.type == "member_expression":
        before = _name(node.child_by_field_name("object"))
        after = _source(node.child_by_field_name("property"))
        return f"{before}.{after}" if before else after
    if node.type == "call_expression":
        return _name(node.child_by_field_name("function"))
    if node.type in ("identifier", "this", "property_identifier"):
        return _source(node)
    if node.type == "await_expression" or node.type in AROUND:
        return _name(node.named_children[0]) if node.named_children else ""
    return ""


def _plain(node: Node | None) -> str:
    """The text in a string, or nothing if it is something else."""
    if node is not None and node.type == "computed_property_name" and node.named_children:
        node = node.named_children[0]  # Such as { ["Idempotency-Key"]: key }.
    if node is None or node.type not in ("string", "template_string"):
        return ""
    return _source(node)[1:-1]


def _pairs(node: Node) -> Mapping[str, Node]:
    """What is in an object, by name."""
    found = {}
    for child in node.named_children:
        if child.type == "pair":
            key, value = child.child_by_field_name("key"), child.child_by_field_name("value")
            if key and value:
                found[_plain(key) or _source(key)] = value
        elif child.type == "shorthand_property_identifier":
            found[_source(child)] = child
        elif child.type == "method_definition":
            found[_source(child.child_by_field_name("name"))] = child
    return found


def _given(call: Node) -> list[Node]:
    inputs = call.child_by_field_name("arguments")
    if inputs is None or inputs.type != "arguments":
        return []
    return [_bare(child) for child in inputs.named_children if child.type != "comment"]


def _bare(node: Node) -> Node:
    """The value in "value as Type"."""
    while node.type in AROUND and node.named_children:
        node = node.named_children[0]
    return node


def _object(node: Node) -> Given:
    """What is in an object."""
    found = Given()
    for child in node.named_children:
        if child.type == "spread_element" and child.named_children:
            inside = _bare(child.named_children[0])
            if inside.type == "object":
                found.add(_object(inside))
            else:
                found.parts.append(Part("", _source(inside)))
    for name, value in _pairs(node).items():
        value = _bare(value)
        found.values[name] = _source(value)
        if value.type == "object":
            found.add(_object(value), name)
    return found


def _inputs(given: Sequence[Node]) -> Given:
    found = Given()
    for number, value in enumerate(given):
        if value.type == "object":
            found.add(_object(value), str(number))
        elif value.type == "spread_element":
            found.parts.append(Part("*", _source(value.named_children[0])))
        elif value.type not in FUNCTIONS:
            found.parts.append(Part(str(number), _source(value)))
    return found


def _leaves(body: Node | None) -> bool:
    if body is None:
        return False
    if body.type != "statement_block":
        return body.type in LEAVING
    lines = [child for child in body.named_children if child.type != "comment"]
    return bool(lines) and lines[-1].type in LEAVING


class _Reader:
    def __init__(self, file: File) -> None:
        self.file = file
        self.function = Function("", file.path, 1)
        self.again: tuple[Again, ...] = ()
        self.arms: tuple[Arm, ...] = ()
        self.case = ""
        self.names: dict[int, tuple[str, str, Mapping[str, int]]] = {}
        """For a function without a name: a name, the tool that it is for, and its promises."""
        self.repeating: dict[int, Again] = {}

    def read(self, root: Node) -> None:
        uses = set()
        for node in root.named_children:
            if node.type != "import_statement":  # They are never inside something else.
                continue
            library = _library(_plain(node.child_by_field_name("source")))
            uses.add(library)
            for name in _find(node, {"identifier"}):
                if library or _source(name)[:1].isupper():
                    self.file.owners[_source(name)] = library or "ours"
        for node in _find(root, {"call_expression"}) if "require" in _source(root) else ():
            if _name(node) == "require" and (given := _given(node)):
                uses.add(_library(_plain(given[0])))
        self.file.uses = frozenset(uses - {""})
        self._visit(root)
        self.file.functions.append(self.function)

    def _visit(self, node: Node) -> None:
        kind = node.type
        if kind in FUNCTIONS and self._stands_alone(node):
            self._read_function(node)
        elif kind == "call_expression" or kind == "new_expression":
            self._read_call(node)
        elif kind in LOOPS:
            self._read_loop(node)
        elif kind == "try_statement":
            self._read_try(node)
        elif kind == "if_statement":
            self._read_if(node)
        elif kind == "switch_case":
            before, self.case = self.case, _plain(node.child_by_field_name("value"))
            self._visit_all(node.named_children)
            self.case = before
        else:
            if kind == "object":
                self._read_object(node)
            elif kind in ("variable_declarator", "assignment_expression"):
                self._read_value(node)
            elif kind in ("required_parameter", "public_field_definition"):
                at = node.child_by_field_name("pattern") or node.child_by_field_name("name")
                self._owned(_source(at), _source(node.child_by_field_name("type")).strip(": "))
            elif kind == "return_statement" and node.named_children:
                self.function.returns.append(_source(node.named_children[0]))
            self._visit_all(node.named_children)

    def _visit_all(self, nodes: Sequence[Node]) -> None:
        for node in nodes:
            if node.named_child_count:  # A name or a number alone does nothing.
                self._visit(node)

    # Functions.

    def _stands_alone(self, node: Node) -> bool:
        """It has a name. Others are part of the function around them."""
        if node.type not in ("arrow_function", "function_expression") or id_of(node) in self.names:
            return True
        parent = node.parent
        return parent is not None and parent.type in (
            "variable_declarator",
            "pair",
            "assignment_expression",
            "public_field_definition",
        )

    def _read_function(self, node: Node) -> None:
        name, tool, hints = self.names.get(id_of(node), ("", "", {}))
        parent = node.parent
        if not name:
            name = _source(node.child_by_field_name("name"))
        if not name and parent is not None:
            for part in ("name", "key", "left", "property"):
                if at := parent.child_by_field_name(part):
                    name = _name(at).rsplit(".", 1)[-1] or _plain(at) or _source(at)
                    break
        inputs = node.child_by_field_name("parameters") or node.child_by_field_name("parameter")
        wanted = re.findall(r"[A-Za-z_$][\w$]*", _source(inputs))
        function = Function(name, self.file.path, _line(node), _source(node), tuple(wanted))
        function.can_be_called = id_of(node) not in self.names
        function.tool, function.hints = tool, hints
        before = (self.function, self.again, self.arms, self.case)
        self.function, self.again, self.arms, self.case = function, (), (), ""
        body = node.child_by_field_name("body")
        if body is not None and body.type != "statement_block":
            function.returns.append(_source(_bare(body)))
        self._visit_all(node.named_children)
        self.function, self.again, self.arms, self.case = before
        self.file.functions.append(function)

    def _owned(self, name: str, made: str) -> None:
        """Remember what a name belongs to, such as client = new Stripe(key)."""
        if not re.match(r"[A-Z]", made):
            return
        first = re.split(r"\W", made)[0]
        known = {"Stripe": "stripe", "Razorpay": "razorpay"}
        self.file.owners[name] = self.file.owners.get(first) or known.get(first, "ours")

    def _read_object(self, node: Node) -> None:
        """A tool that is an object: a description, its inputs, and what to run."""
        parts = _pairs(node)
        for key, value in parts.items():
            if value.type in ("identifier", "member_expression"):
                self.file.runs[key] = _name(value).rsplit(".", 1)[-1]
        address = parts.get("url") or parts.get("path")
        name = _plain(parts.get("name"))
        if name and address is not None and _plain(parts.get("method")).upper() == "POST":
            self.file.functions.append(
                described(self.file.path, _line(node), name, _source(address), _source(node))
            )
        if "description" not in parts or not SCHEMAS & parts.keys():
            return
        run = next((parts[name] for name in RUNS if name in parts), None)
        name = _plain(parts.get("name")) or _plain(parts.get("id")) or self._own_name(node)
        if method := _plain(parts.get("method")):
            self.file.marked.append(Marked(method))
        if run is not None:
            self._make_tool(run, name, _hints(node))
        elif name:
            self.file.marked.append(Marked(name))

    def _own_name(self, node: Node) -> str:
        parent = node.parent
        while parent is not None and parent.type in ("arguments", "call_expression"):
            parent = parent.parent
        if parent is None:
            return ""
        at = parent.child_by_field_name("name") or parent.child_by_field_name("key")
        return _plain(at) or _source(at)

    def _make_tool(self, run: Node, name: str, hints: Mapping[str, int]) -> None:
        if run.type in FUNCTIONS:
            self.names[id_of(run)] = (name, name or "a tool", hints)
        elif run.type in ("identifier", "member_expression", "shorthand_property_identifier"):
            last = _name(run).rsplit(".", 1)[-1] or _source(run)
            self.file.marked.append(Marked(last))

    def _read_value(self, node: Node) -> None:
        at = node.child_by_field_name("name") or node.child_by_field_name("left")
        value = node.child_by_field_name("value") or node.child_by_field_name("right")
        if at is None or value is None or value.type in FUNCTIONS:
            return
        value, source = _bare(value), _source(_bare(value))
        if at.type in ("member_expression", "subscript_expression"):
            # Such as headers["Idempotency-Key"] = key.
            owner = _name(at.child_by_field_name("object")).rsplit(".", 1)[-1]
            key = at.child_by_field_name("property") or at.child_by_field_name("index")
            if owner and owner != "this" and key is not None:
                self._held(owner).values[_plain(key) or _source(key)] = source
        name = _name(at).rsplit(".", 1)[-1] or re.split(r"\W", _source(at))[0]
        if not name:
            return
        self.function.made.append((name, _line(value), source))
        if value.type == "object":
            self._held(name).add(_object(value))
        elif at.type in ("identifier", "member_expression"):
            self._held(name).parts.append(Part("", source))
        if value.type == "new_expression":
            self._owned(name, _name(value.child_by_field_name("constructor")))

    def _held(self, name: str) -> Given:
        return self.function.objects.setdefault(name, Given())

    # Calls.

    def _read_call(self, node: Node) -> None:
        called = node.child_by_field_name("function") or node.child_by_field_name("constructor")
        name, given = _name(called), _given(node)
        last = name.rsplit(".", 1)[-1]
        self._find_tool(name, given)
        named: dict[str, str] = {}
        for item in given:
            if item.type == "object":
                for key, value in _pairs(item).items():
                    named[key] = _source(value)
                    if value.type == "object":
                        named |= {k: _source(v) for k, v in _pairs(value).items() if k not in named}
        first = _source(given[0]) if given else ""
        source = _source(node)
        if name:
            at = called.child_by_field_name("property") if called else None
            self.function.calls.append(
                Call(
                    name,
                    _line(at or node),
                    source,
                    first,
                    named,
                    _inputs(given),
                    self.again,
                    self.arms,
                    self.case,
                )
            )
        before = self.again
        settings = " ".join(_source(item) for item in given if item.type not in FUNCTIONS)
        sure = repeats(settings) if RETRIES.match(last) else False
        if sure is not False:
            self.again = (*before, Again(f"{name}()", _line(node), "wrapper", sure is True))
            for item in given:
                if item.type in ("identifier", "member_expression"):
                    self.file.marked.append(Marked(_name(item).rsplit(".", 1)[-1], self.again[-1]))
        elif last == "addNode" and re.search(r"retryPolicy|retry_policy", source):
            again = Again("LangGraph's retry policy", _line(node), "policy")
            for item in given[1:2]:
                if item.type in ("identifier", "member_expression"):
                    self.file.marked.append(Marked(_name(item).rsplit(".", 1)[-1], again))
        self._visit_all(node.named_children)
        self.again = before

    def _find_tool(self, name: str, given: Sequence[Node]) -> None:
        last = name.rsplit(".", 1)[-1].lower()
        on_a_server = last in ON_A_SERVER or bool(re.fullmatch(r"register\w*tool", last))
        if not given or not (on_a_server or last in TOOL_MAKERS):
            return
        said = next((text for item in given[:2] if (text := _plain(item))), "")
        objects = [item for item in given if item.type == "object"]
        for item in objects:
            said = said or _plain(_pairs(item).get("name")) or _plain(_pairs(item).get("id"))
        said = said or self._own_name(given[0])
        hints: dict[str, int] = {}
        for item in objects:
            hints |= _hints(item)
        for item in objects:
            parts = _pairs(item)
            if run := next((parts[key] for key in RUNS if key in parts), None):
                self._make_tool(run, said, hints)
                return
        if on_a_server:
            inside = [_given(item) for item in given if item.type == "call_expression"]
            choices = [*reversed(given), *(part for call in inside for part in call)]
            ready = [item for item in choices if item.type in FUNCTIONS]
            names = [item for item in choices if item.type in ("identifier", "member_expression")]
            for item in (ready or names)[:1]:
                self._make_tool(item, said, hints)

    # What runs again, and what goes on after an error.

    def _read_loop(self, node: Node) -> None:
        """A loop tries again if it ends when a call worked, and goes on when it didn't."""
        body = node.child_by_field_name("body")
        start = node.child_by_field_name("initializer")
        counters = set(re.findall(r"(?:let|var)\s+(\w+)", _source(start)))
        test = _source(node.child_by_field_name("condition"))
        until = set(re.findall(r"[A-Za-z_$][\w$]*", test)) - counters
        counted = {
            _source(name)
            for change in _find(node, {"update_expression", "augmented_assignment_expression"})
            for name in _find(change, {"identifier"})
        }
        others = _other_each_time(body, counters) if body else set()
        for part in _find(body, {"try_statement"}, False, False) if body else ():
            watched = part.child_by_field_name("body")
            handler = part.child_by_field_name("handler")
            if watched is None or handler is None:
                continue
            after = _after(part, body)
            last = handler.child_by_field_name("body")
            goes_on = _ends_with(last, "continue_statement") or not (
                _leaves(last) or any(line.type in LEAVING for line in after)
            )
            if (
                goes_on
                and _ends(watched, after, until)
                and not is_picky(_source(handler))
                and not _used(watched) & others
            ):
                every = frozenset(counters | counted)
                self.repeating[id_of(part)] = Again("This loop", _line(node), "loop", True, every)
        self._visit_all(node.named_children)

    def _read_try(self, node: Node) -> None:
        body, handler = node.child_by_field_name("body"), node.child_by_field_name("handler")
        repeating = self.repeating.get(id_of(node))
        again = (repeating,) if repeating else ()
        inside = handler.child_by_field_name("body") if handler else None
        if body and inside and handler:
            for part in _find(inside, {"return_statement"}, into_functions=False):
                words = [_source(text) for text in _find(part, {"string", "template_string"})]
                if words:
                    end = int(body.end_point[0]) + 1
                    self.function.excuses.append(
                        Excuse(_line(handler), "", " ".join(words), _line(body), end)
                    )
        self._arm(node, "body", again, body, False)
        self._arm(node, "handler", (), handler, _leaves(inside))
        if last := node.child_by_field_name("finalizer"):
            self._visit(last)

    def _read_if(self, node: Node) -> None:
        if test := node.child_by_field_name("condition"):
            self._visit(test)
        same = re.search(r"""===?\s*(["'`])([^"'`]+)\1""", _source(test))
        before, self.case = self.case, same[2] if same else self.case
        then, other = (node.child_by_field_name(part) for part in ("consequence", "alternative"))
        self._arm(node, "then", (), then, _leaves(then))
        self.case = before
        inside = other.named_children[0] if other and other.named_children else None
        self._arm(node, "else", (), other, _leaves(inside))

    def _arm(
        self, node: Node, side: str, again: tuple[Again, ...], body: Node | None, leaves: bool
    ) -> None:
        if body is None:
            return
        before = (self.again, self.arms)
        self.again, self.arms = self.again + again, (*self.arms, (id_of(node), side, leaves))
        self._visit_all(body.children if body.type in BLOCKS else [body])
        self.again, self.arms = before


def _after(part: Node, body: Node | None) -> Sequence[Node]:
    """The lines below it in the same block."""
    lines = body.named_children if body else []
    place = next((n for n, line in enumerate(lines) if line.id == part.id), None)
    return [] if place is None else lines[place + 1 :]


def _ends(watched: Node, after: Sequence[Node], until: set[str]) -> bool:
    """Whether the loop is over when the call in this "try" worked."""
    calls = [
        call.start_byte
        for call in _find(watched, {"call_expression"}, False)
        if not LOGS.search(_name(call)) and not TAKES.search(_name(call))
    ]
    if not calls:
        return False
    first = min(calls)
    for node in _find(watched, {"return_statement", "assignment_expression"}, False):
        if node.type == "return_statement":
            if node.end_byte >= first:
                return True
        elif _name(node.child_by_field_name("left")) in until and node.end_byte >= first:
            return True  # Such as done = true, in "while (!done)".
    if any(node.start_byte >= first for node in _find(watched, {"break_statement"}, False, False)):
        return True
    leaving = {"return_statement", "break_statement"}
    return any(line.type in leaving or any(_find(line, leaving, False, False)) for line in after)


def _other_each_time(body: Node, counters: set[str]) -> set[str]:
    """Names that mean something else in each round, such as job = queue.shift()."""
    found = set(counters)
    for made in _find(body, {"variable_declarator", "assignment_expression"}, False, False):
        at = made.child_by_field_name("name") or made.child_by_field_name("left")
        value = made.child_by_field_name("value") or made.child_by_field_name("right")
        if at is None or value is None or KEYED.search(_source(at)):
            continue
        inside = [value, *_find(value, {"call_expression", "identifier"}, False)]
        if any(
            (node.type == "call_expression" and TAKES.search(_name(node)))
            or (node.type == "identifier" and _source(node) in found)
            for node in inside
        ):
            found |= {_source(n) for n in [at, *_find(at, {"identifier"})]}
            found |= {_source(n) for n in _find(at, {"shorthand_property_identifier_pattern"})}
    return found


def _used(watched: Node) -> set[str]:
    """Names that go into calls. Not those that are only in a key or in a message."""
    found = set()
    for call in _find(watched, {"call_expression"}, False):
        if LOGS.search(_name(call)):
            continue
        waiting = _given(call)
        while waiting:
            node = waiting.pop()
            if node.type == "pair" and KEYED.search(_source(node.child_by_field_name("key"))):
                continue
            if node.type in ("identifier", "shorthand_property_identifier"):
                found.add(_source(node))
            waiting += node.children
    return found


def id_of(node: Node) -> int:
    """The same place gives the same number. The parser makes a new object for each look."""
    return int(node.id)


def _library(source: str) -> str:
    if source.startswith((".", "/", "node:")) or not source:
        return ""
    return source.split("/")[0].lower()


def _hints(node: Node) -> dict[str, int]:
    return {
        name: _line(value)
        for place in [node, *_find(node, {"object"})]
        for name, value in _pairs(place).items()
        if name in ("idempotentHint", "readOnlyHint") and value.type == "true"
    }


def _ends_with(body: Node | None, kind: str) -> bool:
    return bool(body and body.named_children and body.named_children[-1].type == kind)
