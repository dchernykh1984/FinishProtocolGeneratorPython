"""The delay and "do not show a rider's latest gate" (specs/002, US6, R7, R8)."""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path

from PySide6.QtWidgets import QApplication

from app.config import RACE_TYPE_ELIMINATOR_FINALS, RaceConfig
from app.main_window import _GenerateWorker
from app.models import (
    FinishCompetitorElement,
    FinishProtocolElement,
    GroupStartElement,
    StartProtocolElement,
)
from app.sources import (
    Crossings,
    apply_cuts,
    hold_back,
    hold_back_heats,
    latest_gate_cuts,
    reasons_without_points,
    standard_utc,
)

_app = QApplication.instance() or QApplication(sys.argv)

DAY = 20_000 * 86400.0  # a day of 2024, as the chronometers write it


def _mark(number: str, seconds: float, action: str = "nextLap"):
    return FinishCompetitorElement(number, seconds, action)


def _rider(laps: int = 2, n_points: int = 3) -> FinishProtocolElement:
    start = StartProtocolElement.from_line(f"7#R#M#{laps}#1#####0#")
    return FinishProtocolElement(start, False, n_points)


def test_the_delay_keeps_only_marks_older_than_now_less_it():
    old, new = DAY + 3600.0, DAY + 7000.0
    now = standard_utc(DAY + 7200.0)
    streams = [Crossings("finish", [_mark("7", old), _mark("8", new)])]
    kept, log = hold_back(streams, 30, now)
    assert [m.seconds for m in kept[0].marks] == [old]
    assert log == [
        "INFO: finish: 1 mark(s) of the last 30 minute(s) held back by the delay"
    ]


def test_a_dsq_is_held_back_too_and_a_mark_with_no_day_is_named():
    now = standard_utc(DAY + 7200.0)
    marks = [_mark("7", DAY + 7100.0, "DSQ"), _mark("9", 36000.0)]
    kept, log = hold_back([Crossings("CP 1", marks)], 30, now)
    assert kept[0].marks == []
    assert any("9 at CP 1: a mark with no day" in line for line in log)


def test_the_moment_is_read_as_the_computers_standard_time():
    assert standard_utc(1000.0) == 1000.0 + time.timezone


def test_the_latest_gate_after_the_delay_is_hidden_and_the_ones_before_shown():
    # US6 scenario 3: CP1 an hour ago, CP2 forty minutes ago, CP3 ten minutes ago.
    now_local = DAY + 4 * 3600.0
    finish = Crossings("finish", [_mark("7", now_local - 2 * 3600.0)])
    cp1 = Crossings("CP 1", [_mark("7", now_local - 3600.0)])
    cp2 = Crossings("CP 2", [_mark("7", now_local - 2400.0)])
    cp3 = Crossings("CP 3", [_mark("7", now_local - 600.0)])
    streams, _ = hold_back([finish, cp1, cp2, cp3], 30, standard_utc(now_local))
    fp = _rider()
    cuts, hidden = latest_gate_cuts([fp], [s.marks for s in streams], 60.0)
    shown = apply_cuts(streams, cuts, [])
    assert hidden == {"7"}
    assert [len(s.marks) for s in shown] == [1, 1, 0, 0]


def test_at_the_finish_line_every_mark_within_the_window_of_the_latest_goes():
    marks = [_mark("7", 100.0), _mark("7", 1000.0), _mark("7", 1010.0)]
    cuts, _ = latest_gate_cuts([_rider(3, 0)], [marks], 60.0)
    shown = apply_cuts([Crossings("finish", marks)], cuts, [])
    assert [m.seconds for m in shown[0].marks] == [100.0]
    cuts, _ = latest_gate_cuts([_rider(3, 0)], [marks], 0.0)
    shown = apply_cuts([Crossings("finish", marks)], cuts, [])
    assert [m.seconds for m in shown[0].marks] == [100.0, 1000.0]


def test_at_a_control_point_its_marks_since_the_last_finish_crossing_go():
    finish = [_mark("7", 100.0), _mark("7", 500.0)]
    cp = [_mark("7", 300.0), _mark("7", 700.0), _mark("7", 710.0)]
    cuts, _ = latest_gate_cuts([_rider(3, 1)], [finish, cp], 0.0)
    shown = apply_cuts([Crossings("finish", finish), Crossings("CP 1", cp)], cuts, [])
    assert [m.seconds for m in shown[1].marks] == [300.0]


