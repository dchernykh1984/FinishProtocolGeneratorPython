"""Timing sources: who made each line of a stream, and which marks a run keeps.

specs/002-source-priorities: research R2-R4, contracts/local-sources.md. A stream's
file stays its list; a folder beside it says which device made each line and adds
what the file lacks. Of marks of one crossing from sources of different priorities
the smallest number's are kept. A stream with no folder and no sidecar is read as
before, its marks with no source, and nothing here changes its run.
"""

from __future__ import annotations

import hashlib
import math
import re
import shutil
import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Protocol

from app.models import (
    DEFAULT_PRIORITY,
    INF,
    ONLINE_JUDGE,
    FinishCompetitorElement,
    FinishProtocolElement,
    GroupStartElement,
    Source,
    StartProtocolElement,
)
from app.paths import app_path
from app.protocol_rows import format_time

STREAM_CROSSINGS = "crossings"
STREAM_GROUPS = "groups"

ORIGIN_SITE = "site"
ORIGIN_FTP = "ftp"
ORIGIN_FOLDER = "folder"
#: The lines of a stream's file no device holds: no device, compared with none.
ORIGIN_FILE = "file"

SITE_PREFIX = "site-"
FTP_PREFIX = "ftp-"
#: The names a fetch or an FTP action gives a device's pair in its sub-folder.
DATA_NAME = "lines.txt"
SIDECAR_NAME = "lines.source.txt"

_SIDECAR_ENDING = ".source.txt"
_MAX_DEVICE_ID = 64
_SAFE = re.compile(r"[^A-Za-z0-9._-]")
_SAFE_LENGTH = 40
_HASH_DIGITS = 8


def _side_name(name: str, kind: str, ending: str) -> str:
    """``side_file``'s rule: ``results.txt`` -> ``results.<kind>.<ending>``.

    Only a ``.txt`` ending is dropped; a name with no ending keeps an empty one, so
    ``finish`` and ``finish.txt`` stay apart (WindowsChronometerPython device_files).
    """
    if name.lower().endswith(".txt"):
        base = name[:-4]
    elif not Path(name).suffix:
        base = name + "."
    else:
        base = name
    return f"{base}.{kind}" + (f".{ending}" if ending else "")


def sidecar_path(path: Path) -> Path:
    """The sidecar beside a file of lines: ``results.txt`` -> ``results.source.txt``."""
    return path.with_name(_side_name(path.name, "source", "txt"))


def sources_dir(path: Path) -> Path:
    """The folder of devices beside a stream's file: ``results.sources``."""
    return path.with_name(_side_name(path.name, "sources", ""))


def safe_name(prefix: str, name: str) -> str:
    """A sub-folder's name for a device id or a server's name (R5, R9).

    Characters but letters, digits, ``.``, ``_`` and ``-`` become ``_``, cut to 40,
    then ``-`` and the first 8 hex digits of the SHA-256 of the whole name: no name
    reaches outside the folder or meets another on a disk blind to capitals.
    """
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:_HASH_DIGITS]
    return f"{prefix}{_SAFE.sub('_', name)[:_SAFE_LENGTH]}-{digest}"


def is_fetch_name(prefix: str, name: str) -> bool:
    """Whether a sub-folder's name is of the fetch's (or FTP action's) own pattern."""
    pattern = rf"{re.escape(prefix)}[A-Za-z0-9._-]{{0,{_SAFE_LENGTH}}}-[0-9a-f]{{8}}"
    return re.fullmatch(pattern, name) is not None


def data_file_of(sidecar: Path, names: list[str]) -> str | None:
    """The data file a sidecar ``<S>.source.txt`` describes, among ``names``.

    ``<S>.txt`` (its ending in any case), else ``<S>``, else, for ``<S>`` ending
    with a dot, ``<S>`` without it -- the inverse of :func:`sidecar_path`.
    """
    stem = sidecar.name[: -len(_SIDECAR_ENDING)]
    for name in names:
        if len(name) == len(stem) + 4 and name.startswith(stem + "."):
            if name[len(stem) + 1 :].lower() == "txt":
                return name
    if stem in names:
        return stem
    if stem.endswith(".") and stem[:-1] in names:
        return stem[:-1]
    return None


class SourceError(ValueError):
    """A sidecar or a device's sub-folder that cannot be read (R4 rule 4)."""


@dataclass(frozen=True)
class Sidecar:
    device_id: str
    priority: int
    stream: str
    point: int | None


def _whole(value: str, low: int, high: int | None, key: str) -> int:
    if not (value.isascii() and value.isdecimal()):
        raise SourceError(f"{key}={value!r} is not a whole number")
    number = int(value)
    if number < low or (high is not None and number > high):
        bound = f"{low}-{high}" if high is not None else f"{low} or more"
        raise SourceError(f"{key}={value} is not {bound}")
    return number


def _sidecar_values(path: Path) -> dict[str, str]:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise SourceError(f"{path.name}: {exc}") from exc
    values: dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        key, sep, value = line.partition("=")
        if not sep:
            raise SourceError(f"{path.name}: {line!r} is not key=value")
        values[key.strip()] = value.strip()
    return values


