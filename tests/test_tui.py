from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

from haaarrr.agent.loop import AgentOptions, LoopCallbacks
from haaarrr.agents.tree import AgentTree
from haaarrr.budget import Budget
from haaarrr.checkpoints import CheckpointedTool
from haaarrr.permissions import ApprovalStore, LeveledChecker, PermissionChecker
from haaarrr.providers.provider import Provider, ProviderRequest, StreamEvent
from haaarrr.skills import Skill
from haaarrr.tools.tool import ToolContext, ToolRegistry
from haaarrr.tools.write_file import write_file_tool
from haaarrr.types import Message, ToolUseBlock, Usage
from haaarrr.ui.commands import SessionState
from haaarrr.ui.repl import PermissionBridge, ReplOptions
from haaarrr.ui.tui.app import TuiApp
from haaarrr.ui.tui.modals import HelpModal, PermissionModal, SessionPickerModal
from haaarrr.ui.tui.panels import ActivityPanel, FilesPanel, UsagePanel
from haaarrr.ui.tui.widgets import AssistantBlock, StatusBar, SystemBlock, ToolCard, UserBlock
from haaarrr.session.store import SessionStore
from tests.helpers import FakeProvider, Scripted, reply, temp_dir


class Writer:
    name = "write_file"
    description = "Write a file"
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
        "required": ["path", "content"],
    }
    read_only = False

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def execute(self, input: dict[str, Any], ctx: ToolContext) -> str:
        self.calls.append(input)
        return f"wrote {input['path']}"


def tool_reply() -> Scripted:
    block: ToolUseBlock = {
        "type": "tool_use",
        "id": "t1",
        "name": "write_file",
        "input": {"path": "x.txt", "content": "hi"},
    }
    return Scripted(
        message={"role": "assistant", "content": [block]},
        stop_reason="tool_use",
    )


def make_options(
    provider: Provider,
    *,
    cwd: str | None = None,
    tools: ToolRegistry | None = None,
    gate: Any = None,
    state: SessionState | None = None,
    store: SessionStore | None = None,
    session_id: str | None = None,
    budget: Budget | None = None,
    history: list[Message] | None = None,
    bridge: PermissionBridge | None = None,
    callbacks: LoopCallbacks | None = None,
) -> ReplOptions:
    root = cwd or temp_dir()
    ctx = ToolContext(cwd=root)
    agent = AgentOptions(
        provider=provider,
        model="fake-model",
        system="test system",
        tools=tools or ToolRegistry(),
        ctx=ctx,
        permissions=gate,
        callbacks=callbacks,
    )
    return ReplOptions(
        agent=agent,
        history=history if history is not None else [],
        model="fake-model",
        store=store,
        session_id=session_id,
        state=state if state is not None else SessionState(),
        budget=budget,
        permission_bridge=bridge,
    )


async def wait_until(app: TuiApp, pilot: Any, predicate: Any, timeout: float = 3.0) -> None:
    loops = int(timeout / 0.02)
    for _ in range(loops):
        if predicate():
            return
        await pilot.pause(0.02)
    raise AssertionError("condition not reached")


async def submit(app: TuiApp, pilot: Any, text: str) -> None:
    app.composer.text = text
    await pilot.press("enter")


