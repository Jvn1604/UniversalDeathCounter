"""The app's language: the Tamil list, the lookup, and Qt showing the translations."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.utils import i18n  # noqa: E402


def test_the_tamil_list_is_sound() -> None:
    data = json.loads((ROOT / "src" / "i18n" / "ta.json").read_text(encoding="utf-8"))
    assert len(data) > 600
    for english, tamil in data.items():
        assert tamil.strip(), english
        # A changing part ("{n}") must come through in the translation, and nothing else.
        parts = re.compile(r"\{(\w+)\}")
        assert set(parts.findall(english)) == set(parts.findall(tamil)), english
    assert any("஀" <= ch <= "௿" for ch in data["Home"])  # Tamil letters


def test_lookup_keeps_spacing_case_and_changing_parts(monkeypatch) -> None:
    strings = {"Home": "முகப்பு", "Today": "இன்று", "{n} more to {name}": "{name} ஆக இன்னும் {n}",
               "Bruised": "காயம்பட்டவன்"}
    monkeypatch.setattr(i18n, "_strings", strings)
    monkeypatch.setattr(i18n, "_upper", {k.upper(): v for k, v in strings.items()})
    monkeypatch.setattr(i18n, "_pattern_list", i18n._patterns(strings))
    assert i18n.tr("  Home") == "  முகப்பு"  # the sidebar's spacing stays
    assert i18n.tr("TODAY") == "இன்று"  # a heading written in capitals
    assert i18n.tr("3 more to Bruised") == "காயம்பட்டவன் ஆக இன்னும் 3"
    assert i18n.tr("Elden Ring") == "Elden Ring"  # not in the list: as it is


def test_english_changes_nothing(monkeypatch) -> None:
    monkeypatch.setattr(i18n, "_strings", {})
    assert i18n.tr("Home") == "Home"
    assert i18n.load("en") == {}
    assert i18n.adapt_stylesheet("QLabel { letter-spacing: 2px; }").endswith("2px; }")


_SHOWN_IN_TAMIL = r"""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, r"{root}")
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QPushButton
app = QApplication([])
from src.utils import i18n
i18n.install("ta")
label = QLabel()
label.setText("Settings")
button = QPushButton("Home")
button.show(); app.processEvents()  # a constructor's text, when shown
combo = QComboBox()
combo.addItem("This session", userData="session")
print(label.text() == i18n.tr("Settings") != "Settings",
      button.text() == i18n.tr("Home") != "Home",
      combo.itemText(0) != "This session" and combo.itemData(0) == "session")
from src.detection.status import WATCHING, Status
from src.ui.widgets import StatusPill
pill, later = StatusPill(), StatusPill()
status = Status(WATCHING, "Watching game.exe for deaths")
pill.show_status(status)
pill.show(); app.processEvents()
pill.add_mirror(later)
print(pill.text() != status.text and pill.status == later.status == status, later.state())
"""


def test_qt_shows_the_translations_but_keeps_the_data() -> None:
    # In its own process: the hooks change Qt for the whole process.
    result = subprocess.run(
        [sys.executable, "-c", _SHOWN_IN_TAMIL.format(root=ROOT)],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    shown = result.stdout.split("\n")
    assert "True True True" in shown, result.stderr[-2000:]
    assert "True active" in shown  # the status stays known in English, and its dot green