def read_sidecar(path: Path) -> Sidecar:
    """A sidecar's device, priority, stream and point (contracts/local-sources.md).

    A key not known is ignored; a value that cannot be read makes the whole sidecar
    one that cannot be read, so a typo never raises a device above the others.
    """
    values = _sidecar_values(path)
    device_id = values.get("device_id", "")
    if len(device_id) > _MAX_DEVICE_ID or "#" in device_id:
        raise SourceError(f"{path.name}: device_id is not up to 64 characters, no #")
    priority = DEFAULT_PRIORITY
    if "priority" in values:
        priority = _whole(values["priority"], 1, 99, "priority")
    stream = values.get("stream", "")
    if stream not in ("", STREAM_CROSSINGS, STREAM_GROUPS):
        raise SourceError(f"{path.name}: stream={stream!r} is not known")
    point = None
    if values.get("point", ""):
        point = _whole(values["point"], 0, None, "point")
    return Sidecar(device_id, priority, stream, point)


def read_lines(path: Path) -> list[str]:
    """A file's non-empty lines, decoded as the program reads every stream."""
    for encoding in ("utf-8-sig", "cp1251", "latin-1"):
        try:
            text = path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
        return [line for line in text.splitlines() if line.strip()]
    return []


def _origin(folder_name: str) -> str:
    if folder_name.startswith(SITE_PREFIX):
        return ORIGIN_SITE
    if folder_name.startswith(FTP_PREFIX):
        return ORIGIN_FTP
    return ORIGIN_FOLDER


@dataclass
class Device:
    """One device of a stream's folder: its sub-folder, its source and its lines."""

    folder: str
    source: Source
    lines: list[str]


def lone_data_file(names: list[str]) -> str | None:
    """A sub-folder's one data file when it has no sidecar (R4 rule 4).

    The ``.txt`` file every other file there is a side file of; none when it holds
    no ``.txt`` file; :class:`SourceError` when two could be it.
    """
    texts = [name for name in names if name.lower().endswith(".txt")]
    if not texts:
        return None
    fitting = [
        text
        for text in texts
        if all(other.startswith(text[:-4] + ".") for other in names if other != text)
    ]
    if len(fitting) != 1:
        raise SourceError("two data files and no sidecar")
    return fitting[0]


@dataclass
class _Stream:
    name: str
    stream: str
    point: int | None


def _paired_device(
    sub: Path, sidecar: Path, data: str, want: _Stream, log: list[str]
) -> Device | None:
    side = read_sidecar(sidecar)
    if side.stream and side.stream != want.stream:
        log.append(
            f"ERROR: {want.name}: device {sub.name} is of the {side.stream} stream, "
            f"not this one's ({want.stream}); it is not read"
        )
        return None
    if want.point is not None and side.point is not None and side.point != want.point:
        log.append(
            f"WARNING: {want.name}: device {sub.name} names point {side.point}; read "
            f"as point {want.point}, where it was placed"
        )
    try:
        lines = read_lines(sub / data)
    except OSError as exc:
        raise SourceError(f"{data}: {exc}") from exc
    source = Source(side.device_id or sub.name, side.priority, _origin(sub.name))
    return Device(sub.name, source, lines)


def _read_device(sub: Path, want: _Stream, log: list[str]) -> Device | None:
    """A sub-folder's device; None for one that holds none (yet)."""
    try:
        names = sorted(item.name for item in sub.iterdir() if item.is_file())
    except OSError as exc:
        raise SourceError(str(exc)) from exc
    sidecars = [name for name in names if name.lower().endswith(_SIDECAR_ENDING)]
    pairs = [
        (sub / name, data)
        for name in sidecars
        if (data := data_file_of(sub / name, names)) is not None
    ]
    if len(pairs) > 1:
        raise SourceError("two pairs of a data file and its sidecar")
    if pairs:
        return _paired_device(sub, pairs[0][0], pairs[0][1], want, log)
    if sidecars:
        # Merge+Remove's: a sidecar whose data file has not come yet is no device.
        return None
    data = lone_data_file(names)
    if data is None:
        return None
    log.append(
        f"WARNING: {want.name}: device {sub.name} has no sidecar; read at the "
        f"default priority, {DEFAULT_PRIORITY}"
    )
    try:
        lines = read_lines(sub / data)
    except OSError as exc:
        raise SourceError(f"{data}: {exc}") from exc
    return Device(
        sub.name, Source(sub.name, DEFAULT_PRIORITY, _origin(sub.name)), lines
    )


@dataclass
class StreamLines:
    """A stream's lines in the order a run reads them, and the source of each."""

    lines: list[str] = field(default_factory=list)
    sources: list[Source | None] = field(default_factory=list)
    #: Every device read, the one the file's own sidecar names too (R11).
    devices: list[Source] = field(default_factory=list)
    #: False when a sub-folder or a sidecar could not be read (R4 rule 4).
    priorities: bool = True
    log: list[str] = field(default_factory=list)
    #: The indices of the lines a device adds after the file's (R4 rule 2).
    added: set[int] = field(default_factory=set)

    def add(self, line: str, source: Source | None) -> None:
        self.lines.append(line)
        self.sources.append(source)


