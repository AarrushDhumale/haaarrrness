"""flow.py: draw workflows and agent trees in the terminal.   [YOU: 6.4]

Two pure functions do the layout (easy to test), and thin `rich` wrappers
(given) paint them. Layout first, color second.

READ: rich.readthedocs.io: "Tree", "Panel", "Text".
"""

from __future__ import annotations

from rich.console import Console, RenderableType
from rich.panel import Panel
from rich.text import Text
from rich.tree import Tree

from haaarrr.agents.tree import AgentTree


# TODO(6.4a): Lay out a workflow as text boxes joined by arrows.
# HINT: Each step becomes "[ name ]". The active step (index `active`, None = no highlight)
#       gets a leading "● " inside the box: "[ ● name ]". Others: "[ name ]".
# HINT: HORIZONTAL if it fits: boxes joined by " ──▶ " on one line; return that single line in a list,
#       provided len(line) <= width.
# HINT: Otherwise VERTICAL: one box per line, and between boxes a line "  │" and a line "  ▼".
#       Return the lines. No steps -> [].
# TEST: pytest -k "6_4a"
def flow_lines(steps: list[str], active: int | None = None, width: int = 80) -> list[str]:
    raise NotImplementedError("TODO(6.4a): flow_lines")


# TODO(6.4b): Convert an AgentTree into a rich Tree.
# HINT: Label each node f"{node.name} [{node.role}, {node.tier}] {node.status} ${node.cost_usd:.4f}".
# HINT: Build recursively: for each root in tree.roots(), t = Tree(label); then for child in
#       tree.children_of(node.id): add it with parent.add(label) and recurse.
# GOTCHA: wrap labels in rich.text.Text(label). A plain str is parsed as markup, and "[lead, remote]" looks like a style tag.
# HINT: If tree has several roots, return a Tree("agents") holding them; with one root return that root's Tree.
#       No nodes -> Tree("no agents yet").
def agent_tree(tree: AgentTree) -> Tree:
    raise NotImplementedError("TODO(6.4b): agent_tree")


def render_workflow(name: str, steps: list[str], active: int | None = None, width: int = 80) -> RenderableType:
    """A titled panel around flow_lines. [GIVEN]"""
    body = Text("\n".join(flow_lines(steps, active, width - 4)))
    return Panel(body, title=f"workflow: {name}", border_style="cyan", width=width)


def print_flow(console: Console, name: str, steps: list[str], active: int | None = None) -> None:
    console.print(render_workflow(name, steps, active, min(console.width, 100)))
