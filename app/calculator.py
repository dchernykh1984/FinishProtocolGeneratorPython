"""Protocol calculation logic (calculateProtocol, sorting, etc.)."""

from __future__ import annotations

import itertools
import time
from collections import Counter
from dataclasses import replace

from app.attempt_calculator import calculate_attempts
from app.attempt_rules import parse_attempt_rules
from app.config import RaceConfig
from app.models import (
    CROSSING_ACTIONS,
    INF,
    RECORDED_SIGNS,
    FinishCompetitorElement,
    FinishProtocolElement,
    GroupStartElement,
    StartProtocolElement,
    printed_ticks,
    recorded_ms,
)
from app.protocol_rows import format_time, result_count, result_seconds, status_rank


def _record_dsq_reason(
    fp: FinishProtocolElement, fe: FinishCompetitorElement, where: str
) -> None:
    """Append a "<where>: <reason>" entry for a DSQ mark that carried a reason.

    Bare ``DSQ`` marks (no reason) still disqualify but add nothing to the list, keeping
    the finish-time column unchanged for the legacy format. Duplicates are collapsed.
    """
    reason = fe.dsq_reason
    if not reason:
        return
    entry = f"{where}: {reason}"
    if entry not in fp.dsq_reasons:
        fp.dsq_reasons.append(entry)


def _start_line_for_tries(
    start: StartProtocolElement, log: list[str]
) -> StartProtocolElement:
    """His start line as Number of Tries counts it: an attempt count that is negative
    or not a whole number is 0 -- no attempt: DNF once he has a mark, DNS without
    one -- with an ERROR (maintainer, 2026-11-26). Empty and 0 stay the 1 every race
    type reads them as.
    """
    text = start.laps_text.strip()
    try:
        valid = int(text or 0) >= 0 and start.n_laps >= 0
    except ValueError:
        valid = False
    if valid:
        return start
    log.append(
        f"ERROR: {start.competitor_id} invalid number of attempts in the start "
        f"protocol: {text or str(start.n_laps)!r}, counted as 0 (no attempt)"
    )
    return replace(start, n_laps=0)


def spiridonov(year_of_birth: str) -> float:
    """Spiridonov age-coefficient formula."""
    try:
        birth_year = float(year_of_birth.strip())
    except ValueError, AttributeError:
        return 1.0
    current_year = float(time.localtime().tm_year)
    age = current_year - birth_year
    return (0.02266 * age * age - 1.25437 * age + 117.37067) / 100.0


def _number_less(a_id: str, b_id: str) -> bool:
    """Ascending competitor-number order used as the lowest-priority tie-breaker.

    Both ids numeric -> compare as integers; otherwise compare as strings. So two
    otherwise-equal competitors always resolve to ascending number order rather than
    the arbitrary registration-file order.
    """
    try:
        return int(a_id) < int(b_id)
    except ValueError:
        return a_id < b_id


def _sum_ms(seconds: float) -> float:
    """A sum of attempt times to the recorded millisecond; INF -- no attempt completed,
    which no millisecond holds -- stays INF, behind every finite sum."""
    return seconds if seconds == INF else recorded_ms(seconds)


