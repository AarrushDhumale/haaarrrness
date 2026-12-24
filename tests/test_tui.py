from __future__ import annotations

import asyncio
import subprocess
import time
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

import pytest
from rich.console import Console
from rich.markdown import Markdown as RichMarkdown
from rich.syntax import Syntax
from rich.text import Text
from textual.geometry import Offset
from textual.widgets import Input, Select, Static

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
from haaarrr.ui.tui.agents_view import AgentCard, AgentDiagram
from haaarrr.ui.tui.banner import (
    ART,
    WelcomePanel,
    blend_colors,
    render_wordmark,
    tier_for_width,
)
from haaarrr.ui.tui.theme import palette_for
from haaarrr.ui.tui.file_viewer import (
    CodeRow,
    FileViewerModal,
    QuickOpenModal,
    TabChip,
)
from haaarrr.ui.tui.modals import (
    ActivityDetailModal,
    HelpModal,
    PermissionModal,
    SearchModal,
    SessionPickerModal,
    UsageDetailModal,
    build_file_preview,
    build_help_text,
)
from haaarrr.ui.tui.panels import (
    ActivityChip,
    ActivityPanel,
    FilesPanel,
    GitPanel,
    UsageChip,
    UsagePanel,
    WorkflowLog,
)
from haaarrr.ui.tui import file_viewer as file_viewer_module
from haaarrr.ui.tui.viewer import (
    external_editor_command,
    filter_project_files,
    parse_fold_ranges,
)
from haaarrr.ui.tui.widgets import (
    AssistantBlock,
    SlashHints,
    StatusBar,
    SystemBlock,
    ThinkingBlock,
    ToolCard,
    UserBlock,
)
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