def test_a_mark_set_aside_after_the_hidden_gate_goes_with_it():
    # The judge's 900 was kept, the chip's 901 set aside: both are the hidden gate.
    finish = [_mark("7", 100.0)]
    kept = [finish, [_mark("7", 900.0)]]
    cuts, _ = latest_gate_cuts([_rider(3, 1)], kept, 60.0)
    read = [
        Crossings("finish", finish),
        Crossings("CP 1", [*kept[1], _mark("7", 901.0)]),
    ]
    shown = apply_cuts(read, cuts, [])
    assert [len(s.marks) for s in shown] == [1, 0]


def test_a_finished_rider_keeps_his_marks_to_the_finish_and_none_after():
    fp = _rider(1, 1)
    fp.finished = True
    fp.finish_moment = 500.0
    finish = [_mark("7", 500.0)]
    cp = [_mark("7", 300.0), _mark("7", 800.0), _mark("7", 900.0, "DSQ")]
    cuts, hidden = latest_gate_cuts([fp], [finish, cp], 60.0)
    shown = apply_cuts([Crossings("finish", finish), Crossings("CP 1", cp)], cuts, [])
    assert hidden == set()
    assert [(m.seconds, m.action) for m in shown[1].marks] == [
        (300.0, "nextLap"),
        (900.0, "DSQ"),
    ]


def test_a_hidden_riders_dsq_reasons_lose_their_point():
    fp = _rider()
    fp.dsq_reasons = ["CP 2: cut the course", "finish: cut the course", "finish: x"]
    reasons_without_points([fp], {"7"})
    assert fp.dsq_reasons == ["cut the course", "x"]


def _write(path: Path, *lines: str) -> None:
    path.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")


def test_a_run_hides_a_riding_riders_latest_gate(tmp_path):
    cfg = RaceConfig()
    cfg.start_protocol_file = str(tmp_path / "start.txt")
    cfg.group_time_file = str(tmp_path / "groups.txt")
    cfg.finish_time_file = str(tmp_path / "finish.txt")
    cfg.group_protocol_file = str(tmp_path / "grp.html")
    cfg.absolute_protocol_file = str(tmp_path / "abs.html")
    cfg.use_interface_logger = cfg.use_file_logger = False
    cfg.hide_latest_gate = True
    _write(tmp_path / "start.txt", "7#Rider#M#3#1#2000#T#C##0#")
    _write(tmp_path / "groups.txt", "M#20000 10:00:00.000#")
    _write(
        tmp_path / "finish.txt",
        "7#20000 10:30:00.000#nextLap#",
        "7#20000 11:00:00.000#nextLap#",
    )
    log: list[str] = []
    worker = _GenerateWorker(cfg)
    worker.log_message.connect(log.append)
    worker.run()
    html = (tmp_path / "grp.html").read_text(encoding="utf-8")
    # Both laps took half an hour: with the latest gate shown there would be two.
    assert html.count("00:30:00.0") == 1
    assert any("latest gate of 1 rider(s)" in line for line in log)


def test_a_heats_start_is_held_back_with_its_marks():
    now_local = DAY + 4 * 3600.0
    marks = [_mark("7", now_local - 3590.0), _mark("8", now_local - 590.0)]
    starts = [
        GroupStartElement("Men - 1/2 final 1", now_local - 3600.0),
        GroupStartElement("Men - 1/2 final 2", now_local - 600.0),
        GroupStartElement("Men - Final", 36000.0),
    ]
    kept, started, log = hold_back_heats(marks, starts, 30, standard_utc(now_local))
    assert [m.competitor_id for m in kept] == ["7"]
    assert [s.group_id for s in started] == ["Men - 1/2 final 1"]
    assert (
        "INFO: 1 heat start(s) of the last 30 minute(s) held back by the delay" in log
    )
    assert any("heat Men - Final: a start with no day" in line for line in log)


def _clock(seconds: float) -> str:
    t = int(seconds)
    return f"{t // 86400} {t % 86400 // 3600:02d}:{t % 3600 // 60:02d}:{t % 60:02d}.000"


def _heat(page: str, title: str, end: str) -> str:
    text = re.sub(r"<[^>]+>", " ", page)
    return text[text.index(title) : text.index(end)]


