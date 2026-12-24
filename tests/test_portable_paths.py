"""Protocol inputs and outputs use the portable app folder, not launch cwd."""

from __future__ import annotations

from pathlib import Path

import pytest

from app import paths
from app.config import RaceConfig
from app.file_io import load_template, read_finish_times
from app.ftp_io import merge_files
from app.html_writer import write_absolute_protocol, write_group_protocol
from app.http_io import SiteDevice


@pytest.fixture
def race_dir(tmp_path, monkeypatch):
    race = tmp_path / "race"
    race.mkdir()
    unrelated = tmp_path / "working"
    unrelated.mkdir()
    monkeypatch.chdir(unrelated)
    monkeypatch.setattr(paths.sys, "frozen", True, raising=False)
    monkeypatch.setattr(
        paths.sys,
        "executable",
        str(
            race / "FinishProtocolGenerator.app/Contents/MacOS/FinishProtocolGenerator"
        ),
    )
    return race


def test_relative_inputs_and_template_are_read_next_to_app(race_dir):
    (race_dir / "results.txt").write_text("12#0 12:01:00#finish#\n", encoding="utf-8")
    (race_dir / "template.html").write_text("table-style\n", encoding="utf-8")
    assert len(read_finish_times("results.txt")) == 1
    styles = load_template("template.html")
    assert styles is not None
    assert styles.table_style == "table-style"


def test_relative_protocols_are_written_next_to_app(race_dir):
    cfg = RaceConfig(write_seeding_protocol=True)
    write_group_protocol("gr.html", [], [], cfg)
    write_absolute_protocol("abs.html", [], [], cfg)
    assert (race_dir / "gr.html").exists()
    assert (race_dir / "abs.html").exists()
    assert (race_dir / "gr.html.txt").exists()
    assert not (Path.cwd() / "gr.html").exists()


def test_relative_merge_uses_app_files(race_dir):
    (race_dir / "results.txt").write_text("12#old#\n", encoding="utf-8")
    (race_dir / "download.txt").write_text("13#new#\n", encoding="utf-8")
    assert merge_files("results.txt", "download.txt", True) == 1
    assert (race_dir / "results.txt").read_text(encoding="utf-8") == (
        "12#old#\n13#new#\n"
    )


def test_site_snapshot_is_written_next_to_app(race_dir, monkeypatch):
    from app import main_window as mw

    monkeypatch.setattr(mw, "fetch_start_list", lambda *args: ["12#Rider#GroupA#"])
    cfg = RaceConfig(
        start_protocol_file="data/start.txt",
        http_site_url="https://site.test",
        http_upload_token="test-token",
    )
    (race_dir / "data").mkdir()
    (race_dir / "data/start.txt").write_text("7#Typed#here#\n", encoding="utf-8")
    worker = mw._FTPWorker(cfg)
    said = []
    worker.log_message.connect(said.append)
    assert worker._fetch_start_list_from_site(cfg)
    assert (race_dir / "data/start.txt").read_text(encoding="utf-8") == (
        "12#Rider#GroupA#\n"
    )
    assert cfg.start_protocol_file == "data/start.txt"
    # the list that was there is not lost, and the log names where it is
    (kept,) = (race_dir / "temp").iterdir()
    assert kept.read_text(encoding="utf-8") == "7#Typed#here#\n"
    # -- as a warning: the log may show those alone -- and a timing stream's too
    (race_dir / "data/groups.txt").write_text("M#0 10:00:00.000#\n", encoding="utf-8")
    devices = [SiteDevice("chrono", 10, [])]
    path = str(race_dir / "data/groups.txt")
    assert worker._write_fetched(path, devices, "groups", None, "group times")
    warned = [line for line in said if "WARNING" in line]
    assert len(warned) == len([*(race_dir / "temp").iterdir()]) == 2
    assert f"temp/{kept.name}" in warned[0] and "temp/groups" in warned[1]