def _first_better(  # noqa: C901
    a: FinishProtocolElement,
    b: FinishProtocolElement,
    cfg: RaceConfig,
    n_points: int,
) -> bool:
    """Return True if result *a* beats result *b*.

    The statuses first -- finishers, DNF, DNS, DSQ (specs/001-start-check-dns) -- then,
    inside one status, a port of the C++ comparison.
    """
    # Finishers, DNF, DNS, then DSQ, whatever each rode; inside one status, who
    # finished still goes first, as the C++ comparison had it.
    rank_a, rank_b = status_rank(a, cfg), status_rank(b, cfg)
    if rank_a != rank_b:
        return rank_a < rank_b
    if a.finished != b.finished:
        return a.finished

    if cfg.is_number_of_tries():
        if a.attempt_rules:
            for rule in a.attempt_rules:
                a_count, a_sum = a.attempt_score(rule)
                b_count, b_sum = b.attempt_score(rule)
                if a_count != b_count:
                    return a_count > b_count
                # To the recorded millisecond, as the place is: the float noise of a sum
                # must not order two riders a later rule parts (recorded_ms).
                a_time, b_time = _sum_ms(a_sum), _sum_ms(b_sum)
                if a_time != b_time:
                    return a_time < b_time if rule.sort == "asc" else a_time > b_time
            return _number_less(a.competitor_id, b.competitor_id)
        if a.get_n_successful_tries() != b.get_n_successful_tries():
            return a.get_n_successful_tries() > b.get_n_successful_tries()
        total_a, total_b = _sum_ms(a.get_total_time()), _sum_ms(b.get_total_time())
        if total_a != total_b:
            return total_a < total_b
        return _number_less(a.competitor_id, b.competitor_id)

    if a.n_laps_finished != b.n_laps_finished:
        return a.n_laps_finished > b.n_laps_finished

    cp_a = 0
    cp_b = 0
    if a.n_laps_finished + 1 <= a.n_laps:
        for k in range(n_points):
            if a.control_points[a.n_laps_finished].segment_finishes[k] == -1:
                break
            cp_a = k + 1
    if b.n_laps_finished + 1 <= b.n_laps:
        for k in range(n_points):
            if b.control_points[b.n_laps_finished].segment_finishes[k] == -1:
                break
            cp_b = k + 1

    both_dns = (
        a.n_laps_finished == 0 and b.n_laps_finished == 0 and cp_a == 0 and cp_b == 0
    )

    if cfg.skip_first_lap_effective():
        if a.cross_line_times[0] == INF and b.cross_line_times[0] != INF:
            return False
        if a.cross_line_times[0] != INF and b.cross_line_times[0] == INF:
            return True
    elif both_dns:
        # DNF vs DNS must take priority over start_delay and number ordering.
        # cross_line_times[0] == 0 means group was never found (DNS).
        a_started = a.cross_line_times[0] != 0
        b_started = b.cross_line_times[0] != 0
        if a_started and not b_started:
            return True
        if not a_started and b_started:
            return False

    if both_dns and a.start_delay != b.start_delay:
        return a.start_delay < b.start_delay

    if both_dns:
        return _number_less(a.competitor_id, b.competitor_id)

    if cp_a != cp_b:
        return cp_a > cp_b

    if cp_a == 0:
        fin_a = recorded_ms(a.finish_lap_times[a.n_laps_finished - 1])
        fin_b = recorded_ms(b.finish_lap_times[b.n_laps_finished - 1])
        if fin_a != fin_b:
            return fin_a < fin_b
        return _number_less(a.competitor_id, b.competitor_id)

    prev_a = (
        0.0 if a.n_laps_finished == 0 else a.finish_lap_times[a.n_laps_finished - 1]
    )
    prev_b = (
        0.0 if b.n_laps_finished == 0 else b.finish_lap_times[b.n_laps_finished - 1]
    )
    seg_a = a.control_points[a.n_laps_finished].segment_finishes[cp_a - 1]
    seg_b = b.control_points[b.n_laps_finished].segment_finishes[cp_b - 1]
    total_a = recorded_ms(prev_a + seg_a)
    total_b = recorded_ms(prev_b + seg_b)
    if total_a != total_b:
        return total_a < total_b
    return _number_less(a.competitor_id, b.competitor_id)


def generate_sorted_protocol(
    protocol: list[FinishProtocolElement],
    cfg: RaceConfig,
    n_points: int,
) -> list[FinishProtocolElement]:
    """Selection-sort protocol list (faithful port of C++ generateSortedProtocol)."""
    result: list[FinishProtocolElement] = []
    for _ in range(len(protocol)):
        best: FinishProtocolElement | None = None
        for elem in protocol:
            if not elem.sorted_flag:
                if best is None or _first_better(elem, best, cfg, n_points):
                    best = elem
        if best is not None:
            best.sorted_flag = True
            result.append(best)
    return result