async def wait_until(app: TuiApp, pilot: Any, predicate: Any, timeout: float = 10.0) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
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
        usage_chip = app.query_one(UsageChip)
        assert "Usage" in usage_chip.summary_text
        assert "cost: $0.0000" in usage_chip.summary_text
        assert "context: 0.0%" in usage_chip.summary_text
        activity_chip = app.query_one(ActivityChip)
        assert "Activity" in activity_chip.summary_text
        assert "tools: none" in activity_chip.summary_text
        assert "main idle" in activity_chip.summary_text

        await pilot.click("#usage-chip")
        await wait_until(app, pilot, lambda: isinstance(app.screen, UsageDetailModal))
        await pilot.pause()
        await pilot.pause()
        usage = app.screen.query_one(UsagePanel).usage_text
        assert "Usage" in usage
        assert "input: 0" in usage and "cache read: 0" in usage
        assert "budget: no limit" in usage and "context:" in usage
        await pilot.press("escape")
        await wait_until(app, pilot, lambda: not isinstance(app.screen, UsageDetailModal))

        await pilot.click("#activity-chip")
        await wait_until(app, pilot, lambda: isinstance(app.screen, ActivityDetailModal))
        await pilot.pause()
        await pilot.pause()
        activity = app.screen.query_one(ActivityPanel).activity_text
        assert "Activity" in activity
        assert "active: none" in activity and "used: none" in activity
        assert "Hooks: off" in activity
        assert app.screen.query_one(AgentDiagram).nodes
        await pilot.press("escape")
        await wait_until(app, pilot, lambda: not isinstance(app.screen, ActivityDetailModal))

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
        assert cards[0] in app.workflow_log.children
        assert cards[0] not in app.transcript.children
        assert any(isinstance(child, ToolCard) for child in app.workflow_log.children)
        assert "x.txt  [W]" in app.query_one(FilesPanel).tree_text
        assert "tools: none" in app.query_one(ActivityChip).summary_text
        await pilot.click("#activity-chip")
        await wait_until(app, pilot, lambda: isinstance(app.screen, ActivityDetailModal))
        await pilot.pause()
        await pilot.pause()
        activity = app.screen.query_one(ActivityPanel).activity_text
        assert "used: write_file x1" in activity and "active: none" in activity
        await pilot.press("escape")
        await wait_until(app, pilot, lambda: not isinstance(app.screen, ActivityDetailModal))
        await pilot.click("#usage-chip")
        await wait_until(app, pilot, lambda: isinstance(app.screen, UsageDetailModal))
        await pilot.pause()
        await pilot.pause()
        usage = app.screen.query_one(UsagePanel).usage_text
        assert "input: 20" in usage and "output: 10" in usage
        await pilot.press("escape")
        await wait_until(app, pilot, lambda: not isinstance(app.screen, UsageDetailModal))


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
        await wait_until(
            app,
            pilot,
            lambda: "tools: write_file" in app.query_one(ActivityChip).summary_text,
        )
        await pilot.press("y")
        await wait_until(app, pilot, lambda: not app.busy and len(writer.calls) == 1)
        assert "tools: none" in app.query_one(ActivityChip).summary_text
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
        await pilot.click("#activity-chip")
        await wait_until(app, pilot, lambda: isinstance(app.screen, ActivityDetailModal))
        await pilot.pause()
        await pilot.pause()
        assert "used: tutor" in app.screen.query_one(ActivityPanel).activity_text
        await pilot.press("escape")
        await wait_until(app, pilot, lambda: not isinstance(app.screen, ActivityDetailModal))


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
        assert any(
            "Workflow steps: stage 1, stage 2" in b.system_text
            for b in app.workflow_log.children
            if isinstance(b, SystemBlock)
        )
        assert not any("Workflow steps" in b.system_text for b in app.transcript.children if isinstance(b, SystemBlock))
        await pilot.click("#usage-chip")
        await wait_until(app, pilot, lambda: isinstance(app.screen, UsageDetailModal))
        await pilot.pause()
        await pilot.pause()
        assert "budget: $0.0000 / $0.01" in app.screen.query_one(UsagePanel).usage_text
        await pilot.press("escape")
        await wait_until(app, pilot, lambda: not isinstance(app.screen, UsageDetailModal))

    state2 = SessionState()
    provider2 = FakeProvider([reply("expensive", Usage(input_tokens=10, output_tokens=5, cost_usd=0.02))])
    budget2 = Budget(max_cost_usd=0.01)
    app2 = TuiApp(make_options(provider2, state=state2, budget=budget2))
    async with app2.run_test() as pilot:
        await pilot.pause()
        await submit(app2, pilot, "hi")
        await wait_until(app2, pilot, lambda: not app2.busy and len(app2.query(AssistantBlock)) == 1)
        assert any("Budget stopped:" in b.system_text for b in app2.query(SystemBlock))
        await pilot.click("#usage-chip")
        await wait_until(app2, pilot, lambda: isinstance(app2.screen, UsageDetailModal))
        await pilot.pause()
        await pilot.pause()
        usage2 = app2.screen.query_one(UsagePanel).usage_text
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
    root = tree.add(
        "main-sub", "lead", "remote", task="organize the investigation"
    )
    kid = tree.add(
        "find files", "explorer", "local", root, task="find all test files"
    )
    tree.get(kid).status = "done"
    tree.get(kid).cost_usd = 0.0123
    opts = make_options(FakeProvider([]))
    opts.agent_tree = tree
    app = TuiApp(opts)
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.pause()
        await pilot.click("#activity-chip")
        await wait_until(app, pilot, lambda: isinstance(app.screen, ActivityDetailModal))
        await pilot.pause()
        await pilot.pause()
        modal = app.screen
        assert isinstance(modal, ActivityDetailModal)
        diagram = modal.query_one(AgentDiagram)
        cards = {card.node_id: card for card in modal.query(AgentCard)}
        assert set(cards) == {0, root, kid}
        assert cards[root].node.name == "main-sub"
        assert cards[kid].node.name == "find files"
        assert cards[kid].node.status == "done"
        assert cards[kid].node.cost_usd == 0.0123
        assert "main-sub" in cards[root].render().plain  # type: ignore[union-attr]
        assert "explorer · local" in cards[kid].render().plain  # type: ignore[union-attr]
        assert "subagents 1: main-sub" in app.query_one(ActivityChip).summary_text

        task_pane = modal.query_one("#agent-task-pane", Static)
        await pilot.click(cards[kid])
        await pilot.pause()
        await pilot.pause()
        assert diagram.selected_id == kid
        assert "find all test files" in task_pane.render().plain  # type: ignore[union-attr]
        assert cards[kid].has_class("selected")

        # Hovering another card previews its task without changing selection.
        await pilot.hover(cards[root])
        await pilot.pause()
        await pilot.pause()
        assert "organize the investigation" in task_pane.render().plain  # type: ignore[union-attr]
        await pilot.hover(modal.query_one("#activity-detail-title", Static))
        await pilot.pause()
        await pilot.pause()
        assert "find all test files" in task_pane.render().plain  # type: ignore[union-attr]
        assert "active: none" in modal.query_one(ActivityPanel).activity_text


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


