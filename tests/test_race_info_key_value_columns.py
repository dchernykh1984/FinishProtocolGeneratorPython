"""A key=value race info file sets the Columns tab's headers and the laps' check.

The cycling site writes such a file for an event (its words in the organizer's
language); a key the file leaves out keeps what is on screen.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from PySide6.QtWidgets import QApplication

from app.main_window import MainWindow

_app = QApplication.instance() or QApplication(sys.argv)

_HEADERS = {
    "PlaceLabel": ("place_label", "Mesto"),
    "IdLabel": ("id_label", "Nomer"),
    "NameLabel": ("name_label", "FIO"),
    "AgeLabel": ("age_label", "God rozhdeniya"),
    "TeamLabel": ("team_label", "Komanda"),
    "CityLabel": ("city_label", "Gorod"),
    "GroupLabel": ("group_label", "Kategoriya"),
    "TimeShiftLabel": ("time_shift_label", "Vremya starta"),
    "AdditionalInfoLabel": ("additional_info_label", "Velosiped"),
}


def _load(win: MainWindow, lines: list[str]) -> None:
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "fpg_info.txt"
        path.write_text("\n".join(["# FPG Race Info", *lines, "End"]), encoding="utf-8")
        win._load_race_info_from_path(str(path))


def test_the_file_sets_the_column_headers_and_turns_the_laps_check_off() -> None:
    win = MainWindow()
    try:
        win._cfg.check_laps_difference = True
        _load(
            win,
            [f"{key}={value}" for key, (_, value) in _HEADERS.items()]
            + ["CheckLapsDifference=0"],
        )
        for attr, value in _HEADERS.values():
            assert getattr(win._cfg, attr) == value
        assert win._cfg.check_laps_difference is False
    finally:
        win.deleteLater()


def test_a_header_the_file_leaves_out_keeps_what_is_on_screen() -> None:
    win = MainWindow()
    try:
        win._cfg.team_label = "Club"
        win._cfg.check_laps_difference = True
        _load(win, ["PlaceLabel=Mesto"])
        assert (win._cfg.place_label, win._cfg.team_label) == ("Mesto", "Club")
        assert win._cfg.check_laps_difference is True
    finally:
        win.deleteLater()
