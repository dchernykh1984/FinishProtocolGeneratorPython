"""A time taken from a track says so (specs/002-source-priorities, US4, R6)."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from app.config import RaceConfig
from app.main_window import _GenerateWorker
from app.models import (
    FinishCompetitorElement,
    FinishProtocolElement,
    GroupStartElement,
    Source,
    StartProtocolElement,
)
from app.protocol_document import build_group_document
from app.protocol_rows import split_track, track_line
from app.sources import Crossings, mark_track_times

_app = QApplication.instance() or QApplication(sys.argv)

JUDGE = Source("online-judge", 90, "site")
CHIP = Source("chip", 10, "site")


def _write(path: Path, *lines: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")


def _device(stream: Path, name: str, priority: int, *lines: str) -> None:
    folder = stream.with_name(stream.name[:-4] + ".sources") / name
    _write(folder / "lines.txt", *lines)
    _write(folder / "lines.source.txt", f"device_id={name}", f"priority={priority}")


def _race(tmp: Path, lang: str = "") -> RaceConfig:
    cfg = RaceConfig()
    cfg.start_protocol_file = str(tmp / "start.txt")
    cfg.group_time_file = str(tmp / "groups.txt")
    cfg.finish_time_file = str(tmp / "finish.txt")
    cfg.group_protocol_file = str(tmp / "grp.html")
    cfg.absolute_protocol_file = str(tmp / "abs.html")
    cfg.use_interface_logger = False
    cfg.use_file_logger = False
    cfg.minimal_time_for_lap = 60
    cfg.protocol_language = lang
    _write(
        tmp / "start.txt",
        "1#Rider One#M#1#1#2000#Team#City##0#",
        "2#Rider Two#M#1#1#2000#Team#City##0#",
    )
    _write(tmp / "groups.txt", "M#0 10:00:00.000#")
    return cfg


def _run(cfg: RaceConfig) -> list[str]:
    log: list[str] = []
    errors: list[str] = []
    worker = _GenerateWorker(cfg)
    worker.error.connect(errors.append)
    worker.log_message.connect(log.append)
    worker.run()
    assert errors == []
    return log


def test_a_judges_finish_where_the_chips_timed_the_line_is_marked(tmp_path):
    cfg = _race(tmp_path)
    finish = tmp_path / "finish.txt"
    _write(finish, "1#0 10:30:00.000#nextLap#", "2#0 10:31:00.000#nextLap#")
    _device(finish, "chip", 10, "1#0 10:30:00.000#nextLap#")
    _device(finish, "online-judge", 90, "2#0 10:31:00.000#nextLap#")
    log = _run(cfg)
    html = (tmp_path / "grp.html").read_text(encoding="utf-8")
    assert "00:31:00.0 *" in html
    assert "00:30:00.0 *" not in html
    assert "* the time is taken from the rider&#x27;s track" in html
    assert any(
        line.startswith("INFO: 2 at finish") and "rider's track" in line for line in log
    )


def test_an_event_timed_by_the_judge_alone_shows_no_sign_and_one_line(tmp_path):
    cfg = _race(tmp_path, lang="ru")
    finish = tmp_path / "finish.txt"
    _write(finish, "1#0 10:30:00.000#nextLap#")
    _device(finish, "online-judge", 90, "1#0 10:30:00.000#nextLap#")
    _run(cfg)
    html = (tmp_path / "grp.html").read_text(encoding="utf-8")
    assert " *" not in html
    assert "\u0412\u0440\u0435\u043c\u044f \u0432\u0437\u044f\u0442\u043e" in html


def test_a_run_with_no_devices_has_neither_sign_nor_line(tmp_path):
    cfg = _race(tmp_path)
    _write(tmp_path / "finish.txt", "1#0 10:30:00.000#nextLap#")
    _run(cfg)
    html = (tmp_path / "grp.html").read_text(encoding="utf-8")
    assert " *" not in html and "track" not in html


def _rider(n_points: int = 1) -> FinishProtocolElement:
    start = StartProtocolElement.from_line("1#R#M#1#1#####0#")
    return FinishProtocolElement(start, False, n_points)


def test_a_judges_control_point_crossing_marks_both_of_its_splits():
    fp = _rider()
    fp.cross_line_times[:2] = [100.0, 400.0]
    fp.cross_sources[:2] = [Source("gun", 10), CHIP]
    fp.n_laps_finished = 1
    fp.control_points[0].segment_crosses[:2] = [250.0, 400.0]
    fp.control_points[0].segment_sources[0] = JUDGE
    chips = [FinishCompetitorElement("2", 260.0, "nextLap", source=CHIP)]
    judge = [FinishCompetitorElement("1", 250.0, "nextLap", source=JUDGE)]
    streams = [
        Crossings("finish", [FinishCompetitorElement("1", 400.0, "", source=CHIP)]),
        Crossings("CP 1", chips + judge),
    ]
    lines = mark_track_times([fp], streams, [], custom_start=False)
    assert fp.control_points[0].segment_track[0]
    assert split_track(fp, 0, 0) and split_track(fp, 0, 1)
    assert not fp.cross_track[1]
    assert lines and "CP 1" in lines[0]


def test_a_judges_group_start_is_marked_where_another_source_gave_starts():
    fp = _rider(0)
    fp.cross_sources[0] = JUDGE
    starts = [
        GroupStartElement("M", 100.0, source=JUDGE),
        GroupStartElement("W", 200.0, source=Source("gun", 10)),
    ]
    finish = [FinishCompetitorElement("1", 400.0, "", source=CHIP)]
    mark_track_times([fp], [Crossings("finish", finish)], starts, custom_start=False)
    assert fp.cross_track[0]
    cfg = RaceConfig()
    assert track_line([fp], cfg) == "* the time is taken from the rider's track"
    cfg.protocol_language = "xx"
    assert track_line([fp], cfg).startswith("* the time")


def test_the_document_keeps_a_plain_time_and_the_sign_in_its_sub(tmp_path):
    fp = _rider(0)
    fp.cross_line_times[:2] = [100.0, 400.0]
    fp.cross_track[1] = True
    fp.finish_lap_times[0] = 300.0
    fp.lap_times[0] = 300.0
    fp.n_laps_finished = 1
    fp.finished = True
    cfg = RaceConfig()
    cfg.show_lap_finish = True
    document = build_group_document([fp], [GroupStartElement("M", 100.0)], cfg)
    cells = document["sections"][0]["rows"][0]["cells"]
    result = cells["result"]
    assert result["text"] == "00:05:00.0"
    assert result["sub"][0] == "*"
    assert document["footer"][0] == {
        "type": "text",
        "text": "* the time is taken from the rider's track",
    }
