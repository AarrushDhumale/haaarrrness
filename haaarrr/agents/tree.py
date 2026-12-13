"""tree.py: a live registry of which agents exist and what they are doing.   [YOU: 9.3]"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Status = Literal["running", "done", "failed"]


@dataclass
class AgentNode:
    id: int
    parent_id: int | None
    name: str
    role: str
    tier: str
    status: Status = "running"
    cost_usd: float = 0.0


@dataclass
class AgentTree:
    nodes: list[AgentNode] = field(default_factory=list)

    # TODO(9.3a): Register an agent and return its id.
    # HINT: id = len(self.nodes) + 1 (ids start at 1 and never get reused). Append and return it.
    def add(self, name: str, role: str, tier: str, parent_id: int | None = None) -> int:
        raise NotImplementedError("TODO(9.3a): AgentTree.add")

    def get(self, node_id: int) -> AgentNode:
        for n in self.nodes:
            if n.id == node_id:
                return n
        raise KeyError(node_id)

    def roots(self) -> list[AgentNode]:
        return [n for n in self.nodes if n.parent_id is None]

    def children_of(self, node_id: int) -> list[AgentNode]:
        return [n for n in self.nodes if n.parent_id == node_id]

    # TODO(9.3b): Total spend of a node INCLUDING all descendants (or the whole tree when node_id is None).
    # HINT: recursion: own cost_usd + sum over children_of. None -> sum over roots().
    def total_cost(self, node_id: int | None = None) -> float:
        raise NotImplementedError("TODO(9.3b): AgentTree.total_cost")
