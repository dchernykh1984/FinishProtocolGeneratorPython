"""Timing sources with priorities (specs/002-source-priorities, R2-R4)."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.models import (
    FinishCompetitorElement,
    GroupStartElement,
    Source,
    StartProtocolElement,
)
from app.sources import (
    SourceError,
    choose_group_starts,
    choose_marks,
    crossing_marks,
    data_file_of,
    group_starts,
    is_fetch_name,
    read_sidecar,
    read_stream,
    safe_name,
    sidecar_path,
    sources_dir,
)


def _write(path: Path, *lines: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
    return path


def _sidecar(folder: Path, name: str, device: str, priority: int, **more: str) -> None:
    extra = "".join(f"{k}={v}\n" for k, v in more.items())
    (folder / name).parent.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(
        f"device_id={device}\npriority={priority}\n{extra}", encoding="utf-8"
    )


def _mark(number: str, seconds: float, priority: int, action: str = "nextLap"):
    mark = FinishCompetitorElement(number, seconds, action)
    mark.source = Source(f"dev{priority}", priority, "folder")
    return mark


def _rider(number: str, stages: int = 1) -> StartProtocolElement:
    return StartProtocolElement.from_line(f"{number}#Rider#M#1#{stages}#####0#")


# --- names -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "sidecar", "folder"),
    [
        ("results.txt", "results.source.txt", "results.sources"),
        ("RESULTS.TXT", "RESULTS.source.txt", "RESULTS.sources"),
        ("finish.day1", "finish.day1.source.txt", "finish.day1.sources"),
        ("finish", "finish..source.txt", "finish..sources"),
    ],
)
def test_side_names_follow_the_chronometers_rule(name, sidecar, folder):
    path = Path("/race") / name
    assert sidecar_path(path).name == sidecar
    assert sources_dir(path).name == folder


@pytest.mark.parametrize(
    ("sidecar", "names", "data"),
    [
        ("results.source.txt", ["results.TXT", "results.source.txt"], "results.TXT"),
        ("finish.day1.source.txt", ["finish.day1"], "finish.day1"),
        ("finish..source.txt", ["finish"], "finish"),
        ("lines.source.txt", ["other.txt"], None),
    ],
)
def test_a_sidecar_names_its_data_file(sidecar, names, data):
    assert data_file_of(Path(sidecar), names) == data


def test_a_safe_name_stays_inside_the_folder_and_apart():
    name = safe_name("site-", "../evil id")
    assert name.startswith("site-.._evil_id-")
    assert "/" not in name
    assert safe_name("site-", "A") != safe_name("site-", "a")
    assert is_fetch_name("site-", name)
    assert not is_fetch_name("site-", "site-start")


# --- sidecar ---------------------------------------------------------------


def test_a_sidecar_is_read_and_an_unknown_key_ignored(tmp_path):
    path = _write(
        tmp_path / "results.source.txt",
        "device_id=chrono-1",
        "priority=10",
        "stream=crossings",
        "point=2",
        "colour=blue",
    )
    side = read_sidecar(path)
    assert (side.device_id, side.priority, side.stream, side.point) == (
        "chrono-1",
        10,
        "crossings",
        2,
    )


@pytest.mark.parametrize(
    "line",
    ["priority=0", "priority=100", "priority=ten", "point=-1", "stream=x", "junk"],
)
def test_a_sidecar_with_a_value_it_cannot_read_is_refused(tmp_path, line):
    path = _write(tmp_path / "x.source.txt", "device_id=a", line)
    with pytest.raises(SourceError):
        read_sidecar(path)


def test_a_sidecar_without_a_priority_has_the_default(tmp_path):
    assert read_sidecar(_write(tmp_path / "x.source.txt", "device_id=a")).priority == 50


# --- reading a stream (R4) ---------------------------------------------------


def test_a_stream_with_no_folder_is_read_as_today(tmp_path):
    file = _write(tmp_path / "finish.txt", "1#0 10:00:00.000#nextLap#")
    read = read_stream(str(file), "crossings", 0)
    assert read.lines == ["1#0 10:00:00.000#nextLap#"]
    assert read.sources == [None]
    assert read.log == []


def test_each_line_of_the_file_is_of_the_device_holding_it(tmp_path):
    file = _write(
        tmp_path / "finish.txt",
        "1#0 10:00:00.000#nextLap#",
        "2#0 10:00:01.000#nextLap#",
        "3#0 10:00:02.000#nextLap#",
    )
    folder = sources_dir(file)
    _write(folder / "site-a-00000000" / "lines.txt", "1#0 10:00:00.000#nextLap#")
    _sidecar(folder / "site-a-00000000", "lines.source.txt", "a", 10)
    _write(folder / "site-b-00000000" / "lines.txt", "2#0 10:00:01.000#nextLap#")
    _sidecar(folder / "site-b-00000000", "lines.source.txt", "b", 20)
    read = read_stream(str(file), "crossings", 0, from_site=True)
    assert [s.device_id if s else None for s in read.sources] == [
        "a",
        "b",
        "finish.txt",
    ]
    assert read.sources[2].priority == 50
    assert any("1 line(s) are the file's own" in m for m in read.log)
    assert read.log[0].startswith("WARNING")  # a fetch's folder: seen as broken


def test_two_identical_lines_of_two_devices_are_one_each(tmp_path):
    line = "1#0 10:00:00.000#nextLap#"
    file = _write(tmp_path / "finish.txt", line, line)
    folder = sources_dir(file)
    for name, prio in (("main", 10), ("backup", 20)):
        _write(folder / name / "results.txt", line)
        _sidecar(folder / name, "results.source.txt", name, prio)
    read = read_stream(str(file), "crossings", 0)
    # Sub-folders by name: backup before main.
    assert [s.device_id for s in read.sources] == ["backup", "main"]


def test_a_device_none_of_whose_lines_is_in_the_file_adds_them(tmp_path):
    file = _write(tmp_path / "finish.txt", "1#0 10:00:00.000#nextLap#")
    folder = sources_dir(file)
    _write(folder / "backup" / "results.txt", "1#0 10:00:00.200#nextLap#")
    _sidecar(folder / "backup", "results.source.txt", "backup", 20)
    read = read_stream(str(file), "crossings", 0)
    assert read.lines == ["1#0 10:00:00.000#nextLap#", "1#0 10:00:00.200#nextLap#"]
    assert read.sources[1].device_id == "backup"
    assert any("device backup adds its 1 line(s)" in m for m in read.log)


def test_a_device_written_into_the_file_adds_nothing(tmp_path):
    file = _write(tmp_path / "finish.txt", "1#0 10:00:00.000#nextLap#")
    folder = sources_dir(file)
    _write(
        folder / "main" / "results.txt",
        "1#0 10:00:00.000#nextLap#",
        "2#0 10:00:05.000#nextLap#",
    )
    _sidecar(folder / "main", "results.source.txt", "main", 10)
    read = read_stream(str(file), "crossings", 0)
    assert read.lines == ["1#0 10:00:00.000#nextLap#"]
    assert any("taken as written into the file: 1 of its 2" in m for m in read.log)


def test_a_fetchs_device_never_adds(tmp_path):
    file = _write(tmp_path / "finish.txt", "1#0 10:00:00.000#nextLap#")
    folder = sources_dir(file)
    _write(folder / "site-x-00000000" / "lines.txt", "5#0 11:00:00.000#nextLap#")
    _sidecar(folder / "site-x-00000000", "lines.source.txt", "x", 10)
    read = read_stream(str(file), "crossings", 0, from_site=True)
    assert read.lines == ["1#0 10:00:00.000#nextLap#"]


def test_ftp_sub_folders_are_not_read_while_the_stream_comes_from_the_site(tmp_path):
    file = _write(tmp_path / "finish.txt", "1#0 10:00:00.000#nextLap#")
    folder = sources_dir(file)
    _write(folder / "ftp-old-00000000" / "lines.txt", "9#0 09:00:00.000#nextLap#")
    _sidecar(folder / "ftp-old-00000000", "lines.source.txt", "old", 10)
    read = read_stream(str(file), "crossings", 0, from_site=True)
    assert read.lines == ["1#0 10:00:00.000#nextLap#"]
    assert any("left from an FTP stream" in m for m in read.log)
    read = read_stream(str(file), "crossings", 0)
    assert "9#0 09:00:00.000#nextLap#" in read.lines


def test_no_file_reads_every_device(tmp_path):
    file = tmp_path / "finish.txt"
    folder = sources_dir(file)
    _write(folder / "a" / "results.txt", "1#0 10:00:00.000#nextLap#")
    _sidecar(folder / "a", "results.source.txt", "a", 10)
    _write(folder / "site-b-00000000" / "lines.txt", "2#0 10:00:01.000#nextLap#")
    _sidecar(folder / "site-b-00000000", "lines.source.txt", "b", 20)
    read = read_stream(str(file), "crossings", 0)
    assert read.lines == ["1#0 10:00:00.000#nextLap#", "2#0 10:00:01.000#nextLap#"]


def test_a_sub_folder_that_cannot_be_read_turns_priorities_off(tmp_path):
    file = _write(tmp_path / "finish.txt", "1#0 10:00:00.000#nextLap#")
    folder = sources_dir(file)
    _write(folder / "bad" / "results.txt", "1#0 10:00:00.000#nextLap#")
    _write(folder / "bad" / "results.source.txt", "priority=1O")
    read = read_stream(str(file), "crossings", 0)
    assert not read.priorities
    assert read.lines == ["1#0 10:00:00.000#nextLap#"]
    assert any(m.startswith("ERROR") and "bad" in m for m in read.log)


def test_a_sub_folder_with_two_data_files_and_no_sidecar_cannot_be_read(tmp_path):
    file = _write(tmp_path / "finish.txt", "1#0 10:00:00.000#nextLap#")
    folder = sources_dir(file)
    _write(folder / "two" / "a.txt", "1#0 10:00:00.000#nextLap#")
    _write(folder / "two" / "b.txt", "1#0 10:00:00.000#nextLap#")
    read = read_stream(str(file), "crossings", 0)
    assert not read.priorities


def test_a_sub_folder_with_one_data_file_and_no_sidecar_is_a_device_at_50(tmp_path):
    file = _write(tmp_path / "finish.txt", "1#0 10:00:00.000#nextLap#")
    folder = sources_dir(file)
    _write(folder / "laptop" / "results.txt", "2#0 10:00:00.000#nextLap#")
    _write(folder / "laptop" / "results.chip_reads.txt", "whatever")
    read = read_stream(str(file), "crossings", 0)
    assert read.priorities
    assert read.sources[1] == Source("laptop", 50, "folder")


def test_a_device_of_another_stream_is_not_read(tmp_path):
    file = _write(tmp_path / "finish.txt", "1#0 10:00:00.000#nextLap#")
    folder = sources_dir(file)
    _write(folder / "g" / "results.txt", "M#0 10:00:00.000#")
    _sidecar(folder / "g", "results.source.txt", "g", 10, stream="groups")
    read = read_stream(str(file), "crossings", 0)
    assert read.lines == ["1#0 10:00:00.000#nextLap#"]
    assert any(m.startswith("ERROR") and "groups" in m for m in read.log)


def test_the_files_own_sidecar_names_its_lines(tmp_path):
    file = _write(tmp_path / "results.txt", "1#0 10:00:00.000#nextLap#")
    _sidecar(tmp_path, "results.source.txt", "chrono", 5)
    read = read_stream(str(file), "crossings", 0)
    assert read.sources == [Source("chrono", 5, "folder")]


def test_file_only_reads_the_file_and_names_what_it_leaves_out(tmp_path):
    file = _write(tmp_path / "finish.txt", "1#0 10:00:00.000#nextLap#")
    folder = sources_dir(file)
    _write(folder / "backup" / "results.txt", "1#0 10:00:00.200#nextLap#")
    _sidecar(folder / "backup", "results.source.txt", "backup", 20)
    read = read_stream(str(file), "crossings", 0, file_only=True)
    assert read.lines == ["1#0 10:00:00.000#nextLap#"]
    assert any("leaves out the lines backup add" in m for m in read.log)


def test_marks_and_starts_carry_their_sources(tmp_path):
    file = _write(tmp_path / "groups.txt", "M#0 10:00:00.000#")
    _sidecar(tmp_path, "groups.source.txt", "starter", 3)
    starts = group_starts(read_stream(str(file), "groups"))
    assert starts[0].source == Source("starter", 3, "folder")
    file = _write(tmp_path / "finish.txt", "1#0 10:00:00.000#nextLap#")
    marks = crossing_marks(read_stream(str(file), "crossings", 0))
    assert marks[0].source is None


# --- the choice (R2) ---------------------------------------------------------


def test_of_one_crossing_the_smaller_numbers_mark_is_kept():
    marks = [_mark("1", 100.0, 20), _mark("1", 100.4, 10), _mark("1", 400.0, 20)]
    kept, warnings = choose_marks(marks, 30.0, [_rider("1")], "finish")
    assert [m.seconds for m in kept] == [100.4, 400.0]
    assert len(warnings) == 1
    assert "set aside" in warnings[0] and "dev20" in warnings[0]


def test_equal_priorities_keep_every_mark():
    marks = [_mark("1", 100.0, 10), _mark("1", 100.4, 10)]
    kept, warnings = choose_marks(marks, 30.0, [_rider("1")], "finish")
    assert kept == marks and warnings == []


def test_no_window_sets_nothing_aside():
    marks = [_mark("1", 100.0, 20), _mark("1", 100.4, 10)]
    kept, _ = choose_marks(marks, 0.0, [_rider("1")], "finish")
    assert len(kept) == 2


def test_priorities_not_applied_keep_every_mark():
    marks = [_mark("1", 100.0, 20), _mark("1", 100.4, 10)]
    kept, _ = choose_marks(marks, 30.0, [_rider("1")], "finish", applied=False)
    assert len(kept) == 2


def test_the_window_is_measured_from_the_groups_first_mark():
    marks = [_mark("1", 100.0, 10), _mark("1", 125.0, 20), _mark("1", 135.0, 20)]
    kept, warnings = choose_marks(marks, 30.0, [_rider("1")], "finish")
    # 135 is 35 s after the group's first mark: a crossing of its own.
    assert [m.seconds for m in kept] == [100.0, 135.0]
    assert len(warnings) == 1


def test_a_dsq_mark_is_never_set_aside():
    marks = [_mark("1", 100.0, 10), _mark("1", 101.0, 20, action="DSQ")]
    kept, warnings = choose_marks(marks, 30.0, [_rider("1")], "finish")
    assert len(kept) == 2 and warnings == []


def test_a_stage_lines_numbers_are_one_rider():
    marks = [_mark("100", 100.0, 20), _mark("101", 100.5, 10)]
    kept, _ = choose_marks(marks, 30.0, [_rider("100", stages=2)], "finish")
    assert [m.competitor_id for m in kept] == ["101"]


def test_a_finish_set_aside_passes_to_the_kept_mark():
    marks = [_mark("1", 100.0, 20, action="finish"), _mark("1", 100.5, 10)]
    kept, warnings = choose_marks(marks, 30.0, [_rider("1")], "finish")
    assert kept[0].action == "finish" and kept[0].seconds == 100.5
    assert marks[1].action == "nextLap"  # the input is not changed
    assert any("was a finish" in w for w in warnings)


def test_a_penalty_set_aside_passes_once_and_a_kept_one_stays():
    aside = _mark("1", 100.0, 20)
    aside.penalty = 30.0
    other = _mark("1", 100.2, 30)
    other.penalty = 60.0
    marks = [aside, other, _mark("1", 100.5, 10)]
    kept, warnings = choose_marks(marks, 30.0, [_rider("1")], "CP 1")
    assert [m.penalty for m in kept] == [30.0]
    assert any("passes to the kept mark" in w for w in warnings)
    assert any("keeps its own" in w for w in warnings)


def test_a_penalty_with_no_kept_mark_of_its_number_is_said():
    aside = _mark("101", 100.0, 20)
    aside.penalty = 30.0
    marks = [aside, _mark("100", 100.5, 10)]
    kept, warnings = choose_marks(marks, 30.0, [_rider("100", stages=2)], "CP 1")
    assert kept[0].penalty == 0
    assert any("no kept mark of its number" in w for w in warnings)


def test_kept_marks_come_in_the_order_read():
    marks = [_mark("2", 50.0, 10), _mark("1", 100.5, 20), _mark("1", 100.0, 10)]
    kept, _ = choose_marks(marks, 30.0, [_rider("1"), _rider("2")], "finish")
    assert [(m.competitor_id, m.seconds) for m in kept] == [("2", 50.0), ("1", 100.0)]


def test_of_a_groups_starts_the_smaller_numbers_are_kept():
    starts = [
        GroupStartElement("M", 100.0, source=Source("judge", 20)),
        GroupStartElement("M", 101.0, source=Source("gun", 10)),
        GroupStartElement("W", 200.0, source=Source("judge", 20)),
    ]
    kept, warnings = choose_group_starts(starts)
    assert [(s.group_id, s.seconds) for s in kept] == [("M", 101.0), ("W", 200.0)]
    assert len(warnings) == 1 and "group M" in warnings[0]


# --- a fetch's folder (R5) -----------------------------------------------------


def test_a_fetch_writes_each_device_then_the_file_and_drops_its_leftovers(tmp_path):
    from app.http_io import SiteDevice
    from app.sources import write_fetched

    file = tmp_path / "finish.txt"
    folder = sources_dir(file)
    stale = folder / safe_name("site-", "gone")
    _write(stale / "lines.txt", "x")
    _write(folder / "site-start" / "lines.txt", "kept: the referee's")
    devices = [
        SiteDevice("chrono#1", 10, ["1#0 10:00:00.000#nextLap#"]),
        SiteDevice("online-judge", 90, ["2#0 10:00:01.000#nextLap#"]),
    ]
    write_fetched(str(file), devices, "crossings", 0)
    assert file.read_text(encoding="utf-8").splitlines() == [
        "1#0 10:00:00.000#nextLap#",
        "2#0 10:00:01.000#nextLap#",
    ]
    assert not stale.exists()
    assert (folder / "site-start").is_dir()
    sub = folder / safe_name("site-", "chrono#1")
    side = read_sidecar(sub / "lines.source.txt")
    assert (side.device_id, side.priority, side.stream, side.point) == (
        "chrono1",
        10,
        "crossings",
        0,
    )
    read = read_stream(str(file), "crossings", 0, from_site=True)
    assert [s.priority for s in read.sources] == [10, 90]
    assert not any(message.startswith("ERROR") for message in read.log)


def test_a_fetch_keeps_a_copy_of_a_file_it_did_not_write_itself(tmp_path, monkeypatch):
    from app.http_io import SiteDevice
    from app.sources import write_fetched

    monkeypatch.chdir(tmp_path)  # temp/ is made beside the program
    file = tmp_path / "groups.txt"
    _write(file, "M#0 10:00:00.000#", "typed by hand")
    before = file.read_bytes()

    def fetch(*lines):
        return write_fetched(str(file), [SiteDevice("chrono", 10, [*lines])], "groups")

    kept = fetch()  # the site has nothing yet
    assert file.read_text(encoding="utf-8") == ""
    assert kept.parent == tmp_path / "temp"
    assert kept.read_bytes() == before
    # what a fetch wrote is on the site: replaced every 30 seconds, never copied
    assert fetch("M#0 10:00:00.000#") is None
    assert fetch("M#0 10:00:00.000#", "W#0 10:05:00.000#") is None
    # corrected by hand since: another copy, beside the first
    _write(file, "M#0 10:00:01.000#")
    again = fetch("M#0 10:00:00.000#", "W#0 10:05:00.000#")
    assert again.read_text(encoding="utf-8").splitlines() == ["M#0 10:00:01.000#"]
    assert sorted((tmp_path / "temp").iterdir()) == sorted([kept, again])


def test_a_fetch_that_cannot_keep_a_copy_leaves_the_file_as_it_was(
    tmp_path, monkeypatch
):
    from app.sources import replace_from_site

    monkeypatch.chdir(tmp_path)
    file = tmp_path / "start.txt"
    _write(file, "12#Rider#")
    _write(tmp_path / "temp", "a file where the folder should be")
    with pytest.raises(OSError):
        replace_from_site(file, [])
    assert file.read_text(encoding="utf-8").splitlines() == ["12#Rider#"]
    # the same lines lose nothing: no copy is asked for
    assert replace_from_site(file, ["12#Rider#"]) is None


def test_a_fetch_with_no_devices_leaves_no_empty_folder(tmp_path):
    from app.sources import write_fetched

    file = tmp_path / "groups.txt"
    _write(sources_dir(file) / safe_name("site-", "old") / "lines.txt", "M#")
    write_fetched(str(file), [], "groups")
    assert file.read_text(encoding="utf-8") == ""
    assert not sources_dir(file).exists()


# --- disagreements (R11) -------------------------------------------------------


def _at(number: str, seconds: float, source: Source):
    return FinishCompetitorElement(number, seconds, "nextLap", source=source)


CHIPS = Source("chips", 30, "site")
JUDGE = Source("online-judge", 90, "site")


def test_each_crossing_one_source_has_and_the_other_not_is_said():
    from app.sources import Crossings, disagreements

    marks = [
        _at("7", 100.0, CHIPS),
        _at("7", 100.5, JUDGE),
        _at("7", 400.0, JUDGE),  # the chips missed lap 2
        _at("7", 700.0, CHIPS),  # the judge missed lap 3
        _at("7", 700.2, CHIPS),
        _at("8", 1000.0, CHIPS),
        _at("8", 1000.1, JUDGE),
    ]
    lines = disagreements([Crossings("finish", marks)], [_rider("7")], 30.0)
    assert len(lines) == 3
    assert any("chips" in line and "has a crossing" in line for line in lines)
    assert (
        sum("online-judge (priority 90) has a crossing" in line for line in lines) == 1
    )


def test_a_source_switched_on_late_is_compared_from_when_it_began():
    from app.sources import Crossings, disagreements

    marks = [
        _at("7", 100.0, CHIPS),
        _at("7", 500.0, CHIPS),
        _at("7", 500.3, JUDGE),
    ]
    assert disagreements([Crossings("finish", marks)], [], 30.0) == []


def test_with_no_window_the_counts_are_compared():
    from app.sources import Crossings, disagreements

    marks = [
        _at("7", 100.0, CHIPS),
        _at("7", 500.0, CHIPS),
        _at("7", 100.0, JUDGE),
        _at("7", 300.0, JUDGE),
        _at("7", 500.0, JUDGE),
    ]
    lines = disagreements([Crossings("CP 1", marks)], [], 0.0)
    assert lines == [
        "WARNING: 7 at CP 1: chips (priority 30) has 2 crossing(s), "
        "online-judge (priority 90) has 3"
    ]


@pytest.mark.parametrize("own_sidecar", [False, True])
def test_the_files_own_lines_are_compared_with_no_device(tmp_path, own_sidecar):
    from app.sources import Crossings, disagreements

    file = _write(tmp_path / "finish.txt", "7#0 10:00:00.000#nextLap#")
    if own_sidecar:
        # The file's lines are its own even when its sidecar names their device.
        _sidecar(tmp_path, "finish.source.txt", "main", 10)
    folder = sources_dir(file)
    _write(
        folder / "backup" / "results.txt",
        "7#0 10:00:00.200#nextLap#",
        "9#0 10:05:02.000#nextLap#",
    )
    _sidecar(folder / "backup", "results.source.txt", "backup", 20)
    read = read_stream(str(file), "crossings", 0)
    stream = Crossings("finish", crossing_marks(read), read.priorities, read.added)
    lines = disagreements([stream], [], 30.0)
    assert lines == [
        "WARNING: the file has no mark of 9 at finish near 10:05:02.000; "
        "backup (priority 20) has"
    ]


def test_a_dsq_times_nothing():
    from app.sources import Crossings, disagreements

    marks = [
        _at("7", 100.0, CHIPS),
        FinishCompetitorElement("7", 900.0, "DSQ", source=JUDGE),
    ]
    assert disagreements([Crossings("finish", marks)], [], 30.0) == []


def test_a_device_id_loses_every_line_break_a_sidecar_reader_knows(tmp_path):
    from app.sources import sidecar_lines, write_lines

    breaks = "".join(
        chr(c) for c in range(0x3000) if len(f"a{chr(c)}b".splitlines()) == 2
    )
    path = tmp_path / "x.source.txt"
    write_lines(path, sidecar_lines(f"chip{breaks}#a", 20, "crossings", 0))
    side = read_sidecar(path)
    assert (side.device_id, side.priority) == ("chipa", 20)