def test_relative_race_config_round_trip_uses_app_folder(race_dir, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from app import main_window as mw

    application = QApplication.instance() or QApplication([])
    monkeypatch.setattr(mw.MainWindow, "_try_auto_load", lambda self: None)
    window = mw.MainWindow()
    try:
        window._cfg.start_protocol_file = "start.txt"
        window._save_race_info_to_path("fpg_info.txt")
        assert (race_dir / "fpg_info.txt").exists()
        window._cfg.start_protocol_file = "changed.txt"
        window._load_race_info_from_path("fpg_info.txt")
        assert window._cfg.start_protocol_file == "start.txt"
        assert not (Path.cwd() / "fpg_info.txt").exists()
    finally:
        window.deleteLater()
        application.processEvents()


def test_paths_kept_whole_before_are_saved_from_the_folder(race_dir, monkeypatch):
    """Typed by hand, or by a version that kept them so: a copied folder would read this
    event's files and write over its protocols."""
    from PySide6.QtWidgets import QApplication

    from app import main_window as mw

    application = QApplication.instance() or QApplication([])
    monkeypatch.setattr(mw.MainWindow, "_try_auto_load", lambda self: None)
    window = mw.MainWindow()
    files = [
        "start_protocol_file",
        "group_time_file",
        "finish_time_file",
        "group_protocol_file",
        "absolute_protocol_file",
        "remote_points_path",
        "template_file",
        "seeding_protocol_file",
        "eliminator_ladder_file",
    ]
    try:
        for n, attr in enumerate(files):
            folder = race_dir if n % 2 else race_dir.parent / "lists"
            setattr(window._cfg, attr, f"{folder}/{attr}")
        window._save_race_info_to_path("fpg_info.txt")
        window._load_race_info_from_path("fpg_info.txt")
        assert [getattr(window._cfg, attr) for attr in files] == [
            attr if n % 2 else f"../lists/{attr}" for n, attr in enumerate(files)
        ]
    finally:
        window.deleteLater()
        application.processEvents()


def test_http_upload_reads_protocol_next_to_app(race_dir, monkeypatch):
    from unittest.mock import MagicMock

    from app import http_io

    (race_dir / "gr.html").write_text("right-protocol", encoding="utf-8")
    (Path.cwd() / "gr.html").write_text("wrong-protocol", encoding="utf-8")
    response = MagicMock()
    response.status = 200
    response.url = "https://site.test/api/v1/protocols/upload/"
    response.__enter__.return_value = response
    send = MagicMock(return_value=response)
    monkeypatch.setattr(http_io.urllib.request, "urlopen", send)
    assert (
        http_io.upload_protocol("https://site.test", "test-token", "groups", "gr.html")
        == 0
    )
    body = send.call_args.args[0].data
    assert b"right-protocol" in body
    assert b"wrong-protocol" not in body


def test_files_picked_inside_the_folder_go_along_with_its_copy(race_dir, monkeypatch):
    """The dialogs answer with whole paths: kept so, the copy of the folder made for the
    next event would read this event's files and write its protocols."""
    from PySide6.QtWidgets import QApplication, QPushButton

    from app import main_window as mw

    application = QApplication.instance() or QApplication([])
    monkeypatch.setattr(mw.MainWindow, "_try_auto_load", lambda self: None)
    picked = str(race_dir / "data/picked.txt")
    for dialog in ("getOpenFileName", "getSaveFileName"):
        monkeypatch.setattr(mw.QFileDialog, dialog, lambda *a: (picked, ""))
    monkeypatch.setattr(
        mw.QFileDialog, "getExistingDirectory", lambda *a: str(race_dir / "data")
    )
    window = mw.MainWindow()
    try:
        for button in window.findChildren(QPushButton):
            if button.text() in ("Open", "..."):
                button.setEnabled(True)
                button.click()
        kept = [value for value in vars(window._cfg).values() if isinstance(value, str)]
        assert kept.count("data/picked.txt") == 9
        assert window._cfg.remote_points_path == "data"
        assert not [value for value in kept if str(race_dir) in value]
    finally:
        window.deleteLater()
        application.processEvents()