def _devices(
    folder: Path, want: _Stream, from_site: bool, out: StreamLines
) -> list[Device]:
    if not folder.is_dir():
        return []
    devices: list[Device] = []
    leftovers: list[str] = []
    for sub in sorted(item for item in folder.iterdir() if item.is_dir()):
        if from_site and sub.name.startswith(FTP_PREFIX):
            leftovers.append(sub.name)
            continue
        try:
            device = _read_device(sub, want, out.log)
        except SourceError as exc:
            out.log.append(
                f"ERROR: {want.name}: device {sub.name} cannot be read ({exc}); the "
                "stream is read with the others and its priorities are not applied"
            )
            out.priorities = False
            continue
        if device is not None:
            devices.append(device)
    if leftovers:
        out.log.append(
            f"WARNING: {want.name}: {', '.join(leftovers)} left from an FTP stream "
            "are not read while the stream comes from the site"
        )
    return devices


def _own_source(path: Path, want: _Stream, out: StreamLines) -> Source:
    """The lines no device holds: of the file's sidecar's device, else the file's."""
    sidecar = sidecar_path(path)
    if sidecar.is_file():
        try:
            side = read_sidecar(sidecar)
        except SourceError as exc:
            out.log.append(
                f"ERROR: {want.name}: {sidecar.name} cannot be read ({exc}); the "
                "stream's priorities are not applied"
            )
            out.priorities = False
        else:
            source = Source(side.device_id or path.name, side.priority, ORIGIN_FOLDER)
            out.devices.append(source)
            return source
    return Source(path.name, DEFAULT_PRIORITY, ORIGIN_FILE)


def _attribute(
    file_lines: list[str], devices: list[Device], own: Source, out: StreamLines
) -> list[int]:
    """Rule 1: each line of the file is of the first device holding it."""
    left = [Counter(device.lines) for device in devices]
    matched = [0] * len(devices)
    own_count = 0
    for line in file_lines:
        for index, counter in enumerate(left):
            if counter[line] > 0:
                counter[line] -= 1
                matched[index] += 1
                out.add(line, devices[index].source)
                break
        else:
            own_count += 1
            out.add(line, own)
    if own_count and own.origin == ORIGIN_FILE:
        fetched = any(device.source.origin == ORIGIN_SITE for device in devices)
        level = "WARNING" if fetched else "INFO"
        out.log.append(
            f"{level}: {own.device_id}: {own_count} line(s) are the file's own, at "
            f"priority {own.priority}"
        )
    return matched


def _adds(
    devices: list[Device], matched: list[int], want: _Stream, out: StreamLines
) -> list[Device]:
    """Rule 2: the referee's and FTP devices none of whose lines is in the file."""
    adding: list[Device] = []
    for device, count in zip(devices, matched, strict=True):
        if device.source.origin == ORIGIN_SITE or not device.lines:
            continue
        if count == 0:
            adding.append(device)
            verdict = f"adds its {len(device.lines)} line(s)"
        else:
            verdict = f"is taken as written into the file: {count} of its "
            verdict += f"{len(device.lines)} line(s) are there"
        out.log.append(f"WARNING: {want.name}: device {device.folder} {verdict}")
    return adding


def read_stream(
    path: str,
    stream: str,
    point: int | None = None,
    *,
    from_site: bool = False,
    file_only: bool = False,
) -> StreamLines:
    """A stream's lines and their sources by R4.

    ``from_site`` says the stream comes from the site, so ``ftp-`` sub-folders left
    from an earlier FTP stream are not read. ``file_only`` is Number of Tries' and
    Eliminator Finals' way: the file's lines alone, the devices only named.
    """
    file = app_path(path)
    folder = sources_dir(file)
    out = StreamLines()
    if not folder.is_dir() and not sidecar_path(file).is_file():
        out.lines = read_lines(file)
        out.sources = [None] * len(out.lines)
        return out
    want = _Stream(file.name, stream, point)
    devices = _devices(folder, want, from_site, out)
    out.devices = [device.source for device in devices]
    own = _own_source(file, want, out)
    if not file.is_file():
        if file_only:
            out.log.append(
                f"WARNING: {want.name}: no file, only its devices' folder, which "
                "this run does not read"
            )
            return out
        for device in devices:
            for line in device.lines:
                out.add(line, device.source)
        return out
    matched = _attribute(read_lines(file), devices, own, out)
    adding = _adds(devices, matched, want, out)
    if file_only:
        if adding:
            names = ", ".join(device.folder for device in adding)
            out.log.append(
                f"WARNING: {want.name}: this run reads the file alone and leaves out "
                f"the lines {names} add"
            )
        return out
    for device in adding:
        for line in device.lines:
            out.added.add(len(out.lines))
            out.add(line, device.source)
    return out


def crossing_marks(read: StreamLines) -> list[FinishCompetitorElement]:
    """The stream's lines as marks, each with its source."""
    marks = []
    for line, source in zip(read.lines, read.sources, strict=True):
        mark = FinishCompetitorElement.from_line(line)
        mark.source = source
        marks.append(mark)
    return marks