def calculate_protocol(  # noqa: C901
    start_list: list[StartProtocolElement],
    group_list: list[GroupStartElement],
    finish_list: list[FinishCompetitorElement],
    remote_points: list[list[FinishCompetitorElement]],
    start_check_list: list[FinishCompetitorElement],
    cfg: RaceConfig,
    log: list[str],
) -> list[FinishProtocolElement]:
    """
    Build FinishProtocolElement list from raw input data.
    Faithful port of C++ calculateProtocol().
    """
    n_points = cfg.intermediate_point_count(len(remote_points))
    result: list[FinishProtocolElement] = []
    rules = (
        parse_attempt_rules(cfg.attempt_rules_json) if cfg.is_number_of_tries() else ()
    )
    if cfg.is_number_of_tries() and cfg.n_remote_points != len(remote_points):
        raise ValueError(
            "Number of Tries requires every configured control-point stream."
        )

    if cfg.use_spiridonov_coefficients() and n_points > 0:
        log.append(
            "WARNING: Spiridonov with control points: split times will be incorrect"
        )

    # Each group with no start time, and whether a rider of it has a mark already.
    unstarted: dict[str, bool] = {}
    for line in start_list:
        start = _start_line_for_tries(line, log) if cfg.is_number_of_tries() else line
        fp = FinishProtocolElement(start, cfg.disable_dnf, n_points)
        fp.attempt_rules = rules
        if rules:
            fp.n_tries_for_result = rules[0].attempts

        if cfg.is_number_of_tries() and not rules and not fp._attempts_string_valid:
            log.append(
                f"ERROR: {fp.competitor_id} invalid NumberOfTries format: "
                f"{fp.extra_info!r}"
            )
            fp.n_tries_for_result = 0

        # --- set crossLineTimes[0] (start time) ---
        if cfg.skip_first_lap_effective():
            fp.cross_line_times[0] = INF
            for fe in finish_list:
                if (
                    fp.is_same_competitor(fe)
                    and (not cfg.is_number_of_tries() or not fe.is_dsq)
                    and fe.seconds < fp.cross_line_times[0]
                ):
                    fp.cross_line_times[0] = fe.seconds
                    fp.cross_sources[0] = fe.source
        else:
            group = next((g for g in group_list if g.group_id == fp.group_id), None)
            # 0 and below are no start, as for the finals' heats and the start board.
            if group is not None and group.seconds > 0:
                fp.cross_line_times[0] = group.seconds + fp.start_delay
                fp.cross_sources[0] = group.source
            else:
                # No start line, or one without a time: there is nothing to time the
                # group from, so none of its riders started, whatever his delay.
                unstarted[fp.group_id] = unstarted.get(fp.group_id) or _has_marks(
                    fp, finish_list, remote_points
                )

        # --- start check list ---
        # A start never seen leaves nothing to check a mark against, and calling his
        # mark "too early" would be a lie. Not starting makes him DNS anyway, unless
        # "Disable DNF" or "Disable DNS" says otherwise.
        if (
            cfg.use_start_check_list
            and start_check_list
            and fp.cross_line_times[0] not in (0, INF)
        ):
            passed = False
            for ck in start_check_list:
                if fp.is_same_competitor(ck):
                    if (
                        fp.cross_line_times[0] - cfg.start_registration_period
                        < ck.seconds
                    ):
                        passed = True
                    else:
                        log.append(
                            f"ERROR: {fp.competitor_id} passed registration too early"
                        )
            if not passed:
                log.append(f"ERROR: {fp.competitor_id} did not pass start registration")
                # DNS, not DSQ: he broke no rule on the course (maintainer, 2026-11-24).
                fp.missed_start_check = not cfg.disable_dns

        # --- DSQ and finish marks ---
        _finish_count = 0
        for fe in finish_list:
            if fp.is_same_competitor(fe):
                if fe.is_dsq:
                    fp.disqualified = not cfg.disable_dsq
                    _record_dsq_reason(fp, fe, "finish")
                # Only one after his own start: a warm-up pass in Finish mode, or a
                # results file shared by several waves, finishes nobody (maintainer,
                # 2026-11-26). In Custom Start his earliest mark is that start.
                if (
                    fe.action == "finish"
                    and not cfg.is_number_of_tries()
                    and fe.seconds > fp.cross_line_times[0]
                ):
                    _finish_count += 1
                    fp.finish_moment = min(fp.finish_moment, fe.seconds)
                    if _finish_count > 1:
                        log.append(
                            f"WARNING: {fp.competitor_id} has multiple finish marks"
                        )
                    fp.finished = True

        # A control point can also disqualify (its device uploads DSQ marks to that
        # point's stream); collect those with a "CP <n>" location for the reason list.
        for pt_idx, pts in enumerate(remote_points):
            for rem in pts:
                if rem.is_dsq and fp.is_same_competitor(rem):
                    fp.disqualified = not cfg.disable_dsq
                    _record_dsq_reason(fp, rem, f"CP {pt_idx + 1}")

        if cfg.is_number_of_tries():
            calculate_attempts(fp, finish_list, remote_points, cfg, log)
            result.append(fp)
            continue

        if fp.cross_line_times[0] == 0:
            # Never started: no lap to time and no finish to reach, a finish mark or
            # not. Counting from 0 timed laps from 1970 and sorted him as a finisher.
            fp.finished = cfg.disable_dnf
            if cfg.use_spiridonov_coefficients():
                # His additional info is the coefficient, as everyone else's is.
                fp.extra_info = f"{spiridonov(fp.year_of_birth):.4f}"
            result.append(fp)
            continue

        # Log finish events that occur before this competitor's start time
        if 0.0 < fp.cross_line_times[0] < INF:
            for fe in finish_list:
                if (
                    fp.is_same_competitor(fe)
                    and not fe.is_dsq
                    and fe.seconds < fp.cross_line_times[0]
                ):
                    log.append(
                        f"WARNING: {fp.competitor_id} crossing at {fe.seconds:.3f}s "
                        f"before start {fp.cross_line_times[0]:.3f}s"
                    )

        # --- find all line crossings ---
        # A penalty is in its lap's crossing and so in every later one; the control
        # points are matched against the crossings as they were marked.
        marked = [fp.cross_line_times[0]]
        prev_cross = fp.cross_line_times[0]
        for lap in range(1, fp.n_laps + 1):
            next_cross = INF
            for fe in finish_list:
                if fe.is_dsq or not fp.is_same_competitor(fe):
                    continue
                if not prev_cross < fe.seconds < next_cross:
                    continue
                if (
                    cfg.minimal_time_for_lap > 0
                    and prev_cross > fe.seconds - cfg.minimal_time_for_lap
                ):
                    log.append(
                        f"ERROR: {fp.competitor_id} lap faster than minimal time"
                    )
                    continue
                if (
                    cfg.time_limit > 0
                    and fp.cross_line_times[0] < fe.seconds - cfg.time_limit
                ):
                    log.append(f"ERROR: {fp.competitor_id} crossed after time limit")
                    continue
                next_cross = fe.seconds
                fp.cross_line_times[lap] = fe.seconds
                fp.cross_sources[lap] = fe.source
                if fp.stages != 1:
                    try:
                        fp.lap_finish_numbers[lap - 1] = int(fe.competitor_id)
                    except ValueError:
                        pass
            if next_cross == INF:
                if not fp.finished:
                    log.append(f"WARNING: lap {lap} not found for {fp.competitor_id}")
                break
            fp.n_laps_finished += 1
            fp.cross_line_times[lap] += fp.cross_line_times[lap - 1] - prev_cross
            for pts in remote_points:
                for rem in pts:
                    if rem.is_dsq:
                        continue
                    if (
                        rem.competitor_id == fp.competitor_id
                        and prev_cross <= rem.seconds < next_cross
                    ):
                        fp.cross_line_times[fp.n_laps_finished] += rem.penalty
                        fp.lap_penalty[fp.n_laps_finished - 1] += (
                            f"<BR>{rem.action}:{int(rem.penalty)}sec"
                        )
                        fp.lap_penalty_texts[fp.n_laps_finished - 1].append(
                            f"{rem.action}:{int(rem.penalty)}sec"
                        )
            if cfg.time_limit > 0:
                index = fp.n_laps_finished
                fp.cross_line_times[index] = min(
                    fp.cross_line_times[index],
                    fp.cross_line_times[index - 1] + cfg.time_limit,
                )
            prev_cross = next_cross
            marked.append(next_cross)
        if fp.n_laps_finished == fp.n_laps and fp.n_laps > 0:
            fp.finish_moment = min(fp.finish_moment, prev_cross)

        # --- Spiridonov ---
        if cfg.use_spiridonov_coefficients():
            coeff = spiridonov(fp.year_of_birth)
            for i in range(fp.n_laps_finished + 1):
                if i < len(fp.cross_line_times):
                    fp.cross_line_times[i] /= coeff
            marked = [t / coeff for t in marked]
            fp.extra_info = f"{coeff:.4f}"

        # --- compute lapTimes and finishLapTimes ---
        for lc in range(fp.n_laps_finished):
            fp.lap_times[lc] = fp.cross_line_times[lc + 1] - fp.cross_line_times[lc]
            fp.finish_lap_times[lc] = (
                fp.cross_line_times[lc + 1] - fp.cross_line_times[0]
            )

        # --- mark finished if all laps done ---
        if fp.n_laps_finished == fp.n_laps:
            fp.finished = True

        # --- control points (intermediate) ---
        for lc in range(min(fp.n_laps_finished + 1, fp.n_laps)):
            next_lap_t = INF if lc == fp.n_laps_finished else marked[lc + 1]
            n_cp = len(remote_points)
            for cp_i, pts in enumerate(remote_points):
                prev_seg = (
                    marked[lc]
                    if cp_i == 0
                    else (
                        fp.control_points[lc].segment_crosses[cp_i - 1]
                        if fp.control_points[lc].segment_crosses[cp_i - 1] != -1
                        else marked[lc]
                    )
                )
                for rem in pts:
                    if rem.is_dsq:
                        continue
                    t = rem.seconds
                    if (
                        fp.is_same_competitor(rem)
                        and t > marked[lc]
                        and t < next_lap_t
                        and fp.control_points[lc].segment_crosses[cp_i] == -1
                    ):
                        fp.control_points[lc].segment_crosses[cp_i] = t
                        fp.control_points[lc].segment_sources[cp_i] = rem.source
                        fp.control_points[lc].segment_finishes[cp_i] = t - marked[lc]
                        prev_found = cp_i == 0 or (
                            fp.control_points[lc].segment_crosses[cp_i - 1] != -1
                        )
                        fp.control_points[lc].segment_times[cp_i] = (
                            t - prev_seg if prev_found else -2.0
                        )
            # Last segment: last CP -> lap finish (only for completed laps)
            if n_cp > 0 and lc < fp.n_laps_finished:
                last_cross = fp.control_points[lc].segment_crosses[n_cp - 1]
                if last_cross != -1:
                    # The finish as marked plus this lap's own penalty.
                    finish_t = fp.cross_line_times[lc + 1] - (
                        fp.cross_line_times[lc] - marked[lc]
                    )
                    fp.control_points[lc].segment_crosses[n_cp] = finish_t
                    fp.control_points[lc].segment_times[n_cp] = finish_t - last_cross

        result.append(fp)
    _report_unstarted(unstarted, log)
    return result


