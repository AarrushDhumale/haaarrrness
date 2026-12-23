"""banner.py: the Monolith wordmark for the haaarrr TUI."""

from __future__ import annotations

from textual import events
from textual.widgets import Static
from rich.text import Text

from haaarrr.ui.tui.theme import TuiPalette, widget_palette

SIDEBAR_OPACITY = 0.85

_HERO_RAW = (
    "██╗  ██╗ █████╗  █████╗  █████╗ ██████╗ ██████╗ ██████╗",
    "██║  ██║██╔══██╗██╔══██╗██╔══██╗██╔══██╗██╔══██╗██╔══██╗",
    "███████║███████║███████║███████║██████╔╝██████╔╝██████╔╝",
    "██╔══██║██╔══██║██╔══██║██╔══██║██╔══██╗██╔══██╗██╔══██╗",
    "██║  ██║██║  ██║██║  ██║██║  ██║██║  ██║██║  ██║██║  ██║",
    "╚═╝  ╚═╝╚═╝  ╚═╝╚═╝  ╚═╝╚═╝  ╚═╝╚═╝  ╚═╝╚═╝  ╚═╝╚═╝  ╚═╝",
)
_DEFAULT_RAW = (
    "█░█ ▄▀█ ▄▀█ ▄▀█ █▀█ █▀█ █▀█",
    "█▀█ █▀█ █▀█ █▀█ █▀▄ █▀▄ █▀▄",
    "▀░▀ ▀░▀ ▀░▀ ▀░▀ ▀░▀ ▀░▀ ▀░▀",
)
_MICRO_RAW = (
    "▛▀▖▝▀▖▝▀▖▝▀▖▙▀▖▙▀▖▙▀▖",
    "▌ ▌▞▀▌▞▀▌▞▀▌▌  ▌  ▌",
    "▘ ▘▝▀▘▝▀▘▝▀▘▘  ▘  ▘",
)


def _pad(raw: tuple[str, ...]) -> tuple[str, ...]:
    width = max(len(line) for line in raw)
    return tuple(line.ljust(width) for line in raw)


ART: dict[str, tuple[str, ...]] = {
    "hero": _pad(_HERO_RAW),
    "default": _pad(_DEFAULT_RAW),
    "micro": _pad(_MICRO_RAW),
}
STEM_WIDTH = {
    "hero": 8,
    "default": 4,
    "micro": 3,
}
DIMENSIONS = {
    tier: (len(lines[0]), len(lines)) for tier, lines in ART.items()
}


def tier_for_width(width: int) -> str | None:
    """Pick the largest Monolith tier that fits in the available columns."""
    if width >= len(ART["hero"][0]):
        return "hero"
    if width >= len(ART["default"][0]):
        return "default"
    if width >= len(ART["micro"][0]):
        return "micro"
    return None


def _rgb(color: str) -> tuple[int, int, int]:
    value = color.strip().lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))


def blend_colors(foreground: str, background: str, alpha: float) -> str:
    """Blend foreground over background; alpha 0 is background, 1 is foreground."""
    clamped = max(0.0, min(1.0, alpha))
    if clamped >= 1.0:
        return foreground
    if clamped <= 0.0:
        return background
    fr, fg, fb = _rgb(foreground)
    br, bg, bb = _rgb(background)
    red = round(fr * clamped + br * (1.0 - clamped))
    green = round(fg * clamped + bg * (1.0 - clamped))
    blue = round(fb * clamped + bb * (1.0 - clamped))
    return f"#{red:02x}{green:02x}{blue:02x}"


def letter_color(palette: TuiPalette, letter: int, *, opacity: float = 1.0) -> str:
    """Return the palette color for a letter of 'haaarrr' with opacity applied."""
    if letter <= 0:
        color = palette.title_color
    elif letter <= 3:
        color = palette.primary
    else:
        color = palette.accent
    return blend_colors(color, palette.background, opacity)


def _letter_for_column(tier: str, column: int) -> int:
    return min(column // STEM_WIDTH[tier], 6)


def render_wordmark(
    palette: TuiPalette,
    tier: str = "hero",
    *,
    opacity: float = 1.0,
) -> Text:
    """Render a Monolith tier as Rich Text with haaa cool and rrr warm."""
    lines = ART[tier]
    out = Text()
    for row, line in enumerate(lines):
        if row:
            out.append("\n")
        for column, char in enumerate(line):
            if char.isspace():
                out.append(char)
                continue
            color = letter_color(
                palette, _letter_for_column(tier, column), opacity=opacity
            )
            out.append(char, style=f"bold {color}")
    return out


def render_plain_wordmark(palette: TuiPalette, *, opacity: float = 1.0) -> Text:
    """Single-line fallback used when even the micro tier does not fit."""
    out = Text()
    for index, char in enumerate("haaarrr"):
        color = letter_color(palette, index, opacity=opacity)
        out.append(char, style=f"bold {color}")
    return out


def _available_width(widget: Static) -> int:
    width = widget.content_region.width
    if width <= 0:
        width = widget.size.width
    return width


class BrandMark(Static):
    """Persistent sidebar masthead using the largest tier that fits."""

    def __init__(self) -> None:
        self.wordmark_tier: str | None = None
        self.art = ""
        super().__init__("", id="brand-mark")

    def on_mount(self) -> None:
        self.refresh_theme()

    def on_resize(self, event: events.Resize) -> None:
        self.refresh_theme()

    def refresh_theme(self) -> None:
        palette = widget_palette(self)
        tier = tier_for_width(_available_width(self))
        self.wordmark_tier = tier
        if tier is None:
            content = render_plain_wordmark(palette, opacity=SIDEBAR_OPACITY)
        else:
            content = render_wordmark(palette, tier, opacity=SIDEBAR_OPACITY)
        self.art = content.plain
        self.update(content)


class WelcomePanel(Static):
    """Empty-state wordmark shown in the transcript until the first conversation block."""

    def __init__(self) -> None:
        self.wordmark_tier: str | None = None
        self.art = ""
        super().__init__("", id="welcome-panel")

    def on_mount(self) -> None:
        self.refresh_theme()

    def on_resize(self, event: events.Resize) -> None:
        self.refresh_theme()

    def refresh_theme(self) -> None:
        palette = widget_palette(self)
        tier = tier_for_width(_available_width(self))
        self.wordmark_tier = tier
        if tier is None:
            content = render_plain_wordmark(palette)
        else:
            content = render_wordmark(palette, tier)
        self.art = content.plain
        self.update(content)
