"""A whole run over streams with devices of several priorities (specs/002, US1, US3)."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from app.config import RaceConfig
from app.main_window import _GenerateWorker

_app = QApplication.instance() or QApplication(sys.argv)


def _write(path: Path, *lines: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")


def _device(stream: Path, name: str, priority: int, *lines: str) -> None:
    folder = stream.with_name(stream.name[:-4] + ".sources") / name
    _write(folder / "results.txt", *lines)
    _write(folder / "results.source.txt", f"device_id={name}", f"priority={priority}")


def _race(tmp: Path) -> RaceConfig:
    cfg = RaceConfig()
    cfg.start_protocol_file = str(tmp / "start.txt")
    cfg.group_time_file = str(tmp / "groups.txt")
    cfg.finish_time_file = str(tmp / "finish.txt")
    cfg.group_protocol_file = str(tmp / "grp.html")
    cfg.absolute_protocol_file = str(tmp / "abs.html")
    cfg.use_interface_logger = False
    cfg.use_file_logger = False
    cfg.minimal_time_for_lap = 60
    _write(tmp / "start.txt", "1#Rider One#M#1#1#2000#Team#City##0#")
    return cfg


def _run(cfg: RaceConfig) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    log: list[str] = []
    worker = _GenerateWorker(cfg)
    worker.error.connect(errors.append)
    worker.log_message.connect(log.append)
    worker.run()
    return errors, log


def test_a_backups_earlier_mark_gives_way_to_the_main_chronometers(tmp_path):
    cfg = _race(tmp_path)
    _write(tmp_path / "groups.txt", "M#0 10:00:00.000#")
    _write(tmp_path / "finish.txt", "1#0 10:30:00.000#nextLap#")
    _device(tmp_path / "finish.txt", "main", 10, "1#0 10:30:00.000#nextLap#")
    _device(tmp_path / "finish.txt", "backup", 20, "1#0 10:29:59.000#nextLap#")
    errors, log = _run(cfg)
    assert errors == []
    html = (tmp_path / "grp.html").read_text(encoding="utf-8")
    assert "00:30:00.0<" in html
    assert "00:29:59.0" not in html
    assert any("set aside" in line and "backup" in line for line in log)
    assert not any("lap faster than minimal time" in line for line in log)


def test_the_starters_start_is_kept_over_the_judges(tmp_path):
    cfg = _race(tmp_path)
    _write(tmp_path / "groups.txt", "M#0 10:00:05.000#")
    _device(tmp_path / "groups.txt", "gun", 10, "M#0 10:00:00.000#")
    _device(tmp_path / "groups.txt", "judge", 20, "M#0 10:00:05.000#")
    _write(tmp_path / "finish.txt", "1#0 10:30:00.000#nextLap#")
    errors, log = _run(cfg)
    assert errors == []
    html = (tmp_path / "grp.html").read_text(encoding="utf-8")
    assert "00:30:00.0<" in html
    assert any("group M" in line and "set aside" in line for line in log)
    assert not any("listed 2 times" in line for line in log)


def test_number_of_tries_says_the_priorities_are_not_applied(tmp_path):
    cfg = _race(tmp_path)
    cfg.race_type = "Number of Tries"
    _write(tmp_path / "groups.txt", "M#0 10:00:00.000#")
    _write(
        tmp_path / "finish.txt",
        "1#0 10:30:00.000#nextLap#",
        "1#0 10:29:59.000#nextLap#",
    )
    _device(tmp_path / "finish.txt", "main", 10, "1#0 10:30:00.000#nextLap#")
    _device(tmp_path / "finish.txt", "backup", 20, "1#0 10:29:59.000#nextLap#")
    _device(tmp_path / "finish.txt", "spare", 30, "1#0 10:29:58.000#nextLap#")
    _, log = _run(cfg)
    assert any("does not apply the sources' priorities" in line for line in log)
    assert any("leaves out the lines spare add" in line for line in log)
