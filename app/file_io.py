"""File reading helpers for protocol input files."""

from __future__ import annotations

import re

from app.config import ALL_RACE_TYPES, LEGACY_RACE_TYPE_QUALIFICATION, HtmlStyles
from app.ftp_io import DOWNLOAD_ACTIONS
from app.models import (
    FinishCompetitorElement,
    GroupStartElement,
    StartProtocolElement,
)
from app.paths import app_path


def _read_lines(path: str) -> list[str]:
    """Read non-empty lines from a text file (auto-detect encoding)."""
    p = app_path(path)
    for enc in ("utf-8-sig", "cp1251", "latin-1"):
        try:
            text = p.read_text(encoding=enc)
            return [ln for ln in text.splitlines() if ln.strip()]
        except UnicodeDecodeError:
            continue
    return []


# Every line separator Python's str.splitlines() honours, which is what reads the
# race-info file back. Matching that set exactly is the point: anything splitlines()
# would break on has to be folded here, or the two disagree about where a field ends.
_LINE_BREAKS = re.compile(r"\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]")


def sanitize_config_line(value: str) -> str:
    """Fold any line break inside one race-info value into a single space.

    The race-info file gives every field exactly one physical line, so a value that
    carries a line break is read back as two fields and shifts every field after it
    for good - the loader is positional and cannot tell. A pasted HTML snippet is the
    realistic source: Qt keeps a newline that arrives through a paste in a QLineEdit
    and draws nothing for it, so the field looks single-line while it is not.

    Whitespace is trimmed only when a break was actually folded, so a value that never
    contained one is written back byte for byte.
    """
    folded = _LINE_BREAKS.sub(" ", value)
    return value if folded == value else folded.strip()


def _read_all_lines(path: str) -> list[str]:
    """Read all lines (including empty) from a text file (auto-detect encoding)."""
    p = app_path(path)
    for enc in ("utf-8-sig", "cp1251", "latin-1"):
        try:
            return p.read_text(encoding=enc).splitlines()
        except UnicodeDecodeError:
            continue
    return []


_TEMPLATE_FIELDS = (
    "table_style",
    "top_line_style",
    "even_line_style",
    "odd_line_style",
    "group_name_style",
    "additional_text_top_style",
    "additional_text_style",
    "top_text_style",
    "additional_info_top_style",
    "additional_info_style",
    "common_style_text",
)


def load_template(path: str) -> HtmlStyles | None:
    """Load an HTML styles template file (C++ positional format, 11 lines)."""
    p = app_path(path)
    lines: list[str] = []
    for enc in ("utf-8-sig", "cp1251", "latin-1"):
        try:
            lines = p.read_text(encoding=enc).splitlines()
            break
        except UnicodeDecodeError, OSError:
            continue
    else:
        return None
    while len(lines) < len(_TEMPLATE_FIELDS):
        lines.append("")
    st = HtmlStyles()
    for field, value in zip(_TEMPLATE_FIELDS, lines, strict=False):
        setattr(st, field, value)
    return st


def read_start_protocol(
    path: str, skip_first_lap: bool = False, place_field: bool = False
) -> list[StartProtocolElement]:
    return [
        StartProtocolElement.from_line(
            ln, skip_first_lap=skip_first_lap, place_field=place_field
        )
        for ln in _read_lines(path)
    ]


def read_text_lines(path: str) -> list[str]:
    """Non-empty lines of a text file; Eliminator Finals reads its ladder file as
    plain lines rather than timing records."""
    return _read_lines(path)


def read_group_times(path: str) -> list[GroupStartElement]:
    return [GroupStartElement.from_line(ln) for ln in _read_lines(path)]


def read_finish_times(path: str) -> list[FinishCompetitorElement]:
    return [FinishCompetitorElement.from_line(ln) for ln in _read_lines(path)]


# Maps C++ comboBoxRaceType display strings to Python internal race type constants.
_CPP_RACE_TYPE_MAP: dict[str, str] = {
    "Mass Start or Splitted Start": "Mass/Splitted",
    "Mass Start or Splitted Start with Spiridonov's coefficients": (
        "Mass/Splitted (Spiridonov)"
    ),
}


