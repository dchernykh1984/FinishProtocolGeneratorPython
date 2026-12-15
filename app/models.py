"""Data models for finish protocol generator."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from app.attempt_rules import AttemptRule

INF: float = math.inf


#: The actions that mean the rider crossed the timing line. The results file also
#: carries records that do not -- a stage change, a disqualification -- and counting
#: one of those as a crossing invents a lap.
CROSSING_ACTIONS = ("finish", "nextLap")

#: The digits the chronometer records: its marks are written to the millisecond, so
#: two results equal at this precision are one result and not a rounding of two.
RECORDED_SIGNS = 3
#: How near a whole millisecond a time has to be, in milliseconds, to be taken for
#: one the chronometer recorded. A result is the difference of two times of day a few
#: hours into the day, so it carries a rounding error of a couple of ten-thousandths
#: of a millisecond: this is forty times that, and still a hundredth of the
#: millisecond itself.
_RECORDED_GRID = 0.01


def printed_ticks(t: float, n_signs: int) -> int:
    """A time in units of the last digit a protocol prints, rounded as it rounds.

    Two times with the same ticks come out as the same text, which is the only
    honest test of whether a result can be told from another one: a difference the
    protocol cannot show is one nobody can defend when the result is protested.

    A time that is a recorded one is rounded from the millisecond the chronometer
    wrote rather than from the float the subtraction left. The two differ: a result
    of 37.245 is held as 37.244999999999997 or as 37.245000000000003 depending on
    the time of day it was ridden, and asked for two digits the one printed 37.24
    and the other 37.25 -- the same ride, printed two ways, and next to a shared
    place a plain contradiction. The rounding rule itself is untouched: the C++
    generator rounded with ``Math::Round``, which takes a half to the nearest even
    digit exactly as Python's ``round`` does, so the same recorded time still comes
    out as the same text it always did.

    A time that is not within a rounding error of a whole millisecond was not
    recorded but worked out -- a Spiridonov coefficient, a penalty -- and its digits
    past the millisecond are real, so it is rounded as it stands.

    Clamped to the digits a protocol can actually print. A setting below zero is
    only reachable by hand in ``fpg_info.txt``, and taken at its word it would scale
    every time down instead of up and call whole seconds equal.
    """
    signs = printed_signs(n_signs)
    scaled = abs(t) * 10**RECORDED_SIGNS
    recorded = round(scaled)
    if abs(scaled - recorded) >= _RECORDED_GRID:
        return round(abs(t) * 10**signs)
    if signs >= RECORDED_SIGNS:
        return recorded * 10 ** (signs - RECORDED_SIGNS)
    # An exact half divides exactly, so round() sees the tie the C++ saw.
    return round(recorded / 10 ** (RECORDED_SIGNS - signs))


def recorded_ms(t: float) -> int:
    """A time in the milliseconds the chronometers write, the sign kept.

    Two results are the same result when these agree. Comparing the floats instead
    let the rounding error of subtracting two times of day -- a couple of
    ten-thousandths of a millisecond, and of either sign -- stand in for a real
    difference: of two riders who rode the very same millisecond, the one whose
    start happened to fall where the error went the other way was placed first,
    ahead of the rule that a tie goes to the lower number.
    """
    return round(t * 10**RECORDED_SIGNS)


def as_recorded(t: float) -> float:
    """A time at its millisecond when it is a recorded one, as it stands when it was
    worked out -- the test printed_ticks makes: a Spiridonov time's digits past the
    millisecond are real, and rounding them away would make a difference a tie."""
    ms = recorded_ms(t)
    if abs(t * 10**RECORDED_SIGNS - ms) < _RECORDED_GRID:
        return ms / 10**RECORDED_SIGNS
    return t


def printed_signs(n_signs: int) -> int:
    """How many digits after the point a protocol prints, within what it can show."""
    return min(max(n_signs, 0), 4)


def parse_time_string(s: str) -> float:
    """Parse 'D H:M:S.fff' time string to float seconds since epoch."""
    s = s.strip()
    if not s or s == "0":
        return 0.0
    parts = s.split(" ", 1)
    days = int(parts[0]) if len(parts) > 1 else 0
    rest = parts[1] if len(parts) > 1 else parts[0]
    colon = rest.split(":")
    h = int(colon[0])
    m = int(colon[1])
    sec_str = colon[2] if len(colon) > 2 else "0"
    if "." in sec_str:
        s_int, frac_s = sec_str.split(".", 1)
        secs = int(s_int)
        frac = int(frac_s) / (10 ** len(frac_s))
    else:
        secs = int(sec_str)
        frac = 0.0
    return days * 86400.0 + h * 3600.0 + m * 60.0 + secs + frac


def get_field(line: str, idx: int, sep: str = "#") -> str:
    """Return the idx-th token from a sep-delimited string."""
    parts = line.split(sep)
    return parts[idx] if idx < len(parts) else ""


def to_int(s: str) -> int:
    try:
        return int(s.strip())
    except ValueError, AttributeError:
        return 0


@dataclass
class IntermediateCrosses:
    """Control-point data for one lap."""

    n: int
    segment_crosses: list[float] = field(default_factory=list)
    segment_finishes: list[float] = field(default_factory=list)
    segment_times: list[float] = field(default_factory=list)
    #: Who made each control point's crossing, and whether it is a track's time
    #: the protocols mark (specs/002-source-priorities, R6).
    segment_sources: list[Source | None] = field(default_factory=list)
    segment_track: list[bool] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.segment_crosses = [-1.0] * self.n
        self.segment_finishes = [-1.0] * self.n
        self.segment_times = [-1.0] * self.n
        self.segment_sources = [None] * self.n
        self.segment_track = [False] * self.n


@dataclass
class StartProtocolElement:
    competitor_id: str
    name: str
    group_id: str
    n_laps: int
    stages: int
    year_of_birth: str
    team: str
    city: str
    extra_info: str
    start_delay: float
    number: int = 0
    #: Field 9 read as a plain number. Eliminator Finals puts the qualification place
    #: there instead of a time of day; every other mode ignores this.
    start_place: int = 0
    #: Field 3 as written. n_laps reads text and ``1.5`` as 1, which Number of Tries
    #: must not: there such a count is no attempt at all (calculator).
    laps_text: str = ""

    @classmethod
    def from_line(
        cls,
        line: str,
        sep: str = "#",
        skip_first_lap: bool = False,
        place_field: bool = False,
    ) -> StartProtocolElement:
        """Parse one start protocol line.

        ``place_field`` says field 9 holds a qualification place rather than a time of
        day, which is what Eliminator Finals reads it as; the time parser rejects a
        bare number outright, so it is not even tried then.
        """
        f = lambda i: get_field(line, i, sep)  # noqa: E731
        n_laps = to_int(f(3)) or 1
        try:
            number = int(f(0))
        except ValueError:
            number = 0
        return cls(
            competitor_id=f(0),
            name=f(1),
            group_id=f(2),
            n_laps=n_laps,
            stages=to_int(f(4)) or 1,
            year_of_birth=f(5),
            team=f(6),
            city=f(7),
            extra_info=f(8),
            start_delay=(0.0 if place_field or not f(9) else parse_time_string(f(9))),
            number=number,
            start_place=to_int(f(9)),
            laps_text=f(3),
        )


#: A source that names no priority -- a site before the field, a sidecar without the
#: key, the stream file's own lines -- has this one (specs/002-source-priorities).
DEFAULT_PRIORITY = 50
#: The site's own device: the crossings it counts from riders' tracks.
ONLINE_JUDGE = "online-judge"


@dataclass(frozen=True)
class Source:
    """The timing device a mark or a group start came from, and its priority.

    A smaller priority is the more trusted. ``origin`` is ``site`` for a fetch's
    sub-folder, ``ftp`` for an FTP action's, ``folder`` for the referee's own and
    ``file`` for the lines of a stream's file no device holds.
    """

    device_id: str
    priority: int = DEFAULT_PRIORITY
    origin: str = "file"

    @property
    def online_judge(self) -> bool:
        return self.device_id == ONLINE_JUDGE

    def label(self) -> str:
        return f"{self.device_id} (priority {self.priority})"


@dataclass
class FinishCompetitorElement:
    competitor_id: str
    seconds: float
    action: str
    penalty: float = 0.0
    #: Who made the mark; None where the stream has no devices (read as today).
    source: Source | None = field(default=None, compare=False, repr=False)

    @classmethod
    def from_line(cls, line: str, sep: str = "#") -> FinishCompetitorElement:
        f = lambda i: get_field(line, i, sep)  # noqa: E731
        action = f(2)
        try:
            penalty = float(f(3))
        except ValueError, IndexError:
            penalty = 0.0
        return cls(
            competitor_id=f(0),
            seconds=parse_time_string(f(1)) if f(1) else 0.0,
            action=action,
            penalty=penalty,
        )

    @property
    def is_dsq(self) -> bool:
        """True for a disqualification mark, with or without a reason.

        The chronometers write ``DSQ`` or ``DSQ: <reason>``; both disqualify.
        """
        return self.action == "DSQ" or self.action.startswith("DSQ:")

    @property
    def dsq_reason(self) -> str:
        """The reason text of a ``DSQ: <reason>`` mark, or ``""`` for a bare ``DSQ``."""
        if self.action.startswith("DSQ:"):
            return self.action[len("DSQ:") :].strip()
        return ""


@dataclass
class GroupStartElement:
    group_id: str
    seconds: float
    place: int = 1
    source: Source | None = field(default=None, compare=False, repr=False)

    @classmethod
    def from_line(cls, line: str, sep: str = "#") -> GroupStartElement:
        f = lambda i: get_field(line, i, sep)  # noqa: E731
        return cls(
            group_id=f(0),
            seconds=parse_time_string(f(1)) if f(1) else 0.0,
        )


class FinishProtocolElement:
    """Full race result for one competitor (built from a StartProtocolElement)."""

    def __init__(
        self,
        start: StartProtocolElement,
        disable_dnf: bool,
        n_points: int,
    ) -> None:
        self.competitor_id = start.competitor_id
        self.name = start.name
        self.group_id = start.group_id
        self.n_laps = start.n_laps
        self.stages = start.stages
        self.year_of_birth = start.year_of_birth
        self.team = start.team
        self.city = start.city
        self.extra_info = start.extra_info
        self.start_delay = start.start_delay
        self.number = start.number

        self.finished: bool = disable_dnf
        self.disqualified: bool = False
        # No start check list mark when one was due: DNS, though he keeps the laps he
        # rode (maintainer, 2026-11-24; specs/001-start-check-dns).
        self.missed_start_check: bool = False
        # Human-readable "<where>: <reason>" strings for each DSQ mark that carried a
        # reason (finish line or a control point); shown in the finish-time column.
        self.dsq_reasons: list[str] = []
        self.sorted_flag: bool = False
        self.n_laps_finished: int = 0
        self.attempt_rules: tuple[AttemptRule, ...] = ()
        self.attempt_mode = False
        self.attempts_seen = 0
        self.attempt_starts = [INF] * start.n_laps
        self.attempt_finishes = [INF] * start.n_laps
        self.attempt_closed = [False] * start.n_laps

        # NumberOfTries: extra_info may encode "N:a1,a2,...,ak"
        _attempts_str = str(start.extra_info)
        _strict = re.match(r"^\d+:\d+(,\d+)*$", _attempts_str)
        _m = re.match(r"^(\d+):", _attempts_str)
        _listed = _attempts_str.partition(":")[2].split(",")
        # An attempt listed twice would count twice: malformed, as the rules hold it.
        if _strict and len({int(n) for n in _listed}) == len(_listed):
            self.n_tries_for_result: int = int(_m.group(1))  # type: ignore[union-attr]
            _m2 = re.match(r"^\d+:(.+)$", _attempts_str)
            self._attempt_indices: list[int] = (
                [int(x) - 1 for x in _m2.group(1).split(",") if x.strip()]
                if _m2
                else []
            )
            self._attempts_string_valid: bool = True
        elif _m:
            self.n_tries_for_result = 0
            self._attempt_indices = []
            self._attempts_string_valid = False
        else:
            self.n_tries_for_result = start.n_laps
            self._attempt_indices = []
            self._attempts_string_valid = False

        # A lap count below -1 is kept, as -1 is (files.md), and sized as -1 is.
        sz = max(start.n_laps, -1) + 2
        self.cross_line_times: list[float] = [0.0] * sz
        self.lap_times: list[float] = [0.0] * sz
        self.finish_lap_times: list[float] = [0.0] * sz
        self.lap_penalty: list[str] = [""] * sz
        # The same penalties as plain "<action>:<seconds>sec" lines, unescaped, for the
        # structured protocol document; lap_penalty stays the HTML the writer prints.
        self.lap_penalty_texts: list[list[str]] = [[] for _ in range(sz)]
        self.lap_finish_numbers: list[int] = [-1] * sz
        # Who made each crossing (0 the start) and whether the protocols mark it as a
        # track's time; set after the run by sources.mark_track_times (R6).
        self.cross_sources: list[Source | None] = [None] * sz
        self.cross_track: list[bool] = [False] * sz
        # The run was timed by the online judge alone: its times are all tracks'.
        self.judge_alone = False
        # When he finished, as marked: his last lap's crossing or a finish mark after
        # his start, whichever came first; INF while he rides (R8).
        self.finish_moment: float = INF
        # n_points+1 slots: segments start->CP1, CP1->CP2, ..., last_CP->finish
        self.control_points: list[IntermediateCrosses] = [
            IntermediateCrosses(n_points + 1) for _ in range(start.n_laps + 1)
        ]

    def is_same_competitor(self, elem: FinishCompetitorElement) -> bool:
        if self.competitor_id == elem.competitor_id:
            return True
        if self.stages != 1:
            for i in range(self.stages):
                if str(self.number + i) == elem.competitor_id:
                    return True
        return False

    def get_total_time(self, _with_penalties: bool = True) -> float:
        if self.attempt_rules:
            return self.attempt_score(self.attempt_rules[0])[1]
        if self.n_laps_finished == 0:
            return INF
        if self.attempt_mode:
            return sum(self.lap_times[i] for i in self.counted_attempts())
        if self._attempt_indices:
            # NumberOfTries explicit list: sum times of completed specified attempts
            times = [
                self.lap_times[i]
                for i in self._attempt_indices
                if 0 <= i < self.n_laps_finished and self.lap_times[i] > 0
            ]
            return sum(sorted(times)[: self.n_tries_for_result])
        if self.n_laps_finished <= self.n_tries_for_result:
            return self.finish_lap_times[self.n_laps_finished - 1]
        # NumberOfTries without explicit list: sum best N from all completed laps
        times = [t for t in self.lap_times[: self.n_laps_finished] if t > 0]
        return sum(sorted(times)[: self.n_tries_for_result])

    def get_n_successful_tries(self, _with_penalties: bool = True) -> int:
        if self.attempt_mode:
            return len(self.counted_attempts())
        if self.attempt_rules:
            return self.attempt_score(self.attempt_rules[0])[0]
        if self._attempt_indices:
            completed = sum(
                1 for i in self._attempt_indices if i < self.n_laps_finished
            )
            return min(completed, self.n_tries_for_result)
        return min(self.n_laps_finished, self.n_tries_for_result)

    def selected_attempts(self, rule: AttemptRule) -> list[int]:
        """Indices actually counted: best positive times, earlier attempt wins ties."""
        eligible = [
            n - 1
            for n in rule.attempt_numbers
            if self.lap_completed(n - 1) and self.lap_times[n - 1] > 0
        ]
        # To the recorded millisecond: float noise is no faster attempt.
        return sorted(eligible, key=lambda i: (recorded_ms(self.lap_times[i]), i))[
            : rule.attempts
        ]

    def attempt_score(self, rule: AttemptRule) -> tuple[int, float]:
        indices = self.selected_attempts(rule)
        return len(indices), sum(self.lap_times[i] for i in indices)

    def counted_attempts(self) -> list[int]:
        if self.attempt_rules:
            return self.selected_attempts(self.attempt_rules[0])
        indices = self._attempt_indices or list(range(self.n_laps))
        eligible = [
            i for i in indices if self.lap_completed(i) and self.lap_times[i] > 0
        ]
        return sorted(eligible, key=lambda i: (recorded_ms(self.lap_times[i]), i))[
            : self.n_tries_for_result
        ]

    def lap_completed(self, index: int) -> bool:
        if not 0 <= index < self.n_laps:
            return False
        if self.attempt_mode:
            return self.attempt_finishes[index] < INF
        return index < self.n_laps_finished

    def lap_started(self, index: int) -> bool:
        if self.attempt_mode:
            return 0 <= index < self.attempts_seen
        return index <= self.n_laps_finished and index < self.n_laps

    def visible_laps(self) -> int:
        return self.attempts_seen if self.attempt_mode else self.n_laps_finished

    def has_started(self) -> bool:
        if self.attempt_mode:
            # A start mark of his: with a count of 0 he has marks but no attempt.
            return self.cross_line_times[0] != INF
        return self.cross_line_times[0] not in (0, INF)

    def get_time_diff(
        self, leader: FinishProtocolElement, with_penalties: bool = True
    ) -> float:
        """Positive gap behind the leader in the primary rule's scoring direction."""
        difference = self.get_total_time(with_penalties) - leader.get_total_time(
            with_penalties
        )
        if self.attempt_rules and self.attempt_rules[0].sort == "desc":
            return -difference
        return difference