async def test_tui_tree_collapses_directories_and_opens_file_viewer() -> None:
    root = Path(temp_dir())
    (root / "src").mkdir()
    (root / "src" / "app.py").write_text("print('hi')\n", encoding="utf-8")
    (root / "README.md").write_text("# demo\n\nHello **world**.\n", encoding="utf-8")
    app = TuiApp(make_options(FakeProvider([]), cwd=str(root)))
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        panel = app.query_one(FilesPanel)
        assert "src/" in panel.tree_text and "app.py" in panel.tree_text
        top = panel.content_region.y - panel.region.y
        # Line layout: Files, root, src/, src/app.py, README.md.
        await pilot.click(FilesPanel, offset=Offset(2, top + 2))
        await pilot.pause()
        assert "src" in panel.collapsed
        assert "app.py" not in panel.tree_text
        await pilot.click(FilesPanel, offset=Offset(2, top + 2))
        await pilot.pause()
        assert not panel.collapsed
        assert "app.py" in panel.tree_text

        await pilot.click(FilesPanel, offset=Offset(2, top + 3))
        await wait_until(app, pilot, lambda: isinstance(app.screen, FileViewerModal))
        modal = app.screen
        assert isinstance(modal, FileViewerModal) and modal.path == "src/app.py"
        await pilot.press("escape")
        await wait_until(app, pilot, lambda: not isinstance(app.screen, FileViewerModal))

        await pilot.click(FilesPanel, offset=Offset(2, top + 4))
        await wait_until(app, pilot, lambda: isinstance(app.screen, FileViewerModal))
        modal = app.screen
        assert isinstance(modal, FileViewerModal) and modal.path == "README.md"
        await pilot.press("q")
        await wait_until(app, pilot, lambda: not isinstance(app.screen, FileViewerModal))

    code_title, code_body = build_file_preview(root, "src/app.py")
    assert "python" in code_title and isinstance(code_body, Syntax)
    md_title, md_body = build_file_preview(root, "README.md")
    assert "markdown" in md_title and isinstance(md_body, RichMarkdown)


async def test_tui_sections_are_separate_and_activity_is_grouped() -> None:
    app = TuiApp(make_options(FakeProvider([])))
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        files = app.query_one("#files-panel", FilesPanel)
        workflow = app.query_one(WorkflowLog)
        usage_chip = app.query_one("#usage-chip", UsageChip)
        activity_chip = app.query_one("#activity-chip", ActivityChip)
        assert files is app.files_panel and workflow is app.workflow_log
        assert usage_chip is app.usage_chip and activity_chip is app.activity_chip
        assert files in app.query_one("#files-scroll").children
        assert files.styles.border_top[0] is not None
        assert workflow.styles.border_top[0] is not None
        assert usage_chip.parent is app.query_one("#bottom-bar")
        assert activity_chip.parent is app.query_one("#bottom-bar")

        await pilot.click("#activity-chip")
        await wait_until(app, pilot, lambda: isinstance(app.screen, ActivityDetailModal))
        await pilot.pause()
        await pilot.pause()
        text = app.screen.query_one(ActivityPanel).activity_text
        assert "active: none" in text and "Hooks: off" in text
        assert "\n\nSkills\n" in text
        assert "  pending: none" in text and "  available: 0" in text
        assert app.screen.query_one(AgentDiagram).selected_id == 0


async def test_tui_skills_command_help_descriptions_and_completion() -> None:
    state = SessionState(
        skills={
            "tutor": Skill("tutor", "Teach a topic through short steps", "body"),
            "fix-bug": Skill("fix-bug", "Fix a bug methodically", "body"),
        }
    )
    app = TuiApp(make_options(FakeProvider([]), state=state))
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        await submit(app, pilot, "/skills")
        await wait_until(
            app,
            pilot,
            lambda: any("Available skills" in b.system_text for b in app.query(SystemBlock)),
        )
        listing = [b.system_text for b in app.query(SystemBlock) if "Available skills" in b.system_text][-1]
        assert "Teach a topic through short steps" in listing
        assert "Fix a bug methodically" in listing

        app.composer.text = "/sk"
        await pilot.pause()
        hints = app.query_one(SlashHints)
        assert hints.display is True
        rendered = hints.render().plain  # type: ignore[union-attr]
        assert "/skill" in rendered and "/skills" in rendered

        app.composer.text = "/skill tut"
        await pilot.press("tab")
        await pilot.pause()
        assert app.composer.text == "/skill tutor"

        help_text = build_help_text(state.skills)
        assert "/compact" in help_text and "/skills" in help_text
        assert "Teach a topic through short steps" in help_text
        assert "Ctrl+F" in help_text and "F2" in help_text and "F4" in help_text

        await submit(app, pilot, "/help")
        await wait_until(app, pilot, lambda: isinstance(app.screen, HelpModal))
        await pilot.press("escape")
        await wait_until(app, pilot, lambda: not isinstance(app.screen, HelpModal))


