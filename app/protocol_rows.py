"""What a protocol says about each competitor, worked out once for every view of it.

The HTML writer, the structured document sent to the website and the live statistics all
show the same race. Everything they share -- who is printed, the place or status, the
result and its gap, a lap or attempt cell, a split, the lap ranks, the place within a
group -- is computed here, without changing the competitors, so each consumer gets the
same answer however many of them run and in whatever order.
"""

from __future__ import annotations

import calendar
import html
import re
from dataclasses import dataclass, field

from app.config import RaceConfig
from app.models import (
    INF,
    RECORDED_SIGNS,
    FinishProtocolElement,
    GroupStartElement,
    printed_signs,
    printed_ticks,
    recorded_ms,
)


def format_time(t: float, n_signs: int, write_date: bool = False) -> str:
    """Format a float seconds value the same way as C++ writeTimeByDouble."""
    if t > 356.0 * 24 * 3600 and not write_date:
        return "UNKNOWN"
    neg = t < 0
    if neg:
        t = -t

    n_signs = printed_signs(n_signs)
    factor = 10**n_signs
    t_rounded = printed_ticks(t, n_signs)
    frac = int(t_rounded % factor)
    t_int = int(t_rounded // factor)
    seconds = t_int % 60
    t_int //= 60
    minutes = t_int % 60
    t_int //= 60
    hours = t_int % 24
    t_int //= 24
    days = t_int

    out = "-" if neg else ""
    if days != 0:
        if write_date:
            year, month, day = 1970, 1, days + 1
            while True:
                dim = calendar.monthrange(year, month)[1]
                if day <= dim:
                    break
                day -= dim
                month += 1
                if month > 12:
                    month = 1
                    year += 1
            out += f"{year}-{month:02d}-{day:02d} "
        else:
            out += f"{days} {'day' if days == 1 else 'days'} "
    out += f"{hours:02d}:{minutes:02d}:"
    if n_signs > 0:
        frac_str = str(frac).zfill(n_signs)
        out += f"{seconds:02d}.{frac_str}"
    else:
        out += f"{seconds:02d}"
    return out


#: A line break as the labels and the site's relay teams carry it.
BREAK = re.compile(r"<br\s*/?>", re.IGNORECASE)
#: What the site's escaping writes for & < > " and '. The # of the last one parts a
#: start line's fields, so StartProtocolMaker writes a space there. Nothing else is
#: undone: a name typed "Fit&center" is no "&cent" that a page would read in it.
_ESCAPED = re.compile(r"&(?:amp|lt|gt|quot|[# ](?:x27|39));")


def member_texts(field_text: str) -> list[str]:
    """A rider's name, year or city as text, one a member of a relay team: the site
    joins the members by <BR> and escapes each one for a page."""
    return [
        _ESCAPED.sub(lambda found: html.unescape(found[0].replace(" ", "#")), part)
        for part in BREAK.split(field_text)
    ]


def prepare_statuses(protocol: list[FinishProtocolElement], cfg: RaceConfig) -> None:
    """Settle who finished before anything shows the protocol.

    A competitor whose start was never seen has not finished, unless DNF is disabled.
    This is the one change made to the competitors, done here once for every consumer:
    the writers, the document and the live statistics then read the same statuses. It
    is idempotent, so each of them may call it.
    """
    if cfg.disable_dnf:
        return
    for fp in protocol:
        if not fp.has_started():
            fp.finished = False


def is_printed(fp: FinishProtocolElement, cfg: RaceConfig) -> bool:
    """Whether the competitor appears in the protocol at all (the print_* settings)."""
    if fp.missed_start_check and not fp.disqualified:
        # A DNS row whatever he rode: "Print DNS", and "Print DNF" as well when he did
        # not finish, as every rider who did not finish needs.
        return cfg.print_dns and (fp.finished or cfg.print_dnf)
    started = cfg.disable_dns or fp.has_started()
    return bool(
        (fp.finished or cfg.print_dnf)
        and (fp.n_laps_finished != 0 or cfg.print_dns or (cfg.print_dnf and started))
        and (not fp.disqualified or cfg.print_dsq)
    )


def place_status(
    fp: FinishProtocolElement, place: int, cfg: RaceConfig
) -> tuple[str, str]:
    """(what the place column says, the competitor's status: ok, dnf, dns or dsq)."""
    if fp.disqualified:
        return "DSQ", "dsq"
    if fp.missed_start_check:
        return "DNS", "dns"
    if not fp.finished:
        if (
            cfg.disable_dns
            or fp.has_started()
            or (cfg.skip_first_lap_effective() and fp.cross_line_times[0] != INF)
        ):
            return "DNF", "dnf"
        return "DNS", "dns"
    return str(place), "ok"


#: The order statuses come in, in every table: finishers, DNF, DNS, then DSQ.
_STATUS_ORDER = ("ok", "dnf", "dns", "dsq")


def status_rank(fp: FinishProtocolElement, cfg: RaceConfig) -> int:
    """Where the rider's status puts him: 0 for a finisher, up to 3 for DSQ."""
    return _STATUS_ORDER.index(place_status(fp, 0, cfg)[1])


def shared_places(
    rows: list[FinishProtocolElement], cfg: RaceConfig, first: int = 1
) -> dict[int, int]:
    """The place to print against each row of one table, by id().

    Two rows with the same result to the recorded millisecond, over the same number
    of laps, share the first of their places, both keeping their own row: that is a
    dead heat, and the rider behind them still takes the number his position gives
    him -- 1, 2, 2, 4.

    Equal to the millisecond, not equal once printed. Two riders 0.08 s apart come
    out as the same tenth on the page, but they did not ride the same time and
    handing them one place would put a dead heat in the protocol that never
    happened; that case is reported instead, so the referee can print more digits.
    Equal to the millisecond is also the only comparison the arithmetic survives: a
    result is the difference of two times carried as seconds since 1970, and two
    riders who rode the same 125.555 come out of it 1e-7 apart.

    ``rows`` are one table's printed rows in the order they are printed, and
    ``first`` is the number the first of them takes.

    In Number of Tries the result is a count of attempts and the time only separates
    equal counts, so both have to match for a place to be shared -- and so does every
    later scoring rule: a tie-break parts the place it breaks. The competitor number,
    the order's last word, parts nothing.
    """
    places: dict[int, int] = {}
    previous: tuple[object, ...] = (-1, -1)
    shown = first
    for offset, fp in enumerate(rows):
        seconds = result_seconds(fp, cfg)
        ticks = printed_ticks(seconds, RECORDED_SIGNS) if seconds > 0 else -1
        # What was ridden counts as much as the clock: a leader lapping a backmarker
        # crosses with him on the same millisecond and shares nothing with him, and
        # in Number of Tries the attempts are the result and the time the separator.
        current = (ticks, result_count(fp, cfg), *_tie_breaks(fp, cfg))
        if ticks < 0 or current != previous:
            shown = first + offset
        places[id(fp)] = shown
        previous = current
    return places


def group_places(
    protocol: list[FinishProtocolElement],
    group_list: list[GroupStartElement],
    cfg: RaceConfig,
) -> dict[int, int]:
    """Each printed finisher's place within their group, in protocol order (by id()).

    A group's first place is the one its start line gives it, and finishers share a
    place as ``shared_places`` shares one: the same recorded millisecond over the same
    laps or counted attempts -- and in Number of Tries the same on every later rule.
    """
    firsts = {g.group_id: g.place for g in reversed(group_list)}
    places: dict[int, int] = {}
    for group_id, first in firsts.items():
        places.update(
            shared_places(
                [
                    fp
                    for fp in protocol
                    if fp.group_id == group_id
                    and is_printed(fp, cfg)
                    and fp.finished
                    and not fp.disqualified
                    and not fp.missed_start_check
                ],
                cfg,
                first,
            )
        )
    return places


@dataclass
class ResultParts:
    """The result column: the time, its gap to the leader, the laps or attempts."""

    time: str = ""
    gap: str = ""
    count: str = ""
    #: The result is a track's time: its start or its last crossing is (R6).
    track: bool = False


def result_seconds(fp: FinishProtocolElement, cfg: RaceConfig) -> float:
    """The number of seconds the protocol prints as this finisher's result, or 0.

    Pulled out of ``result_parts`` so that whatever else needs to know what a rider's
    printed result is -- the check that looks for two of them coming out the same --
    asks the same question of the same data.
    """
    if not (fp.finished and not fp.disqualified):
        return 0.0
    if cfg.is_number_of_tries():
        # Infinite under a legacy rule with no attempt completed: there is no result.
        total = fp.get_total_time()
        return total if total < INF else 0.0
    n = fp.n_laps_finished
    return fp.finish_lap_times[n - 1] if n > 0 else 0.0


def _tie_breaks(
    fp: FinishProtocolElement, cfg: RaceConfig
) -> tuple[tuple[int, int], ...]:
    """In Number of Tries the scoring rules after the first, each as its attempts and
    time to the recorded millisecond: riders a tie-break parts take places of their own
    (maintainer, 2026-11-24)."""
    if not cfg.is_number_of_tries():
        return ()
    scores = (fp.attempt_score(rule) for rule in fp.attempt_rules[1:])
    return tuple((count, printed_ticks(time, RECORDED_SIGNS)) for count, time in scores)


def result_count(fp: FinishProtocolElement, cfg: RaceConfig) -> int:
    """What the protocol counts beside this finisher's time: the attempts it scored
    for him, or the laps he rode. Two results are one result only if both match."""
    if cfg.is_number_of_tries():
        return fp.get_n_successful_tries()
    return fp.n_laps_finished


def leads(fp: FinishProtocolElement) -> bool:
    """Whether this row can be a table's leader, the one gaps are measured from."""
    return fp.finished and not fp.disqualified and not fp.missed_start_check


def result_parts(
    fp: FinishProtocolElement,
    leader: FinishProtocolElement | None,
    cfg: RaceConfig,
) -> ResultParts:
    """The result of a finisher measured against the leader of their table.

    A rider who missed the start check is nobody's leader, being DNS, and keeps his
    time all the same -- also in a table where nobody else finished -- but no gap: a
    gap measures a place, and his laps can even outnumber the leader's.
    """
    parts = ResultParts()
    if not (fp.finished and not fp.disqualified):
        return parts
    if leader is None and not fp.missed_start_check:
        return parts
    tries = cfg.is_number_of_tries()
    last_t = result_seconds(fp, cfg)
    if last_t <= 0:
        return parts
    parts.time = format_time(last_t, cfg.n_signs_after_point)
    parts.track = not tries and (_track(fp, 0) or _track(fp, fp.n_laps_finished))
    if cfg.show_time_difference and leader is not None and not fp.missed_start_check:
        if tries:
            diff = fp.get_time_diff(leader)
            leader_t = leader.get_total_time()
        else:
            n = fp.n_laps_finished
            leader_t = (
                leader.finish_lap_times[n - 1]
                if 0 < n <= leader.n_laps_finished
                else 0.0
            )
            diff = last_t - leader_t
        if recorded_ms(last_t) == recorded_ms(leader_t):
            # A dead heat to the recorded millisecond has no gap: not a recorded
            # time's float noise, nor a Spiridonov time's digits past it.
            diff = 0.0
        sign = "+" if diff > 0 else ""
        parts.gap = f"({sign}{format_time(diff, cfg.n_signs_after_point)})"
    if cfg.show_n_finished_laps:
        shown = fp.get_n_successful_tries() if tries else fp.n_laps_finished
        parts.count = f"({shown})"
    return parts


@dataclass
class LapParts:
    """One lap or attempt cell: what it says and what goes with it."""

    state: str = "empty"  # done | running | empty
    text: str = ""
    strong: bool = False
    penalties: list[str] = field(default_factory=list)
    finish_number: str = ""
    finish_time: str = ""
    #: The lap's time, and the running total shown with it, are tracks' (R6).
    lap_track: bool = False
    total_track: bool = False


def lap_parts(fp: FinishProtocolElement, lc: int, cfg: RaceConfig) -> LapParts:
    """A lap (or, in Number of Tries, an attempt) as the protocol shows it."""
    if fp.lap_completed(lc):
        parts = LapParts(state="done")
        parts.text = format_time(fp.lap_times[lc], cfg.n_signs_after_point)
        if cfg.is_number_of_tries():
            parts.strong = lc in fp.counted_attempts()
            parts.penalties = list(fp.lap_penalty_texts[lc])
        if fp.stages != 1 and fp.lap_finish_numbers[lc] != -1:
            parts.finish_number = f"({fp.lap_finish_numbers[lc]})"
        if cfg.show_lap_finish:
            parts.finish_time = (
                f"({format_time(fp.finish_lap_times[lc], cfg.n_signs_after_point)})"
            )
            parts.total_track = _track(fp, 0) or _track(fp, lc + 1)
        parts.lap_track = _track(fp, lc) or _track(fp, lc + 1)
        return parts
    if fp.lap_started(lc):
        crossed = lc < len(fp.control_points) and any(
            v != -1 for v in fp.control_points[lc].segment_crosses
        )
        if fp.attempt_mode and fp.attempt_closed[lc]:
            return LapParts(state="running", text="DNF")
        return LapParts(state="running", text="UNKNOWN" if crossed else "")
    return LapParts()


def split_text(fp: FinishProtocolElement, lc: int, cp_i: int, cfg: RaceConfig) -> str:
    """One control-point segment of a lap: its time, ERR, UNKNOWN or nothing."""
    in_progress = fp.lap_started(lc) and not fp.lap_completed(lc)
    if not ((fp.lap_completed(lc) or in_progress) and lc < len(fp.control_points)):
        return ""
    crosses = fp.control_points[lc]
    if crosses.segment_crosses[cp_i] != -1:
        value = crosses.segment_times[cp_i]
        return "ERR" if value == -2.0 else format_time(value, cfg.n_signs_after_point)
    if fp.lap_completed(lc) or any(v != -1 for v in crosses.segment_crosses):
        return "UNKNOWN"
    return ""


@dataclass
class LapRanks:
    gap_lap: float
    place_lap: int
    gap_finish: float
    place_finish: int


def lap_ranks(
    fp: FinishProtocolElement, j: int, peers: list[FinishProtocolElement]
) -> LapRanks | None:
    """How a completed lap compares with the same lap of the others in the table."""
    if not fp.lap_completed(j):
        return None
    best_lap = fp.lap_times[j]
    place_lap = 1
    best_finish = fp.finish_lap_times[j]
    place_finish = 1
    for other in peers:
        if not other.lap_completed(j):
            continue
        # To the recorded millisecond, as places are: float noise is no faster lap.
        if recorded_ms(other.lap_times[j]) < recorded_ms(fp.lap_times[j]):
            place_lap += 1
            best_lap = min(best_lap, other.lap_times[j])
        if recorded_ms(other.finish_lap_times[j]) < recorded_ms(fp.finish_lap_times[j]):
            place_finish += 1
            best_finish = min(best_finish, other.finish_lap_times[j])
    return LapRanks(
        fp.lap_times[j] - best_lap,
        place_lap,
        fp.finish_lap_times[j] - best_finish,
        place_finish,
    )


def time_shift_text(fp: FinishProtocolElement, cfg: RaceConfig) -> str:
    """The start column: the first crossing (with its date) or the start delay."""
    if cfg.skip_first_lap_effective():
        if fp.cross_line_times[0] == INF:
            return "NOT STARTED"
        return format_time(
            fp.cross_line_times[0], cfg.n_signs_after_point, write_date=True
        )
    return format_time(fp.start_delay, cfg.n_signs_after_point)


def laps_to_show(
    protocol: list[FinishProtocolElement],
    group_id: str | None,
    cfg: RaceConfig,
    n_points: int,
) -> tuple[int, bool]:
    """(how many lap columns a table has, whether it shows laps at all).

    ``group_id`` None is the absolute table, with every competitor.
    """
    members = [fp for fp in protocol if group_id is None or fp.group_id == group_id]
    columns = configured = 0
    if cfg.hide_empty_columns:
        for fp in members:
            columns = max(columns, fp.visible_laps())
            configured = max(configured, fp.n_laps)
            if group_id is not None and n_points > 0 and fp.n_laps_finished < fp.n_laps:
                lp = fp.n_laps_finished
                if lp < len(fp.control_points) and any(
                    v != -1 for v in fp.control_points[lp].segment_crosses
                ):
                    columns = max(columns, lp + 1)
    elif group_id is None:
        columns = configured = max((fp.n_laps for fp in members), default=0)
    else:
        first = next((fp for fp in members if fp.n_laps > 0), None)
        columns = configured = first.n_laps if first else 0
    multi_lap = (
        configured > 1
        or not cfg.show_finish_time
        or (n_points > 0 and cfg.show_lap_times)
    )
    return columns, multi_lap


#: What follows a time the protocols show from a track (specs/002-source-priorities).
TRACK_SIGN = " *"
#: The line under the tables, by the protocol's language; English otherwise.
TRACK_LINES: dict[str, dict[str, str]] = {
    "sign": {
        "en": "* the time is taken from the rider's track",
        "ru": (
            "* \u0432\u0440\u0435\u043c\u044f \u0432\u0437\u044f\u0442"
            "\u043e \u0438\u0437 \u0442\u0440\u0435\u043a\u0430 \u0443"
            "\u0447\u0430\u0441\u0442\u043d\u0438\u043a\u0430"
        ),
        "kk": (
            "* \u0443\u0430\u049b\u044b\u0442 \u049b\u0430\u0442\u044b"
            "\u0441\u0443\u0448\u044b\u043d\u044b\u04a3 \u0442\u0440"
            "\u0435\u0433\u0456\u043d\u0435\u043d \u0430\u043b\u044b"
            "\u043d\u0434\u044b"
        ),
    },
    "alone": {
        "en": "The times are taken from the riders' tracks",
        "ru": (
            "\u0412\u0440\u0435\u043c\u044f \u0432\u0437\u044f\u0442"
            "\u043e \u0438\u0437 \u0442\u0440\u0435\u043a\u043e\u0432 "
            "\u0443\u0447\u0430\u0441\u0442\u043d\u0438\u043a\u043e\u0432"
        ),
        "kk": (
            "\u0423\u0430\u049b\u044b\u0442 \u049b\u0430\u0442\u044b"
            "\u0441\u0443\u0448\u044b\u043b\u0430\u0440\u0434\u044b\u04a3"
            " \u0442\u0440\u0435\u043a\u0442\u0435\u0440\u0456\u043d"
            "\u0435\u043d \u0430\u043b\u044b\u043d\u0434\u044b"
        ),
    },
}

#: The tables' own headings, which no setting names, by the protocol's language; English
#: otherwise. A heat's name in the chronometer's group list is eliminator.heat_name's.
HEADINGS: dict[str, dict[str, str]] = {
    "split": {
        "en": "{0} split",
        "ru": "\u043e\u0442\u0441\u0435\u0447\u043a\u0430 {0}",
        "kk": "{0}-\u0430\u0440\u0430\u043b\u044b\u049b",
    },
    "round": {
        "en": "1/{0} final",
        "ru": "1/{0} \u0444\u0438\u043d\u0430\u043b\u0430",
        "kk": "1/{0} \u0444\u0438\u043d\u0430\u043b",
    },
    "final": {
        "en": "Final",
        "ru": "\u0424\u0438\u043d\u0430\u043b",
        "kk": "\u0424\u0438\u043d\u0430\u043b",
    },
    "small": {
        "en": "Small final",
        "ru": "\u041c\u0430\u043b\u044b\u0439 \u0444\u0438\u043d\u0430\u043b",
        "kk": "\u041a\u0456\u0448\u0456 \u0444\u0438\u043d\u0430\u043b",
    },
}


def _worded(words: dict[str, str], cfg: RaceConfig) -> str:
    return words.get(cfg.protocol_language.strip().lower()[:2], words["en"])


def heading_word(kind: str, cfg: RaceConfig, number: int = 0) -> str:
    """One of HEADINGS in the protocol's language, with its number."""
    return _worded(HEADINGS[kind], cfg).format(number)


def _track(fp: FinishProtocolElement, index: int) -> bool:
    return 0 <= index < len(fp.cross_track) and fp.cross_track[index]


def split_track(fp: FinishProtocolElement, lc: int, cp_i: int) -> bool:
    """Whether a split's time is a track's: either of its two crossings is (R6)."""
    if lc >= len(fp.control_points):
        return False
    crosses = fp.control_points[lc]
    last = len(crosses.segment_crosses) - 1
    if cp_i == last:
        return _track(fp, lc + 1) or (last > 0 and crosses.segment_track[last - 1])
    if crosses.segment_track[cp_i]:
        return True
    if cp_i > 0 and crosses.segment_crosses[cp_i - 1] != -1:
        return crosses.segment_track[cp_i - 1]
    return _track(fp, lc)


def start_track(fp: FinishProtocolElement, cfg: RaceConfig) -> bool:
    """Whether Custom Start's start, the start column's time, is a track's."""
    return cfg.skip_first_lap_effective() and _track(fp, 0)


def track_line(protocol: list[FinishProtocolElement], cfg: RaceConfig) -> str:
    """The line under the tables about times from tracks, or "" when none shows one."""
    if any(fp.judge_alone for fp in protocol):
        kind = "alone"
    elif any(
        any(fp.cross_track) or any(any(c.segment_track) for c in fp.control_points)
        for fp in protocol
    ):
        kind = "sign"
    else:
        return ""
    return _worded(TRACK_LINES[kind], cfg)