async def test_tui_boot_status_slash_commands_and_help() -> None:
    state = SessionState()
    root = Path(temp_dir())
    (root / "src").mkdir()
    (root / "README.md").write_text("# demo\n", encoding="utf-8")
    (root / "src" / "app.py").write_text("print('hi')\n", encoding="utf-8")
    app = TuiApp(
        make_options(FakeProvider([]), cwd=str(root), state=state, session_id="sess-abc")
    )
    async with app.run_test() as pilot:
        await pilot.pause()
        status = app.query_one(StatusBar).status_text
        assert "model: fake-model" in status
        assert "mode: code" in status
        assert "perms: manual" in status
        assert "workflow: auto" in status
        assert "session: sess-abc" in status
        assert "in" not in status and "cost" not in status
        assert len(app.query(UserBlock)) == 0

        files = app.query_one(FilesPanel).tree_text
        assert "Files" in files
        assert "README.md" in files and "src/" in files and "app.py" in files
        usage = app.query_one(UsagePanel).usage_text
        assert "Usage" in usage
        assert "input: 0" in usage and "cache read: 0" in usage
        assert "budget: no limit" in usage and "context:" in usage
        activity = app.query_one(ActivityPanel).activity_text
        assert "Activity" in activity
        assert "main: idle" in activity and "subagents: none" in activity
        assert "active: none" in activity and "used: none" in activity
        assert "Hooks: off" in activity

        await submit(app, pilot, "/mode chat")
        await wait_until(app, pilot, lambda: state.mode == "chat")
        await wait_until(app, pilot, lambda: "mode: chat" in app.query_one(StatusBar).status_text)

        await submit(app, pilot, "/permissions auto-safe")
        await wait_until(app, pilot, lambda: state.level == "auto-safe")
        await submit(app, pilot, "/workflow routing")
        await wait_until(app, pilot, lambda: state.workflow == "routing")
        status = app.query_one(StatusBar).status_text
        assert "perms: auto-safe" in status
        assert "workflow: routing" in status

        await submit(app, pilot, "/attach pic.png")
        await wait_until(app, pilot, lambda: state.pending_attachments == ["pic.png"])
        assert "attachments:1" in app.query_one(StatusBar).status_text
        await submit(app, pilot, "/detach")
        await wait_until(app, pilot, lambda: state.pending_attachments == [])

        await submit(app, pilot, "/help")
        await wait_until(app, pilot, lambda: isinstance(app.screen, HelpModal))
        await pilot.press("escape")
        await wait_until(app, pilot, lambda: not isinstance(app.screen, HelpModal))
        assert app.screen is app.screen_stack[0]
        assert any("Mode set to chat" in block.system_text for block in app.query(SystemBlock))


async def test_tui_streams_reply_and_renders_tool_card_with_diff() -> None:
    writer = Writer()
    root = Path(temp_dir())
    (root / "x.txt").write_text("old", encoding="utf-8")
    provider = FakeProvider([tool_reply(), reply("All done.")])
    app = TuiApp(make_options(provider, cwd=str(root), tools=ToolRegistry([writer])))
    async with app.run_test() as pilot:
        await pilot.pause()
        await submit(app, pilot, "make a file")
        await wait_until(app, pilot, lambda: not app.busy and len(app.query(AssistantBlock)) == 1)
        await wait_until(app, pilot, lambda: app.query_one(AssistantBlock).reply_text == "All done.")
        assert app.query_one(UserBlock).prompt_text == "make a file"
        cards = list(app.query(ToolCard))
        assert len(cards) == 1
        assert cards[0].done is True and cards[0].is_error is False
        assert cards[0].summary == "wrote x.txt"
        assert "+ hi" in cards[0].diff_text
        assert writer.calls == [{"path": "x.txt", "content": "hi"}]
        assert "x.txt  [W]" in app.query_one(FilesPanel).tree_text
        activity = app.query_one(ActivityPanel).activity_text
        assert "used: write_file x1" in activity and "active: none" in activity
        usage = app.query_one(UsagePanel).usage_text
        assert "input: 20" in usage and "output: 10" in usage


async def test_tui_permission_modal_allow_and_deny_and_always() -> None:
    writer = Writer()
    bridge = PermissionBridge()
    ctx = ToolContext(cwd=temp_dir())
    gate = LeveledChecker("manual", ctx, prompt=bridge)
    provider = FakeProvider([tool_reply(), reply("ok")])
    app = TuiApp(make_options(provider, tools=ToolRegistry([writer]), gate=gate, bridge=bridge))
    async with app.run_test() as pilot:
        await pilot.pause()
        await submit(app, pilot, "write")
        await wait_until(app, pilot, lambda: isinstance(app.screen, PermissionModal))
        await wait_until(app, pilot, lambda: "active: write_file" in app.activity_panel.activity_text)
        await pilot.press("y")
        await wait_until(app, pilot, lambda: not app.busy and len(writer.calls) == 1)
        assert "active: none" in app.activity_panel.activity_text
        assert writer.calls[0]["path"] == "x.txt"

    # Deny path
    writer2 = Writer()
    bridge2 = PermissionBridge()
    ctx2 = ToolContext(cwd=temp_dir())
    gate2 = LeveledChecker("manual", ctx2, prompt=bridge2)
    provider2 = FakeProvider([tool_reply(), reply("denied")])
    app2 = TuiApp(make_options(provider2, tools=ToolRegistry([writer2]), gate=gate2, bridge=bridge2))
    async with app2.run_test() as pilot:
        await pilot.pause()
        await submit(app2, pilot, "write")
        await wait_until(app2, pilot, lambda: isinstance(app2.screen, PermissionModal))
        await pilot.press("n")
        await wait_until(app2, pilot, lambda: not app2.busy and len(app2.query(ToolCard)) == 1)
        assert writer2.calls == []
        card = app2.query_one(ToolCard)
        assert card.is_error is True

    # Always path persists approval
    writer3 = Writer()
    bridge3 = PermissionBridge()
    store_path = f"{temp_dir()}/approvals.json"
    approvals = ApprovalStore(store_path)
    ctx3 = ToolContext(cwd=temp_dir())
    gate3 = LeveledChecker("manual", ctx3, prompt=bridge3, approvals=approvals)
    provider3 = FakeProvider([tool_reply(), reply("ok")])
    app3 = TuiApp(make_options(provider3, tools=ToolRegistry([writer3]), gate=gate3, bridge=bridge3))
    async with app3.run_test() as pilot:
        await pilot.pause()
        await submit(app3, pilot, "write")
        await wait_until(app3, pilot, lambda: isinstance(app3.screen, PermissionModal))
        await pilot.press("a")
        await wait_until(app3, pilot, lambda: not app3.busy and len(writer3.calls) == 1)
        assert approvals.load() == [{"tool": "write_file", "pattern": "x.txt", "decision": "allow"}]