async def test_tui_theme_switch_and_responsive_sidebar() -> None:
    app = TuiApp(make_options(FakeProvider([])))
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        sidebar = app.query_one("#sidebar")
        assert sidebar.display is True
        await submit(app, pilot, "/theme light")
        await wait_until(app, pilot, lambda: app.theme == "haaarrr-light")
        assert app.current_theme.dark is False
        assert any("Theme set to light" in b.system_text for b in app.query(SystemBlock))

        await pilot.resize_terminal(70, 30)
        await pilot.pause()
        assert sidebar.display is False
        await pilot.press("f2")
        await pilot.pause()
        assert sidebar.display is True

        await pilot.resize_terminal(120, 40)
        await pilot.pause()
        await pilot.press("f4")
        await wait_until(app, pilot, lambda: app.theme == "haaarrr-dark")


async def test_tui_assistant_rendering_is_throttled(monkeypatch: pytest.MonkeyPatch) -> None:
    app = TuiApp(make_options(FakeProvider([])))
    async with app.run_test() as pilot:
        await pilot.pause()
        block = AssistantBlock()
        await app.transcript.mount(block)
        calls: list[int] = []
        original = block._build

        def wrapped() -> Any:
            calls.append(1)
            return original()

        monkeypatch.setattr(block, "_build", wrapped)
        block._last_render = time.monotonic()
        for _ in range(50):
            block.append_text("hello ")
        assert block.reply_text == "hello " * 50
        assert calls == []
        assert block._render_timer is not None
        block.flush_render()
        assert calls == [1]


async def test_tui_transcript_pruning_search_and_page_scroll() -> None:
    app = TuiApp(make_options(FakeProvider([])))
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        app.transcript.max_blocks = 5
        for index in range(8):
            await app.transcript.add_block(SystemBlock(f"block-{index}"))
        texts = [b.system_text for b in app.transcript.children if isinstance(b, SystemBlock)]
        assert texts == [f"block-{index}" for index in range(3, 8)]

        await app.transcript.add_block(UserBlock("find this needle"))
        app.action_search_transcript()
        await wait_until(app, pilot, lambda: isinstance(app.screen, SearchModal))
        await pilot.pause()
        search_input = app.screen.query_one("#search-input", Input)
        search_input.value = "needle"
        await pilot.press("enter")
        await wait_until(
            app,
            pilot,
            lambda: any("Match 1/1" in b.system_text for b in app.query(SystemBlock)),
        )

        app.transcript.max_blocks = 100
        for index in range(40):
            await app.transcript.add_block(SystemBlock(f"scroll-{index}"))
        await pilot.pause()
        app.action_transcript_page_down()
        await pilot.pause()
        assert app.transcript.scroll_y > 0


async def test_tui_session_picker_keyboard_navigation() -> None:
    d = temp_dir()
    store = SessionStore(d)
    first = store.create(temp_dir(), "m1")
    store.create(temp_dir(), "m2")
    store.create(temp_dir(), "m3")
    sessions = store.list()
    expected = sessions[1].id
    assert expected != first.id
    app = TuiApp(make_options(FakeProvider([]), store=store, session_id=first.id))
    async with app.run_test() as pilot:
        await pilot.pause()
        await submit(app, pilot, "/sessions")
        await wait_until(app, pilot, lambda: isinstance(app.screen, SessionPickerModal))
        await pilot.pause()
        await pilot.press("down")
        await pilot.press("enter")
        await wait_until(app, pilot, lambda: not isinstance(app.screen, SessionPickerModal))
        await wait_until(app, pilot, lambda: app.controller.session_id == expected)


