"""index.py: the default tool set.   [GIVEN]"""

from __future__ import annotations

from haaarrr.tools.bash import bash_tool
from haaarrr.tools.edit_file import edit_file_tool
from haaarrr.tools.grep import grep_tool
from haaarrr.tools.list_files import list_files_tool
from haaarrr.repo_map import repo_map_tool, symbol_search_tool
from haaarrr.tools.read_file import read_file_tool
from haaarrr.tools.tool import Tool, ToolRegistry
from haaarrr.tools.write_file import write_file_tool

default_tools: list[Tool] = [
    read_file_tool,
    list_files_tool,
    grep_tool,
    repo_map_tool,
    symbol_search_tool,
    write_file_tool,
    edit_file_tool,
    bash_tool,
]


def default_registry() -> ToolRegistry:
    return ToolRegistry(default_tools)
