"""Reads JavaScript and TypeScript, also with JSX. Nothing is run."""

import re
from collections.abc import Iterator, Mapping, Sequence

import tree_sitter_typescript
from tree_sitter import Language, Node, Parser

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
    language = PLAIN if path.endswith((".ts", ".mts", ".cts")) else WITH_JSX
    tree = Parser(language).parse(text.encode())
    file = File(path, "javascript", text.splitlines())
    reader = _Reader(file)
    reader.read(tree.root_node)
    return file


def _source(node: Node | None) -> str:
    """The code of a node, without its comments."""
    if node is None or node.text is None:
        return ""
    text, start = node.text, node.start_byte
    for comment in reversed(list(_find(node, {"comment"}))):
        text = text[: comment.start_byte - start] + text[comment.end_byte - start :]
    return text.decode(errors="replace")


def _find(node: Node, kinds: set[str], into_functions: bool = True) -> Iterator[Node]:
    waiting = list(reversed(node.children))
    while waiting:
        child = waiting.pop()
        if child.type in kinds:
            yield child
        if into_functions or child.type not in FUNCTIONS:
            waiting.extend(reversed(child.children))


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
    if node.type in ("await_expression", "parenthesized_expression", "non_null_expression"):
        return _name(node.named_children[0]) if node.named_children else ""
    return ""


def _plain(node: Node | None) -> str:
    """The text in a string, or nothing if it is something else."""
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
    return [child for child in inputs.named_children if child.type != "comment"]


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
        self.repeating: dict[int, int] = {}

    def read(self, root: Node) -> None:
        uses = set()
        for node in _find(root, {"import_statement"}):
            uses.add(_library(_plain(node.child_by_field_name("source"))))
        for node in _find(root, {"call_expression"}):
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
            self._visit_all(node.children)
            self.case = before
        else:
            if kind == "object":
                self._read_object(node)
            elif kind in ("variable_declarator", "assignment_expression"):
                self._read_value(node)
            self._visit_all(node.children)

    def _visit_all(self, nodes: Sequence[Node]) -> None:
        for node in nodes:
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
        self._visit_all(node.children)
        self.function, self.again, self.arms, self.case = before
        self.file.functions.append(function)

    def _read_object(self, node: Node) -> None:
        """A tool that is an object: a description, its inputs, and what to run."""
        parts = _pairs(node)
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
        name = _name(at).rsplit(".", 1)[-1] or re.split(r"\W", _source(at))[0]
        if name:
            self.function.made.append((name, _line(value), _source(value)))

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
                    name, _line(at or node), source, first, named, self.again, self.arms, self.case
                )
            )
        before = self.again
        if RETRIES.match(last) and leaves_doubt(source):
            self.again = (*before, Again(f"{name}()", _line(node), "wrapper"))
            for item in given:
                if item.type in ("identifier", "member_expression"):
                    self.file.marked.append(Marked(_name(item).rsplit(".", 1)[-1], self.again[-1]))
        elif last == "addNode" and re.search(r"retryPolicy|retry_policy", source):
            again = Again("LangGraph's retry policy", _line(node), "policy")
            for item in given[1:2]:
                if item.type in ("identifier", "member_expression"):
                    self.file.marked.append(Marked(_name(item).rsplit(".", 1)[-1], again))
        self._visit_all(node.children)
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
        for part in _find(node, {"try_statement"}, into_functions=False) if body else ():
            watched = part.child_by_field_name("body")
            handler = part.child_by_field_name("handler")
            if watched is None or handler is None:
                continue
            ends = any(_find(watched, {"return_statement", "break_statement"}, False))
            last = handler.child_by_field_name("body")
            stops = _leaves(last) and not _ends_with(last, "continue_statement")
            stops = stops or is_picky(_source(handler))
            used = {
                _source(name)
                for call in _find(watched, {"call_expression"}, False)
                if not re.match(r"console|log|sleep|setTimeout", _name(call))
                for item in _given(call)
                for name in [item, *_find(item, {"identifier"})]
                if name.type == "identifier"
            }
            if ends and not stops and not used & counters:
                self.repeating[id_of(part)] = _line(node)
        self._visit_all(node.children)

    def _read_try(self, node: Node) -> None:
        body, handler = node.child_by_field_name("body"), node.child_by_field_name("handler")
        line = self.repeating.get(id_of(node), 0)
        again = (Again("This loop", line, "loop"),) if line else ()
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