def group_starts(read: StreamLines) -> list[GroupStartElement]:
    """The stream's lines as groups' starts, each with its source."""
    starts = []
    for line, source in zip(read.lines, read.sources, strict=True):
        start = GroupStartElement.from_line(line)
        start.source = source
        starts.append(start)
    return starts


def _clock(seconds: float) -> str:
    return format_time(seconds, 3, write_date=True)


def _named(source: Source | None) -> str:
    return source.label() if source is not None else "the file"


def _priority(mark: FinishCompetitorElement | GroupStartElement) -> int:
    return mark.source.priority if mark.source is not None else DEFAULT_PRIORITY


def several_priorities(
    marks: list[FinishCompetitorElement] | list[GroupStartElement],
) -> bool:
    return len({_priority(mark) for mark in marks if mark.source is not None}) > 1


def _rider_keys(start_list: list[StartProtocolElement]) -> dict[str, str]:
    """Each number a rider is marked by -- his own, his stage line's -- to the rider."""
    keys: dict[str, str] = {}
    for line in start_list:
        keys.setdefault(line.competitor_id, line.competitor_id)
        if line.stages != 1:
            for stage in range(line.stages):
                keys.setdefault(str(line.number + stage), line.competitor_id)
    return keys


def _crossing_groups(
    indices: list[int], marks: list[FinishCompetitorElement], window: float
) -> list[list[int]]:
    """A mark and every later one within the window of that first mark (FR-003)."""
    ordered = sorted(indices, key=lambda i: (marks[i].seconds, i))
    groups: list[list[int]] = []
    for index in ordered:
        if groups and marks[index].seconds - marks[groups[-1][0]].seconds < window:
            groups[-1].append(index)
        else:
            groups.append([index])
    return groups


@dataclass
class _Choice:
    marks: list[FinishCompetitorElement]
    where: str
    kept: dict[int, FinishCompetitorElement] = field(default_factory=dict)
    aside: set[int] = field(default_factory=set)
    #: Kept marks given a set-aside one's penalty: their own, as far as the rest go.
    penalised: set[int] = field(default_factory=set)
    warnings: list[str] = field(default_factory=list)

    def mark(self, index: int) -> FinishCompetitorElement:
        return self.kept.get(index, self.marks[index])

    def says(self, index: int, text: str) -> None:
        mark = self.marks[index]
        self.warnings.append(
            f"WARNING: {mark.competitor_id} at {self.where}: the mark at "
            f"{_clock(mark.seconds)} from {_named(mark.source)} {text}"
        )


def _pass_finish(choice: _Choice, index: int, target: int) -> None:
    kept = choice.mark(target)
    if kept.action != "finish":
        choice.kept[target] = replace(kept, action="finish")
    choice.says(
        index,
        f"was a finish: it passes to the kept mark at {_clock(kept.seconds)}",
    )


def _pass_penalty(choice: _Choice, index: int, group: list[int]) -> None:
    number = choice.marks[index].competitor_id
    takers = [i for i in group if i not in choice.aside]
    same = [i for i in takers if choice.marks[i].competitor_id == number]
    if not same:
        choice.says(index, "carried a penalty no kept mark of its number takes")
        return
    target = same[0]
    kept = choice.mark(target)
    if kept.penalty or target in choice.penalised:
        choice.says(index, "carried a penalty; the kept mark keeps its own")
        return
    choice.kept[target] = replace(kept, penalty=choice.marks[index].penalty)
    choice.penalised.add(target)
    choice.says(
        index,
        f"carried a penalty: it passes to the kept mark at {_clock(kept.seconds)}",
    )


def _choose_group(choice: _Choice, group: list[int]) -> None:
    best = min(_priority(choice.marks[i]) for i in group)
    takers = [i for i in group if _priority(choice.marks[i]) == best]
    first = takers[0]
    for index in group:
        if index in takers:
            continue
        choice.aside.add(index)
        choice.says(
            index,
            f"is set aside for the mark at {_clock(choice.marks[first].seconds)} "
            f"from {_named(choice.marks[first].source)}",
        )
    for index in group:
        if index not in choice.aside:
            continue
        if choice.marks[index].action == "finish":
            _pass_finish(choice, index, first)
        if choice.marks[index].penalty:
            _pass_penalty(choice, index, group)


def choose_marks(
    marks: list[FinishCompetitorElement],
    window: float,
    start_list: list[StartProtocolElement],
    where: str,
    applied: bool = True,
) -> tuple[list[FinishCompetitorElement], list[str]]:
    """The marks a run counts at one point, and a WARNING for each set aside (R2).

    Of a rider's marks within ``window`` ("Minimal lap time") of the first, every
    mark of the smallest priority number is kept and the others are set aside; a
    ``finish`` or a penalty of a mark set aside passes to the earliest kept mark of
    its crossing. ``DSQ`` marks are never grouped. The kept marks come in the order
    they were read: the calculation takes the first in its window.
    """
    if not applied or window <= 0 or not several_priorities(marks):
        return list(marks), []
    keys = _rider_keys(start_list)
    riders: dict[str, list[int]] = {}
    for index, mark in enumerate(marks):
        if not mark.is_dsq:
            key = keys.get(mark.competitor_id, mark.competitor_id)
            riders.setdefault(key, []).append(index)
    choice = _Choice(marks, where)
    for indices in riders.values():
        for group in _crossing_groups(indices, marks, window):
            if len({_priority(marks[i]) for i in group}) > 1:
                _choose_group(choice, group)
    kept = [choice.mark(i) for i in range(len(marks)) if i not in choice.aside]
    return kept, choice.warnings


