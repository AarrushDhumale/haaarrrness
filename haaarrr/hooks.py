"""hooks.py: user scripts around tool, permission, session and compaction events.

Hooks receive a JSON payload on stdin and can return JSON on stdout. Exit code 2
means "block this action"; other non-zero exits also fail closed. JSON can be:

    {"decision": "allow" | "deny" | "ask", "reason": "...", "updatedInput": {...}}

Config file shape (JSON/JSONC):
    {
      "PreToolUse": [
        {"matcher": "^bash$", "command": "./guard.sh", "timeout": 30, "name": "guard"}
      ],
      "PermissionRequest": [...]
    }
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from haaarrr.jsonc import strip_json_comments

HookDecision = Literal["allow", "deny", "ask"]
HookEvent = Literal[
    "PreToolUse",
    "PostToolUse",
    "PermissionRequest",
    "PreCompact",
    "PostCompact",
    "SessionStart",
    "SessionEnd",
    "UserPromptSubmit",
    "Stop",
]


@dataclass
class HookConfig:
    event: str
    command: str
    matcher: str = ""
    timeout: float = 30.0
    name: str = ""


@dataclass
class HookOutcome:
    blocked: bool = False
    reason: str = ""
    decision: HookDecision | None = None
    updated_input: dict[str, Any] | None = None
    outputs: list[str] = field(default_factory=list)


class HookManager:
    def __init__(self, hooks: dict[str, list[HookConfig]] | None = None) -> None:
        self.hooks: dict[str, list[HookConfig]] = hooks if hooks is not None else {}

    @classmethod
    def from_dict(cls, data: Any) -> "HookManager":
        if not isinstance(data, dict):
            raise ValueError("hooks config must be a JSON object")
        if "hooks" in data and isinstance(data["hooks"], dict):
            data = data["hooks"]
        hooks: dict[str, list[HookConfig]] = {}
        for event, entries in data.items():
            if not isinstance(event, str) or not isinstance(entries, list):
                raise ValueError(f"invalid hook event {event!r}")
            parsed: list[HookConfig] = []
            for raw in entries:
                if not isinstance(raw, dict):
                    raise ValueError(f"{event}: hook entry must be an object")
                command = raw.get("command")
                matcher = raw.get("matcher", "")
                timeout = raw.get("timeout", 30)
                name = raw.get("name", "")
                if not isinstance(command, str) or not command:
                    raise ValueError(f"{event}: hook needs a non-empty command")
                if not isinstance(matcher, str):
                    raise ValueError(f"{event}: matcher must be a string")
                if matcher:
                    try:
                        re.compile(matcher)
                    except re.error as e:
                        raise ValueError(f"{event}: invalid matcher regex: {e}") from None
                if not isinstance(timeout, (int, float)):
                    raise ValueError(f"{event}: timeout must be a number")
                parsed.append(
                    HookConfig(
                        event=event,
                        command=command,
                        matcher=matcher,
                        timeout=float(timeout),
                        name=str(name or command[:40]),
                    )
                )
            hooks[event] = parsed
        return cls(hooks)

    @classmethod
    def from_file(cls, path: str | Path) -> "HookManager":
        p = Path(path)
        if not p.is_file():
            return cls()
        text = strip_json_comments(p.read_text(encoding="utf-8"))
        return cls.from_dict(json.loads(text))

    def _matching(self, event: str, match: str) -> list[HookConfig]:
        result: list[HookConfig] = []
        for hook in self.hooks.get(event, []):
            if hook.matcher and not re.search(hook.matcher, match):
                continue
            result.append(hook)
        return result

    async def _run_one(self, hook: HookConfig, payload: dict[str, Any], cwd: str) -> HookOutcome:
        data = json.dumps(payload).encode("utf-8")
        try:
            proc = await asyncio.create_subprocess_shell(
                hook.command,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=cwd,
            )
        except OSError as e:
            return HookOutcome(blocked=True, reason=f"hook {hook.name} failed to start: {e}")
        try:
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(input=data), timeout=hook.timeout)
        except asyncio.TimeoutError:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            await proc.wait()
            return HookOutcome(blocked=True, reason=f"hook {hook.name} timed out after {hook.timeout:g}s")
        stdout = stdout_b.decode("utf-8", errors="replace").strip()
        stderr = stderr_b.decode("utf-8", errors="replace").strip()
        outcome = HookOutcome(outputs=[stdout] if stdout else [])
        code = proc.returncode or 0
        if code == 2:
            outcome.blocked = True
            outcome.reason = stderr or stdout or f"blocked by hook {hook.name}"
            outcome.decision = "deny"
            return outcome
        if code != 0:
            outcome.blocked = True
            outcome.reason = f"hook {hook.name} failed (exit {code}): {stderr or stdout or 'no output'}"
            outcome.decision = "deny"
            return outcome
        if stdout:
            try:
                parsed = json.loads(stdout)
            except json.JSONDecodeError:
                return outcome
            if isinstance(parsed, dict):
                decision = parsed.get("decision")
                if decision in ("allow", "ask", "deny", "block"):
                    outcome.decision = "deny" if decision == "block" else decision
                    if outcome.decision == "deny":
                        outcome.blocked = True
                updated = parsed.get("updatedInput", parsed.get("updated_input"))
                if isinstance(updated, dict):
                    outcome.updated_input = updated
                reason = parsed.get("reason")
                if isinstance(reason, str) and reason:
                    outcome.reason = reason
        return outcome

    async def run(
        self,
        event: HookEvent,
        payload: dict[str, Any],
        *,
        match: str = "",
        cwd: str = ".",
    ) -> HookOutcome:
        result = HookOutcome()
        for hook in self._matching(event, match):
            body = {"hook_event_name": event, **payload}
            outcome = await self._run_one(hook, body, cwd)
            result.outputs.extend(outcome.outputs)
            if outcome.updated_input is not None:
                result.updated_input = outcome.updated_input
            if outcome.blocked:
                result.blocked = True
                result.decision = "deny"
                result.reason = outcome.reason
                return result
            if outcome.decision == "deny":
                result.decision = "deny"
                result.blocked = True
                result.reason = outcome.reason or result.reason
                return result
            if outcome.decision is not None:
                result.decision = outcome.decision
            if outcome.reason:
                result.reason = outcome.reason
        return result