async def test_tui_undo_checkpoint_via_slash() -> None:
    root = temp_dir()
    state = SessionState()
    wrapped = CheckpointedTool(write_file_tool, state.checkpoints)
    provider = FakeProvider([tool_reply(), reply("done")])
    app = TuiApp(
        make_options(
            provider,
            cwd=root,
            tools=ToolRegistry([wrapped]),
            state=state,
        )
    )
    async with app.run_test() as pilot:
        await pilot.pause()
        await submit(app, pilot, "write file")
        await wait_until(app, pilot, lambda: not app.busy and Path(root, "x.txt").is_file())
        await submit(app, pilot, "/undo")
        await wait_until(app, pilot, lambda: not Path(root, "x.txt").exists())
        assert any("Removed new file x.txt" in block.system_text for block in app.query(SystemBlock))


async def test_tui_attachments_and_pending_skill_are_applied() -> None:
    root = temp_dir()
    Path(root, "pic.png").write_bytes(b"img")
    state = SessionState(skills={"tutor": Skill("tutor", "teach", "SKILL BODY")})
    provider = FakeProvider([reply("looked")])
    history: list[Message] = []
    app = TuiApp(
        make_options(
            provider,
            cwd=root,
            state=state,
            history=history,
        )
    )
    async with app.run_test() as pilot:
        await pilot.pause()
        await submit(app, pilot, "/attach pic.png")
        await wait_until(app, pilot, lambda: state.pending_attachments == ["pic.png"])
        await submit(app, pilot, "/skill tutor")
        await wait_until(app, pilot, lambda: state.pending_skill == "tutor")
        await submit(app, pilot, "describe this")
        await wait_until(app, pilot, lambda: not app.busy and len(provider.requests) == 1)
        blocks = history[0]["content"]
        assert [block["type"] for block in blocks] == ["image", "text"]
        assert "SKILL BODY" in blocks[1]["text"]  # type: ignore[typeddict-item]
        assert "describe this" in blocks[1]["text"]  # type: ignore[typeddict-item]
        assert state.pending_attachments == [] and state.pending_skill is None
        assert "used: tutor" in app.query_one(ActivityPanel).activity_text


async def test_tui_forced_workflow_and_budget_stop() -> None:
    state = SessionState(workflow="prompt_chain")
    provider = FakeProvider([reply("draft"), reply("better")])
    budget = Budget(max_cost_usd=0.01)
    app = TuiApp(make_options(provider, state=state, budget=budget))
    async with app.run_test() as pilot:
        await pilot.pause()
        await submit(app, pilot, "write an essay")
        await wait_until(app, pilot, lambda: not app.busy and len(app.query(AssistantBlock)) == 1)
        assert app.query_one(AssistantBlock).reply_text == "better"
        assert any("Workflow steps: stage 1, stage 2" in b.system_text for b in app.query(SystemBlock))
        assert "budget: $0.0000 / $0.01" in app.query_one(UsagePanel).usage_text

    state2 = SessionState()
    provider2 = FakeProvider([reply("expensive", Usage(input_tokens=10, output_tokens=5, cost_usd=0.02))])
    budget2 = Budget(max_cost_usd=0.01)
    app2 = TuiApp(make_options(provider2, state=state2, budget=budget2))
    async with app2.run_test() as pilot:
        await pilot.pause()
        await submit(app2, pilot, "hi")
        await wait_until(app2, pilot, lambda: not app2.busy and len(app2.query(AssistantBlock)) == 1)
        assert any("Budget stopped:" in b.system_text for b in app2.query(SystemBlock))
        usage2 = app2.query_one(UsagePanel).usage_text
        assert "cost: $0.0200" in usage2 and "budget: $0.0200 / $0.01" in usage2


