from __future__ import annotations

from rich.console import Console

from haaarrr.agents.tree import AgentTree
from haaarrr.ui.flow import agent_tree, flow_lines


def test_6_4a_horizontal() -> None:
    assert flow_lines(["a", "b", "c"]) == ["[ a ] ──▶ [ b ] ──▶ [ c ]"]
    assert flow_lines(["a", "b"], active=1) == ["[ a ] ──▶ [ ● b ]"]
    assert flow_lines([]) == []


def test_6_4a_vertical_when_narrow() -> None:
    assert flow_lines(["alpha", "beta"], width=10) == ["[ alpha ]", "  │", "  ▼", "[ beta ]"]
    assert flow_lines(["alpha", "beta"], active=0, width=10)[0] == "[ ● alpha ]"


def render(tree: object) -> str:
    c = Console(record=True, width=100)
    c.print(tree)
    return c.export_text()


def test_6_4b_agent_tree() -> None:
    t = AgentTree()
    root = t.add("main", "lead", "remote")
    kid = t.add("find files", "explorer", "local", root)
    t.get(kid).status = "done"
    t.get(kid).cost_usd = 0.0123
    out = render(agent_tree(t))
    assert "main [lead, remote] running $0.0000" in out
    assert "find files [explorer, local] done $0.0123" in out
    assert out.index("main") < out.index("find files")


def test_6_4b_empty() -> None:
    assert "no agents yet" in render(agent_tree(AgentTree()))
