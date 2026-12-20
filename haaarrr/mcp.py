"""mcp.py: minimal Model Context Protocol client over stdio.

Speaks newline-delimited JSON-RPC to a local MCP server process. Supports the
core lifecycle (`initialize`, `notifications/initialized`, `tools/list`,
`tools/call`) and wraps each remote tool as a normal haaarrr tool. Transport is
stdio only; HTTP/SSE transports can be added later behind the same adapter.
"""

from __future__ import annotations

import asyncio
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from haaarrr.jsonc import strip_json_comments
from haaarrr.tools.tool import ToolContext, ToolError, ToolRegistry
from haaarrr.tools.tool import Tool as ToolProtocol

MCP_PROTOCOL_VERSION = "2025-06-18"


class McpError(RuntimeError):
    """JSON-RPC or transport error from an MCP server."""


@dataclass
class McpServerConfig:
    name: str
    command: str
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    cwd: str | None = None
    timeout: float = 30.0


def load_mcp_config(path: str | Path) -> list[McpServerConfig]:
    p = Path(path)
    if not p.is_file():
        return []
    data = json.loads(strip_json_comments(p.read_text(encoding="utf-8")))
    if not isinstance(data, dict):
        raise ValueError("MCP config must be a JSON object")
    servers = data.get("mcpServers", data.get("servers", data))
    if not isinstance(servers, dict):
        raise ValueError("MCP config needs an 'mcpServers' object")
    result: list[McpServerConfig] = []
    for name, raw in servers.items():
        if not isinstance(raw, dict):
            raise ValueError(f"MCP server {name!r} must be an object")
        command = raw.get("command")
        args = raw.get("args", [])
        env = raw.get("env", {})
        cwd = raw.get("cwd")
        timeout = raw.get("timeout", 30)
        if not isinstance(command, str) or not command:
            raise ValueError(f"MCP server {name!r} needs a command")
        if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
            raise ValueError(f"MCP server {name!r}: args must be a list of strings")
        if not isinstance(env, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in env.items()):
            raise ValueError(f"MCP server {name!r}: env must be a string map")
        if cwd is not None and not isinstance(cwd, str):
            raise ValueError(f"MCP server {name!r}: cwd must be a string")
        if not isinstance(timeout, (int, float)):
            raise ValueError(f"MCP server {name!r}: timeout must be a number")
        result.append(
            McpServerConfig(
                name=str(name),
                command=command,
                args=list(args),
                env=dict(env),
                cwd=cwd,
                timeout=float(timeout),
            )
        )
    return result