async def test_tui_sessions_persist_resume_and_picker_modal() -> None:
    d = temp_dir()
    store = SessionStore(d)
    meta = store.create(temp_dir(), "fake-model")
    history: list[Message] = []

    async def persist(message: Message) -> None:
        store.append(meta.id, message)

    provider = FakeProvider([reply("remembered")])
    app = TuiApp(
        make_options(
            provider,
            store=store,
            session_id=meta.id,
            history=history,
            callbacks=LoopCallbacks(on_message=persist),
        )
    )
    async with app.run_test() as pilot:
        await pilot.pause()
        await submit(app, pilot, "hello")
        await wait_until(app, pilot, lambda: not app.busy and len(store.load(meta.id).messages) == 2)
        loaded = store.load(meta.id)
        assert loaded.messages[0]["role"] == "user" and loaded.messages[1]["role"] == "assistant"

        other = store.create(temp_dir(), "model-2")
        store.append(other.id, {"role": "user", "content": [{"type": "text", "text": "old prompt"}]})
        await submit(app, pilot, "/sessions")
        await wait_until(app, pilot, lambda: isinstance(app.screen, SessionPickerModal))
        await pilot.pause()
        await pilot.click("#session-0")
        await wait_until(app, pilot, lambda: not isinstance(app.screen, SessionPickerModal))
        await wait_until(app, pilot, lambda: app.controller.session_id == other.id)
        assert app.controller.history[0]["role"] == "user"
        assert any("Resumed session" in block.system_text for block in app.query(SystemBlock))


async def test_tui_activity_panel_shows_subagent_tree() -> None:
    tree = AgentTree()
    root = tree.add("main-sub", "lead", "remote")
    kid = tree.add("find files", "explorer", "local", root)
    tree.get(kid).status = "done"
    tree.get(kid).cost_usd = 0.0123
    opts = make_options(FakeProvider([]))
    opts.agent_tree = tree
    app = TuiApp(opts)
    async with app.run_test() as pilot:
        await pilot.pause()
        activity = app.query_one(ActivityPanel).activity_text
        assert "main-sub [lead/remote] running $0.0000" in activity
        assert "find files [explorer/local] done $0.0123" in activity


async def test_tui_ctrl_c_aborts_active_turn_and_history_keys() -> None:
    class SlowProvider:
        name = "slow"

        async def stream(self, req: ProviderRequest) -> AsyncGenerator[StreamEvent, None]:
            yield {"type": "text_delta", "text": "partial"}
            for _ in range(200):
                if req.signal is not None and req.signal.is_set():
                    yield {"type": "error", "error": "aborted"}
                    return
                await asyncio.sleep(0.01)
            yield {
                "type": "message_done",
                "message": {"role": "assistant", "content": [{"type": "text", "text": "done"}]},
                "stop_reason": "end_turn",
                "usage": Usage(),
            }

    app = TuiApp(make_options(SlowProvider()))
    async with app.run_test() as pilot:
        await pilot.pause()
        await submit(app, pilot, "slow please")
        await wait_until(app, pilot, lambda: app.busy and len(app.query(AssistantBlock)) == 1)
        await wait_until(app, pilot, lambda: app.query_one(AssistantBlock).reply_text == "partial")
        await pilot.press("ctrl+c")
        await wait_until(app, pilot, lambda: not app.busy)
        assert any("aborted" in b.system_text for b in app.query(SystemBlock))

        await pilot.press("up")
        await pilot.pause()
        assert app.composer.text == "slow please"
        app.composer.text = ""
        await pilot.press("shift+enter")
        await pilot.pause()
        assert "\n" in app.composer.text
