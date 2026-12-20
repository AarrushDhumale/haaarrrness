"""TUI package entry point."""

from __future__ import annotations

from haaarrr.ui.repl import ReplOptions
from haaarrr.ui.tui.app import TuiApp


async def run_tui(opts: ReplOptions) -> None:
    await TuiApp(opts).run_async()


__all__ = ["TuiApp", "run_tui", "ReplOptions"]
