"""file_viewer.py: tabbed, foldable code/Markdown viewer modal and quick-open picker."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from rich.markdown import Markdown as RichMarkdown
from rich.text import Text
from textual import events, on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, ScrollableContainer, Vertical, VerticalScroll
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Input, OptionList, Select, Static
from textual.widgets.option_list import Option

from haaarrr.ui.tui.banner import blend_colors
from haaarrr.ui.tui.theme import widget_palette
from haaarrr.ui.tui.viewer import (
    MAX_VIEWER_LINES,
    TabState,
    ViewerWorkspace,
    collect_project_files,
    ensure_highlighted,
    ensure_line_visible,
    filter_project_files,
    fold_start_map,
    launch_external,
    search_tab_lines,
    tab_display_label,
    visible_line_numbers,
)

DENSITY_NAMES = {0: "compact", 1: "normal", 2: "comfortable"}


class CodeRow(Static):
    class FoldToggled(Message):
        def __init__(self, line_no: int) -> None:
            self.line_no = line_no
            super().__init__()

    def __init__(
        self,
        line_no: int,
        renderable: Text,
        *,
        fold_line: int | None,
        click_gutter_width: int,
    ) -> None:
        self.line_no = line_no
        self.fold_line = fold_line
        self.click_gutter_width = click_gutter_width
        super().__init__(renderable, classes="code-row")

    def on_click(self, event: events.Click) -> None:
        if event.button != 1 or self.fold_line is None:
            return
        if event.x < self.click_gutter_width:
            event.stop()
            self.post_message(self.FoldToggled(self.fold_line))


class CodeView(ScrollableContainer):
    def __init__(
        self,
        tab: TabState,
        *,
        show_line_numbers: bool,
        wrap: bool,
        density: int,
        id: str = "viewer-code",
    ) -> None:
        self.tab = tab
        self.show_line_numbers = show_line_numbers
        self.wrap = wrap
        density_name = DENSITY_NAMES.get(density, "normal")
        classes = f"code-view density-{density_name}"
        if wrap:
            classes += " wrap-on"
        super().__init__(id=id, classes=classes)

    def compose(self) -> ComposeResult:
        palette = widget_palette(self)
        visible = visible_line_numbers(self.tab)
        folds = fold_start_map(self.tab)
        max_line = max(visible) if visible else 1
        number_width = max(2, len(str(max_line)))
        current_match_line = None
        if (
            self.tab.search_matches
            and 0 <= self.tab.current_match < len(self.tab.search_matches)
        ):
            current_match_line = self.tab.search_matches[self.tab.current_match]
        matched_lines = set(self.tab.search_matches)

        for line_no in visible:
            fold = folds.get(line_no)
            marker = " "
            if fold is not None:
                marker = "▸" if line_no in self.tab.collapsed else "▾"
            if self.show_line_numbers:
                gutter = f" {marker} {line_no:>{number_width}} │ "
            else:
                gutter = f" {marker} │ "
            git_kind = self.tab.git.marker_for(line_no)
            if git_kind == "added":
                git_marker = "▎"
                git_style = f"bold {palette.success}"
            elif git_kind == "modified":
                git_marker = "▎"
                git_style = f"bold {palette.primary}"
            elif git_kind == "deleted":
                git_marker = "▾"
                git_style = f"bold {palette.error}"
            else:
                git_marker = " "
                git_style = f"dim {palette.muted}"
            out = Text()
            out.append(git_marker, style=git_style)
            if fold is not None:
                out.append(marker, style=f"bold {palette.accent}")
            else:
                out.append(" ")
            if self.show_line_numbers:
                out.append(f" {line_no:>{number_width}}", style=f"dim {palette.muted}")
            out.append(" │ ", style=f"dim {palette.muted}")
            highlighted = self.tab.highlighted
            if highlighted is not None and 1 <= line_no <= len(highlighted):
                code_text = highlighted[line_no - 1].copy()
            else:
                code_text = Text(
                    self.tab.lines[line_no - 1] if line_no <= len(self.tab.lines) else ""
                )
            if git_kind == "added":
                tint = blend_colors(palette.success, palette.background, 0.12)
                code_text.stylize(f"on {tint}")
            elif git_kind == "modified":
                tint = blend_colors(palette.primary, palette.background, 0.12)
                code_text.stylize(f"on {tint}")
            if line_no == current_match_line:
                code_text.stylize(f"on {palette.selected_bg}")
            elif line_no in matched_lines:
                code_text.stylize(f"on {palette.panel}")
            out.append(code_text)
            if fold is not None and line_no in self.tab.collapsed:
                hidden_count = fold.end_line - fold.start_line
                out.append(
                    f"  ⋯ {hidden_count} lines",
                    style=f"dim italic {palette.muted}",
                )
            yield CodeRow(
                line_no,
                out,
                fold_line=line_no if fold is not None else None,
                click_gutter_width=len(gutter),
            )
        if self.tab.line_count > MAX_VIEWER_LINES:
            yield Static(
                Text(
                    f"… viewer shows the first {MAX_VIEWER_LINES:,} lines "
                    f"({self.tab.line_count:,} total; open externally for the rest)",
                    style=f"dim italic {palette.muted}",
                ),
                classes="code-row",
            )

    def goto_line(self, line_no: int) -> None:
        for row in self.query(CodeRow):
            if row.line_no == line_no:
                row.scroll_visible(animate=False)
                return


class TabChip(Static):
    class Selected(Message):
        def __init__(self, index: int) -> None:
            self.index = index
            super().__init__()

    def __init__(self, index: int, label: str, active: bool) -> None:
        self.tab_index = index
        classes = "viewer-tab active" if active else "viewer-tab"
        super().__init__(Text(label), classes=classes, id=f"viewer-tab-{index}")

    def on_click(self, event: events.Click) -> None:
        if event.button == 1:
            event.stop()
            self.post_message(self.Selected(self.tab_index))


class TabClose(Static):
    class Closed(Message):
        def __init__(self, index: int) -> None:
            self.index = index
            super().__init__()

    def __init__(self, index: int) -> None:
        self.tab_index = index
        super().__init__(
            Text("×"),
            classes="viewer-tab-close",
            id=f"viewer-tab-close-{index}",
        )

    def on_click(self, event: events.Click) -> None:
        if event.button == 1:
            event.stop()
            self.post_message(self.Closed(self.tab_index))


class QuickOpenModal(ModalScreen[str | None]):
    BINDINGS = [Binding("escape", "cancel", "Cancel", show=False)]

    def __init__(self, root: Path | str, paths: list[str] | None = None) -> None:
        super().__init__()
        self.root = Path(root)
        self.paths = list(paths) if paths is not None else collect_project_files(root)
        self._by_id: dict[str, str] = {}
        self._filtered: list[str] = []

    def compose(self) -> ComposeResult:
        with Vertical(id="quick-open-dialog"):
            yield Static(Text("Quick Open"), id="quick-open-title")
            yield Input(
                placeholder="Type a file name to open in a new tab…",
                id="quick-open-input",
            )
            yield OptionList(id="quick-open-list")

    def on_mount(self) -> None:
        self.call_after_refresh(self._prepare)

    def _prepare(self) -> None:
        self._update_options("")
        self.query_one("#quick-open-input", Input).focus()

    def _update_options(self, query: str) -> None:
        self._filtered = filter_project_files(self.paths, query)
        self._by_id = {
            f"file-{index}": path for index, path in enumerate(self._filtered)
        }
        option_list = self.query_one("#quick-open-list", OptionList)
        option_list.clear_options()
        if self._filtered:
            option_list.add_options(
                [Option(path, id=f"file-{index}") for index, path in enumerate(self._filtered)]
            )
        else:
            option_list.add_options([Option("No matching files", id="none")])

    @on(Input.Changed, "#quick-open-input")
    def handle_query_changed(self, event: Input.Changed) -> None:
        self._update_options(event.value)

    @on(Input.Submitted, "#quick-open-input")
    def handle_submit(self, event: Input.Submitted) -> None:
        event.stop()
        if self._filtered:
            self.dismiss(self._filtered[0])

    @on(OptionList.OptionSelected)
    def handle_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        option_id = event.option.id or ""
        self.dismiss(self._by_id.get(option_id))

    def on_key(self, event: events.Key) -> None:
        if event.key == "down":
            option_list = self.query_one("#quick-open-list", OptionList)
            if option_list.option_count and self._filtered:
                event.stop()
                event.prevent_default()
                if option_list.highlighted is None:
                    option_list.highlighted = 0
                option_list.focus()

    def action_cancel(self) -> None:
        self.dismiss(None)


class FileViewerModal(ModalScreen[None]):
    BINDINGS = [
        Binding("escape", "close_or_cancel", "Close", show=False),
        Binding("q", "close_viewer", "Close", show=False),
        Binding("w", "toggle_wrap", "Wrap"),
        Binding("plus,equals_sign", "density_up", "Zoom +", show=False),
        Binding("minus", "density_down", "Zoom -", show=False),
        Binding("l", "toggle_line_numbers", "Lines", show=False),
        Binding("ctrl+p", "quick_open", "Open file"),
        Binding("ctrl+w", "close_tab", "Close tab", show=False),
        Binding("x", "close_tab", "Close tab", show=False),
        Binding("right_square_bracket", "next_tab", "Next tab", show=False),
        Binding("left_square_bracket", "prev_tab", "Prev tab", show=False),
        Binding("o", "open_external", "External"),
        Binding("r", "reload", "Reload", show=False),
        Binding("ctrl+f", "find", "Find", show=False),
        Binding("ctrl+g", "go_to_line", "Go to line", show=False),
        Binding("n", "next_match", "Next match", show=False),
        Binding("shift+n", "prev_match", "Prev match", show=False),
        Binding("pageup", "viewer_page_up", "Page up", show=False),
        Binding("pagedown", "viewer_page_down", "Page down", show=False),
    ]

    def __init__(
        self,
        workspace: ViewerWorkspace | Path | str,
        path: str | None = None,
    ) -> None:
        super().__init__()
        if isinstance(workspace, (str, Path)):
            self.workspace = ViewerWorkspace(Path(workspace))
        else:
            self.workspace = workspace
        if path is not None:
            self.workspace.open(path, dark=self._is_dark())
        self._updating_outline = False
        self._setting_input = False
        self._input_mode: str | None = None
        self._notice: str | None = None
        self.status_text = ""
        self.meta_text = ""

    @property
    def path(self) -> str:
        tab = self.workspace.active
        return tab.path if tab is not None else ""

    def _is_dark(self) -> bool:
        return bool(widget_palette(self).dark)

    def compose(self) -> ComposeResult:
        with Vertical(id="file-dialog"):
            yield Horizontal(id="viewer-tabs")
            with Horizontal(id="viewer-toolbar"):
                yield Select(
                    [("No symbols", "none")],
                    prompt="Jump to symbol",
                    id="viewer-outline",
                    compact=True,
                    allow_blank=True,
                )
                yield Static("", id="viewer-meta")
            yield Static("", id="viewer-status")
            with Horizontal(id="viewer-input-row"):
                yield Static("Find", id="viewer-input-label")
                yield Input(
                    placeholder="Search in file…",
                    id="viewer-input",
                    compact=True,
                )
            yield Vertical(id="viewer-body")
            yield Static(
                Text(
                    "Esc close · Ctrl+P open · Ctrl+W close tab · Ctrl+F find · Ctrl+G line · "
                    "n/N match · w wrap · +/- zoom · l lines · o external · r reload"
                ),
                id="file-hint",
            )

    async def on_mount(self) -> None:
        await self._refresh_all(restore_scroll=False)

    async def _refresh_all(self, *, restore_scroll: bool = True, goto_line: int | None = None) -> None:
        tab = self.workspace.active
        if tab is not None:
            ensure_highlighted(tab, dark=self._is_dark())
        await self._refresh_tabs()
        self._refresh_outline()
        self._refresh_meta_and_status()
        self._sync_input_bar()
        await self._render_active_body(
            restore_scroll=restore_scroll,
            goto_line=goto_line,
        )

    async def _refresh_tabs(self) -> None:
        container = self.query_one("#viewer-tabs", Horizontal)
        await container.remove_children()
        widgets: list[Any] = []
        for index in range(len(self.workspace.tabs)):
            active = index == self.workspace.active_index
            widgets.append(
                TabChip(index, tab_display_label(self.workspace, index), active)
            )
            widgets.append(TabClose(index))
        if not widgets:
            palette = widget_palette(self)
            widgets.append(
                Static(
                    Text("No files open", style=f"dim {palette.muted}"),
                    classes="viewer-tab-empty",
                )
            )
        await container.mount_all(widgets)

    def _refresh_outline(self) -> None:
        tab = self.workspace.active
        select = self.query_one("#viewer-outline", Select)
        self._updating_outline = True
        try:
            if tab is None or tab.kind != "code" or not tab.outline:
                select.set_options([("No symbols", "none")])
                select.disabled = True
            else:
                select.disabled = False
                options = [
                    (
                        f"{item.kind} · line {item.line} · {item.label}",
                        str(item.line),
                    )
                    for item in tab.outline
                ]
                select.set_options(options)
        finally:
            self._updating_outline = False

    def _refresh_meta_and_status(self) -> None:
        palette = widget_palette(self)
        tab = self.workspace.active
        density_name = DENSITY_NAMES.get(self.workspace.density, "normal")
        self.meta_text = (
            f"wrap: {'on' if self.workspace.wrap else 'off'}  ·  "
            f"zoom: {density_name}  ·  "
            f"lines: {'on' if self.workspace.show_line_numbers else 'off'}"
        )
        self.query_one("#viewer-meta", Static).update(
            Text(self.meta_text, style=f"dim {palette.muted}")
        )
        if tab is None:
            self.status_text = "No files open."
        else:
            parts = [tab.path, tab.language, f"{tab.line_count:,} lines"]
            if tab.truncated:
                parts.append("truncated")
            if tab.kind == "code":
                parts.append(f"{len(tab.fold_ranges)} folds")
                if tab.git.has_changes:
                    parts.append(f"git {tab.git.counts_text()}")
            if tab.search_query:
                if tab.search_matches and 0 <= tab.current_match < len(tab.search_matches):
                    parts.append(
                        f"match {tab.current_match + 1}/{len(tab.search_matches)}"
                    )
                else:
                    parts.append("0 matches")
            if tab.error:
                parts.append(tab.error)
            if self._notice:
                parts.append(self._notice)
            self.status_text = "  ·  ".join(parts)
        self.query_one("#viewer-status", Static).update(
            Text(self.status_text, style=palette.text)
        )

    def _sync_input_bar(self) -> None:
        row = self.query_one("#viewer-input-row", Horizontal)
        row.display = self._input_mode is not None
        if self._input_mode is None:
            return
        tab = self.workspace.active
        label = self.query_one("#viewer-input-label", Static)
        input_widget = self.query_one("#viewer-input", Input)
        self._setting_input = True
        try:
            if self._input_mode == "find":
                label.update(Text("Find"))
                input_widget.placeholder = "Search in file…"
                input_widget.value = tab.search_query if tab is not None else ""
            else:
                label.update(Text("Go to line"))
                input_widget.placeholder = "Line number…"
                input_widget.value = ""
        finally:
            self._setting_input = False

    def _current_scroll_y(self) -> float:
        body = self.query_one("#viewer-body", Vertical)
        children = list(body.children)
        if not children:
            return 0.0
        child = children[0]
        scroll_y = getattr(child, "scroll_y", None)
        return float(scroll_y) if isinstance(scroll_y, (int, float)) else 0.0

    def _capture_scroll(self) -> None:
        tab = self.workspace.active
        if tab is not None:
            tab.scroll_y = self._current_scroll_y()

    async def _render_active_body(
        self,
        *,
        restore_scroll: bool = True,
        goto_line: int | None = None,
    ) -> None:
        body = self.query_one("#viewer-body", Vertical)
        tab = self.workspace.active
        restore_y = (
            tab.scroll_y
            if restore_scroll and goto_line is None and tab is not None
            else 0.0
        )
        await body.remove_children()
        if tab is None:
            await body.mount(Static(Text("No files open."), id="viewer-message"))
            return
        if tab.kind == "markdown":
            container = VerticalScroll(id="viewer-markdown")
            await body.mount(container)
            await container.mount(
                Static(RichMarkdown(tab.text), id="viewer-markdown-body")
            )
            if restore_y:
                self.call_after_refresh(
                    lambda: container.scroll_to(y=restore_y, animate=False)
                )
            self.set_focus(container)
            return
        if tab.kind in ("binary", "error"):
            palette = widget_palette(self)
            await body.mount(
                Static(
                    Text(tab.text, style=f"bold {palette.warning}"),
                    id="viewer-message",
                )
            )
            return
        view = CodeView(
            tab,
            show_line_numbers=self.workspace.show_line_numbers,
            wrap=self.workspace.wrap,
            density=self.workspace.density,
        )
        await body.mount(view)
        if restore_y:
            self.call_after_refresh(lambda: view.scroll_to(y=restore_y, animate=False))
        if goto_line is not None:
            self.call_after_refresh(lambda: view.goto_line(goto_line))
        self.set_focus(view)

    def _hide_input(self) -> None:
        self._input_mode = None
        self._sync_input_bar()
        self._capture_focus_after_input()

    def _capture_focus_after_input(self) -> None:
        body = self.query_one("#viewer-body", Vertical)
        children = list(body.children)
        if children:
            self.set_focus(children[0])
        else:
            self.set_focus(None)

    def _show_input(self, mode: str) -> None:
        self._notice = None
        self._input_mode = mode
        self._sync_input_bar()
        self.query_one("#viewer-input", Input).focus()

    async def action_find(self) -> None:
        self._show_input("find")

    async def action_go_to_line(self) -> None:
        self._show_input("goto")

    @on(Input.Changed, "#viewer-input")
    async def handle_viewer_input_changed(self, event: Input.Changed) -> None:
        if self._setting_input or self._input_mode != "find":
            return
        await self._apply_search(event.value, jump=True)

    @on(Input.Submitted, "#viewer-input")
    async def handle_viewer_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        tab = self.workspace.active
        if self._input_mode == "find":
            if tab is not None and tab.search_matches:
                await self._cycle_match(1)
            return
        if self._input_mode == "goto":
            raw = event.value.strip()
            self._hide_input()
            if raw.isdigit() and tab is not None:
                await self.jump_to_line(max(1, min(int(raw), max(1, tab.line_count))))

    async def _apply_search(self, query: str, *, jump: bool) -> None:
        tab = self.workspace.active
        if tab is None:
            return
        tab.search_query = query
        tab.search_matches = search_tab_lines(tab, query)
        tab.current_match = 0 if tab.search_matches else -1
        if not tab.search_matches:
            self._refresh_meta_and_status()
            self._capture_scroll()
            await self._render_active_body(restore_scroll=True)
            return
        target = tab.search_matches[tab.current_match]
        ensure_line_visible(tab, target)
        self._refresh_meta_and_status()
        if jump:
            await self._render_active_body(restore_scroll=False, goto_line=target)
        else:
            await self._render_active_body(restore_scroll=True)

    async def _cycle_match(self, direction: int) -> None:
        tab = self.workspace.active
        if tab is None or not tab.search_matches:
            return
        tab.current_match = (tab.current_match + direction) % len(tab.search_matches)
        target = tab.search_matches[tab.current_match]
        ensure_line_visible(tab, target)
        self._refresh_meta_and_status()
        await self._render_active_body(restore_scroll=False, goto_line=target)

    async def action_next_match(self) -> None:
        tab = self.workspace.active
        if tab is None or not tab.search_query:
            await self.action_find()
            return
        if not tab.search_matches:
            tab.search_matches = search_tab_lines(tab, tab.search_query)
            tab.current_match = -1
        await self._cycle_match(1)

    async def action_prev_match(self) -> None:
        tab = self.workspace.active
        if tab is None or not tab.search_query:
            return
        await self._cycle_match(-1)

    async def jump_to_line(self, line_no: int) -> None:
        tab = self.workspace.active
        if tab is None:
            return
        ensure_line_visible(tab, line_no)
        self._capture_scroll()
        self._refresh_meta_and_status()
        await self._render_active_body(restore_scroll=False, goto_line=line_no)

    @on(Select.Changed, "#viewer-outline")
    async def handle_outline_changed(self, event: Select.Changed) -> None:
        if self._updating_outline:
            return
        value = event.value
        if isinstance(value, str) and value.isdigit():
            self._notice = None
            await self.jump_to_line(int(value))

    @on(CodeRow.FoldToggled)
    async def handle_fold_toggled(self, event: CodeRow.FoldToggled) -> None:
        await self._toggle_fold(event.line_no)

    async def _toggle_fold(self, line_no: int) -> None:
        tab = self.workspace.active
        if tab is None:
            return
        if line_no not in {fold.start_line for fold in tab.fold_ranges}:
            return
        self._capture_scroll()
        if line_no in tab.collapsed:
            tab.collapsed.discard(line_no)
        else:
            tab.collapsed.add(line_no)
        self._notice = None
        self._refresh_meta_and_status()
        await self._render_active_body(restore_scroll=True)

    @on(TabChip.Selected)
    async def handle_tab_selected(self, event: TabChip.Selected) -> None:
        if event.index == self.workspace.active_index:
            return
        await self._switch_tab(event.index)

    @on(TabClose.Closed)
    async def handle_tab_closed(self, event: TabClose.Closed) -> None:
        await self._close_tab(event.index)

    async def _switch_tab(self, index: int) -> None:
        if not (0 <= index < len(self.workspace.tabs)):
            return
        self._capture_scroll()
        self.workspace.active_index = index
        self._notice = None
        if self._input_mode is not None:
            self._input_mode = None
        tab = self.workspace.active
        if tab is not None:
            ensure_highlighted(tab, dark=self._is_dark())
        await self._refresh_all(restore_scroll=True)

    async def _close_tab(self, index: int) -> None:
        if not self.workspace.tabs:
            self.dismiss(None)
            return
        if index != self.workspace.active_index:
            self._capture_scroll()
        if not self.workspace.close(index):
            self.dismiss(None)
            return
        self._notice = None
        if self._input_mode is not None:
            self._input_mode = None
        tab = self.workspace.active
        if tab is not None:
            ensure_highlighted(tab, dark=self._is_dark())
        await self._refresh_all(restore_scroll=True)

    async def action_next_tab(self) -> None:
        if len(self.workspace.tabs) < 2:
            return
        await self._switch_tab((self.workspace.active_index + 1) % len(self.workspace.tabs))

    async def action_prev_tab(self) -> None:
        if len(self.workspace.tabs) < 2:
            return
        await self._switch_tab((self.workspace.active_index - 1) % len(self.workspace.tabs))

    async def action_close_tab(self) -> None:
        await self._close_tab(self.workspace.active_index)

    async def action_toggle_wrap(self) -> None:
        self._capture_scroll()
        self.workspace.wrap = not self.workspace.wrap
        self._notice = None
        self._refresh_meta_and_status()
        await self._render_active_body(restore_scroll=True)

    async def action_toggle_line_numbers(self) -> None:
        self._capture_scroll()
        self.workspace.show_line_numbers = not self.workspace.show_line_numbers
        self._notice = None
        self._refresh_meta_and_status()
        await self._render_active_body(restore_scroll=True)

    async def action_density_up(self) -> None:
        self._capture_scroll()
        self.workspace.density = min(2, self.workspace.density + 1)
        self._notice = None
        self._refresh_meta_and_status()
        await self._render_active_body(restore_scroll=True)

    async def action_density_down(self) -> None:
        self._capture_scroll()
        self.workspace.density = max(0, self.workspace.density - 1)
        self._notice = None
        self._refresh_meta_and_status()
        await self._render_active_body(restore_scroll=True)

    async def action_reload(self) -> None:
        tab = self.workspace.active
        if tab is None:
            return
        self._capture_scroll()
        self.workspace.reload_active(dark=self._is_dark())
        fresh = self.workspace.active
        if fresh is not None and fresh.search_query:
            fresh.search_matches = search_tab_lines(fresh, fresh.search_query)
            fresh.current_match = 0 if fresh.search_matches else -1
        self._notice = "reloaded"
        await self._refresh_all(restore_scroll=True)

    async def action_open_external(self) -> None:
        tab = self.workspace.active
        if tab is None:
            return
        line = 1
        if tab.search_matches and 0 <= tab.current_match < len(tab.search_matches):
            line = tab.search_matches[tab.current_match]
        ok = launch_external(self.workspace.root / tab.path, line)
        self._notice = "opened externally" if ok else "no external editor found"
        self._refresh_meta_and_status()

    async def action_quick_open(self) -> None:
        def on_result(path: str | None) -> None:
            if path:
                self.run_worker(self._open_path(path), group="viewer-open")

        self.app.push_screen(QuickOpenModal(self.workspace.root), on_result)

    async def _open_path(self, path: str) -> None:
        self._capture_scroll()
        self.workspace.open(path, dark=self._is_dark())
        self._notice = None
        if self._input_mode is not None:
            self._input_mode = None
        await self._refresh_all(restore_scroll=True)

    def _scroll_body(self, direction: int) -> None:
        body = self.query_one("#viewer-body", Vertical)
        children = list(body.children)
        if not children:
            return
        child = children[0]
        method_name = "scroll_page_down" if direction > 0 else "scroll_page_up"
        method = getattr(child, method_name, None)
        if callable(method):
            method(animate=False)

    def action_viewer_page_up(self) -> None:
        self._scroll_body(-1)

    def action_viewer_page_down(self) -> None:
        self._scroll_body(1)

    async def action_close_or_cancel(self) -> None:
        if self._input_mode is not None:
            self._hide_input()
            return
        self.dismiss(None)

    def action_close_viewer(self) -> None:
        if self._input_mode is not None:
            self._hide_input()
            return
        self.dismiss(None)
