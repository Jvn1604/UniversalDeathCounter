"""
Build the downloadable themes: Synthwave, Bonfire (``themes/*.qss``).

Both start from Phantom Dark: each gets its own palette, then its own layer of
rules on top (later rules win). Building them from the built-in theme means
every screen it styles is styled in them too. The colored glow behind the
panels is painted by the main window (``ThemeInfo.backdrop``); the panels here
are see-through so it shows. Run after changing ``src/themes/dark.qss``:

    python packaging/make_themes.py
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SYNTH_PALETTE = {
    "rgba(255, 61, 85,": "rgba(255, 79, 216,",  # accent tints: crimson -> hot pink
    "#ff3d55": "#ff4fd8",
    "#c51b36": "#b52a9c",
    "#d91f3c": "#d434b6",
    "#df2a43": "#e23cc2",
    "#e82d4a": "#ec44cb",
    "#ff6a7d": "#ff7ae2",
    "#ff6477": "#ff72df",
    "#0b0c10": "#0e0a1f",  # window (see-through over the glow)
    "#0c0d12": "rgba(16, 11, 36, 0.55)",
    "#0f1016": "rgba(20, 14, 44, 0.55)",  # sidebar and top bar
    "#16171e": "rgba(32, 22, 66, 0.60)",  # cards
    "#1e2028": "rgba(190, 160, 255, 0.08)",  # controls
    "#22242d": "rgba(190, 160, 255, 0.12)",
    "#1a1c24": "rgba(190, 160, 255, 0.07)",
    "#2c2f3a": "rgba(190, 160, 255, 0.18)",  # borders
    "#262833": "rgba(190, 160, 255, 0.14)",
    "#1c1e26": "rgba(190, 160, 255, 0.10)",
    "#3c404d": "rgba(190, 160, 255, 0.30)",
    "#ececf1": "#f4ecff",
    "#8a8f9c": "#a99cc9",
    "#b3b6c2": "#c9bde6",
    "#555a66": "#6c5f94",
    "#7d8291": "#9285bd",
}

SYNTH_LAYER = """
/* ================================================================ Synthwave layer
 * Retro neon: hot pink and electric cyan over a deep purple night, with a
 * glowing horizon behind see-through panels. Pop-ups stay solid.
 */

QMainWindow, QDialog {
    background-color: #0e0a1f;
}

QFrame#TopBar {
    background-color: rgba(14, 9, 32, 0.55);
    border-bottom: 1px solid rgba(255, 79, 216, 0.35);
}

QFrame#Sidebar {
    background-color: rgba(14, 9, 32, 0.50);
    border-right: 1px solid rgba(94, 242, 255, 0.22);
}

QFrame#Card, QFrame#StatTile {
    background-color: rgba(30, 20, 62, 0.55);
    border: 1px solid rgba(190, 160, 255, 0.16);
    border-top: 1px solid rgba(94, 242, 255, 0.35);
    border-radius: 14px;
}

QFrame#HeroCard {
    background-color: qlineargradient(x1: 0, y1: 0, x2: 1, y2: 1,
        stop: 0 rgba(255, 79, 216, 0.22), stop: 0.55 rgba(30, 20, 62, 0.60),
        stop: 1 rgba(94, 242, 255, 0.18));
    border: 1px solid rgba(255, 79, 216, 0.40);
    border-top: 1px solid rgba(94, 242, 255, 0.55);
    border-radius: 16px;
}

QLabel#CounterLabel, QLabel#HomeCount {
    color: #5ef2ff;
}

QPushButton#NavButton:checked {
    color: #ffffff;
    background-color: rgba(255, 79, 216, 0.16);
    border: 1px solid rgba(255, 79, 216, 0.55);
}

QPushButton#AccentButton {
    color: #ffffff;
    background-color: qlineargradient(x1: 0, y1: 0, x2: 1, y2: 0,
        stop: 0 #ff4fd8, stop: 1 #8b5cf6);
    border: 1px solid rgba(255, 255, 255, 0.35);
}

QPushButton#AccentButton:hover {
    background-color: qlineargradient(x1: 0, y1: 0, x2: 1, y2: 0,
        stop: 0 #ff6fe0, stop: 1 #a07af8);
}

QMenu, QComboBox QAbstractItemView, QComboBox QFrame, QToolTip {
    background-color: #1a1236;
}