def choose_group_starts(
    starts: list[GroupStartElement], applied: bool = True
) -> tuple[list[GroupStartElement], list[str]]:
    """Of a group's starts from several priorities the smallest number's (FR-005)."""
    if not applied or not several_priorities(starts):
        return list(starts), []
    best: dict[str, int] = {}
    first: dict[str, GroupStartElement] = {}
    for start in starts:
        if start.group_id not in best or _priority(start) < best[start.group_id]:
            best[start.group_id] = _priority(start)
            first[start.group_id] = start
    kept: list[GroupStartElement] = []
    warnings: list[str] = []
    for start in starts:
        if _priority(start) == best[start.group_id]:
            kept.append(start)
            continue
        chosen = first[start.group_id]
        warnings.append(
            f"WARNING: group {start.group_id}: the start at {_clock(start.seconds)} "
            f"from {_named(start.source)} is set aside for the start at "
            f"{_clock(chosen.seconds)} from {_named(chosen.source)}"
        )
    return kept, warnings


@dataclass
class Crossings:
    """One crossing stream as read: where it is, its marks, whether priorities hold."""

    where: str
    marks: list[FinishCompetitorElement]
    applied: bool = True
    #: The marks a device added after the file's lines (R4 rule 2), by index. Only a
    #: stream as read has them: the delay's and the latest gate's copies leave marks
    #: out, so their indices would not hold, and they come after ``disagreements``.
    added: set[int] = field(default_factory=set)


def choose_crossings(
    start_list: list[StartProtocolElement],
    streams: list[Crossings],
    window: float,
    mode: str = "",
    starts_differ: bool = False,
) -> tuple[list[list[FinishCompetitorElement]], list[str]]:
    """Every crossing stream's marks a run counts, and the WARNINGs as one block (R2).

    ``mode`` names a run that keeps today's way -- Number of Tries -- which says once
    that the priorities were not applied where they would have mattered: in its
    marks, or in its groups' starts (``starts_differ``).
    """
    if mode:
        several = starts_differ or any(
            several_priorities(stream.marks) for stream in streams
        )
        block = (
            [f"WARNING: {mode} does not apply the sources' priorities: every mark kept"]
            if several
            else []
        )
        return [list(stream.marks) for stream in streams], block
    kept_streams = []
    block = []
    for stream in streams:
        kept, warnings = choose_marks(
            stream.marks, window, start_list, stream.where, stream.applied
        )
        kept_streams.append(kept)
        block.extend(warnings)
    return kept_streams, block


class DeviceLines(Protocol):
    """A device's lines as a fetch has them (``http_io.SiteDevice``)."""

    @property
    def device_id(self) -> str: ...

    @property
    def priority(self) -> int: ...

    @property
    def lines(self) -> list[str]: ...


def write_lines(path: Path, lines: list[str]) -> None:
    """Write a file of lines in one step: a reader sees the old file or the new one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".part")
    temporary.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    temporary.replace(path)


#: What the last fetch left in each file since the program started.
_fetched: dict[Path, bytes] = {}


def replace_from_site(path: Path, lines: list[str]) -> Path | None:
    """Write a fetched file; return the copy of what it replaced, made in ``temp/``.

    None when nothing is lost: no file or an empty one there, the same lines, or what
    the last fetch wrote. OSError, the file as it was, when either cannot be written.
    """
    old = path.read_bytes() if path.exists() else b""
    kept = None
    if (
        old
        and old != _fetched.get(path)
        and old.decode("utf-8", "replace").splitlines() != lines
    ):
        kept = _free_name(app_path("temp"), f"{path.stem}{int(time.time())}")
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_bytes(old)
    write_lines(path, lines)
    _fetched[path] = path.read_bytes()
    return kept


def _free_name(folder: Path, stem: str) -> Path:
    n = 0
    while (folder / f"{stem}_{n}.txt").exists():
        n += 1
    return folder / f"{stem}_{n}.txt"


#: ``#`` and every character ``str.splitlines`` breaks a sidecar's line at.
_NOT_IN_ID = re.compile(r"[#\n\r\v\f\x1c-\x1e\x85\u2028\u2029]")


def sidecar_lines(
    device_id: str, priority: int, stream: str, point: int | None
) -> list[str]:
    """A sidecar's content; ``#`` and line breaks are dropped from the id (contract)."""
    clean = _NOT_IN_ID.sub("", device_id)[:_MAX_DEVICE_ID]
    lines = [f"device_id={clean}", f"priority={priority}", f"stream={stream}"]
    if point is not None:
        lines.append(f"point={point}")
    return lines