async def test_viewer_multiple_tabs_quick_open_switch_and_persistence() -> None:
    root = Path(temp_dir())
    (root / "a.py").write_text("print('a')\n", encoding="utf-8")
    (root / "b.py").write_text("print('b')\n", encoding="utf-8")
    (root / "README.md").write_text("# demo\n", encoding="utf-8")
    app = TuiApp(make_options(FakeProvider([]), cwd=str(root)))
    async with app.run_test(size=(120, 45)) as pilot:
        await pilot.pause()
        app.open_file("a.py")
        await wait_until(app, pilot, lambda: isinstance(app.screen, FileViewerModal))
        await pilot.pause()
        await pilot.pause()
        modal = app.screen
        assert isinstance(modal, FileViewerModal)
        assert [tab.path for tab in modal.workspace.tabs] == ["a.py"]

        await pilot.press("ctrl+p")
        await wait_until(app, pilot, lambda: isinstance(app.screen, QuickOpenModal))
        await pilot.pause()
        await pilot.pause()
        quick = app.screen
        assert isinstance(quick, QuickOpenModal)
        quick_input = quick.query_one("#quick-open-input", Input)
        quick_input.value = "b.py"
        await pilot.pause()
        await pilot.press("enter")
        await wait_until(app, pilot, lambda: isinstance(app.screen, FileViewerModal))
        await pilot.pause()
        await pilot.pause()
        await pilot.pause()
        modal = app.screen
        assert isinstance(modal, FileViewerModal)
        assert [tab.path for tab in modal.workspace.tabs] == ["a.py", "b.py"]
        assert modal.path == "b.py"
        assert modal.status_text.startswith("b.py")

        # Switch tabs with keyboard and clicking.
        await pilot.press("left_square_bracket")
        await pilot.pause()
        await pilot.pause()
        assert modal.path == "a.py"
        await pilot.click("#viewer-tab-1")
        await pilot.pause()
        await pilot.pause()
        assert modal.path == "b.py"
        chips = list(modal.query(TabChip))
        assert len(chips) == 2

        # Close the active tab, then keep remaining tab in workspace after viewer closes.
        await pilot.press("ctrl+w")
        await pilot.pause()
        await pilot.pause()
        assert [tab.path for tab in modal.workspace.tabs] == ["a.py"]
        assert modal.path == "a.py"
        await pilot.press("escape")
        await wait_until(app, pilot, lambda: not isinstance(app.screen, FileViewerModal))
        assert [tab.path for tab in app.viewer_workspace.tabs] == ["a.py"]

        # Clicking another tree file adds a tab instead of starting over.
        app.open_file("README.md")
        await wait_until(app, pilot, lambda: isinstance(app.screen, FileViewerModal))
        await pilot.pause()
        await pilot.pause()
        modal2 = app.screen
        assert isinstance(modal2, FileViewerModal)
        assert [tab.path for tab in modal2.workspace.tabs] == ["a.py", "README.md"]
        assert modal2.path == "README.md"

        # Closing the last remaining tab dismisses the viewer.
        await pilot.press("x")
        await pilot.pause()
        await pilot.pause()
        await pilot.press("x")
        await wait_until(app, pilot, lambda: not isinstance(app.screen, FileViewerModal))
        assert app.viewer_workspace.tabs == []


async def test_viewer_folding_outline_search_wrap_zoom_and_reload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = Path(temp_dir())
    source = (
        "def foo(x):\n"
        "    for i in range(x):\n"
        "        print(i)\n"
        "    return x\n"
        "\n"
        "def bar():\n"
        "    return range(2)\n"
    )
    (root / "mod.py").write_text(source, encoding="utf-8")
    app = TuiApp(make_options(FakeProvider([]), cwd=str(root)))
    async with app.run_test(size=(120, 45)) as pilot:
        await pilot.pause()
        app.open_file("mod.py")
        await wait_until(app, pilot, lambda: isinstance(app.screen, FileViewerModal))
        await pilot.pause()
        await pilot.pause()
        modal = app.screen
        assert isinstance(modal, FileViewerModal)
        tab = modal.workspace.active
        assert tab is not None and len(tab.fold_ranges) == 3
        assert [item.kind for item in tab.outline] == ["function", "for", "function"]

        rows = list(modal.query(CodeRow))
        assert [row.line_no for row in rows] == list(range(1, 8))
        row1 = rows[0]
        await pilot.click(row1, offset=Offset(2, 0))
        await pilot.pause()
        await pilot.pause()
        assert 1 in tab.collapsed
        folded_rows = [row.line_no for row in modal.query(CodeRow)]
        assert folded_rows == [1, 5, 6, 7]
        row1 = next(row for row in modal.query(CodeRow) if row.line_no == 1)
        await pilot.click(row1, offset=Offset(2, 0))
        await pilot.pause()
        await pilot.pause()
        assert not tab.collapsed

        # Outline dropdown jumps into a folded block and expands it.
        select = modal.query_one("#viewer-outline", Select)
        tab.collapsed.add(1)
        await pilot.pause()
        await pilot.pause()
        select.value = "2"
        await pilot.pause()
        await pilot.pause()
        assert 1 not in tab.collapsed

        # Search in file, live matches, highlight state, and hide bar with Esc.
        await pilot.press("ctrl+f")
        await pilot.pause()
        await pilot.pause()
        assert modal.query_one("#viewer-input-row").display is True
        find_input = modal.query_one("#viewer-input", Input)
        find_input.value = "range"
        await pilot.pause()
        await pilot.pause()
        assert tab.search_matches == [2, 7]
        assert tab.search_query == "range"
        assert "match 1/2" in modal.status_text
        await pilot.press("escape")
        await pilot.pause()
        await pilot.pause()
        assert modal.query_one("#viewer-input-row").display is False
        await pilot.press("n")
        await pilot.pause()
        await pilot.pause()
        assert tab.current_match == 1
        assert "match 2/2" in modal.status_text

        # Go to line.
        await pilot.press("ctrl+g")
        await pilot.pause()
        await pilot.pause()
        goto_input = modal.query_one("#viewer-input", Input)
        goto_input.value = "6"
        await pilot.press("enter")
        await pilot.pause()
        await pilot.pause()
        assert modal.query_one("#viewer-input-row").display is False

        # Wrap, line numbers, density zoom, reload, and external open action.
        assert modal.workspace.wrap is False
        await pilot.press("w")
        await pilot.pause()
        await pilot.pause()
        assert modal.workspace.wrap is True
        assert "wrap: on" in modal.meta_text
        await pilot.press("l")
        await pilot.pause()
        await pilot.pause()
        assert modal.workspace.show_line_numbers is False
        await pilot.press("plus")
        await pilot.pause()
        await pilot.pause()
        assert modal.workspace.density == 2
        await pilot.press("plus")
        await pilot.pause()
        await pilot.pause()
        assert modal.workspace.density == 2
        await pilot.press("minus")
        await pilot.pause()
        await pilot.pause()
        assert modal.workspace.density == 1

        (root / "mod.py").write_text(source + "def baz():\n    return 3\n", encoding="utf-8")
        await pilot.press("r")
        await pilot.pause()
        await pilot.pause()
        assert modal.workspace.active is not None
        assert modal.workspace.active.line_count == 9

        calls: list[tuple[Path, int]] = []

        def fake_launch(path: Path | str, line: int = 1) -> bool:
            calls.append((Path(path), line))
            return True

        monkeypatch.setattr(file_viewer_module, "launch_external", fake_launch)
        await pilot.press("o")
        await pilot.pause()
        await pilot.pause()
        assert calls and calls[0][0].name == "mod.py"
        assert "opened externally" in modal.status_text


