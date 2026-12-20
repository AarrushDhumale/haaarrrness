from __future__ import annotations

import sys
from pathlib import Path

import pytest

from haaarrr.mcp import McpClient, McpError, McpServerConfig, McpSession, load_mcp_config
from haaarrr.tools.tool import ToolContext, ToolError, ToolRegistry
from tests.helpers import temp_dir

SERVER_SOURCE = r'''
import json, sys
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    msg = json.loads(line)
    method = msg.get("method")
    rid = msg.get("id")
    if method == "notifications/initialized":
        continue
    if method == "initialize":
        resp = {"jsonrpc": "2.0", "id": rid, "result": {"protocolVersion": "2025-06-18", "capabilities": {}, "serverInfo": {"name": "fake"}}}
    elif method == "tools/list":
        resp = {"jsonrpc": "2.0", "id": rid, "result": {"tools": [
            {"name": "echo", "description": "Echo text", "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}, "annotations": {"readOnlyHint": True}},
            {"name": "fail", "description": "Always fails", "inputSchema": {"type": "object"}}
        ]}}
    elif method == "tools/call":
        params = msg.get("params", {})
        name = params.get("name")
        args = params.get("arguments", {})
        if name == "echo":
            result = {"content": [{"type": "text", "text": "echo:" + str(args.get("text", ""))}]}
        elif name == "fail":
            result = {"isError": True, "content": [{"type": "text", "text": "boom"}]}
        else:
            result = {"isError": True, "content": [{"type": "text", "text": "unknown tool"}]}
        resp = {"jsonrpc": "2.0", "id": rid, "result": result}
    else:
        resp = {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "unknown method"}}
    sys.stdout.write(json.dumps(resp) + "\n")
    sys.stdout.flush()
'''


def test_load_mcp_config() -> None:
    d = Path(temp_dir())
    assert load_mcp_config(d / "missing.json") == []
    cfg = d / "mcp.jsonc"
    cfg.write_text(
        """
        {
          // server comment
          "mcpServers": {
            "demo": {"command": "python3", "args": ["srv.py"], "env": {"A": "B"}, "timeout": 5}
          }
        }
        """,
        encoding="utf-8",
    )
    servers = load_mcp_config(cfg)
    assert len(servers) == 1
    assert servers[0].name == "demo"
    assert servers[0].command == "python3"
    assert servers[0].args == ["srv.py"]
    assert servers[0].env == {"A": "B"}
    assert servers[0].timeout == 5.0
    with pytest.raises(ValueError):
        bad = d / "bad.json"
        bad.write_text('{"mcpServers": {"x": {}}}', encoding="utf-8")
        load_mcp_config(bad)


async def test_mcp_session_connect_list_call_and_close() -> None:
    d = Path(temp_dir())
    server = d / "server.py"
    server.write_text(SERVER_SOURCE, encoding="utf-8")
    cfg = load_mcp_config_from_text(
        f'{{"mcpServers": {{"demo": {{"command": "{sys.executable}", "args": ["{server}"]}}}}}}'
    )
    registry = ToolRegistry()
    session = McpSession()
    await session.connect(cfg, registry)
    try:
        assert sorted(registry.names()) == ["demo_echo", "demo_fail"]
        echo = registry.get("demo_echo")
        fail = registry.get("demo_fail")
        assert echo is not None and fail is not None
        assert echo.read_only is True
        assert fail.read_only is False
        out = await echo.execute({"text": "hi"}, ToolContext(cwd=str(d)))
        assert out == "echo:hi"
        with pytest.raises(ToolError, match="boom"):
            await fail.execute({}, ToolContext(cwd=str(d)))
    finally:
        await session.close()


def load_mcp_config_from_text(text: str) -> list[McpServerConfig]:
    d = Path(temp_dir())
    path = d / "config.json"
    path.write_text(text, encoding="utf-8")
    return load_mcp_config(path)


async def test_mcp_client_bad_command_reports_error() -> None:
    client = McpClient(load_mcp_config_from_text('{"mcpServers": {"bad": {"command": "definitely-not-a-command-xyz"}}}')[0])
    with pytest.raises(McpError):
        await client.start()
    await client.close()