def test_a_heat_ridden_within_the_delay_reads_as_not_ridden_yet(tmp_path):
    # Standard local time now, as the chronometer writes it (R7).
    now = time.time() - time.timezone
    semi1, semi2 = now - 7200.0, now - 600.0
    _write(
        tmp_path / "start.txt",
        *(f"{100 + p}#Rider {p}#Men#1#1#1990#Team#City##{p}#" for p in range(1, 9)),
    )
    _write(tmp_path / "ladders.txt", "Men#4#2#")
    _write(
        tmp_path / "groups.txt",
        f"Men - 1/2 final 1#{_clock(semi1)}#",
        f"Men - 1/2 final 2#{_clock(semi2)}#",
    )
    _write(
        tmp_path / "results.txt",
        *(f"{b}#{_clock(semi1 + i)}#finish#" for i, b in enumerate(SEMI1, 1)),
        *(f"{b}#{_clock(semi2 + i)}#finish#" for i, b in enumerate(SEMI2, 1)),
    )
    cfg = RaceConfig()
    cfg.race_type = RACE_TYPE_ELIMINATOR_FINALS
    cfg.start_protocol_file = str(tmp_path / "start.txt")
    cfg.eliminator_ladder_file = str(tmp_path / "ladders.txt")
    cfg.group_time_file = str(tmp_path / "groups.txt")
    cfg.finish_time_file = str(tmp_path / "results.txt")
    cfg.group_protocol_file = str(tmp_path / "grp.html")
    cfg.use_interface_logger = cfg.use_file_logger = False
    cfg.publish_delay_minutes = 30
    cfg.hide_latest_gate = True
    log: list[str] = []
    worker = _GenerateWorker(cfg)
    worker.log_message.connect(log.append)
    worker.run()
    page = (tmp_path / "grp.html").read_text(encoding="utf-8")
    assert "00:00:01.0" in _heat(page, "1/2 final 1", "Final")
    second = _heat(page, "1/2 final 2", "Small final")
    assert "00:00:0" not in second and "DNF" not in second
    assert (
        "INFO: 1 heat start(s) of the last 30 minute(s) held back by the delay" in log
    )
    assert any("Eliminator Finals do not hide" in line for line in log)
    # The chronometer's heat list is the ladders' names: the delay changes none.
    heats = (tmp_path / "heats.txt").read_text(encoding="utf-8").splitlines()
    assert "Men - 1/2 final 2" in heats and "Men - Final" in heats


SEMI1 = ["101", "105", "104", "108"]
SEMI2 = ["102", "106", "103", "107"]


def test_a_finish_set_aside_within_the_delay_passes_to_no_kept_mark(tmp_path):
    # The chip (10) crossed 31 minutes ago, the judge (90) marked the finish 29.5
    # minutes ago: one crossing, but with a 30-minute delay the finish is not yet out.
    now = time.time() - time.timezone
    _write(tmp_path / "start.txt", "7#Rider#M#3#1#2000#T#C##0#")
    _write(tmp_path / "groups.txt", f"M#{_clock(now - 7200.0)}#")
    _write(tmp_path / "finish.txt", f"7#{_clock(now - 1860.0)}#nextLap#")
    _write(tmp_path / "finish.source.txt", "device_id=chips", "priority=10")
    judge = tmp_path / "finish.sources" / "judge"
    judge.mkdir(parents=True)
    _write(judge / "results.txt", f"7#{_clock(now - 1770.0)}#finish#")
    _write(judge / "results.source.txt", "device_id=judge", "priority=90")
    cfg = RaceConfig()
    cfg.start_protocol_file = str(tmp_path / "start.txt")
    cfg.group_time_file = str(tmp_path / "groups.txt")
    cfg.finish_time_file = str(tmp_path / "finish.txt")
    cfg.group_protocol_file = str(tmp_path / "grp.html")
    cfg.absolute_protocol_file = str(tmp_path / "abs.html")
    cfg.use_interface_logger = cfg.use_file_logger = False
    cfg.minimal_time_for_lap = 120
    cfg.publish_delay_minutes = 30
    log: list[str] = []
    worker = _GenerateWorker(cfg)
    worker.log_message.connect(log.append)
    worker.run()
    assert any("held back by the delay" in line for line in log)
    assert not any("passes to the kept mark" in line for line in log)
    cfg.publish_delay_minutes = 0
    log.clear()
    worker = _GenerateWorker(cfg)
    worker.log_message.connect(log.append)
    worker.run()
    assert any("passes to the kept mark" in line for line in log)
