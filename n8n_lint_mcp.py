"""n8n MCP server."""

import inspect
import json
import re
import sys
from collections import Counter
from pathlib import Path

VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
TYPES = {"string": str, "integer": int}
TOOLS = {}


def tool(description, **arguments):
    """Register a function as a tool; arguments maps names to descriptions."""

    def decorator(func):
        parameters = inspect.signature(func).parameters
        properties = {
            name: {"type": "integer" if param.annotation is int else "string",
                   "description": arguments[name]}
            for name, param in parameters.items()
        }
        required = [name for name, param in parameters.items()
                    if param.default is param.empty]
        TOOLS[func.__name__] = {
            "func": func,
            "info": {
                "name": func.__name__,
                "description": description,
                "inputSchema": {"type": "object", "properties": properties,
                                "required": required},
                "annotations": {"readOnlyHint": True},
            },
        }
        return func

    return decorator


def check_arguments(schema, arguments):
    for name in schema["required"]:
        if name not in arguments:
            raise ValueError(f"Missing argument: {name}")
    for name, value in arguments.items():
        if name not in schema["properties"]:
            raise ValueError(f"Unknown argument: {name}")
        kind = schema["properties"][name]["type"]
        if isinstance(value, bool) or not isinstance(value, TYPES[kind]):
            raise ValueError(f"Argument {name} must be of type {kind}")


def call_tool(params):
    entry = TOOLS[params["name"]]
    arguments = params.get("arguments") or {}
    try:
        check_arguments(entry["info"]["inputSchema"], arguments)
        text, failed = json.dumps(entry["func"](**arguments), indent=2), False
    except Exception as exc:  # a failing tool must not stop the server
        text, failed = f"{type(exc).__name__}: {exc}", True
    return {"content": [{"type": "text", "text": text}], "isError": failed}


def error(request_id, code, message):
    return {"jsonrpc": "2.0", "id": request_id,
            "error": {"code": code, "message": message}}


def handle(message):
    """Return the reply to a message, or None for notifications."""
    if not isinstance(message, dict):
        return error(None, -32600, "Invalid request")
    if "id" not in message:
        return None
    request_id, method = message["id"], message.get("method")
    params = message.get("params")
    params = params if isinstance(params, dict) else {}
    if method == "initialize":
        asked = params.get("protocolVersion")
        result = {
            "protocolVersion": asked if asked in VERSIONS else VERSIONS[0],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "n8n-lint-mcp", "version": "0.1.0"},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [entry["info"] for entry in TOOLS.values()]}
    elif method == "tools/call":
        if params.get("name") not in TOOLS:
            return error(request_id, -32602, f"Unknown tool: {params.get('name')}")
        result = call_tool(params)
    else:
        return error(request_id, -32601, f"Method not found: {method}")
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


FILE = "Path to a workflow exported from n8n as JSON"
SECRET = re.compile(r"password|passwd|secret|token|api[_-]?key|authorization", re.I)
TRIGGER = re.compile(r"trigger|\.webhook$", re.I)
NOTE = "n8n-nodes-base.stickyNote"


def load(file):
    data = json.loads(Path(file).expanduser().read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("nodes"), list):
        raise ValueError("This is not an n8n workflow export")
    nodes = [node for node in data["nodes"] if node.get("type") != NOTE]
    return data, nodes


def links(data):
    """Yield (source node, target node) for every connection."""
    for source, outputs in (data.get("connections") or {}).items():
        for branches in outputs.values():
            for branch in branches or []:
                for target in branch or []:
                    yield source, target["node"]


def secrets(value, path=""):
    """Yield the paths of parameters that look like hard-coded secrets."""
    if isinstance(value, dict):
        named = value.get("name")
        if (isinstance(named, str) and SECRET.search(named)
                and isinstance(value.get("value"), str)
                and value["value"] and not value["value"].startswith("=")):
            yield f"{path}.{named}".lstrip(".")
        for key, item in value.items():
            here = f"{path}.{key}".lstrip(".")
            if isinstance(item, str):
                if SECRET.search(key) and item and not item.startswith("="):
                    yield here
            else:
                yield from secrets(item, here)
    elif isinstance(value, list):
        for item in value:
            yield from secrets(item, path)


@tool("Describe a workflow: its nodes, triggers and connections.", file=FILE)
def describe_workflow(file: str):
    data, nodes = load(file)
    return {
        "name": data.get("name", ""),
        "nodes": [{"name": n["name"], "type": n["type"]} for n in nodes],
        "triggers": [n["name"] for n in nodes if TRIGGER.search(n["type"])],
        "connections": [f"{source} -> {target}" for source, target in links(data)],
    }


@tool("Find mistakes: loose nodes, broken links, open webhooks and exposed secrets.",
      file=FILE)
def lint_workflow(file: str):
    data, nodes = load(file)
    names, pairs = Counter(n["name"] for n in nodes), list(links(data))
    linked = {name for pair in pairs for name in pair}
    issues = []

    def report(level, node, message):
        issues.append({"level": level, "node": node, "message": message})

    if not any(TRIGGER.search(n["type"]) for n in nodes):
        report("warning", "", "The workflow has no trigger")
    for name, count in names.items():
        if count > 1:
            report("error", name, "Several nodes share this name")
    for source, target in pairs:
        for name in (source, target):
            if name not in names:
                report("error", name, "A connection uses a node that does not exist")
    for node in nodes:
        name, parameters = node["name"], node.get("parameters") or {}
        if len(nodes) > 1 and name not in linked:
            report("warning", name, "The node is not connected to anything")
        if node.get("disabled"):
            report("note", name, "The node is disabled")
        if (node["type"] == "n8n-nodes-base.webhook"
                and parameters.get("authentication", "none") == "none"):
            report("warning", name, "The webhook accepts requests without authentication")
        for path in secrets(parameters):
            report("error", name, f"Possible hard-coded secret in {path}")
    return issues


@tool("List the saved credentials that a workflow uses.", file=FILE)
def list_credentials(file: str):
    return [{"node": node["name"], "kind": kind, "credential": info.get("name", "")
             if isinstance(info, dict) else str(info)}
            for node in load(file)[1]
            for kind, info in (node.get("credentials") or {}).items()]


def serve(stdin, stdout):
    for line in stdin:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except ValueError:
            reply = error(None, -32700, "Parse error")
        else:
            reply = handle(message)
        if reply is not None:
            stdout.write(json.dumps(reply) + "\n")
            stdout.flush()


def main():
    serve(sys.stdin, sys.stdout)


if __name__ == "__main__":
    main()