def write_fetched(
    path: str,
    devices: Sequence[DeviceLines],
    stream: str,
    point: int | None = None,
) -> Path | None:
    """A fetch's stream: each device's pair first, then the file, then the leftovers.

    Each device's lines and sidecar go into ``X.sources/site-<safe id>-<hash>/``,
    then the devices' lines joined in the site's order into ``X.txt``, then the
    fetch's own sub-folders of devices no longer listed are removed (R5). Any other
    sub-folder is the referee's and is left. Returns the copy of the file it replaced
    (replace_from_site). OSError on a file that cannot be written.
    """
    file = app_path(path)
    folder = sources_dir(file)
    current: set[str] = set()
    for device in devices:
        if not device.device_id:
            continue
        name = safe_name(SITE_PREFIX, device.device_id)
        current.add(name)
        write_lines(folder / name / DATA_NAME, device.lines)
        write_lines(
            folder / name / SIDECAR_NAME,
            sidecar_lines(device.device_id, device.priority, stream, point),
        )
    kept = replace_from_site(file, [line for d in devices for line in d.lines])
    if not folder.is_dir():
        return kept
    for sub in folder.iterdir():
        if sub.is_dir() and is_fetch_name(SITE_PREFIX, sub.name):
            if sub.name not in current:
                shutil.rmtree(sub)
    if not any(folder.iterdir()):
        folder.rmdir()
    return kept


def _timers(marks: list[FinishCompetitorElement]) -> set[str]:
    """The sources that time a point: those with a crossing mark there, not a DSQ.

    The stream file's own lines, and a stream with no devices at all, are "": no
    device, but a source all the same.
    """
    return {
        ""
        if mark.source is None or mark.source.origin == ORIGIN_FILE
        else mark.source.device_id
        for mark in marks
        if not mark.is_dsq
    }


def _judge(source: Source | None) -> bool:
    return source is not None and source.online_judge


@dataclass
class _TrackRule:
    #: Per point (0 the finish line, n control point n): another source timed it.
    others: list[bool]
    starts_others: bool
    custom_start: bool


def _mark_rider(fp: FinishProtocolElement, rule: _TrackRule) -> list[tuple[str, float]]:
    """Set a rider's flags; the crossings marked, as (where, moment), for the log."""
    marked: list[tuple[str, float]] = []
    start_rule = rule.others[0] if rule.custom_start else rule.starts_others
    fp.cross_track[0] = _judge(fp.cross_sources[0]) and start_rule
    if fp.cross_track[0] and rule.custom_start:
        marked.append(("finish", fp.cross_line_times[0]))
    for lap in range(1, fp.n_laps_finished + 1):
        if _judge(fp.cross_sources[lap]) and rule.others[0]:
            fp.cross_track[lap] = True
            marked.append(("finish", fp.cross_line_times[lap]))
    for crosses in fp.control_points:
        for cp_i, source in enumerate(crosses.segment_sources):
            point = cp_i + 1
            if point < len(rule.others) and _judge(source) and rule.others[point]:
                crosses.segment_track[cp_i] = True
                marked.append((f"CP {point}", crosses.segment_crosses[cp_i]))
    return marked


def mark_track_times(
    protocol: list[FinishProtocolElement],
    streams: list[Crossings],
    starts: list[GroupStartElement],
    custom_start: bool,
) -> list[str]:
    """Mark the times the protocols show from the online judge's crossings (R6).

    A crossing is marked when it is the online judge's and another source -- a device
    or the stream file's own lines -- timed the same point in the run, on every mark
    read, kept and set aside alike; a group's start from the judge when another
    source gave starts. A run whose every crossing mark is the judge's marks nothing
    and is noted as timed by tracks alone. Returns the log's lines, one a crossing.
    """
    timers = [_timers(stream.marks) for stream in streams]
    crossing = set().union(*timers) if timers else set()
    if crossing and all(_judge_id(device) for device in crossing):
        for fp in protocol:
            fp.judge_alone = True
        return []
    rule = _TrackRule(
        [bool(t - {ONLINE_JUDGE}) for t in timers],
        any(s.source is not None and not s.source.online_judge for s in starts),
        custom_start,
    )
    lines = []
    for fp in protocol:
        for where, moment in _mark_rider(fp, rule):
            lines.append(
                f"INFO: {fp.competitor_id} at {where}: {_clock(moment)} is taken "
                "from the rider's track"
            )
    return lines


def _judge_id(device_id: str) -> bool:
    return device_id == ONLINE_JUDGE


def _span(moments: list[float]) -> tuple[float, float]:
    return min(moments), max(moments)


def _device_crossings(
    stream: Crossings, keys: dict[str, str]
) -> dict[Source, dict[str, list[float]]]:
    """Each device's crossing moments at the point, by rider (R11)."""
    crossings: dict[Source, dict[str, list[float]]] = {}
    for mark in stream.marks:
        if mark.is_dsq or mark.source is None or mark.source.origin == ORIGIN_FILE:
            continue
        rider = keys.get(mark.competitor_id, mark.competitor_id)
        crossings.setdefault(mark.source, {}).setdefault(rider, []).append(mark.seconds)
    return crossings