class McpClient:
    def __init__(self, config: McpServerConfig) -> None:
        self.config = config
        self.proc: asyncio.subprocess.Process | None = None
        self._next_id = 1
        self._pending: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._reader_task: asyncio.Task[None] | None = None
        self._stderr_task: asyncio.Task[None] | None = None
        self._write_lock = asyncio.Lock()
        self.stderr_tail: list[str] = []

    async def start(self) -> None:
        if self.proc is not None:
            return
        env = os.environ.copy()
        env.update(self.config.env)
        try:
            self.proc = await asyncio.create_subprocess_exec(
                self.config.command,
                *self.config.args,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=self.config.cwd,
                env=env,
            )
        except OSError as e:
            raise McpError(f"failed to start MCP server {self.config.name}: {e}") from None
        self._reader_task = asyncio.create_task(self._read_loop())
        self._stderr_task = asyncio.create_task(self._drain_stderr())

    async def _drain_stderr(self) -> None:
        assert self.proc is not None and self.proc.stderr is not None
        while True:
            line = await self.proc.stderr.readline()
            if not line:
                return
            text = line.decode("utf-8", errors="replace").rstrip()
            if text:
                self.stderr_tail.append(text)
                if len(self.stderr_tail) > 50:
                    self.stderr_tail.pop(0)

    async def _read_loop(self) -> None:
        assert self.proc is not None and self.proc.stdout is not None
        try:
            while True:
                line = await self.proc.stdout.readline()
                if not line:
                    break
                try:
                    message = json.loads(line.decode("utf-8", errors="replace"))
                except json.JSONDecodeError:
                    continue
                if not isinstance(message, dict) or "id" not in message:
                    continue
                request_id = message.get("id")
                if not isinstance(request_id, int):
                    continue
                future = self._pending.pop(request_id, None)
                if future is not None and not future.done():
                    future.set_result(message)
        finally:
            error = McpError(
                f"MCP server {self.config.name} exited"
                + (f" (stderr: {self.stderr_tail[-1]})" if self.stderr_tail else "")
            )
            for future in list(self._pending.values()):
                if not future.done():
                    future.set_exception(error)
            self._pending.clear()

    async def _write(self, message: dict[str, Any]) -> None:
        if self.proc is None or self.proc.stdin is None:
            raise McpError(f"MCP server {self.config.name} is not running")
        data = (json.dumps(message, separators=(",", ":")) + "\n").encode("utf-8")
        async with self._write_lock:
            try:
                self.proc.stdin.write(data)
                await self.proc.stdin.drain()
            except (BrokenPipeError, ConnectionResetError) as e:
                raise McpError(f"MCP write failed for {self.config.name}: {e}") from None

    async def _request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if self.proc is None:
            await self.start()
        request_id = self._next_id
        self._next_id += 1
        future: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._pending[request_id] = future
        message: dict[str, Any] = {"jsonrpc": "2.0", "id": request_id, "method": method}
        if params is not None:
            message["params"] = params
        await self._write(message)
        try:
            response = await asyncio.wait_for(future, timeout=self.config.timeout)
        except asyncio.TimeoutError:
            self._pending.pop(request_id, None)
            raise McpError(f"MCP request {method} timed out after {self.config.timeout:g}s") from None
        if "error" in response:
            error = response.get("error")
            if isinstance(error, dict):
                raise McpError(f"MCP error {error.get('code')}: {error.get('message')}")
            raise McpError(f"MCP error: {error}")
        result = response.get("result")
        return result if isinstance(result, dict) else {}

    async def _notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        message: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            message["params"] = params
        await self._write(message)

    async def initialize(self) -> dict[str, Any]:
        result = await self._request(
            "initialize",
            {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "haaarrr", "version": "0.1.0"},
            },
        )
        await self._notify("notifications/initialized")
        return result

    async def list_tools(self) -> list[dict[str, Any]]:
        result = await self._request("tools/list", {})
        tools = result.get("tools")
        if not isinstance(tools, list):
            return []
        return [tool for tool in tools if isinstance(tool, dict)]

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return await self._request("tools/call", {"name": name, "arguments": arguments})

    async def close(self) -> None:
        if self.proc is not None and self.proc.returncode is None:
            try:
                self.proc.terminate()
            except ProcessLookupError:
                pass
            try:
                await asyncio.wait_for(self.proc.wait(), timeout=3)
            except asyncio.TimeoutError:
                try:
                    self.proc.kill()
                except ProcessLookupError:
                    pass
                await self.proc.wait()
        for task in (self._reader_task, self._stderr_task):
            if task is not None and not task.done():
                task.cancel()
        self.proc = None


def _flatten_content(content: Any) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    parts: list[str] = []
    for item in content:
        if isinstance(item, str):
            parts.append(item)
            continue
        if not isinstance(item, dict):
            continue
        item_type = item.get("type")
        if item_type == "text":
            text = item.get("text")
            if isinstance(text, str):
                parts.append(text)
        elif item_type == "resource":
            resource = item.get("resource")
            if isinstance(resource, dict):
                text = resource.get("text")
                uri = resource.get("uri")
                if isinstance(text, str):
                    parts.append(text)
                elif isinstance(uri, str):
                    parts.append(f"[resource: {uri}]")
        elif item_type == "image":
            parts.append("[image]")
        else:
            parts.append(f"[{item_type or 'content'}]")
    return "\n".join(parts)


class McpTool:
    def __init__(self, server_name: str, tool_name: str, spec: dict[str, Any], client: McpClient) -> None:
        self.server_name = server_name
        self.tool_name = tool_name
        self.client = client
        self.name = f"{server_name}_{tool_name}"
        description = spec.get("description")
        self.description = str(description) if description else f"MCP tool {tool_name} from {server_name}"
        schema = spec.get("inputSchema", spec.get("input_schema"))
        self.input_schema: dict[str, Any] = schema if isinstance(schema, dict) else {"type": "object", "properties": {}}
        annotations = spec.get("annotations")
        self.read_only = bool(annotations.get("readOnlyHint")) if isinstance(annotations, dict) else False

    async def execute(self, input: dict[str, Any], ctx: ToolContext) -> str:
        try:
            result = await self.client.call_tool(self.tool_name, input)
        except McpError as e:
            raise ToolError(str(e)) from None
        text = _flatten_content(result.get("content"))
        if result.get("isError"):
            raise ToolError(text or "MCP tool returned an error")
        return text or "(no output)"


class McpSession:
    """Owns connected clients so callers can close them all in one place."""

    def __init__(self) -> None:
        self.clients: list[McpClient] = []

    async def connect(self, configs: list[McpServerConfig], registry: ToolRegistry) -> None:
        for config in configs:
            client = McpClient(config)
            await client.start()
            self.clients.append(client)
            await client.initialize()
            tools = await client.list_tools()
            for spec in tools:
                name = spec.get("name")
                if not isinstance(name, str) or not name:
                    continue
                tool: ToolProtocol = McpTool(config.name, name, spec, client)
                registry.register(tool)

    async def close(self) -> None:
        for client in self.clients:
            await client.close()
        self.clients.clear()