def _has_marks(
    fp: FinishProtocolElement,
    finish_list: list[FinishCompetitorElement],
    remote_points: list[list[FinishCompetitorElement]],
) -> bool:
    """Whether the rider crossed a timing line, at the finish or a control point."""
    return any(
        fp.is_same_competitor(mark) and not mark.is_dsq
        for stream in (finish_list, *remote_points)
        for mark in stream
    )


def _report_unstarted(unstarted: dict[str, bool], log: list[str]) -> None:
    """One line per group without a start time (maintainer, 2026-11-24).

    A WARNING while nobody of it has a mark -- a later wave not started yet is a normal
    moment of a race -- and an ERROR once one has: marks that nothing can time.
    """
    for group_id, marked in unstarted.items():
        if marked:
            log.append(
                f"ERROR: group {group_id} has no start time in the group times file, "
                "but its riders have marks: none of their laps can be timed"
            )
        else:
            log.append(
                f"WARNING: group {group_id} has no start time in the group times file"
            )


def report_double_marks(
    finish_list: list[FinishCompetitorElement],
    minimal_time_for_lap: float,
    log: list[str],
    is_number_of_tries: bool = False,
) -> None:
    """Bibs whose marks come in pairs a fraction of a second apart.

    Which is what a second timekeeper on the finish line looks like. The site hands
    out every device's stream of a competition merged into one, and a backup
    chronometer uploads by itself as soon as it has the address and the token, so
    each crossing arrives twice -- once from the beam and once from a judge's thumb.
    Nothing downstream can tell the copy from the crossing, and in Custom Start the
    copy of a rider's start becomes his finish and gives him a lap of a tenth of a
    second.

    Reported here rather than guessed at: which device to believe is the referee's
    decision, and "Minimal time for lap" is both the setting that drops the copy and
    the one that says how close two crossings have to be to be the same crossing.
    Left at nothing, it asks nothing and nothing is reported.

    Only crossings are compared. The same file carries a stage change next to a
    finish and a disqualification stamped seconds after one, and neither is a second
    reading of the line.
    """
    if minimal_time_for_lap <= 0 or is_number_of_tries:
        # In Number of Tries the setting is the shortest attempt, not the shortest
        # gap between marks: there the marks come in start/finish pairs and the rest
        # between attempts is as short as the rider wants it.
        return
    by_bib: dict[str, list[float]] = {}
    for mark in finish_list:
        if mark.action in CROSSING_ACTIONS:
            by_bib.setdefault(mark.competitor_id, []).append(mark.seconds)
    doubled = []
    for bib, seconds in by_bib.items():
        ordered = sorted(seconds)
        if any(b - a < minimal_time_for_lap for a, b in itertools.pairwise(ordered)):
            doubled.append(bib)
    if doubled:
        log.append(
            f"ERROR: {', '.join(doubled)} have two crossings less than "
            f"{minimal_time_for_lap:g} s apart, the minimal time for lap, which is "
            "one crossing recorded twice; check whether a second device is writing "
            "the same finish line"
        )


