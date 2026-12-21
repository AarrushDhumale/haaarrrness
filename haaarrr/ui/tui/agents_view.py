"""agents_view.py: interactive, diagrammatic agent/subagent tree for the TUI."""

from __future__ import annotations

from dataclasses import dataclass

from rich.text import Text
from textual import events, on
from textual.containers import Horizontal, VerticalScroll
from textual.message import Message
from textual.widgets import Static

from haaarrr.agents.tree import AgentNode
from haaarrr.ui.tui.controller import TuiController
from haaarrr.ui.tui.theme import widget_palette


@dataclass
class DisplayAgent:
    id: int
    parent_id: int | None
    name: str
    role: str
    tier: str
    status: str
    cost_usd: float
    task: str


def build_agent_nodes(
    controller: TuiController,
) -> tuple[dict[int, DisplayAgent], list[tuple[int, str]]]:
    main_task = controller.last_prompt or "Main agent coordinates tools and subagents."
    main_status = "busy" if controller.busy else "idle"
    main_cost = controller.total_usage.cost_usd or 0.0
    nodes: dict[int, DisplayAgent] = {
        0: DisplayAgent(
            id=0,
            parent_id=None,
            name="main",
            role="agent",
            tier="",
            status=main_status,
            cost_usd=main_cost,
            task=main_task,
        )
    }
    order: list[tuple[int, str]] = [(0, "")]
    tree = controller.opts.agent_tree
    if tree is None:
        return nodes, order

    def add_node(node: AgentNode, prefix: str, is_last: bool) -> None:
        nodes[node.id] = DisplayAgent(
            id=node.id,
            parent_id=node.parent_id,
            name=node.name,
            role=node.role,
            tier=node.tier,
            status=node.status,
            cost_usd=node.cost_usd,
            task=node.task or node.name,
        )
        connector = "└──▶ " if is_last else "├──▶ "
        order.append((node.id, prefix + connector))
        child_prefix = prefix + ("    " if is_last else "│   ")
        children = tree.children_of(node.id)
        for index, child in enumerate(children):
            add_node(child, child_prefix, index == len(children) - 1)

    roots = tree.roots()
    for index, root in enumerate(roots):
        add_node(root, "", index == len(roots) - 1)
    return nodes, order


class AgentCard(Static):
    class Selected(Message):
        def __init__(self, node_id: int) -> None:
            self.node_id = node_id
            super().__init__()

    class Hovered(Message):
        def __init__(self, node_id: int, entered: bool) -> None:
            self.node_id = node_id
            self.entered = entered
            super().__init__()

    def __init__(self, node: DisplayAgent, *, selected: bool = False) -> None:
        self.node_id = node.id
        self.node = node
        classes = f"agent-card status-{node.status}"
        if selected:
            classes += " selected"
        super().__init__(self._build(), classes=classes, id=f"agent-card-{node.id}")

    def _build(self) -> Text:
        palette = widget_palette(self)
        node = self.node
        status_color = {
            "running": palette.warning,
            "busy": palette.warning,
            "done": palette.success,
            "idle": palette.muted,
            "failed": palette.error,
        }.get(node.status, palette.text)
        icon = {
            "running": "●",
            "busy": "◉",
            "done": "✓",
            "idle": "○",
            "failed": "✗",
        }.get(node.status, "•")
        out = Text()
        out.append(f"{icon} ", style=f"bold {status_color}")
        out.append(node.name, style=f"bold {palette.primary}")
        out.append("\n")
        meta = f"[{node.role}]" if not node.tier else f"[{node.role} · {node.tier}]"
        out.append(meta, style=f"dim {palette.muted}")
        out.append("  ")
        out.append(f"{node.status}", style=f"bold {status_color}")
        out.append(f"  ${node.cost_usd:.4f}", style=f"dim {palette.muted}")
        return out

    def on_click(self, event: events.Click) -> None:
        if event.button == 1:
            event.stop()
            self.post_message(self.Selected(self.node_id))

    def on_enter(self, event: events.Enter) -> None:
        event.stop()
        self.post_message(self.Hovered(self.node_id, True))

    def on_leave(self, event: events.Leave) -> None:
        event.stop()
        self.post_message(self.Hovered(self.node_id, False))

    def refresh_theme(self) -> None:
        self.update(self._build())


class AgentDiagram(VerticalScroll):
    """Boxed, connected agent/subagent diagram with selectable/hoverable cards."""

    def __init__(
        self,
        controller: TuiController,
        *,
        id: str = "agent-diagram",
    ) -> None:
        self.controller = controller
        self.nodes: dict[int, DisplayAgent] = {}
        self.selected_id: int | None = None
        self._snapshot: tuple[object, ...] | None = None
        super().__init__(id=id, classes="agent-diagram")

    async def rebuild(self) -> None:
        nodes, order = build_agent_nodes(self.controller)
        self.nodes = nodes
        if self.selected_id not in nodes:
            self.selected_id = order[0][0] if order else None
        snapshot = tuple(
            (
                node_id,
                prefix,
                nodes[node_id].name,
                nodes[node_id].role,
                nodes[node_id].tier,
                nodes[node_id].status,
                nodes[node_id].cost_usd,
                nodes[node_id].task,
            )
            for node_id, prefix in order
        )
        if snapshot == self._snapshot:
            return
        self._snapshot = snapshot
        palette = widget_palette(self)
        await self.remove_children()
        rows: list[Horizontal] = []
        for node_id, prefix in order:
            connector_text = prefix if prefix else "◆ "
            style = f"dim {palette.muted}" if prefix else f"bold {palette.accent}"
            connector = Static(
                Text(connector_text, style=style),
                classes="agent-connector",
            )
            card = AgentCard(nodes[node_id], selected=node_id == self.selected_id)
            rows.append(Horizontal(connector, card, classes="agent-row"))
        if not rows:
            rows.append(
                Horizontal(
                    Static(
                        Text("No agents yet", style=f"dim {palette.muted}"),
                        classes="agent-empty",
                    ),
                    classes="agent-row",
                )
            )
        await self.mount_all(rows)

    @on(AgentCard.Selected)
    def handle_card_selected(self, event: AgentCard.Selected) -> None:
        self.select(event.node_id)

    def select(self, node_id: int) -> None:
        if node_id not in self.nodes:
            return
        self.selected_id = node_id
        for card in self.query(AgentCard):
            card.set_class(card.node_id == node_id, "selected")

    def node(self, node_id: int | None) -> DisplayAgent | None:
        if node_id is None:
            return None
        return self.nodes.get(node_id)
