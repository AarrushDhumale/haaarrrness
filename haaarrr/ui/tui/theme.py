"""theme.py: semantic palettes and Textual themes for the haaarrr TUI."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from textual.app import App
from textual.theme import Theme


@dataclass(frozen=True)
class TuiPalette:
    name: str
    dark: bool
    primary: str
    secondary: str
    accent: str
    warning: str
    error: str
    success: str
    text: str
    muted: str
    background: str
    surface: str
    panel: str
    border: str
    border_focus: str
    user_bg: str
    assistant_bg: str
    tool_bg: str
    system_color: str
    dir_color: str
    trace_color: str
    title_color: str
    code_bg: str
    selected_bg: str


DARK = TuiPalette(
    name="haaarrr-dark",
    dark=True,
    primary="#6cb6ff",
    secondary="#8ab4f8",
    accent="#e0af68",
    warning="#d6b656",
    error="#ff6b6b",
    success="#7ee787",
    text="#d8dee9",
    muted="#7d8590",
    background="#0f1419",
    surface="#151b22",
    panel="#1a222b",
    border="#3b4652",
    border_focus="#6cb6ff",
    user_bg="#1a2733",
    assistant_bg="#101820",
    tool_bg="#1c1c1c",
    system_color="#d6b656",
    dir_color="#7aa2f7",
    trace_color="#e0af68",
    title_color="#7fd6ff",
    code_bg="#11161c",
    selected_bg="#243447",
)

LIGHT = TuiPalette(
    name="haaarrr-light",
    dark=False,
    primary="#0969da",
    secondary="#218bff",
    accent="#9a6700",
    warning="#9a6700",
    error="#cf222e",
    success="#1a7f37",
    text="#1f2328",
    muted="#6e7781",
    background="#f6f8fa",
    surface="#ffffff",
    panel="#eaeef2",
    border="#c9d1d9",
    border_focus="#0969da",
    user_bg="#ddf4ff",
    assistant_bg="#f0f3f6",
    tool_bg="#f6f8fa",
    system_color="#9a6700",
    dir_color="#0550ae",
    trace_color="#9a6700",
    title_color="#0550ae",
    code_bg="#ffffff",
    selected_bg="#d0e8ff",
)

PALETTES: dict[str, TuiPalette] = {DARK.name: DARK, LIGHT.name: LIGHT}
THEME_ALIASES = {
    "dark": DARK.name,
    "light": LIGHT.name,
    "haaarrr-dark": DARK.name,
    "haaarrr-light": LIGHT.name,
}


def resolve_theme_name(name: str | None) -> str:
    if not name:
        return DARK.name
    return THEME_ALIASES.get(name.strip().lower(), DARK.name)


def palette_for(theme_name: str | None) -> TuiPalette:
    return PALETTES.get(resolve_theme_name(theme_name), DARK)


def to_textual_theme(palette: TuiPalette) -> Theme:
    return Theme(
        name=palette.name,
        primary=palette.primary,
        secondary=palette.secondary,
        accent=palette.accent,
        warning=palette.warning,
        error=palette.error,
        success=palette.success,
        foreground=palette.text,
        background=palette.background,
        surface=palette.surface,
        panel=palette.panel,
        dark=palette.dark,
        variables={
            "hr-background": palette.background,
            "hr-surface": palette.surface,
            "hr-panel": palette.panel,
            "hr-border": palette.border,
            "hr-border-focus": palette.border_focus,
            "hr-muted": palette.muted,
            "hr-user-bg": palette.user_bg,
            "hr-assistant-bg": palette.assistant_bg,
            "hr-tool-bg": palette.tool_bg,
            "hr-system": palette.system_color,
            "hr-code-bg": palette.code_bg,
            "hr-selected-bg": palette.selected_bg,
        },
    )


def widget_palette(widget: Any) -> TuiPalette:
    try:
        return palette_for(getattr(widget.app, "theme", None))
    except Exception:
        return DARK


def register_textual_themes(app: App[Any]) -> None:
    for palette in PALETTES.values():
        app.register_theme(to_textual_theme(palette))