def _missing(
    rider: str, where: str, pair: tuple[Source, Source], moments: tuple, window: float
) -> list[str]:
    """Crossings of the first source the second, timing then, has no mark near."""
    ours, theirs, span = moments
    lines = []
    for moment in sorted(ours):
        if not span[0] <= moment <= span[1]:
            continue
        if any(abs(moment - other) < window for other in theirs):
            continue
        lines.append(
            f"WARNING: {rider} at {where}: {pair[0].label()} has a crossing at "
            f"{_clock(moment)} that {pair[1].label()} has not"
        )
    return lines


def _counted(
    rider: str, where: str, pair: tuple[Source, Source], moments: tuple
) -> list[str]:
    """With no window no two marks are one crossing: the counts are compared."""
    ours, theirs, span_a, span_b = moments
    low, high = max(span_a[0], span_b[0]), min(span_a[1], span_b[1])
    count_a = sum(low <= t <= high for t in ours)
    count_b = sum(low <= t <= high for t in theirs)
    if count_a == count_b:
        return []
    return [
        f"WARNING: {rider} at {where}: {pair[0].label()} has {count_a} crossing(s), "
        f"{pair[1].label()} has {count_b}"
    ]


def _pairs(stream: Crossings, keys: dict[str, str], window: float) -> list[str]:
    devices = _device_crossings(stream, keys)
    spans = {
        source: _span([t for ts in riders.values() for t in ts])
        for source, riders in devices.items()
    }
    lines: list[str] = []
    order = sorted(devices, key=lambda source: (source.priority, source.device_id))
    for a_index, a in enumerate(order):
        for b in order[a_index + 1 :]:
            riders = sorted(set(devices[a]) | set(devices[b]))
            for rider in riders:
                ours, theirs = devices[a].get(rider, []), devices[b].get(rider, [])
                if window <= 0:
                    moments = (ours, theirs, spans[a], spans[b])
                    lines += _counted(rider, stream.where, (a, b), moments)
                    continue
                lines += _missing(
                    rider, stream.where, (a, b), (ours, theirs, spans[b]), window
                )
                lines += _missing(
                    rider, stream.where, (b, a), (theirs, ours, spans[a]), window
                )
    return lines


def _added_lines(stream: Crossings, keys: dict[str, str], window: float) -> list[str]:
    """A line a device adds that the file lacks: the file missed it (R11).

    The file's lines are every mark no device added, whoever each is of: a file with
    its own sidecar, or lines a device holds too, are the file's all the same.
    """
    added = set(stream.added)
    own: dict[str, list[float]] = {}
    for index, mark in enumerate(stream.marks):
        if index not in added and not mark.is_dsq:
            rider = keys.get(mark.competitor_id, mark.competitor_id)
            own.setdefault(rider, []).append(mark.seconds)
    lines = []
    for index in sorted(stream.added):
        mark = stream.marks[index]
        if mark.is_dsq or mark.source is None:
            continue
        rider = keys.get(mark.competitor_id, mark.competitor_id)
        if window > 0 and any(
            abs(mark.seconds - t) < window for t in own.get(rider, [])
        ):
            continue
        lines.append(
            f"WARNING: the file has no mark of {rider} at {stream.where} near "
            f"{_clock(mark.seconds)}; {mark.source.label()} has"
        )
    return lines


def disagreements(
    streams: list[Crossings], start_list: list[StartProtocolElement], window: float
) -> list[str]:
    """Where the sources timing a point disagree, as one block of WARNINGs (R11).

    For each rider, point and pair of devices timing it -- each from its first to
    its last mark there -- a crossing of one with no mark of the other within
    ``window``; with no window, counts that differ. Worked out on every mark read,
    kept and set aside alike. The stream file's own lines are no device and are
    compared with none, but a line a device adds that the file lacks is said.
    """
    keys = _rider_keys(start_list)
    lines: list[str] = []
    for stream in streams:
        lines += _pairs(stream, keys, window)
        lines += _added_lines(stream, keys, window)
    return lines


#: A mark's seconds below a day have no day: an older file, a line typed by hand.
_ONE_DAY = 86400.0


def standard_utc(seconds: float) -> float:
    """A mark's moment in UTC, its time read as this computer's standard time (R7).

    The zone's offset without the summer hour: no hour happens twice or is skipped,
    so the delay is the same before and after summer time ends. A mark written in
    summer wall time is held back up to an hour longer, never released early.
    """
    return seconds + time.timezone


def hold_back(
    streams: list[Crossings], minutes: int, now: float
) -> tuple[list[Crossings], list[str]]:
    """Each stream's marks earlier than ``now`` less the delay, both in UTC (R7).

    ``DSQ`` marks too: a judge's mark says where a rider was. A mark with no day
    cannot be placed in time and is held back, named in the log; the rest held
    back are counted a stream.
    """
    cutoff = now - minutes * 60
    kept_streams: list[Crossings] = []
    log: list[str] = []
    for stream in streams:
        kept: list[FinishCompetitorElement] = []
        held = 0
        for mark in stream.marks:
            if mark.seconds < _ONE_DAY:
                log.append(
                    f"WARNING: {mark.competitor_id} at {stream.where}: a mark with no "
                    f"day ({_clock(mark.seconds)}) cannot be placed in time and is "
                    "held back"
                )
            elif standard_utc(mark.seconds) < cutoff:
                kept.append(mark)
            else:
                held += 1
        if held:
            log.append(
                f"INFO: {stream.where}: {held} mark(s) of the last {minutes} "
                "minute(s) held back by the delay"
            )
        kept_streams.append(Crossings(stream.where, kept, stream.applied))
    return kept_streams, log


