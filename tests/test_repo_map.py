from __future__ import annotations

from pathlib import Path

import pytest

from haaarrr.repo_map import RepoMapTool, SymbolSearchTool, build_repo_map
from haaarrr.tools.tool import ToolContext, ToolError
from tests.helpers import temp_dir


def make_project() -> str:
    d = Path(temp_dir())
    (d / "pkg").mkdir()
    (d / "pkg" / "app.py").write_text(
        "\n".join(
            [
                "CONSTANT = 1",
                "",
                "class Greeter:",
                "    def hello(self, name):",
                "        return name",
                "",
                "async def fetch(url):",
                "    return url",
            ]
        ),
        encoding="utf-8",
    )
    (d / "pkg" / "web.ts").write_text(
        "\n".join(
            [
                "export function render(): void {}",
                "export class Page {}",
                "export interface Props { title: string }",
                "export type Id = string;",
                "export const handler = (x: number) => x + 1;",
            ]
        ),
        encoding="utf-8",
    )
    (d / "node_modules" / "pkg").mkdir(parents=True)
    (d / "node_modules" / "pkg" / "ignored.py").write_text("def ignored(): pass\n", encoding="utf-8")
    return str(d)


def test_build_repo_map_python_and_typescript_symbols() -> None:
    root = make_project()
    repo_map = build_repo_map(root)
    names = {(s.path, s.kind, s.name) for s in repo_map.symbols}
    assert ("pkg/app.py", "constant", "CONSTANT") in names
    assert ("pkg/app.py", "class", "Greeter") in names
    assert ("pkg/app.py", "method", "Greeter.hello") in names
    assert ("pkg/app.py", "function", "fetch") in names
    assert ("pkg/web.ts", "function", "render") in names
    assert ("pkg/web.ts", "class", "Page") in names
    assert ("pkg/web.ts", "interface", "Props") in names
    assert ("pkg/web.ts", "type", "Id") in names
    assert ("pkg/web.ts", "function", "handler") in names
    assert all("ignored" not in s.name for s in repo_map.symbols)
    rendered = repo_map.render()
    assert "pkg/app.py" in rendered and "[method] Greeter.hello" in rendered
    assert "3: [class] Greeter" in rendered


def test_search_repo_map_and_tools() -> None:
    root = make_project()
    repo_map = build_repo_map(root)
    assert [s.name for s in repo_map.search("hello")] == ["Greeter.hello"]
    assert [s.name for s in repo_map.search("re", kind="class")] == ["Greeter"]
    assert repo_map.search("nope") == []

    import asyncio

    async def run() -> None:
        ctx = ToolContext(cwd=root)
        out = await RepoMapTool().execute({}, ctx)
        assert "pkg/app.py" in out and "Greeter.hello" in out
        out2 = await SymbolSearchTool().execute({"query": "render"}, ctx)
        assert out2 == "pkg/web.ts:1: [function] render"
        assert await SymbolSearchTool().execute({"query": "zzz"}, ctx) == "No matching symbols found."
        with pytest.raises(ToolError):
            await RepoMapTool().execute({"path": "../outside"}, ctx)

    asyncio.run(run())