def test_viewer_fold_helpers_quick_open_and_external_command(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    js = "function add(a, b) {\n  if (a) {\n    return a + b;\n  }\n  return b;\n}\n"
    folds = parse_fold_ranges(js, "javascript")
    assert [(fold.start_line, fold.end_line, fold.kind) for fold in folds] == [
        (1, 6, "function"),
        (2, 4, "if"),
    ]
    python_folds = parse_fold_ranges(
        "def a():\n    for i in range(3):\n        print(i)\n", "python"
    )
    assert [(fold.start_line, fold.end_line, fold.kind) for fold in python_folds] == [
        (1, 3, "function"),
        (2, 3, "for"),
    ]
    assert filter_project_files(["tests/app.py", "src/app.py", "README.md"], "app") == [
        "src/app.py",
        "tests/app.py",
    ]
    assert external_editor_command(
        "/tmp/a.py", 10, {"HAAARRR_EXTERNAL_EDITOR": "code --wait"}
    ) == ["code", "--wait", "-g", "/tmp/a.py:10:1"]
    assert external_editor_command("/tmp/a.py", 10, {"HAAARRR_EXTERNAL_EDITOR": "vim"}) == [
        "vim",
        "/tmp/a.py",
    ]
    monkeypatch.setattr("shutil.which", lambda name: None)
    assert external_editor_command("/tmp/a.py", 10, {}) is None


async def test_tui_thinking_streams_into_workflow_log_not_chat() -> None:
    class ThinkingProvider:
        name = "thinking"

        async def stream(self, req: ProviderRequest) -> AsyncGenerator[StreamEvent, None]:
            yield {"type": "thinking_delta", "text": "checking files"}
            yield {"type": "text_delta", "text": "done"}
            yield {
                "type": "message_done",
                "message": {"role": "assistant", "content": [{"type": "text", "text": "done"}]},
                "stop_reason": "end_turn",
                "usage": Usage(),
            }

    app = TuiApp(make_options(ThinkingProvider()))
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.pause()
        await submit(app, pilot, "think please")
        await wait_until(app, pilot, lambda: not app.busy and len(app.query(AssistantBlock)) == 1)
        assert app.query_one(AssistantBlock).reply_text == "done"
        assert app.query_one(AssistantBlock).thinking_text == ""
        thinking_blocks = list(app.workflow_log.query(ThinkingBlock))
        assert len(thinking_blocks) == 1
        assert thinking_blocks[0].thinking_text == "checking files"
        assert all(
            "checking files" not in getattr(child, "thinking_text", "")
            for child in app.transcript.children
        )


async def test_tui_text_around_a_tool_call_is_separated() -> None:
    first = tool_reply()
    assert first.message is not None
    first.message["content"].insert(0, {"type": "text", "text": "I will write it."})
    provider = FakeProvider([first, reply("Done.")])
    app = TuiApp(make_options(provider, tools=ToolRegistry([Writer()])))
    async with app.run_test() as pilot:
        await pilot.pause()
        await submit(app, pilot, "make a file")
        await wait_until(app, pilot, lambda: not app.busy and len(provider.requests) == 2)
        await wait_until(
            app, pilot, lambda: app.query_one(AssistantBlock).reply_text == "I will write it.\n\nDone."
        )


async def test_tui_shows_startup_notices() -> None:
    opts = make_options(FakeProvider([]))
    opts.notices = ["ignored in .env: PATH"]
    app = TuiApp(opts)
    async with app.run_test() as pilot:
        await wait_until(app, pilot, lambda: len(app.query(SystemBlock)) > 0)
        notice = app.query_one(SystemBlock)
        assert notice.system_text == "ignored in .env: PATH"
        assert notice.is_error is False
        assert app.query(WelcomePanel)


async def test_tui_usage_window_and_outline_have_one_heading() -> None:
    app = TuiApp(make_options(FakeProvider([])))
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.pause()
        await pilot.click("#usage-chip")
        await wait_until(app, pilot, lambda: isinstance(app.screen, UsageDetailModal))
        await pilot.pause()
        panel = app.screen.query_one(UsagePanel)
        assert not panel.render().plain.lstrip().startswith("Usage")  # type: ignore[union-attr]
        await pilot.press("escape")
        await pilot.click("#activity-chip")
        await wait_until(app, pilot, lambda: isinstance(app.screen, ActivityDetailModal))
        await pilot.pause()
        activity = app.screen.query_one(ActivityPanel)
        assert not activity.render().plain.lstrip().startswith("Activity")  # type: ignore[union-attr]


async def test_tui_reasoning_after_a_tool_call_gets_its_own_block() -> None:
    class ThinkingToolProvider(FakeProvider):
        async def stream(self, req: ProviderRequest) -> AsyncGenerator[StreamEvent, None]:
            yield {"type": "thinking_delta", "text": f"thought {len(self.requests)}"}
            async for event in super().stream(req):
                yield event

    provider = ThinkingToolProvider([tool_reply(), reply("Done.")])
    app = TuiApp(make_options(provider, tools=ToolRegistry([Writer()])))
    async with app.run_test() as pilot:
        await pilot.pause()
        await submit(app, pilot, "make a file")
        await wait_until(app, pilot, lambda: not app.busy and len(provider.requests) == 2)
        await wait_until(app, pilot, lambda: len(app.query(ThinkingBlock)) == 2)
        assert [b.thinking_text for b in app.query(ThinkingBlock)] == ["thought 0", "thought 1"]


def test_banner_monolith_art_dimensions_and_tiers() -> None:
    assert {tier: (len(lines[0]), len(lines)) for tier, lines in ART.items()} == {
        "hero": (56, 6),
        "default": (27, 3),
        "micro": (21, 3),
    }
    for lines in ART.values():
        assert len({len(line) for line in lines}) == 1
    assert tier_for_width(56) == "hero"
    assert tier_for_width(55) == "default"
    assert tier_for_width(27) == "default"
    assert tier_for_width(26) == "micro"
    assert tier_for_width(21) == "micro"
    assert tier_for_width(20) is None


def _wordmark_color(text: Text, offset: int) -> str:
    color = text.get_style_at_offset(Console(), offset).color
    assert color is not None
    return color.name


def test_banner_wordmark_colors_and_opacity() -> None:
    dark = palette_for("haaarrr-dark")
    hero = render_wordmark(dark, "hero")
    console = Console()
    assert len(hero.plain.splitlines()) == 6
    assert _wordmark_color(hero, 0) == dark.title_color
    assert hero.get_style_at_offset(console, 0).bold is True
    assert _wordmark_color(hero, 32) == dark.accent
    assert _wordmark_color(hero, 17) == dark.primary

    faded = render_wordmark(dark, "default", opacity=0.5)
    expected = blend_colors(dark.title_color, dark.background, 0.5)
    assert _wordmark_color(faded, 0) == expected
    assert blend_colors("#ffffff", "#000000", 0.0) == "#000000"
    assert blend_colors("#ffffff", "#000000", 1.0) == "#ffffff"


async def test_tui_welcome_wordmark_follows_theme_and_messages() -> None:
    app = TuiApp(make_options(FakeProvider([])))
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        welcome = app.query_one(WelcomePanel)
        assert welcome.wordmark_tier == "hero"
        assert welcome.art.splitlines()[1].strip().startswith("██║")

        await submit(app, pilot, "/theme light")
        await wait_until(app, pilot, lambda: app.theme == "haaarrr-light")
        await pilot.pause()
        light = palette_for("haaarrr-light")
        assert _wordmark_color(render_wordmark(light, "micro"), 0) == light.title_color
        assert app.query(WelcomePanel)  # slash and notice output do not hide the logo
        await app.transcript.add_block(UserBlock("hello"))
        assert not app.query(WelcomePanel)


async def test_tui_welcome_wordmark_resize_fallbacks() -> None:
    app = TuiApp(make_options(FakeProvider([])))
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        assert app.query_one(WelcomePanel).wordmark_tier == "hero"

        await pilot.resize_terminal(50, 30)
        await pilot.pause()
        assert app.query_one(WelcomePanel).wordmark_tier == "default"


async def test_tui_git_panel_and_viewer_line_markers() -> None:
    root = Path(temp_dir())
    subprocess.run(["git", "-C", str(root), "init", "-q", "-b", "main"], check=True)
    subprocess.run(
        ["git", "-C", str(root), "config", "user.email", "dev@example.com"],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(root), "config", "user.name", "Dev"], check=True
    )
    mod = root / "mod.py"
    mod.write_text("def a():\n    return 1\ndef b():\n    return 2\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(["git", "-C", str(root), "commit", "-qm", "initial"], check=True)
    mod.write_text(
        "def a():\n    return 1\ndef b():\n    return 2\ndef c():\n    return 3\n",
        encoding="utf-8",
    )
    (root / "wip.py").write_text("wip = True\n", encoding="utf-8")

    app = TuiApp(make_options(FakeProvider([]), cwd=str(root)))
    async with app.run_test(size=(120, 45)) as pilot:
        await pilot.pause()
        panel = app.query_one(GitPanel)
        assert panel.summary.available is True
        assert panel.summary.repo == root.name
        assert panel.summary.branch == "main"
        assert panel.summary.changed == 2
        assert f"repo: {root.name}" in panel.summary_text
        assert "branch: main" in panel.summary_text
        assert "2 changed" in panel.summary_text

        app.open_file("mod.py")
        await wait_until(app, pilot, lambda: isinstance(app.screen, FileViewerModal))
        await pilot.pause()
        await pilot.pause()
        modal = app.screen
        assert isinstance(modal, FileViewerModal)
        tab = modal.workspace.active
        assert tab is not None
        assert tab.git.added == {5, 6}
        assert "git +2 ~0 -0" in modal.status_text
        rows: dict[int, str] = {}
        for row in modal.query(CodeRow):
            rows[row.line_no] = str(getattr(row.render(), "plain", ""))
        assert rows[5].startswith("▎")
        assert rows[1].startswith(" ")

        mod.write_text(
            "def a():\n    return 1\ndef b():\n    return 2\ndef c():\n"
            "    return 3\ndef d():\n    return 4\n",
            encoding="utf-8",
        )
        await pilot.press("r")
        await pilot.pause()
        await pilot.pause()
        tab = modal.workspace.active
        assert tab is not None and tab.git.added == {5, 6, 7, 8}
        assert "git +4 ~0 -0" in modal.status_text

        (root / "wip2.py").write_text("more = True\n", encoding="utf-8")
        panel.refresh_git()
        assert panel.summary.changed == 3
        assert "3 changed" in panel.summary_text


async def test_tui_tree_long_lines_stay_single_row_and_click_aligned() -> None:
    root = Path(temp_dir())
    nested = root / "src" / "nested"
    nested.mkdir(parents=True)
    (nested / "feature_request_long_name.md").write_text("# feature\n", encoding="utf-8")
    (nested / "another_long_filename_here.py").write_text("x = 1\n", encoding="utf-8")
    (root / "README.md").write_text("# demo\n", encoding="utf-8")
    app = TuiApp(make_options(FakeProvider([]), cwd=str(root)))
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        panel = app.query_one(FilesPanel)
        lines = panel.tree_text.splitlines()
        feature_idx = next(
            i for i, line in enumerate(lines) if line.endswith("feature_request_long_name.md")
        )
        readme_idx = next(i for i, line in enumerate(lines) if line.endswith("README.md"))
        src_idx = next(i for i, line in enumerate(lines) if line.endswith("src/"))
        rendered = str(getattr(panel.render(), "plain", "")).splitlines()
        assert len(rendered) == len(lines)
        assert all(len(line) <= panel.content_region.width for line in rendered)
        top = panel.content_region.y - panel.region.y

        await pilot.click(FilesPanel, offset=Offset(2, top + feature_idx))
        await wait_until(app, pilot, lambda: isinstance(app.screen, FileViewerModal))
        modal = app.screen
        assert isinstance(modal, FileViewerModal)
        assert modal.path == "src/nested/feature_request_long_name.md"
        await pilot.press("escape")
        await wait_until(app, pilot, lambda: not isinstance(app.screen, FileViewerModal))

        await pilot.click(FilesPanel, offset=Offset(2, top + readme_idx))
        await wait_until(app, pilot, lambda: isinstance(app.screen, FileViewerModal))
        modal = app.screen
        assert isinstance(modal, FileViewerModal) and modal.path == "README.md"
        await pilot.press("escape")
        await wait_until(app, pilot, lambda: not isinstance(app.screen, FileViewerModal))

        await pilot.click(FilesPanel, offset=Offset(2, top + src_idx))
        await pilot.pause()
        assert "src" in panel.collapsed