def report_repeated_groups(group_list: list[GroupStartElement], log: list[str]) -> None:
    """Groups the group times file lists more than once.

    A group is saved once: after a false start it is started again without being saved,
    and it is saved when its start went well. A second line is therefore a slip -- the
    first one still counts, and every line still prints a table of its own -- and the
    referee is the one to take it out of the file.
    """
    for group_id, count in Counter(g.group_id for g in group_list).items():
        if count > 1:
            log.append(
                f"ERROR: group {group_id} is listed {count} times in the group times "
                "file; a group is saved once, after a start that went well"
            )


def _report_shared_times(
    protocol: list[FinishProtocolElement],
    cfg: RaceConfig,
    log: list[str],
) -> None:
    """Finishers of one group whose results the protocol prints the same way.

    Two riders do not really share a thousandth, so this is a timing slip, and in a
    qualification it is one that decides something: the places it hands out are what
    the finals are seeded from, and two riders shown the same time went into
    different heats on an order nobody can read off the page. The finals have said
    this about a heat all along; the qualification said nothing at all.

    Riders who really did ride the same millisecond are left out: a dead heat is
    printed as one, both of them taking the same place -- or, in Number of Tries, a
    later scoring rule parts them -- so the order is no timing slip and the page is
    not hiding anything. The laps count too -- a leader lapping a backmarker crosses
    with him on the same second and is not sharing anything with him.

    In Number of Tries the count the protocol prints beside the time is part of the
    result, so riders are only compared against the others on the same count.
    """
    seen: dict[tuple[str, int, str], list[tuple[str, int]]] = {}
    for fp in protocol:
        seconds = result_seconds(fp, cfg)
        if seconds <= 0 or fp.missed_start_check:
            continue  # a DNS rider takes no place, so there is no order to read
        key = (
            fp.group_id,
            result_count(fp, cfg),
            format_time(seconds, cfg.n_signs_after_point),
        )
        seen.setdefault(key, []).append(
            (fp.competitor_id, printed_ticks(seconds, RECORDED_SIGNS))
        )
    for (group_id, _laps, text), riders in seen.items():
        if len({ticks for _bib, ticks in riders}) < 2:
            continue
        log.append(
            f"WARNING: {', '.join(bib for bib, _t in riders)} are all printed as "
            f"{text} in group {group_id} without riding the same time, so the places "
            "between them cannot be read off the protocol"
        )


