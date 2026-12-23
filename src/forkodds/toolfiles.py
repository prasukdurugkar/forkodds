"""Reads the tool list a team already has, so that the AI under test sees the original tools.

Understands lists for OpenAI and Anthropic, an MCP server's ``tools/list`` answer, and OpenAPI.
"""

import json
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

from forkodds.world import Tool, WorldError

METHODS = ("get", "post", "put", "patch", "delete")


def read_tools(path: Path) -> dict[str, Tool]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise WorldError(f"There is no tool list at {path}.") from None
    except ValueError as problem:
        raise WorldError(f"{path} is not valid JSON: {problem}") from None
    tools: dict[str, Tool] = {}
    for tool in _tools_in(data, path):
        if tool.name in tools:
            raise WorldError(f"{path} describes {tool.name} twice.")
        tools[tool.name] = tool
    if not tools:
        raise WorldError(f"{path} has no tools in it.")
    return tools


def _tools_in(data: Any, path: Path) -> Iterator[Tool]:
    if isinstance(data, Mapping) and "paths" in data:
        yield from _operations(data)
        return
    if isinstance(data, Mapping):
        data = data.get("result", data)  # A saved answer from an MCP server.
        data = data.get("tools", data) if isinstance(data, Mapping) else data
    if not isinstance(data, list):
        raise WorldError(f"{path} is not a tool list that ForkOdds knows.")
    for number, item in enumerate(data, 1):
        entry = item.get("function", item) if isinstance(item, Mapping) else None
        if not isinstance(entry, Mapping) or not isinstance(entry.get("name"), str):
            raise WorldError(f"{path}: tool {number} has no name.")
        schema = next(
            (entry[key] for key in ("parameters", "input_schema", "inputSchema") if key in entry),
            {"type": "object", "properties": {}},
        )
        if not isinstance(schema, Mapping):
            raise WorldError(f"{path}: the inputs of {entry['name']} must be a JSON schema.")
        yield Tool(entry["name"], str(entry.get("description") or ""), (), schema)


def _operations(document: Mapping[str, Any]) -> Iterator[Tool]:
    """Turn each OpenAPI operation into a tool. Path, query and body fields become inputs."""
    for route, methods in document["paths"].items():
        for method in METHODS:
            operation = methods.get(method)
            if not isinstance(operation, Mapping):
                continue
            name = operation.get("operationId") or f"{method}{route}"
            name = "".join(c if c.isalnum() or c in "_-" else "_" for c in name).strip("_")
            fields: dict[str, Any] = {}
            required: list[str] = []
            for raw in (*methods.get("parameters", ()), *operation.get("parameters", ())):
                parameter = _resolve(raw, document)
                if parameter.get("in") not in ("path", "query", "header"):
                    continue
                fields[parameter["name"]] = dict(parameter.get("schema") or {}) | (
                    {"description": parameter["description"]} if "description" in parameter else {}
                )
                if parameter.get("required"):
                    required.append(parameter["name"])
            body = _resolve(operation.get("requestBody") or {}, document)
            content = body.get("content") or {}
            schema = (content.get("application/json") or {}).get("schema") or {}
            schema = _resolve(schema, document)
            fields |= schema.get("properties") or {}
            required += [part for part in schema.get("required") or () if part not in required]
            about = operation.get("description") or operation.get("summary") or ""
            inputs = {"type": "object", "properties": fields, "required": required}
            yield Tool(name, about, (), inputs, (method.upper(), route))


def _resolve(value: Any, document: Mapping[str, Any], depth: int = 0) -> Any:
    """Follow "$ref" links inside the same document."""
    if depth > 20:
        raise WorldError("The OpenAPI file has a type that contains itself. Export it without it.")
    if isinstance(value, list):
        return [_resolve(item, document, depth) for item in value]
    if not isinstance(value, Mapping):
        return value
    link = value.get("$ref")
    if isinstance(link, str):
        if not link.startswith("#/"):
            raise WorldError(f"The OpenAPI file links to another file: {link}. Bundle it first.")
        found: Any = document
        for part in link[2:].split("/"):
            found = found.get(part.replace("~1", "/").replace("~0", "~"), {})
        return _resolve(found, document, depth + 1)
    return {key: _resolve(item, document, depth) for key, item in value.items()}