def hold_back_heats(
    marks: list[FinishCompetitorElement],
    starts: list[GroupStartElement],
    minutes: int,
    now: float,
) -> tuple[list[FinishCompetitorElement], list[GroupStartElement], list[str]]:
    """Eliminator Finals' marks and heat starts the delay leaves (R7).

    A heat's start is held back with its marks, so a heat ridden within the delay
    reads as not ridden yet, not as a heat of DNFs. A start with no day is held back
    and named, as a mark is.
    """
    kept, log = hold_back([Crossings("finish", marks)], minutes, now)
    cutoff = now - minutes * 60
    started: list[GroupStartElement] = []
    held = 0
    for start in starts:
        if start.seconds < _ONE_DAY:
            log.append(
                f"WARNING: heat {start.group_id}: a start with no day "
                f"({_clock(start.seconds)}) cannot be placed in time and is held back"
            )
        elif standard_utc(start.seconds) < cutoff:
            started.append(start)
        else:
            held += 1
    if held:
        log.append(
            f"INFO: {held} heat start(s) of the last {minutes} minute(s) held back "
            "by the delay"
        )
    return kept[0].marks, started, log


@dataclass(frozen=True)
class Cut:
    """A rider's marks a run leaves out (R8): at one point, or every, after a moment.

    It runs to the end: a rider still riding has no kept mark after his latest, so
    what follows it there is a mark the priorities set aside, hidden with it.
    """

    rider: str
    point: int | None
    after: float

    def takes(self, rider: str, point: int, mark: FinishCompetitorElement) -> bool:
        return (
            rider == self.rider
            and (self.point is None or point == self.point)
            and not mark.is_dsq
            and self.after < mark.seconds
        )


def _rider_marks(
    fp: FinishProtocolElement, streams: list[list[FinishCompetitorElement]]
) -> list[tuple[float, int]]:
    return [
        (mark.seconds, point)
        for point, marks in enumerate(streams)
        for mark in marks
        if not mark.is_dsq and fp.is_same_competitor(mark)
    ]


def _latest_cut(
    fp: FinishProtocolElement,
    streams: list[list[FinishCompetitorElement]],
    window: float,
) -> Cut | None:
    """A riding rider's latest gate: the point of his latest crossing, all of it."""
    moments = _rider_marks(fp, streams)
    if not moments:
        return None
    latest, point = max(moments)
    if point == 0:
        # Every mark within "Minimal lap time" of the latest; with none, it alone.
        after = latest - window if window > 0 else math.nextafter(latest, -math.inf)
        return Cut(fp.competitor_id, 0, after)
    # At a control point, every mark of his there since his last finish crossing.
    before = [t for t, p in moments if p == 0 and t < latest]
    return Cut(fp.competitor_id, point, max(before, default=-math.inf))


def latest_gate_cuts(
    first: list[FinishProtocolElement],
    streams: list[list[FinishCompetitorElement]],
    window: float,
) -> tuple[list[Cut], set[str]]:
    """What "do not show a rider's latest gate" leaves out (R8).

    ``first`` is a calculation on the marks the delay left, with "Disable DNF" off,
    to learn who has finished. A finished rider loses his marks after his finish; a
    rider still riding his latest gate. Returns the cuts and the riders still riding
    whose latest gate is hidden.
    """
    cuts: list[Cut] = []
    hidden: set[str] = set()
    for fp in first:
        if fp.finished and fp.finish_moment < INF:
            cuts.append(Cut(fp.competitor_id, None, fp.finish_moment))
        elif not fp.finished:
            cut = _latest_cut(fp, streams, window)
            if cut is not None:
                cuts.append(cut)
                hidden.add(fp.competitor_id)
    return cuts, hidden


def apply_cuts(
    streams: list[Crossings], cuts: list[Cut], start_list: list[StartProtocolElement]
) -> list[Crossings]:
    """The streams less every mark a cut takes; ``DSQ`` marks always stay."""
    keys = _rider_keys(start_list)
    out = []
    for point, stream in enumerate(streams):
        kept = [
            mark
            for mark in stream.marks
            if not any(
                cut.takes(keys.get(mark.competitor_id, mark.competitor_id), point, mark)
                for cut in cuts
            )
        ]
        out.append(Crossings(stream.where, kept, stream.applied))
    return out


def reasons_without_points(
    protocol: list[FinishProtocolElement], hidden: set[str]
) -> None:
    """A hidden rider's DSQ reasons without their point: it would tell where he is."""
    for fp in protocol:
        if fp.competitor_id not in hidden:
            continue
        reasons: list[str] = []
        for entry in fp.dsq_reasons:
            reason = entry.partition(": ")[2] or entry
            if reason not in reasons:
                reasons.append(reason)
        fp.dsq_reasons = reasons