def load_config_file(path: str) -> dict[str, str]:  # noqa: C901
    """Load a C++ fpg_info.txt race-info config file into a key-value dict.

    Mirrors the C++ buttonLoadRaceInfoData_Click sequential positional format.
    All lines (including empty) are preserved so that empty FTP/path fields
    don't cause mis-alignment.
    """
    lines = _read_all_lines(path)
    it = iter(lines)
    result: dict[str, str] = {}

    def nxt() -> str | None:
        return next(it, None)

    # 13 fixed positional fields
    fixed_keys = (
        "sponsor",
        "race_name",
        "race_date",
        "race_place",
        "weather",
        "main_referee",
        "additional_referee",
        "organizer",
        "track_conditions",
        "minimal_time_for_lap",
        "time_limit",
        "n_signs_after_point",
        "race_type",
    )
    for key in fixed_keys:
        v = nxt()
        if v is None:
            return result
        result[key] = v

    if result.get("race_type") in _CPP_RACE_TYPE_MAP:
        result["race_type"] = _CPP_RACE_TYPE_MAP[result["race_type"]]

    # optional "Info" block
    tok = nxt()
    if tok is None:
        return result
    if tok == "Info":
        result["show_additional_info"] = "1"
        v = nxt()
        if v is not None:
            result["additional_info_label"] = v
        tok = nxt()
        if tok is None:
            return result

    # optional "RefreshProtocol" block
    # C++ stores timerRefresh->Interval directly (milliseconds); convert to seconds.
    if tok == "RefreshProtocol":
        result["auto_refresh_enabled"] = "1"
        v = nxt()
        if v is not None:
            try:
                result["auto_refresh_interval"] = str(int(v) // 1000)
            except ValueError:
                result["auto_refresh_interval"] = v
        tok = nxt()
        if tok is None:
            return result

    # always: referee_label, secretary_label
    result["referee_label"] = tok
    tok = nxt()
    if tok is None:
        return result
    result["secretary_label"] = tok

    # optional column tags
    tok = nxt()
    if tok is None:
        return result

    if tok == "ID":
        result["show_id"] = "1"
        v = nxt()
        if v is not None:
            result["id_label"] = v
        tok = nxt()
        if tok is None:
            return result

    if tok == "Name":
        result["show_name"] = "1"
        v = nxt()
        if v is not None:
            result["name_label"] = v
        tok = nxt()
        if tok is None:
            return result

    if tok == "Age":
        result["show_age"] = "1"
        v = nxt()
        if v is not None:
            result["age_label"] = v
        tok = nxt()
        if tok is None:
            return result

    if tok == "Team":
        result["show_team"] = "1"
        v = nxt()
        if v is not None:
            result["team_label"] = v
        tok = nxt()
        if tok is None:
            return result

    if tok == "City":
        result["show_city"] = "1"
        v = nxt()
        if v is not None:
            result["city_label"] = v
        tok = nxt()
        if tok is None:
            return result

    # optional "Laps" block
    if tok == "Laps":
        result["show_lap_times"] = "1"
        tok = nxt()
        if tok is None:
            return result
        if tok == "Lap Name":
            v = nxt()
            if v is not None:
                result["lap_name"] = v
            tok = nxt()
            if tok is None:
                return result
        if tok == "Lap Finish Info":
            v = nxt()
            if v is not None:
                result["lap_additional_info"] = v
            tok = nxt()
            if tok is None:
                return result
        if tok == "Lap Finish":
            result["show_lap_finish"] = "1"
            tok = nxt()
            if tok is None:
                return result
        if tok == "Hide Empty Columns":
            result["hide_empty_columns"] = "1"
            tok = nxt()
            if tok is None:
                return result

    # optional "Buttons" / "All Buttons"
    if tok == "Buttons":
        result["use_buttons"] = "1"
        tok = nxt()
        if tok is None:
            return result

    if tok == "All Buttons":
        result["use_all_buttons"] = "1"
        tok = nxt()
        if tok is None:
            return result

    # optional "UploadGroups" / "UploadAbsolute"
    if tok == "UploadGroups":
        result["upload_groups"] = "1"
        tok = nxt()
        if tok is None:
            return result

    if tok == "UploadAbsolute":
        result["upload_absolute"] = "1"
        tok = nxt()
        if tok is None:
            return result

    # optional "SendGroupStatistics" / "SendAbsoluteStatistics" (live stats for Garmin)
    if tok == "SendGroupStatistics":
        result["send_group_statistics"] = "1"
        tok = nxt()
        if tok is None:
            return result

    if tok == "SendAbsoluteStatistics":
        result["send_absolute_statistics"] = "1"
        tok = nxt()
        if tok is None:
            return result

    # always: 4 action values (current tok is start_list_action)
    result["start_list_action"] = tok
    for key in ("group_times_action", "result_times_action", "remote_points_action"):
        v = nxt()
        if v is None:
            return result
        result[key] = v

    # always: 3 FTP values (may be empty lines)
    for key in ("ftp_path", "ftp_login", "ftp_password"):
        v = nxt()
        if v is None:
            return result
        result[key] = v

    tok = nxt()
    if tok is None:
        return result

    # optional "Finish" block
    if tok == "Finish":
        result["show_finish_time"] = "1"
        tok = nxt()
        if tok is None:
            return result
        if tok == "Time Difference":
            result["show_time_difference"] = "1"
            tok = nxt()
            if tok is None:
                return result
        if tok == "Number Of Laps Finished":
            result["show_n_finished_laps"] = "1"
            tok = nxt()
            if tok is None:
                return result
    # optional "Group" block
    if tok == "Group":
        result["show_group"] = "1"
        v = nxt()
        if v is not None:
            result["group_label"] = v
        tok = nxt()
        if tok is None:
            return result

    # optional "Place" block
    if tok == "Place":
        result["show_place"] = "1"
        v = nxt()
        if v is not None:
            result["place_label"] = v
        tok = nxt()
        if tok is None:
            return result

    # optional "TimeShift" block
    if tok == "TimeShift":
        result["show_time_shift"] = "1"
        v = nxt()
        if v is not None:
            result["time_shift_label"] = v
        tok = nxt()
        if tok is None:
            return result

    # optional flags (Stratch is a preserved C++ typo for "Stretch")
    if tok == "Stratch":
        result["stretch"] = "1"
        tok = nxt()
        if tok is None:
            return result

    if tok == "Print DNF":
        result["print_dnf"] = "1"
        tok = nxt()
        if tok is None:
            return result

    if tok == "Print DNS":
        result["print_dns"] = "1"
        tok = nxt()
        if tok is None:
            return result

    if tok == "Print DSQ":
        result["print_dsq"] = "1"
        tok = nxt()
        if tok is None:
            return result

    # always: 5 file paths (current tok is start_protocol_file)
    result["start_protocol_file"] = tok
    for key in (
        "group_time_file",
        "finish_time_file",
        "group_protocol_file",
        "absolute_protocol_file",
    ):
        v = nxt()
        if v is None:
            return result
        result[key] = v

    # always: remote points path and count
    for key in ("remote_points_path", "n_remote_points"):
        v = nxt()
        if v is None:
            return result
        result[key] = v

    tok = nxt()
    if tok is None:
        return result

    # optional disable flags and logger options
    if tok == "Disable DNF":
        result["disable_dnf"] = "1"
        tok = nxt()
        if tok is None:
            return result

    if tok == "Disable DSQ":
        result["disable_dsq"] = "1"
        tok = nxt()
        if tok is None:
            return result

    if tok == "Use File Logger":
        result["use_file_logger"] = "1"
        tok = nxt()
        if tok is None:
            return result

    if tok == "Use Interface Logger":
        result["use_interface_logger"] = "1"
        tok = nxt()
        if tok is None:
            return result

    if tok == "Err and Wrn only":
        result["errors_warnings_only"] = "1"
        tok = nxt()
        if tok is None:
            return result

    # optional "Laps Difference Erroros" (preserved C++ typo)
    if tok == "Laps Difference Erroros":
        result["check_laps_difference"] = "1"
        v = nxt()
        if v is not None:
            result["laps_difference_pct"] = v
        tok = nxt()
        if tok is None:
            return result

    # optional "UseStartCheckList" block
    # C++ stores: action (None/Download/Merge/Merge+Remove), then registration period.
    # The file path is hardcoded in C++ as temp\results_start.txt; mirror that default.
    if tok == "UseStartCheckList":
        result["use_start_check_list"] = "1"
        result["start_check_list_file"] = "temp/results_start.txt"
        v = nxt()
        if v is not None:
            result["start_check_list_action"] = v
        v = nxt()
        if v is not None:
            result["start_registration_period"] = v
        tok = nxt()
        if tok is None:
            return result

    # always: bottom_text (last C++ field)
    result["bottom_text"] = tok

    # Python-only label extensions (after bottom_text so C++ ignores them)
    tok = nxt()
    if tok is None:
        return result
    if tok == "FinishTimeLabel":
        v = nxt()
        if v is not None:
            result["finish_time_label"] = v
        tok = nxt()
        if tok is None:
            return result
    if tok == "TimeDifferenceLabel":
        v = nxt()
        if v is not None:
            result["time_difference_label"] = v
        tok = nxt()
        if tok is None:
            return result

    if tok == "NFinishedLapsLabel":
        v = nxt()
        if v is not None:
            result["n_finished_laps_label"] = v
        tok = nxt()
        if tok is None:
            return result

    if tok == "TemplateFile":
        v = nxt()
        if v is not None:
            result["template_file"] = v
        tok = nxt()
        if tok is None:
            return result

    if tok == "ButtonsLabel":
        v = nxt()
        if v is not None:
            result["use_buttons_label"] = v
        tok = nxt()
        if tok is None:
            return result

    if tok == "AllButtonsLabel":
        v = nxt()
        if v is not None:
            result["use_all_buttons_label"] = v
        tok = nxt()
        if tok is None:
            return result

    if tok == "LapRankLabel":
        v = nxt()
        if v is not None:
            result["lap_rank_label"] = v
        tok = nxt()
        if tok is None:
            return result

    if tok == "LapFinishRankLabel":
        v = nxt()
        if v is not None:
            result["lap_finish_rank_label"] = v
        tok = nxt()
        if tok is None:
            return result

    if tok == "WeatherLabel":
        v = nxt()
        if v is not None:
            result["weather_label"] = v
        tok = nxt()
        if tok is None:
            return result

    if tok == "TrackLabel":
        v = nxt()
        if v is not None:
            result["track_conditions_label"] = v
        tok = nxt()
        if tok is None:
            return result

    if tok == "OrganizerLabel":
        v = nxt()
        if v is not None:
            result["organizer_label"] = v
        tok = nxt()
        if tok is None:
            return result

    if tok == "OverallResultsLabel":
        v = nxt()
        if v is not None:
            result["overall_results_label"] = v
        tok = nxt()
        if tok is None:
            return result

    if tok == "HttpSiteUrl":
        v = nxt()
        if v is not None:
            result["http_site_url"] = v
        tok = nxt()
        if tok is None:
            return result

    if tok == "HttpUploadToken":
        v = nxt()
        if v is not None:
            result["http_upload_token"] = v
        tok = nxt()
        if tok is None:
            return result

    # Per-stream "local vs site" sources, in the order saved by _save_race_info_to_path
    # (right after HttpUploadToken). Old files lack these tags, so each block is skipped
    # when the current token doesn't match.
    for save_tag, key in (
        ("StartListSource", "start_list_source"),
        ("GroupTimesSource", "group_times_source"),
        ("FinishTimesSource", "finish_times_source"),
        ("RemotePointsSource", "remote_points_source"),
    ):
        if tok == save_tag:
            v = nxt()
            if v is not None:
                result[key] = v
            tok = nxt()
            if tok is None:
                return result

    if tok == "HttpCompetitionId":
        nxt()  # removed field - consume value and discard
        tok = nxt()
        if tok is None:
            return result

    if tok == "HttpProtocolType":
        nxt()  # removed field - consume value and discard
        tok = nxt()
        if tok is None:
            return result

    if tok == "HttpIsLive":
        v = nxt()
        if v is not None:
            result["http_is_live"] = v
        tok = nxt()
        if tok is None:
            return result

    if tok == "HttpStageLabel":
        v = nxt()
        if v is not None:
            result["http_stage_label"] = v
        tok = nxt()
        if tok is None:
            return result

    # Legacy tags (pre per-protocol actions); kept so old configs still migrate.
    if tok == "UploadHttpGroups":
        v = nxt()
        if v is not None:
            result["upload_http_groups"] = v
        tok = nxt()
        if tok is None:
            return result

    if tok == "UploadHttpAbsolute":
        v = nxt()
        if v is not None:
            result["upload_http_absolute"] = v
        tok = nxt()
        if tok is None:
            return result

    if tok == "HttpGroupsAction":
        v = nxt()
        if v is not None:
            result["http_groups_action"] = v
        tok = nxt()
        if tok is None:
            return result

    if tok == "HttpAbsoluteAction":
        v = nxt()
        if v is not None:
            result["http_absolute_action"] = v
        tok = nxt()
        if tok is None:
            return result

    if tok == "PackGapSeconds":
        v = nxt()
        if v is not None:
            result["pack_gap_seconds"] = v
        tok = nxt()

    if tok == "AttemptRules":
        v = nxt()
        if v is not None:
            result["attempt_rules_json"] = v
        tok = nxt()

    if tok == "HttpProtocolFormat":
        v = nxt()
        if v is not None:
            result["http_protocol_format"] = v
        tok = nxt()

    if tok == "ProtocolLanguage":
        v = nxt()
        if v is not None:
            result["protocol_language"] = v
        tok = nxt()

    if tok == "WriteSeedingProtocol":
        v = nxt()
        if v is not None:
            result["write_seeding_protocol"] = v
        tok = nxt()

    if tok == "SeedingProtocolFile":
        v = nxt()
        if v is not None:
            result["seeding_protocol_file"] = v
        tok = nxt()

    if tok == "HttpSection":
        v = nxt()
        if v is not None:
            result["http_section"] = v
        tok = nxt()

    if tok == "EliminatorLadderFile":
        v = nxt()
        if v is not None:
            result["eliminator_ladder_file"] = v
        tok = nxt()

    if tok == "NotRiddenLabel":
        v = nxt()
        if v is not None:
            result["not_ridden_label"] = v
        tok = nxt()

    if tok == "EliminatorSmallFinal":
        v = nxt()
        if v is not None:
            result["eliminator_small_final"] = v
        tok = nxt()

    if tok == "EliminatorSeeding":
        v = nxt()
        if v is not None:
            result["eliminator_seeding"] = v
        tok = nxt()

    if tok == "EliminatorLaps":
        v = nxt()
        if v is not None:
            result["eliminator_laps"] = v
        tok = nxt()

    if tok == "ShowQualificationPlace":
        v = nxt()
        if v is not None:
            result["show_qualification_place"] = v
        tok = nxt()

    if tok == "QualificationPlaceLabel":
        v = nxt()
        if v is not None:
            result["qualification_place_label"] = v
        tok = nxt()

    if tok == "DisableDNS":
        v = nxt()
        if v is not None:
            result["disable_dns"] = v
        tok = nxt()

    if tok == "MergeByID":
        v = nxt()
        if v is not None:
            result["merge_by_id"] = v
        tok = nxt()

    if tok == "PublishDelayMinutes":
        v = nxt()
        if v is not None:
            result["publish_delay_minutes"] = v
        tok = nxt()

    if tok == "HideLatestGate":
        v = nxt()
        if v is not None:
            result["hide_latest_gate"] = v

    return result


KEY_VALUE_HEADER = "# FPG Race Info"


def is_key_value_config(path: str) -> bool:
    """Whether the race-info file at `path` is the tagged key=value format.

    That format names every field, so it cannot shift the way the positional one can -
    and the positional parser must never be pointed at it: read as positions, its
    header and its key=value lines land in whatever field each position happens to be,
    which is indistinguishable from damage.
    """
    for line in _read_all_lines(path):
        stripped = line.strip()
        if stripped:
            return stripped == KEY_VALUE_HEADER
    return False


# Positional fields whose value comes from a closed set, with the line the format puts
# them on. They are the anchors: a shifted file lands something else in them, which is
# the only way to notice that the file no longer means what it says.
_ANCHORS: tuple[tuple[str, str, int, tuple[str, ...]], ...] = (
    # The retired qualification type still counts as a known value: a config written
    # before it became a setting is old, not damaged, and is migrated on load.
    (
        "race_type",
        "race type",
        13,
        (*ALL_RACE_TYPES, LEGACY_RACE_TYPE_QUALIFICATION),
    ),
    ("start_list_action", "start list action", 0, DOWNLOAD_ACTIONS),
    ("group_times_action", "group times action", 0, DOWNLOAD_ACTIONS),
    ("result_times_action", "result times action", 0, DOWNLOAD_ACTIONS),
    ("remote_points_action", "remote points action", 0, DOWNLOAD_ACTIONS),
)


def config_file_problems(data: dict[str, str]) -> list[str]:
    """Describe why a loaded race-info file cannot be trusted, if it cannot.

    The format is positional, so one field holding a line break shifts every field
    after it and the loader reads a value into the wrong name without noticing. The
    fields below accept only a fixed set of values, so an unexpected one there means
    the file no longer lines up - and that nothing read out of it can be relied on.

    Returns one message per failed anchor, empty when the file looks consistent. A
    field missing entirely is not reported: a truncated file is a separate matter, and
    the loader already stops cleanly on one.
    """
    problems: list[str] = []
    for key, name, line, allowed in _ANCHORS:
        value = data.get(key)
        if value is None or value in allowed:
            continue
        where = f" The {line}th line of the file should hold it." if line else ""
        problems.append(
            f'The {name} reads "{value}", which is not a known value.{where}'
        )
    return problems