def check_start_protocol(  # noqa: C901
    protocol: list[FinishProtocolElement],
    finish_list: list[FinishCompetitorElement],
    start_list: list[StartProtocolElement],
    remote_points: list[list[FinishCompetitorElement]],
    cfg: RaceConfig,
    log: list[str],
) -> None:
    """Validate protocol and log warnings/errors."""
    _report_shared_times(protocol, cfg, log)
    report_double_marks(
        finish_list, cfg.minimal_time_for_lap, log, cfg.is_number_of_tries()
    )
    for fe in finish_list:
        found = any(fp.is_same_competitor(fe) for fp in protocol)
        if not found:
            log.append(
                f"ERROR: competitor {fe.competitor_id} in results but not in start protocol"  # noqa: E501
            )

    ids = [sp.competitor_id for sp in start_list]
    for i, a in enumerate(ids):
        for b in ids[:i]:
            if a == b:
                log.append(f"ERROR: duplicate competitor ID {a} in start protocol")

    for j, pts in enumerate(remote_points):
        for rem in pts:
            found = any(fp.is_same_competitor(rem) for fp in protocol)
            if not found:
                log.append(
                    f"ERROR: competitor {rem.competitor_id} at control point {j + 1} "
                    "not in start protocol"
                )

    for fp in protocol:
        crossings = sum(
            1 for fe in finish_list if fp.is_same_competitor(fe) and not fe.is_dsq
        )
        if cfg.is_number_of_tries():
            expected = fp.n_laps if remote_points else fp.n_laps * 2
        else:
            expected = fp.n_laps + (1 if cfg.skip_first_lap_effective() else 0)
        if crossings > expected:
            log.append(
                f"ERROR: {fp.competitor_id} has {crossings} crossings, expected {expected}"  # noqa: E501
            )

    if cfg.check_laps_difference and cfg.laps_difference_pct > 0:
        threshold = cfg.laps_difference_pct / 100.0
        for fp in protocol:
            if fp.n_laps_finished < 2:
                continue
            # By their own numbers: an unfinished attempt keeps its slot, as printed.
            lap_times = {
                i + 1: fp.lap_times[i] for i in range(fp.n_laps) if fp.lap_completed(i)
            }
            avg = sum(lap_times.values()) / len(lap_times)
            if avg <= 0:
                continue
            for lap, lt in lap_times.items():
                if lt > avg * (1.0 + threshold) or lt < avg / (1.0 + threshold):
                    log.append(
                        f"ERROR: {fp.competitor_id} lap {lap} time {lt:.1f}s "
                        f"deviates more than {cfg.laps_difference_pct}% from "
                        f"average {avg:.1f}s"
                    )
