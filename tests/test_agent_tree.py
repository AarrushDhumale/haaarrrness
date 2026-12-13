from __future__ import annotations

from haaarrr.agents.tree import AgentTree


def test_9_3a_add_ids() -> None:
    t = AgentTree()
    a = t.add("a", "lead", "remote")
    b = t.add("b", "explorer", "local", a)
    assert (a, b) == (1, 2)
    assert t.get(b).parent_id == a and t.get(b).status == "running"
    assert [n.id for n in t.children_of(a)] == [b]


def test_9_3b_total_cost() -> None:
    t = AgentTree()
    a = t.add("a", "lead", "remote")
    b = t.add("b", "x", "local", a)
    c = t.add("c", "x", "local", b)
    t.get(a).cost_usd, t.get(b).cost_usd, t.get(c).cost_usd = 1.0, 0.5, 0.25
    assert t.total_cost(c) == 0.25
    assert t.total_cost(b) == 0.75
    assert t.total_cost(a) == 1.75
    assert t.total_cost() == 1.75