QMessageBox, QInputDialog, QProgressDialog, QColorDialog, QFileDialog {
    background-color: #140e2c;
}
"""

BONFIRE_PALETTE = {
    "rgba(255, 61, 85,": "rgba(242, 163, 58,",  # accent tints: crimson -> ember gold
    "#ff3d55": "#f2a33a",
    "#c51b36": "#b8701c",
    "#d91f3c": "#cc7f24",
    "#df2a43": "#d98a2b",
    "#e82d4a": "#e8952f",
    "#ff6a7d": "#f7bb63",
    "#ff6477": "#f5b55a",
    "#0b0c10": "#0f0b08",  # window (see-through over the embers)
    "#0c0d12": "rgba(16, 11, 8, 0.55)",
    "#0f1016": "rgba(22, 15, 11, 0.55)",  # sidebar and top bar
    "#16171e": "rgba(36, 25, 18, 0.62)",  # cards
    "#1e2028": "rgba(255, 214, 160, 0.07)",  # controls
    "#22242d": "rgba(255, 214, 160, 0.11)",
    "#1a1c24": "rgba(255, 214, 160, 0.06)",
    "#2c2f3a": "rgba(255, 196, 120, 0.17)",  # borders
    "#262833": "rgba(255, 196, 120, 0.13)",
    "#1c1e26": "rgba(255, 196, 120, 0.09)",
    "#3c404d": "rgba(255, 196, 120, 0.28)",
    "#ececf1": "#f3e6d0",
    "#8a8f9c": "#b39f86",
    "#b3b6c2": "#d2c2a8",
    "#555a66": "#7a6a58",
    "#7d8291": "#9c8a74",
}

BONFIRE_LAYER = """
/* ================================================================ Bonfire layer
 * Rest at the bonfire: charred panels and ember gold over a warm glow
 * rising from the bottom of the window. Pop-ups stay solid.
 */

QMainWindow, QDialog {
    background-color: #0f0b08;
}

QFrame#TopBar {
    background-color: rgba(18, 12, 9, 0.55);
    border-bottom: 1px solid rgba(242, 163, 58, 0.22);
}

QFrame#Sidebar {
    background-color: rgba(18, 12, 9, 0.50);
    border-right: 1px solid rgba(242, 163, 58, 0.16);
}

QFrame#Card, QFrame#StatTile {
    background-color: rgba(34, 24, 17, 0.60);
    border: 1px solid rgba(255, 196, 120, 0.14);
    border-bottom: 1px solid rgba(242, 120, 40, 0.30);
    border-radius: 10px;
}

QFrame#HeroCard {
    background-color: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1,
        stop: 0 rgba(34, 24, 17, 0.62), stop: 1 rgba(242, 120, 40, 0.20));
    border: 1px solid rgba(242, 163, 58, 0.35);
    border-radius: 12px;
}

QPushButton#NavButton:checked {
    color: #fff3dc;
    background-color: rgba(242, 163, 58, 0.14);
    border: 1px solid rgba(242, 163, 58, 0.45);
}

QPushButton#AccentButton {
    color: #1a1005;
    background-color: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1,
        stop: 0 #f7c062, stop: 1 #e08a24);
    border: 1px solid rgba(255, 230, 180, 0.45);
}

QPushButton#AccentButton:hover {
    background-color: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1,
        stop: 0 #fbd07e, stop: 1 #ea9a36);
}

QPushButton#AccentButton QLabel {
    color: #1a1005;
}

QPushButton#AccentButton QLabel#KeyCap {
    color: #1a1005;
    background-color: rgba(0, 0, 0, 0.08);
    border: 1px solid rgba(0, 0, 0, 0.22);
    border-bottom: 2px solid rgba(0, 0, 0, 0.28);
}

QComboBox QAbstractItemView {
    selection-color: #1a1005;
}

QListWidget::item:selected, QTableWidget::item:selected {
    color: #1a1005;
}

QLabel#NavState[on="true"], QCheckBox::indicator:checked {
    color: #1a1005;
}

QMenu, QComboBox QAbstractItemView, QComboBox QFrame, QToolTip {
    background-color: #1d1510;
}

QMessageBox, QInputDialog, QProgressDialog, QColorDialog, QFileDialog {
    background-color: #17110c;
}
"""

HEADERS = {
    "synthwave": "/*\n * Synthwave: hot pink and cyan neon over a deep purple night.\n"
    " * Built by packaging/make_themes.py from Phantom Dark:\n"
    " * edit that script, not this file.\n */\n",
    "bonfire": "/*\n * Bonfire: charred panels and ember gold over a warm glow.\n"
    " * Built by packaging/make_themes.py from Phantom Dark:\n"
    " * edit that script, not this file.\n */\n",
}


def build(source: str, palette: dict[str, str], layer: str, header: str) -> str:
    text = (ROOT / "src" / "themes" / f"{source}.qss").read_text(encoding="utf-8")
    text = text[text.index("*/") + 2 :].lstrip("\n")  # drop the source theme's header
    for old, new in palette.items():
        text = text.replace(old, new)
    return header + "\n" + text.rstrip() + "\n" + layer


def main() -> int:
    for name, source, palette, layer in (
        ("synthwave", "dark", SYNTH_PALETTE, SYNTH_LAYER),
        ("bonfire", "dark", BONFIRE_PALETTE, BONFIRE_LAYER),
    ):
        target = ROOT / "themes" / f"{name}.qss"
        target.write_text(build(source, palette, layer, HEADERS[name]), encoding="utf-8")
        print(f"Wrote {target.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
