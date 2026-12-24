"""PySide6 main window for Finish Protocol Generator."""

from __future__ import annotations

import time
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.attempt_rules import parse_attempt_rules, rules_json
from app.attempt_rules_editor import AttemptRulesEditor
from app.calculator import (
    calculate_protocol,
    check_start_protocol,
    generate_sorted_protocol,
    report_double_marks,
    report_repeated_groups,
)
from app.config import (
    ALL_RACE_TYPES,
    FIRST_SECTION,
    HTTP_ACTION_DELETE,
    HTTP_ACTION_UPLOAD,
    HTTP_ACTIONS,
    LAST_SECTION,
    LEGACY_RACE_TYPE_QUALIFICATION,
    MAX_DELAY_MINUTES,
    PROTOCOL_FORMAT_DATA,
    PROTOCOL_FORMAT_HTML,
    PROTOCOL_FORMATS,
    RACE_TYPE_MASS_SPLITTED,
    START_LIST_SOURCE_SITE,
    START_LIST_SOURCES,
    TIMING_SOURCE_SITE,
    TIMING_SOURCES,
    HtmlStyles,
    RaceConfig,
    delay_minutes,
    migrate_http_actions,
    normalize_http_action,
    normalize_protocol_format,
)
from app.eliminator import (
    SEEDING_SCHEMES,
    build_brackets,
    group_problems,
    missing_ladders,
    normalize_seeding,
    parse_eliminator_groups,
)
from app.eliminator_ladders_editor import EliminatorLaddersEditor
from app.eliminator_output import (
    build_finals_document,
    write_finals_protocol,
    write_heat_list,
)
from app.file_io import (
    KEY_VALUE_HEADER,
    config_file_problems,
    is_key_value_config,
    load_config_file,
    load_template,
    read_finish_times,
    read_start_protocol,
    read_text_lines,
    sanitize_config_line,
)
from app.ftp_io import DOWNLOAD_ACTIONS, download_file, upload_file
from app.ftp_sources import download_sources
from app.html_writer import write_absolute_protocol, write_group_protocol
from app.http_io import REFUSED_DATA as HTTP_REFUSED_DATA
from app.http_io import (
    SiteDevice,
    fetch_finish_times,
    fetch_group_times,
    fetch_remote_points,
    fetch_start_list,
    joined,
    upload_live_stats,
)
from app.http_io import delete_protocol as http_delete_protocol
from app.http_io import upload_protocol as http_upload_protocol
from app.live_stats import build_live_stats
from app.models import (
    FinishCompetitorElement,
    FinishProtocolElement,
    GroupStartElement,
)
from app.paths import app_path, portable_path
from app.protocol_document import build_absolute_document, build_group_document
from app.sources import (
    STREAM_CROSSINGS,
    STREAM_GROUPS,
    Crossings,
    StreamLines,
    apply_cuts,
    choose_crossings,
    choose_group_starts,
    crossing_marks,
    disagreements,
    group_starts,
    hold_back,
    hold_back_heats,
    latest_gate_cuts,
    mark_track_times,
    read_stream,
    reasons_without_points,
    replace_from_site,
    several_priorities,
    write_fetched,
)
from app.time_trial import StartEntry, build_start_entries
from app.time_trial_window import TimeTrialWindow

_DOWNLOAD_ACTIONS = ("Download", "Merge", "Merge+Remove")


def _effective_ftp_actions(cfg: RaceConfig) -> dict[str, str]:
    """Return FTP actions that can still run after source selection."""
    start_list_action = (
        "None"
        if cfg.start_list_source == START_LIST_SOURCE_SITE
        else cfg.start_list_action
    )
    group_times_action = (
        "None"
        if cfg.group_times_source == TIMING_SOURCE_SITE
        else cfg.group_times_action
    )
    finish_times_action = (
        "None"
        if cfg.finish_times_source == TIMING_SOURCE_SITE
        else cfg.result_times_action
    )
    remote_points_action = (
        "None"
        if cfg.remote_points_source == TIMING_SOURCE_SITE
        else cfg.remote_points_action
    )
    start_check_list_action = (
        cfg.start_check_list_action if cfg.use_start_check_list else "None"
    )
    return {
        "start_list": start_list_action,
        "group_times": group_times_action,
        "finish_times": finish_times_action,
        "remote_points": remote_points_action,
        "start_check_list": start_check_list_action,
    }


def _site_source_conflicts(cfg: RaceConfig) -> list[tuple[str, str]]:
    """Return streams where HTTP source wins over a configured FTP action."""
    conflicts: list[tuple[str, str]] = []
    if (
        cfg.start_list_source == START_LIST_SOURCE_SITE
        and cfg.start_list_action in _DOWNLOAD_ACTIONS
    ):
        conflicts.append(("Start list", cfg.start_list_action))
    if (
        cfg.group_times_source == TIMING_SOURCE_SITE
        and cfg.group_times_action in _DOWNLOAD_ACTIONS
    ):
        conflicts.append(("Group times", cfg.group_times_action))
    if (
        cfg.finish_times_source == TIMING_SOURCE_SITE
        and cfg.result_times_action in _DOWNLOAD_ACTIONS
    ):
        conflicts.append(("Finish times", cfg.result_times_action))
    if (
        cfg.remote_points_source == TIMING_SOURCE_SITE
        and cfg.remote_points_action in _DOWNLOAD_ACTIONS
    ):
        conflicts.append(("Remote points", cfg.remote_points_action))
    return conflicts


class _FTPWorker(QThread):
    log_message = Signal(str)
    finished_ok = Signal()
    finished_with_errors = Signal()
    error = Signal(str)

    def __init__(self, cfg: RaceConfig) -> None:
        super().__init__()
        self._cfg = cfg

    def run(self) -> None:
        # A worker that dies without a signal leaves Generate and Download disabled and
        # the run never starting, so whatever goes wrong the run is still let go on.
        try:
            failed = self._download_all()
        except Exception as exc:
            self.log_message.emit(
                f"  ERROR: the download step stopped, and the downloads after it were "
                f"not tried: {str(exc) or type(exc).__name__}"
            )
            failed = True
        if failed:
            self.log_message.emit(
                "WARNING: some downloads failed; continuing with local files."
            )
            self.finished_with_errors.emit()
        else:
            self.finished_ok.emit()

    def _download_all(self) -> bool:
        """Every configured download, site streams first; True when any failed."""
        cfg = self._cfg
        for label, action in _site_source_conflicts(cfg):
            self.log_message.emit(
                f"  ERROR: {label} source conflict: HTTP and FTP {action} "
                "are both configured; using HTTP data."
            )
        failed = self._fetch_sources_from_site(cfg)

        effective_actions = _effective_ftp_actions(cfg)
        tasks = [
            ("Remote points", effective_actions["remote_points"], False),
            ("Start list", effective_actions["start_list"], cfg.merge_by_id),
            ("Group times", effective_actions["group_times"], False),
            ("Finish times", effective_actions["finish_times"], False),
            ("Start check list", effective_actions["start_check_list"], False),
        ]

        local_map = {
            "Start list": cfg.start_protocol_file,
            "Group times": cfg.group_time_file,
            "Finish times": cfg.finish_time_file,
            "Start check list": cfg.start_check_list_file,
        }
        for label, action, by_id in tasks:
            if action not in _DOWNLOAD_ACTIONS:
                continue
            if label != "Remote points":
                timing = label in ("Group times", "Finish times")
                failed = (
                    self._download_stream(
                        cfg, label, local_map[label], action, by_id, timing
                    )
                    or failed
                )
                continue
            if not cfg.n_remote_points or not cfg.remote_points_path:
                continue
            for i in range(1, cfg.n_remote_points + 1):
                local = str(Path(cfg.remote_points_path) / f"results_{i}.txt")
                failed = (
                    self._download_stream(
                        cfg, f"remote point {i}", local, action, by_id, True
                    )
                    or failed
                )
        return failed

    def _download_stream(
        self,
        cfg: RaceConfig,
        label: str,
        local: str,
        action: str,
        by_id: bool,
        timing: bool,
    ) -> bool:
        """One stream from FTP, a timing stream's devices first; True when it failed."""
        self.log_message.emit(f"Downloading {label}...")
        failed = timing and not self._sources_over_ftp(cfg, local, action, by_id)
        merge = action in ("Merge", "Merge+Remove")
        remove = action == "Merge+Remove"
        if (
            download_file(
                cfg.ftp_path,
                cfg.ftp_login,
                cfg.ftp_password,
                local,
                merge,
                remove,
                by_id,
            )
            == -1
        ):
            self.log_message.emit(f"  ERROR: {label}")
            return True
        self.log_message.emit(f"  {label[0].upper()}{label[1:]}: OK")
        return failed

    def _sources_over_ftp(
        self, cfg: RaceConfig, local: str, action: str, by_id: bool
    ) -> bool:
        """The stream's sidecar and devices from the server, before its file (R9)."""
        log: list[str] = []
        ok = download_sources(
            cfg.ftp_path, cfg.ftp_login, cfg.ftp_password, local, action, by_id, log
        )
        for line in log:
            self.log_message.emit(f"  {line}")
        return ok

    def _fetch_sources_from_site(self, cfg: RaceConfig) -> bool:
        """Fetch each site-sourced stream (start list, group, finish, remote points).

        Returns True if any fetch failed (generation still proceeds with on-disk data).
        """
        failed = False
        if cfg.start_list_source == START_LIST_SOURCE_SITE:
            failed = not self._fetch_start_list_from_site(cfg)
        if cfg.group_times_source == TIMING_SOURCE_SITE:
            failed = (not self._fetch_group_times_from_site(cfg)) or failed
        if cfg.finish_times_source == TIMING_SOURCE_SITE:
            failed = (not self._fetch_finish_times_from_site(cfg)) or failed
        if cfg.remote_points_source == TIMING_SOURCE_SITE:
            failed = (not self._fetch_remote_points_from_site(cfg)) or failed
        return failed

    def _fetch_start_list_from_site(self, cfg: RaceConfig) -> bool:
        """Fetch the merged start list from the site and write it to the start file.

        On any error the local start file is left untouched (not overwritten) and False
        is returned, so generation continues with whatever is already on disk.
        """
        self.log_message.emit("Fetching start list from site...")
        if not cfg.http_site_url or not cfg.http_upload_token:
            self.log_message.emit("  ERROR: site URL and upload token must be set")
            return False
        try:
            lines = fetch_start_list(cfg.http_site_url, cfg.http_upload_token)
        except ValueError as exc:
            self.log_message.emit(f"  ERROR: {exc}")
            return False
        try:
            kept = replace_from_site(app_path(cfg.start_protocol_file), lines)
        except OSError as exc:
            self.log_message.emit(f"  ERROR: cannot write start list: {exc}")
            return False
        self._say_kept(kept)
        self.log_message.emit(f"  Start list: {len(lines)} competitor(s) from site")
        return True

    def _write_fetched(
        self,
        path: str,
        devices: list[SiteDevice],
        stream: str,
        point: int | None,
        label: str,
    ) -> bool:
        """Write a fetched stream and its devices' folder; on error say so (R5)."""
        try:
            kept = write_fetched(path, devices, stream, point)
        except OSError as exc:
            self.log_message.emit(f"  ERROR: cannot write {label}: {exc}")
            return False
        self._say_kept(kept)
        return True

    def _say_kept(self, kept: Path | None) -> None:
        if kept is not None:
            # A warning: the log may be asked for those alone, and a list typed by hand
            # was replaced.
            self.log_message.emit(
                f"  WARNING: the file that was there is kept as temp/{kept.name}"
            )

    def _fetch_group_times_from_site(self, cfg: RaceConfig) -> bool:
        self.log_message.emit("Fetching group times from site...")
        if not cfg.http_site_url or not cfg.http_upload_token:
            self.log_message.emit("  ERROR: site URL and upload token must be set")
            return False
        try:
            devices = fetch_group_times(cfg.http_site_url, cfg.http_upload_token)
        except ValueError as exc:
            self.log_message.emit(f"  ERROR: {exc}")
            return False
        if not self._write_fetched(
            cfg.group_time_file, devices, STREAM_GROUPS, None, "group times"
        ):
            return False
        count = len(joined(devices))
        self.log_message.emit(f"  Group times: {count} line(s) from site")
        return True

    def _fetch_finish_times_from_site(self, cfg: RaceConfig) -> bool:
        self.log_message.emit("Fetching finish times from site...")
        if not cfg.http_site_url or not cfg.http_upload_token:
            self.log_message.emit("  ERROR: site URL and upload token must be set")
            return False
        try:
            devices = fetch_finish_times(cfg.http_site_url, cfg.http_upload_token)
        except ValueError as exc:
            self.log_message.emit(f"  ERROR: {exc}")
            return False
        if not self._write_fetched(
            cfg.finish_time_file, devices, STREAM_CROSSINGS, 0, "finish times"
        ):
            return False
        count = len(joined(devices))
        self.log_message.emit(f"  Finish times: {count} line(s) from site")
        return True

    def _fetch_remote_points_from_site(self, cfg: RaceConfig) -> bool:
        """Fetch each remote point to ``<remote_points_path>/results_<n>.txt``."""
        self.log_message.emit("Fetching remote points from site...")
        if not cfg.http_site_url or not cfg.http_upload_token:
            self.log_message.emit("  ERROR: site URL and upload token must be set")
            return False
        if not cfg.n_remote_points or not cfg.remote_points_path:
            self.log_message.emit("  (skipped: control points count / path not set)")
            return True
        try:
            points = fetch_remote_points(cfg.http_site_url, cfg.http_upload_token)
        except ValueError as exc:
            self.log_message.emit(f"  ERROR: {exc}")
            return False
        beyond = sorted(n for n in points if not 1 <= n <= cfg.n_remote_points)
        if beyond:
            # Never written anywhere, so say so: the count is likely set too low.
            self.log_message.emit(
                f"  WARNING: the site has control point(s) "
                f"{', '.join(map(str, beyond))} outside the 1..{cfg.n_remote_points} "
                "configured; their marks are not used"
            )
        ok = True
        for i in range(1, cfg.n_remote_points + 1):
            devices = points.get(i, [])
            local = str(Path(cfg.remote_points_path) / f"results_{i}.txt")
            if self._write_fetched(
                local, devices, STREAM_CROSSINGS, i, f"remote point {i}"
            ):
                self.log_message.emit(
                    f"  Remote point {i}: {len(joined(devices))} line(s) from site"
                )
            else:
                ok = False
        return ok


class _GenerateWorker(QThread):
    log_message = Signal(str)
    finished_ok = Signal()
    error = Signal(str)
    # The time-trial start schedule, rebuilt from the files this run just read.
    time_trial_ready = Signal(object)

    def __init__(self, cfg: RaceConfig) -> None:
        super().__init__()
        self._cfg = cfg

    def _do_uploads(  # noqa: C901
        self,
        cfg: RaceConfig,
        protocol: list[FinishProtocolElement],
        documents: dict[str, dict] | None = None,
    ) -> tuple[bool, list[str]]:
        """Attempt configured FTP and HTTP uploads.

        *documents* maps "group" / "absolute" to the structured protocol sent with (or
        instead of) the HTML, per ``cfg.http_protocol_format``.

        Returns (any_failed, error_messages).
        """
        failed = False
        errors: list[str] = []

        # FTP uploads
        if cfg.upload_groups:
            self.log_message.emit("Uploading group protocol via FTP...")
            if (
                upload_file(
                    cfg.ftp_path,
                    cfg.ftp_login,
                    cfg.ftp_password,
                    cfg.group_protocol_file,
                    errors,
                )
                == -1
            ):
                failed = True
            else:
                self.log_message.emit("  Group protocol: uploaded")
        if cfg.upload_absolute and not cfg.is_eliminator_finals():
            self.log_message.emit("Uploading absolute protocol via FTP...")
            if (
                upload_file(
                    cfg.ftp_path,
                    cfg.ftp_login,
                    cfg.ftp_password,
                    cfg.absolute_protocol_file,
                    errors,
                )
                == -1
            ):
                failed = True
            else:
                self.log_message.emit("  Absolute protocol: uploaded")

        # HTTP protocol publishing: each protocol has an independent action --
        # Nothing (leave the site alone), Upload (publish it) or Delete (remove it).
        if cfg.http_site_url:
            group_action = cfg.http_groups_action
            absolute_action = cfg.http_absolute_action
            # The absolute protocol is never uploaded in eliminator finals; an Upload
            # request falls back to removing any stale copy from the site.
            if absolute_action == HTTP_ACTION_UPLOAD and cfg.is_eliminator_finals():
                absolute_action = HTTP_ACTION_DELETE
            documents = documents or {}
            if self._publish_http_protocol(
                cfg,
                "group",
                cfg.group_protocol_file,
                group_action,
                errors,
                documents.get("group"),
            ):
                failed = True
            if self._publish_http_protocol(
                cfg,
                "absolute",
                cfg.absolute_protocol_file,
                absolute_action,
                errors,
                documents.get("absolute"),
            ):
                failed = True

            # Live per-competitor stats for the Garmin field (full snapshot each run).
            # A ladder has no times to report, and sending an empty snapshot would
            # wipe whatever the qualification round published.
            if (
                cfg.send_group_statistics or cfg.send_absolute_statistics
            ) and not cfg.is_eliminator_finals():
                self.log_message.emit("Sending live statistics...")
                stats = build_live_stats(protocol, cfg)
                count = upload_live_stats(
                    cfg.http_site_url, cfg.http_upload_token, stats, errors
                )
                if count == -1:
                    failed = True
                else:
                    self.log_message.emit(
                        f"  Live statistics: sent {count} competitor(s)"
                    )

        return failed, errors

    def _publish_http_protocol(
        self, cfg, protocol_type, local_path, action, errors, document=None
    ):
        """Perform the configured HTTP *action* for one protocol; True on error."""
        label = protocol_type.capitalize()
        if action == HTTP_ACTION_UPLOAD:
            self.log_message.emit(f"Uploading {protocol_type} protocol via HTTP...")
            fmt = normalize_protocol_format(cfg.http_protocol_format)
            send = document if fmt != PROTOCOL_FORMAT_HTML else None
            # Data only, but the data could not be built: the HTML still goes out.
            send_html = fmt != PROTOCOL_FORMAT_DATA or send is None
            warnings: list[str] = []

            def upload(document_part, with_html):
                return http_upload_protocol(
                    cfg.http_site_url,
                    cfg.http_upload_token,
                    protocol_type,
                    local_path,
                    is_live=cfg.http_is_live,
                    stage_label=cfg.http_stage_label,
                    section=cfg.http_section,
                    errors_out=errors,
                    document=document_part,
                    send_html=with_html,
                    warnings_out=warnings,
                )

            result = upload(send, send_html)
            if result == HTTP_REFUSED_DATA:
                # Data only, refused: publish the HTML rather than show nothing.
                warnings.append("the HTML was published instead")
                result = upload(None, True)
            if result != 0:
                return True
            for warning in warnings:
                self.log_message.emit(f"  WARNING: {label} protocol: {warning}")
            self.log_message.emit(f"  {label} protocol: uploaded via HTTP")
            return False

        if action == HTTP_ACTION_DELETE:
            self.log_message.emit(
                f"Removing {protocol_type} protocol from site via HTTP..."
            )
            if (
                http_delete_protocol(
                    cfg.http_site_url,
                    cfg.http_upload_token,
                    protocol_type,
                    errors_out=errors,
                    section=cfg.http_section,
                )
                == -1
            ):
                return True
            self.log_message.emit(f"  {label} protocol: removed from site")
            return False

        # HTTP_ACTION_NOTHING or any unrecognised value: leave the site untouched.
        return False

    def _safe_seeding_cfg(self, cfg: RaceConfig, log: list[str]) -> RaceConfig:
        """The config to write protocols with, never one that destroys a race file.

        The seeding protocol is written where its setting points, so a path naming
        one of this race's own files would replace it -- a start list turned into a
        finishing order mid-event. The protocols are still worth having, so the
        export alone is dropped and the clash is reported.
        """
        if not cfg.generate_text_protocol_effective():
            return cfg
        try:
            clash = cfg.seeding_protocol_conflict(cfg.group_protocol_file)
        except (OSError, ValueError, RuntimeError) as exc:
            log.append(f"ERROR: the seeding protocol path cannot be used: {exc}")
            return replace(cfg, write_seeding_protocol=False)
        if clash:
            log.append(
                "ERROR: the seeding protocol would overwrite the "
                f"{clash}; it was not written"
            )
            return replace(cfg, write_seeding_protocol=False)
        # The export is an extra. Writing it happens inside the group protocol, so a
        # folder that is not there yet would abort the run and cost the absolute
        # protocol as well -- make the folder, and give up on the export alone if
        # even that is refused.
        try:
            target = app_path(cfg.seeding_protocol_path(cfg.group_protocol_file))
            target.parent.mkdir(parents=True, exist_ok=True)
            # Touch it as well: making the folder says nothing about the name, and a
            # name the system refuses would otherwise raise where it is written.
            target.touch()
        except (OSError, ValueError, RuntimeError) as exc:
            log.append(f"ERROR: the seeding protocol cannot be written: {exc}")
            return replace(cfg, write_seeding_protocol=False)
        return cfg

    def _build_documents(self, cfg, sorted_proto, group_list, n_points):
        """The structured protocols for the site, when it is to be sent any.

        A failure here must not cost a live race its publication: it is logged and the
        HTML goes out as before.
        """
        if normalize_protocol_format(cfg.http_protocol_format) == PROTOCOL_FORMAT_HTML:
            return {}
        if not cfg.http_site_url or HTTP_ACTION_UPLOAD not in (
            cfg.http_groups_action,
            cfg.http_absolute_action,
        ):
            return {}
        try:
            return {
                "group": build_group_document(sorted_proto, group_list, cfg, n_points),
                "absolute": build_absolute_document(
                    sorted_proto, group_list, cfg, n_points
                ),
            }
        except Exception as exc:
            self.log_message.emit(f"  WARNING: protocol data not built: {exc}")
            return {}

    def _build_finals_documents(self, cfg, brackets, start_list):
        """The ladder as site data, under the same conditions as a timed protocol."""
        if normalize_protocol_format(cfg.http_protocol_format) == PROTOCOL_FORMAT_HTML:
            return {}
        if not cfg.http_site_url or cfg.http_groups_action != HTTP_ACTION_UPLOAD:
            return {}
        try:
            return {"group": build_finals_document(brackets, start_list, cfg)}
        except Exception as exc:
            self.log_message.emit(f"  WARNING: protocol data not built: {exc}")
            return {}

    def _refuse(self, log: list[str], message: str) -> None:
        """Stop before anything is written, with the log saying why.

        A finals protocol that is merely wrong is worse than none: it looks finished.
        """
        for msg in log:
            self.log_message.emit(msg)
        raise ValueError(message)

    def _write_heat_list(self, cfg: RaceConfig, brackets, log: list[str]) -> None:
        """Save the heat names for the chronometer's group list.

        Written on every run so a ladder reshaped between rounds cannot leave the
        chronometer offering heats that no longer exist.
        """
        clash = cfg.heat_list_conflict(cfg.group_protocol_file)
        if clash:
            log.append(
                f"ERROR: the heat list would overwrite the {clash}; it was not written"
            )
            return
        path = cfg.heat_list_path(cfg.group_protocol_file)
        try:
            write_heat_list(path, brackets)
        except OSError as exc:
            log.append(f"ERROR: heat list not written to {path}: {exc}")
            return
        self.log_message.emit(f"  heat names for the chronometer: {path}")

    @staticmethod
    def _heats_guards(
        cfg: RaceConfig,
        marks: list[FinishCompetitorElement],
        group_list: list[GroupStartElement],
        log: list[str],
    ) -> tuple[list[FinishCompetitorElement], list[GroupStartElement]]:
        """The delay (R7) and "do not show a rider's latest gate" (R8) for the heats.

        One build of the brackets is enough: the heat list for the chronometer holds
        the ladders' heat names alone, which no mark changes.
        """
        if cfg.hide_latest_gate:
            log.append(
                "WARNING: Eliminator Finals do not hide a rider's latest gate: their "
                "crossings are heats, not gates on a course"
            )
        if cfg.publish_delay_minutes <= 0:
            return marks, group_list
        marks, group_list, held = hold_back_heats(
            marks, group_list, cfg.publish_delay_minutes, time.time()
        )
        log.extend(held)
        return marks, group_list

    def _emit_upload_result(
        self, upload_failed: bool, upload_errors: list[str]
    ) -> None:
        if upload_failed:
            for err in upload_errors:
                self.log_message.emit(f"  ERROR: {err}")
        else:
            self.log_message.emit("Done.")

    def _run_eliminator_finals(self, cfg: RaceConfig) -> None:
        """Ladders and times. The ladder file shapes each bracket, the start protocol
        carries qualification places, and the chronometer's own two files say when
        every heat started and who crossed when -- a heat is scored from the marks
        inside its own start window.
        """
        log: list[str] = []
        self.log_message.emit("Reading ladders...")
        try:
            ladders = read_text_lines(cfg.eliminator_ladder_file)
        except OSError as exc:
            # The first finals of an event start from no file at all, and "no ladder
            # for Men" says what to do about it; an errno does not.
            log.append(f"ERROR: cannot read {cfg.eliminator_ladder_file}: {exc}")
            ladders = []
        log.extend(group_problems(ladders))
        groups = parse_eliminator_groups(
            ladders,
            small_final=cfg.eliminator_small_final,
            seeding=cfg.eliminator_seeding,
            laps=cfg.eliminator_laps,
        )
        self.log_message.emit(f"  {len(groups)} ladder(s) loaded")

        self.log_message.emit("Reading start protocol...")
        start_list = read_start_protocol(cfg.start_protocol_file, place_field=True)
        self.log_message.emit(f"  {len(start_list)} competitors loaded")

        unknown = missing_ladders(groups, start_list)
        if unknown:
            for name in unknown:
                log.append(f"ERROR: group {name} has qualifiers but no ladder")
            # A group without a ladder comes out as a heading with nothing under it,
            # which reads like a group that did not race.
            self._refuse(
                log,
                "No ladder for: "
                + ", ".join(unknown)
                + ". Set riders per heat and rounds for each of them in the "
                "Eliminator ladders table, then generate again.",
            )

        self.log_message.emit("Reading heat starts...")
        # Neither file exists before the first heat has been ridden, and that first
        # run is the one that writes the heat list the chronometer needs.
        try:
            groups_read = read_stream(
                cfg.group_time_file, STREAM_GROUPS, file_only=True
            )
        except OSError as exc:
            log.append(f"ERROR: cannot read {cfg.group_time_file}: {exc}")
            groups_read = StreamLines()
        log.extend(groups_read.log)
        group_list = group_starts(groups_read)
        self.log_message.emit(f"  {len(group_list)} heat start(s) loaded")

        self.log_message.emit("Reading finish marks...")
        try:
            marks_read = read_stream(
                cfg.finish_time_file, STREAM_CROSSINGS, 0, file_only=True
            )
        except OSError as exc:
            log.append(f"ERROR: cannot read {cfg.finish_time_file}: {exc}")
            marks_read = StreamLines()
        log.extend(marks_read.log)
        marks = crossing_marks(marks_read)
        _, not_applied = choose_crossings(
            start_list,
            [Crossings("finish", marks)],
            cfg.minimal_time_for_lap,
            "Eliminator Finals",
            several_priorities(group_list),
        )
        log.extend(not_applied)
        if cfg.disable_dsq:
            # Disable DSQ means a disqualification mark does not disqualify, and it
            # is not a crossing either, so for a ladder it means nothing at all.
            marks = [mark for mark in marks if not mark.is_dsq]
        self.log_message.emit(f"  {len(marks)} finish mark(s) loaded")
        marks, group_list = self._heats_guards(cfg, marks, group_list, log)

        report_double_marks(marks, cfg.minimal_time_for_lap, log)
        brackets = build_brackets(
            groups,
            start_list,
            group_list,
            marks,
            log,
            cfg.n_signs_after_point,
            cfg.minimal_time_for_lap,
        )

        self.log_message.emit("Writing finals protocol...")
        write_finals_protocol(cfg.group_protocol_file, brackets, start_list, cfg)
        self._write_heat_list(cfg, brackets, log)

        for msg in log:
            self.log_message.emit(msg)

        documents = self._build_finals_documents(cfg, brackets, start_list)
        upload_failed, upload_errors = self._do_uploads(cfg, [], documents)
        self._emit_upload_result(upload_failed, upload_errors)
        self.finished_ok.emit()

    def _crossings(
        self, cfg: RaceConfig, point: int, path: str, log: list[str]
    ) -> Crossings:
        """A crossing stream's marks with their sources (finish line 0, CP n)."""
        from_site = (
            cfg.finish_times_source if point == 0 else cfg.remote_points_source
        ) == TIMING_SOURCE_SITE
        read = read_stream(
            path,
            STREAM_CROSSINGS,
            point,
            from_site=from_site,
            file_only=cfg.is_number_of_tries(),
        )
        log.extend(read.log)
        where = "finish" if point == 0 else f"CP {point}"
        return Crossings(where, crossing_marks(read), read.priorities, read.added)

    def _read_crossings(
        self,
        cfg: RaceConfig,
        start_list: list,
        starts_differ: bool,
        starts_block: list[str],
        log: list[str],
    ) -> tuple[list, list[list], list[Crossings]]:
        """The finish line's and the control points' marks a run counts (R2, R4).

        The WARNINGs of the starts and the marks set aside go to the log as one block.
        The streams as read come back too: the protocols' signs are worked out on
        every mark read (R6).
        """
        self.log_message.emit("Reading finish times...")
        streams = [self._crossings(cfg, 0, cfg.finish_time_file, log)]
        self.log_message.emit(f"  {len(streams[0].marks)} finish records loaded")
        if cfg.n_remote_points > 0 and cfg.remote_points_path:
            self.log_message.emit("Reading remote control points...")
            for i in range(1, cfg.n_remote_points + 1):
                path = str(Path(cfg.remote_points_path) / f"results_{i}.txt")
                streams.append(self._crossings(cfg, i, path, log))
                self.log_message.emit(f"  Point {i}: {len(streams[-1].marks)} records")
        tries = "Number of Tries" if cfg.is_number_of_tries() else ""
        window = cfg.minimal_time_for_lap
        # On every mark read: which lines a device added holds for these alone.
        read_block = disagreements(streams, start_list, window)
        held: list[str] = []
        if cfg.publish_delay_minutes > 0:
            # Before the choice, so a run publishes what one at now less the delay
            # would have: a finish set aside within it passes to no kept mark yet.
            streams, held = hold_back(streams, cfg.publish_delay_minutes, time.time())
        kept, block = choose_crossings(
            start_list, streams, window, tries, starts_differ
        )
        log.extend(starts_block + block + read_block + held)
        return kept[0], kept[1:], streams

    def _read_groups(
        self, cfg: RaceConfig, start_list: list, log: list[str]
    ) -> tuple[list[GroupStartElement], list[GroupStartElement], list[str]]:
        """The groups' starts a run uses, those read, and the WARNINGs of the choice.

        A group of the start list with no line gets one with no time, as before.
        """
        self.log_message.emit("Reading group times...")
        tries = cfg.is_number_of_tries()
        groups_read = read_stream(
            cfg.group_time_file,
            STREAM_GROUPS,
            from_site=cfg.group_times_source == TIMING_SOURCE_SITE,
            file_only=tries,
        )
        log.extend(groups_read.log)
        read_starts = group_starts(groups_read)
        group_list = list(read_starts)
        block: list[str] = []
        if not tries:
            group_list, block = choose_group_starts(read_starts, groups_read.priorities)
        report_repeated_groups(group_list, log)
        known = {gs.group_id for gs in group_list}
        for s in start_list:
            if s.group_id not in known:
                known.add(s.group_id)
                group_list.append(GroupStartElement(group_id=s.group_id, seconds=0.0))
        self.log_message.emit(f"  {len(group_list)} groups loaded")
        return group_list, read_starts, block

    def _hide_latest(
        self,
        cfg: RaceConfig,
        lists: tuple[list, list, list],
        kept: list[list],
        streams: list[Crossings],
        log: list[str],
    ) -> tuple[list, list[list], list[Crossings], set[str]]:
        """ "Do not show a rider's latest gate" (R8), after the delay.

        A first calculation, its log not kept and "Disable DNF" off, says who has
        finished; each rider still riding loses his latest gate, a finished one his
        marks after his finish -- the marks the priorities set aside too, so the
        signs of R6 tell of nothing held back.
        """
        if cfg.is_number_of_tries():
            log.append(
                "WARNING: Number of Tries does not hide a rider's latest gate: its "
                "crossings are attempts, not gates on a course"
            )
            return kept[0], kept[1:], streams, set()
        start_list, group_list, start_check_list = lists
        first = calculate_protocol(
            start_list,
            group_list,
            kept[0],
            kept[1:],
            start_check_list,
            replace(cfg, disable_dnf=False),
            [],
        )
        cuts, hidden = latest_gate_cuts(first, kept, cfg.minimal_time_for_lap)
        chosen = [Crossings(s.where, k) for s, k in zip(streams, kept, strict=True)]
        chosen = apply_cuts(chosen, cuts, start_list)
        if hidden:
            log.append(
                f"INFO: the latest gate of {len(hidden)} rider(s) still riding is "
                "not shown"
            )
        streams = apply_cuts(streams, cuts, start_list)
        marks = [stream.marks for stream in chosen]
        return marks[0], marks[1:], streams, hidden

    def run(self) -> None:
        cfg = self._cfg
        if cfg.is_eliminator_finals():
            try:
                self._run_eliminator_finals(cfg)
            except Exception as exc:
                self.error.emit(str(exc))
            return
        log: list[str] = []
        try:
            self.log_message.emit("Reading start protocol...")
            start_list = read_start_protocol(
                cfg.start_protocol_file, cfg.skip_first_lap_effective()
            )
            self.log_message.emit(f"  {len(start_list)} competitors loaded")

            group_list, read_starts, block = self._read_groups(cfg, start_list, log)
            # Emitted here rather than at the end so the start board still refreshes
            # when a later step fails: both files it needs have just been read.
            self.time_trial_ready.emit(build_start_entries(start_list, group_list))

            finish_list, remote_points, streams = self._read_crossings(
                cfg, start_list, several_priorities(read_starts), block, log
            )

            start_check_list: list = []
            if cfg.use_start_check_list and cfg.start_check_list_file:
                self.log_message.emit("Reading start check list...")
                start_check_list = read_finish_times(cfg.start_check_list_file)
                self.log_message.emit(f"  {len(start_check_list)} check records")

            hidden: set[str] = set()
            if cfg.hide_latest_gate:
                finish_list, remote_points, streams, hidden = self._hide_latest(
                    cfg,
                    (start_list, group_list, start_check_list),
                    [finish_list, *remote_points],
                    streams,
                    log,
                )
            self.log_message.emit("Calculating protocol...")
            protocol = calculate_protocol(
                start_list,
                group_list,
                finish_list,
                remote_points,
                start_check_list,
                cfg,
                log,
            )
            reasons_without_points(protocol, hidden)
            if not cfg.is_number_of_tries():
                log.extend(
                    mark_track_times(
                        protocol, streams, read_starts, cfg.skip_first_lap_effective()
                    )
                )
            n_points = cfg.intermediate_point_count(len(remote_points))
            self.log_message.emit("Sorting protocol...")
            sorted_proto = generate_sorted_protocol(protocol, cfg, n_points)

            self.log_message.emit("Writing group protocol...")
            write_group_protocol(
                cfg.group_protocol_file,
                sorted_proto,
                group_list,
                self._safe_seeding_cfg(cfg, log),
                n_points,
            )
            self.log_message.emit("Writing absolute protocol...")
            write_absolute_protocol(
                cfg.absolute_protocol_file, sorted_proto, group_list, cfg, n_points
            )

            self.log_message.emit("Checking protocol...")
            check_start_protocol(
                protocol, finish_list, start_list, remote_points, cfg, log
            )

            for msg in log:
                self.log_message.emit(msg)

            documents = self._build_documents(cfg, sorted_proto, group_list, n_points)
            upload_failed, upload_errors = self._do_uploads(cfg, protocol, documents)
            self._emit_upload_result(upload_failed, upload_errors)
            self.finished_ok.emit()
        except Exception as exc:
            self.error.emit(str(exc))


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Finish Protocol Generator")
        self.setWindowIcon(QIcon(str(Path(__file__).parent / "app.ico")))
        self._cfg = RaceConfig()
        self._worker: _GenerateWorker | None = None
        self._ftp_worker: _FTPWorker | None = None
        self._timer: QTimer | None = None
        # Whether auto-refresh started the run or download in progress: its errors
        # then go to the log alone (maintainer, 2026-11-26).
        self._run_by_timer = False
        self._chk_refresh: QCheckBox
        self._spin_refresh: QSpinBox
        self._chk_use_scl: QCheckBox
        self._combo_start_action: QComboBox
        self._combo_group_action: QComboBox
        self._combo_result_action: QComboBox
        self._combo_rp_action: QComboBox
        self._btn_ftp_download: QPushButton
        self._combo_scl_action: QComboBox
        self._spin_srp: QDoubleSpinBox
        self._log_file_path: str | None = None
        self._time_trial_window: TimeTrialWindow | None = None
        # Kept so a board opened after a run starts populated rather than blank.
        self._time_trial_entries: list[StartEntry] = []
        self._setup_ui()
        self._try_auto_load()

    def closeEvent(self, event) -> None:  # type: ignore[override]  # noqa: N802
        invalid_rules = self._cfg.is_number_of_tries() and not (
            self._validate_attempt_rules(show_error=False)
        )
        message = (
            "Attempt rules are invalid. Discard invalid rule edits and exit?\n"
            "The last valid rules (or an empty list) and all other settings "
            "will be saved."
            if invalid_rules
            else "Are you sure to exit?"
        )
        reply = QMessageBox.question(
            self,
            "Exit",
            message,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            if invalid_rules:
                self._cfg.attempt_rules_json = (
                    self._attempt_rules_editor.last_valid_rules_json
                )
                self._attempt_rules_editor.set_rules_json(self._cfg.attempt_rules_json)
                self._append_log(
                    "WARNING: Invalid attempt rule edits discarded on exit; "
                    "restored the last valid rules or an empty list."
                )
            if not self._validate_attempt_rules():
                event.ignore()
                return
            self._close_time_trial_window()
            self._stop_workers()
            self._save_race_info_to_path(str(app_path("fpg_info.txt")))
            event.accept()
        else:
            event.ignore()

    def _close_time_trial_window(self) -> None:
        """Close the start board so the application can actually exit.

        Parenting is not enough: a child carrying the Window flag is skipped by Qt's
        hide-children pass, so the board stays up with its timer running, and because
        it has WA_QuitOnClose the "last window closed" quit never fires. The process
        would linger after the user confirmed the exit.
        """
        if self._time_trial_window is not None:
            self._time_trial_window.close()

    def _stop_workers(self) -> None:
        """Stop background threads before the app tears them down.

        Destroying a QThread that is still running aborts the process with Qt's
        "QThread: Destroyed while thread is still running" fatal. That happens on exit
        when a worker is blocked on the network (e.g. a live-stats upload stuck in DNS
        getaddrinfo, which urlopen's timeout does not bound). Stop the auto-refresh
        timer so it cannot launch a new run, then wait for each worker; terminate as a
        last resort so a wedged thread cannot crash the shutdown.
        """
        if self._timer is not None:
            self._timer.stop()
        for worker in (self._ftp_worker, self._worker):
            if worker is None or not worker.isRunning():
                continue
            worker.quit()
            if not worker.wait(5000):
                worker.terminate()
                worker.wait()

    # ------------------------------------------------------------------
    # UI setup
    # ------------------------------------------------------------------

    def _setup_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)

        tabs = QTabWidget()
        root.addWidget(tabs)

        tabs.addTab(self._make_main_tab(), "Main")
        tabs.addTab(self._make_race_info_tab(), "Race Info")
        tabs.addTab(self._make_columns_tab(), "Columns")
        tabs.addTab(self._make_options_tab(), "Options")
        tabs.addTab(self._make_ftp_tab(), "FTP")
        tabs.addTab(self._make_http_tab(), "HTTP")
        tabs.addTab(self._make_logger_tab(), "Log")

    def _bind_line_edit(self, attr: str, masked: bool = False) -> QLineEdit:
        """A race-info field bound to one config attribute, refusing line breaks.

        Qt keeps a line break that arrives through a paste and draws nothing for it, so
        a pasted HTML snippet (a sponsor logo, say) leaves the field looking like one
        line while the value is two. The race-info file stores one field per physical
        line, so drop the break where it enters instead of only noticing it on save.
        """
        edit = QLineEdit(getattr(self._cfg, attr))
        edit.setObjectName(attr)
        if masked:
            edit.setEchoMode(QLineEdit.EchoMode.Password)
        edit.textChanged.connect(
            lambda text, e=edit, a=attr: self._on_field_edited(e, a, text)
        )
        return edit

    def _on_field_edited(self, edit: QLineEdit, attr: str, text: str) -> None:
        clean = sanitize_config_line(text)
        if clean != text:
            # Show what will actually be stored; an invisible break left in the widget
            # is exactly how this stayed unnoticed before.
            edit.blockSignals(True)
            edit.setText(clean)
            edit.blockSignals(False)
        setattr(self._cfg, attr, clean)

    def _keep_damaged_file(self, path: str) -> bool:
        """Whether a damaged race-info file already at `path` must be left alone.

        The values about to be written were themselves misread out of that file, so
        writing them back is how the damage became permanent last time: file and
        config then agreed with each other and nothing ever looked wrong again. The
        copy on disk is the only record of what the settings used to be, so ask, and
        default to keeping it.

        A file that is merely absent, empty or short is not damaged - it has no anchor
        holding an impossible value - so a first run and a half-written file still save
        without a question.
        """
        try:
            if not app_path(path).exists() or is_key_value_config(path):
                return False
            problems = config_file_problems(load_config_file(path))
        except OSError:
            # Unreadable: nothing was loaded out of it either, so there is nothing
            # misread to write back. Let the save run and report its own failure
            # rather than block it with a question about a file nobody can read.
            return False
        if not problems:
            return False
        reply = QMessageBox.question(
            self,
            "Overwrite damaged race info file?",
            f"{path}\n\nThe file already there does not line up:\n\n"
            + "\n".join(f"- {problem}" for problem in problems)
            + "\n\nThe settings now loaded were read out of that same file, so saving "
            "over it loses the only record of what they used to be.\n\n"
            "Overwrite it with the settings currently loaded?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return reply != QMessageBox.StandardButton.Yes

    def _warn_config_damaged(self, path: str, problems: list[str]) -> None:
        """Report a race-info file whose fields no longer line up.

        Worth interrupting for: the file parses, so without this the wrong values
        simply appear in the interface as though somebody had chosen them.
        """
        QMessageBox.critical(
            self,
            "Race info file damaged",
            f"{path}\n\nThis file does not line up, so the settings shown are not "
            "the ones it was saved with:\n\n"
            + "\n".join(f"- {problem}" for problem in problems)
            + "\n\nA value in it most likely holds a line break, which shifts every "
            "field after it. Check the file before relying on these settings.",
        )

    def _make_seeding_row(self) -> QWidget:
        """The seeding export: checkbox, where it goes, and a file picker.

        An ordinary race can be ridden as a qualifier, and this is what hands its
        finishing order to an Eliminator Finals ladder.
        """
        self._seeding_row = QWidget()
        row_seed = QHBoxLayout(self._seeding_row)
        row_seed.setContentsMargins(0, 0, 0, 0)
        self._chk_seeding = QCheckBox("Seeding protocol for the finals:")
        self._chk_seeding.setObjectName("write_seeding_protocol")
        self._chk_seeding.setChecked(self._cfg.write_seeding_protocol)
        self._chk_seeding.toggled.connect(self._on_seeding_toggled)
        row_seed.addWidget(self._chk_seeding)
        self._edit_seeding = self._bind_line_edit("seeding_protocol_file")
        self._edit_seeding.setPlaceholderText("beside the group protocol")
        self._edit_seeding.setEnabled(self._cfg.write_seeding_protocol)
        row_seed.addWidget(self._edit_seeding)

        def _pick_seeding(_checked: bool) -> None:
            path, _ = QFileDialog.getSaveFileName(self, "Select seeding protocol file")
            if path:
                self._edit_seeding.setText(portable_path(path))

        self._btn_seeding = QPushButton("...")
        self._btn_seeding.setFixedWidth(60)
        self._btn_seeding.setEnabled(self._cfg.write_seeding_protocol)
        self._btn_seeding.clicked.connect(_pick_seeding)
        row_seed.addWidget(self._btn_seeding)
        self._seeding_row.setVisible(not self._cfg.is_eliminator_finals())
        return self._seeding_row

    def _make_ladders_row(self) -> QWidget:
        """The two meeting-wide finals settings, then the ladder file with a picker.

        On two rows: three controls side by side left the checkbox stuck against the
        next label with nothing to say which it belonged to.
        """
        self._ladders_row = QWidget()
        outer = QVBoxLayout(self._ladders_row)
        outer.setContentsMargins(0, 0, 0, 0)

        top = QHBoxLayout()
        self._chk_small_final = QCheckBox("Small final")
        self._chk_small_final.setObjectName("eliminator_small_final")
        self._chk_small_final.setToolTip(
            "Ride a small final for the places behind the podium. Off: the riders "
            "the last round dropped have no further heat."
        )
        self._chk_small_final.setChecked(self._cfg.eliminator_small_final)
        self._chk_small_final.toggled.connect(
            lambda on: setattr(self._cfg, "eliminator_small_final", on)
        )
        top.addWidget(self._chk_small_final)
        top.addSpacing(20)
        top.addWidget(QLabel("Seeding:"))
        self._combo_seeding = QComboBox()
        self._combo_seeding.setObjectName("eliminator_seeding")
        self._combo_seeding.addItems(SEEDING_SCHEMES)
        self._combo_seeding.setCurrentText(
            normalize_seeding(self._cfg.eliminator_seeding)
        )
        self._combo_seeding.setToolTip(
            "How the qualification places are spread over the first round. "
            "Eight riders become 1-4-5-8 and 2-3-6-7 the UCI way, or 1-2-7-8 and "
            "3-4-5-6 keeping adjacent places together. Take it from the race "
            "regulations: it changes who meets whom, not how many go through."
        )
        self._combo_seeding.currentTextChanged.connect(
            lambda value: setattr(self._cfg, "eliminator_seeding", value)
        )
        top.addWidget(self._combo_seeding)
        top.addSpacing(20)
        top.addWidget(QLabel("Laps per heat:"))
        self._spin_laps = QSpinBox()
        self._spin_laps.setObjectName("eliminator_laps")
        self._spin_laps.setRange(1, 99)
        self._spin_laps.setValue(max(self._cfg.eliminator_laps, 1))
        self._spin_laps.setToolTip(
            "How many laps a heat is. A rider is placed, and sent up a round, once "
            "he has ridden them all -- before that a crossing of his is a lap."
        )
        self._spin_laps.valueChanged.connect(
            lambda value: setattr(self._cfg, "eliminator_laps", value)
        )
        top.addWidget(self._spin_laps)
        top.addStretch()
        outer.addLayout(top)

        row = QHBoxLayout()
        row.addWidget(QLabel("Eliminator ladders file:"))
        self._edit_ladders = self._bind_line_edit("eliminator_ladder_file")
        self._edit_ladders.setPlaceholderText("ladders.txt")
        self._edit_ladders.textChanged.connect(lambda _text: self._reload_ladders())
        row.addWidget(self._edit_ladders)

        def _pick_ladders(_checked: bool) -> None:
            path, _ = QFileDialog.getSaveFileName(self, "Select Eliminator ladder file")
            if path:
                self._edit_ladders.setText(portable_path(path))

        button = QPushButton("...")
        button.setFixedWidth(60)
        button.clicked.connect(_pick_ladders)
        row.addWidget(button)
        outer.addLayout(row)
        self._ladders_row.setVisible(self._cfg.is_eliminator_finals())
        return self._ladders_row

    def _sync_ladders_row(self) -> None:
        """Show the ladders only where they mean something, and reload them there."""
        finals = self._cfg.is_eliminator_finals()
        self._ladders_row.setVisible(finals)
        self._ladders_editor.setVisible(finals)
        if finals:
            self._reload_ladders()

    def _reload_ladders(self) -> None:
        """Point the editor at the configured files and show what they hold."""
        self._ladders_editor.set_files(
            self._cfg.eliminator_ladder_file, self._cfg.start_protocol_file
        )

    def _on_seeding_toggled(self, checked: bool) -> None:
        self._cfg.write_seeding_protocol = checked
        self._edit_seeding.setEnabled(checked)
        self._btn_seeding.setEnabled(checked)

    def _migrate_qualification_race_type(self) -> None:
        """Turn the retired Eliminator Qualification race type into the setting.

        It only ever added the seeding export on top of an ordinary mass start, so a
        config that still names it keeps scoring the same way and gets the export
        ticked. Without this the race type would not match any entry of the combo,
        which falls back to the first one and drops the export without saying so.
        """
        if self._cfg.race_type != LEGACY_RACE_TYPE_QUALIFICATION:
            return
        self._cfg.race_type = RACE_TYPE_MASS_SPLITTED
        self._cfg.write_seeding_protocol = True

    def _fold_cfg_line_breaks(self) -> None:
        """Fold line breaks out of every text value a load just took on.

        The save folds them too, so the file is safe either way, but the config is read
        for more than saving: html_writer writes cfg.sponsor into the protocol
        verbatim, which is how a pasted logo left a raw line break in the generated
        HTML. The "# FPG Race Info" import is the live source, because it decodes \\n
        escapes into real breaks that no positional file could carry.
        """
        cfg = self._cfg
        for name in type(cfg).__dataclass_fields__:
            value = getattr(cfg, name)
            if isinstance(value, str):
                setattr(cfg, name, sanitize_config_line(value))

    def _make_main_tab(self) -> QWidget:
        w = QWidget()
        ly = QVBoxLayout(w)

        def _file_row(label: str, attr: str, is_save: bool = False) -> QHBoxLayout:
            row = QHBoxLayout()
            row.addWidget(QLabel(label))
            edit = self._bind_line_edit(attr)
            row.addWidget(edit)
            btn = QPushButton("..." if is_save else "Open")
            btn.setFixedWidth(60)

            def _pick(_, e=edit, s=is_save) -> None:
                if s:
                    p, _ = QFileDialog.getSaveFileName(self, "Select file")
                else:
                    p, _ = QFileDialog.getOpenFileName(self, "Select file")
                if p:
                    e.setText(portable_path(p))

            btn.clicked.connect(_pick)
            row.addWidget(btn)
            return row

        ly.addLayout(_file_row("Start protocol:", "start_protocol_file"))
        ly.addLayout(_file_row("Group times:", "group_time_file"))
        ly.addLayout(_file_row("Finish times:", "finish_time_file"))
        ly.addLayout(_file_row("Group protocol (output):", "group_protocol_file", True))
        ly.addLayout(
            _file_row("Absolute protocol (output):", "absolute_protocol_file", True)
        )
        ly.addLayout(_file_row("HTML styles template:", "template_file"))

        ly.addWidget(self._make_seeding_row())

        # remote control points
        row_rp = QHBoxLayout()
        row_rp.addWidget(QLabel("Control points (0=off):"))
        spin_rp = QSpinBox()
        spin_rp.setRange(0, 99)
        spin_rp.setObjectName("n_remote_points")
        spin_rp.setValue(self._cfg.n_remote_points)
        spin_rp.setFixedWidth(60)
        spin_rp.valueChanged.connect(lambda v: setattr(self._cfg, "n_remote_points", v))
        row_rp.addWidget(spin_rp)
        row_rp.addWidget(QLabel("Path prefix:"))
        edit_rp = QLineEdit(self._cfg.remote_points_path)
        edit_rp.setObjectName("remote_points_path")
        edit_rp.textChanged.connect(
            lambda t: setattr(self._cfg, "remote_points_path", t)
        )
        row_rp.addWidget(edit_rp)

        def _pick_rp(_checked: bool, e: QLineEdit = edit_rp) -> None:
            p = QFileDialog.getExistingDirectory(
                self, "Select directory for remote points"
            )
            if p:
                e.setText(portable_path(str(Path(p))))

        btn_rp = QPushButton("Open")
        btn_rp.setFixedWidth(60)
        btn_rp.clicked.connect(_pick_rp)
        row_rp.addWidget(btn_rp)
        ly.addLayout(row_rp)

        # start check list
        row_scl = QHBoxLayout()
        self._chk_use_scl = QCheckBox("Use start check list:")
        self._chk_use_scl.setObjectName("use_start_check_list")
        self._chk_use_scl.setChecked(self._cfg.use_start_check_list)
        self._chk_use_scl.toggled.connect(self._on_scl_toggled)
        row_scl.addWidget(self._chk_use_scl)
        self._combo_scl_action = QComboBox()
        self._combo_scl_action.setObjectName("start_check_list_action")
        self._combo_scl_action.addItems(DOWNLOAD_ACTIONS)
        self._combo_scl_action.setCurrentText(self._cfg.start_check_list_action)
        self._combo_scl_action.setEnabled(self._cfg.use_start_check_list)
        self._combo_scl_action.currentTextChanged.connect(
            lambda t: setattr(self._cfg, "start_check_list_action", t)
        )
        row_scl.addWidget(self._combo_scl_action)
        edit_scl = QLineEdit(self._cfg.start_check_list_file)
        edit_scl.setObjectName("start_check_list_file")
        edit_scl.textChanged.connect(
            lambda t: setattr(self._cfg, "start_check_list_file", t)
        )
        row_scl.addWidget(edit_scl)

        def _pick_scl(_checked: bool, e: QLineEdit = edit_scl) -> None:
            p, _ = QFileDialog.getOpenFileName(self, "Select start check list file")
            if p:
                e.setText(portable_path(p))

        btn_scl = QPushButton("Open")
        btn_scl.setFixedWidth(60)
        btn_scl.clicked.connect(_pick_scl)
        row_scl.addWidget(btn_scl)
        ly.addLayout(row_scl)

        # start registration period (used with start check list)
        row_srp = QHBoxLayout()
        row_srp.addWidget(QLabel("  Registration period (sec):"))
        self._spin_srp = QDoubleSpinBox()
        self._spin_srp.setObjectName("start_registration_period")
        self._spin_srp.setRange(0.0, 9999.0)
        self._spin_srp.setDecimals(3)
        self._spin_srp.setValue(self._cfg.start_registration_period)
        self._spin_srp.setEnabled(self._cfg.use_start_check_list)
        self._spin_srp.valueChanged.connect(
            lambda v: setattr(self._cfg, "start_registration_period", v)
        )
        row_srp.addWidget(self._spin_srp)
        row_srp.addStretch()
        ly.addLayout(row_srp)

        # race type
        row = QHBoxLayout()
        row.addWidget(QLabel("Race type:"))
        self._combo_race_type = QComboBox()
        self._combo_race_type.addItems(ALL_RACE_TYPES)
        self._combo_race_type.setCurrentText(self._cfg.race_type)
        self._combo_race_type.currentTextChanged.connect(
            lambda t: setattr(self._cfg, "race_type", t)
        )
        row.addWidget(self._combo_race_type)
        row.addStretch()
        ly.addLayout(row)

        self._attempt_rules_editor = AttemptRulesEditor()
        self._attempt_rules_editor.set_rules_json(self._cfg.attempt_rules_json)
        self._attempt_rules_editor.changed.connect(
            lambda value: setattr(self._cfg, "attempt_rules_json", value)
        )
        self._attempt_rules_editor.setVisible(self._cfg.is_number_of_tries())
        self._combo_race_type.currentTextChanged.connect(
            lambda _value: self._attempt_rules_editor.setVisible(
                self._cfg.is_number_of_tries()
            )
        )
        # A finals round has no places of its own, so there is nothing to seed from.
        self._combo_race_type.currentTextChanged.connect(
            lambda _value: self._seeding_row.setVisible(
                not self._cfg.is_eliminator_finals()
            )
        )
        ly.addWidget(self._attempt_rules_editor)

        ly.addWidget(self._make_ladders_row())
        self._ladders_editor = EliminatorLaddersEditor()
        self._ladders_editor.conflict = lambda: self._cfg.ladder_file_conflict(
            self._cfg.group_protocol_file
        )
        self._ladders_editor.setVisible(self._cfg.is_eliminator_finals())
        self._combo_race_type.currentTextChanged.connect(
            lambda _value: self._sync_ladders_row()
        )
        ly.addWidget(self._ladders_editor)
        if self._cfg.is_eliminator_finals():
            self._reload_ladders()

        # generate button
        self._btn_generate = QPushButton("Generate Protocol")
        self._btn_generate.setFixedHeight(40)
        self._btn_generate.clicked.connect(self._on_generate)
        ly.addWidget(self._btn_generate)

        self._btn_time_trial = QPushButton("Open Time Trial Window")
        self._btn_time_trial.setFixedHeight(40)
        self._btn_time_trial.clicked.connect(self._on_open_time_trial)
        ly.addWidget(self._btn_time_trial)
        ly.addStretch()
        return w

    def _make_race_info_tab(self) -> QWidget:
        w = QWidget()
        ly = QVBoxLayout(w)
        fields = [
            ("Race name:", "race_name"),
            ("Date:", "race_date"),
            ("Place:", "race_place"),
            ("Weather label:", "weather_label"),
            ("Weather:", "weather"),
            ("Main referee:", "main_referee"),
            ("Additional referee:", "additional_referee"),
            ("Referee column header:", "referee_label"),
            ("Secretary column header:", "secretary_label"),
            ("Organizer label:", "organizer_label"),
            ("Organizer:", "organizer"),
            ("Track conditions label:", "track_conditions_label"),
            ("Track conditions:", "track_conditions"),
            ("Sponsor:", "sponsor"),
            ("Bottom text:", "bottom_text"),
        ]
        for label, attr in fields:
            row = QHBoxLayout()
            row.addWidget(QLabel(label), 1)
            edit = self._bind_line_edit(attr)
            row.addWidget(edit, 3)
            ly.addLayout(row)

        # n_signs_after_point
        row = QHBoxLayout()
        row.addWidget(QLabel("Digits after decimal:"), 1)
        spin = QSpinBox()
        spin.setRange(0, 4)
        spin.setObjectName("n_signs_after_point")
        spin.setValue(self._cfg.n_signs_after_point)
        spin.valueChanged.connect(
            lambda v: setattr(self._cfg, "n_signs_after_point", v)
        )
        row.addWidget(spin)
        row.addStretch(3)
        ly.addLayout(row)

        btn_row = QHBoxLayout()
        btn_save_info = QPushButton("Save Race Info to file...")
        btn_save_info.clicked.connect(self._on_save_race_info)
        btn_row.addWidget(btn_save_info)
        btn_load_info = QPushButton("Load Race Info from file...")
        btn_load_info.clicked.connect(self._on_load_race_info)
        btn_row.addWidget(btn_load_info)
        ly.addLayout(btn_row)

        ly.addStretch()
        return w

    def _make_columns_tab(self) -> QWidget:
        w = QWidget()
        ly = QVBoxLayout(w)

        def _check_label_row(
            chk_text: str, chk_attr: str, lbl_attr: str | None = None
        ) -> QHBoxLayout:
            row = QHBoxLayout()
            cb = QCheckBox(chk_text)
            cb.setObjectName(chk_attr)
            cb.setChecked(bool(getattr(self._cfg, chk_attr)))
            cb.toggled.connect(lambda v, a=chk_attr: setattr(self._cfg, a, v))
            row.addWidget(cb, 1)
            if lbl_attr:
                edit = self._bind_line_edit(lbl_attr)
                row.addWidget(edit, 2)
            return row

        ly.addLayout(_check_label_row("Show place", "show_place", "place_label"))
        ly.addLayout(_check_label_row("Show number (ID)", "show_id", "id_label"))
        ly.addLayout(_check_label_row("Show name", "show_name", "name_label"))
        ly.addLayout(_check_label_row("Show year of birth", "show_age", "age_label"))
        ly.addLayout(_check_label_row("Show team", "show_team", "team_label"))
        ly.addLayout(_check_label_row("Show city", "show_city", "city_label"))
        ly.addLayout(
            _check_label_row(
                "Show group (absolute protocol)", "show_group", "group_label"
            )
        )
        row_orl = QHBoxLayout()
        row_orl.addWidget(QLabel("Absolute protocol title:"), 1)
        edit_orl = QLineEdit(self._cfg.overall_results_label)
        edit_orl.setObjectName("overall_results_label")
        edit_orl.textChanged.connect(
            lambda t: setattr(self._cfg, "overall_results_label", t)
        )
        row_orl.addWidget(edit_orl, 2)
        ly.addLayout(row_orl)
        ly.addLayout(
            _check_label_row(
                "Show additional info", "show_additional_info", "additional_info_label"
            )
        )
        ly.addLayout(
            _check_label_row(
                "Show start time / time shift", "show_time_shift", "time_shift_label"
            )
        )

        ly.addLayout(
            _check_label_row(
                "Show finish time", "show_finish_time", "finish_time_label"
            )
        )
        ly.addLayout(
            _check_label_row(
                "Show time difference", "show_time_difference", "time_difference_label"
            )
        )

        row_nr = QHBoxLayout()
        row_nr.addWidget(QLabel("Heat not ridden label (Eliminator Finals):"), 1)
        row_nr.addWidget(self._bind_line_edit("not_ridden_label"), 2)
        ly.addLayout(row_nr)
        ly.addLayout(
            _check_label_row(
                "Show qualification place (Eliminator Finals)",
                "show_qualification_place",
                "qualification_place_label",
            )
        )

        ly.addLayout(_check_label_row("Show lap times", "show_lap_times", "lap_name"))
        row_lai = QHBoxLayout()
        row_lai.addWidget(QLabel("Lap additional info label:"), 1)
        edit_lai = QLineEdit(self._cfg.lap_additional_info)
        edit_lai.setObjectName("lap_additional_info")
        edit_lai.textChanged.connect(
            lambda t: setattr(self._cfg, "lap_additional_info", t)
        )
        row_lai.addWidget(edit_lai, 2)
        ly.addLayout(row_lai)

        ly.addLayout(
            _check_label_row(
                "Show number of finished laps",
                "show_n_finished_laps",
                "n_finished_laps_label",
            )
        )
        for chk_text, attr in [
            ("Show lap finish cumulative time", "show_lap_finish"),
            ("Hide empty lap columns", "hide_empty_columns"),
            ("Stretch table to page width", "stretch"),
        ]:
            cb = QCheckBox(chk_text)
            cb.setObjectName(attr)
            cb.setChecked(bool(getattr(self._cfg, attr)))
            cb.toggled.connect(lambda v, a=attr: setattr(self._cfg, a, v))
            ly.addWidget(cb)
        ly.addLayout(
            _check_label_row(
                "Show intermediate splits button",
                "use_buttons",
                "use_buttons_label",
            )
        )
        ly.addLayout(
            _check_label_row(
                "Show lap stats button",
                "use_all_buttons",
                "use_all_buttons_label",
            )
        )
        for attr, lbl in [
            ("lap_rank_label", "Lap rank label:"),
            ("lap_finish_rank_label", "Lap finish rank label:"),
        ]:
            row = QHBoxLayout()
            row.addWidget(QLabel(lbl), 1)
            edit = self._bind_line_edit(attr)
            row.addWidget(edit, 2)
            ly.addLayout(row)

        ly.addStretch()
        return w

    def _make_options_tab(self) -> QWidget:
        w = QWidget()
        ly = QVBoxLayout(w)
        checks = [
            ("Print DNF", "print_dnf"),
            ("Print DNS", "print_dns"),
            ("Print DSQ", "print_dsq"),
            ("Disable DNF (everyone counts as finished)", "disable_dnf"),
            ("Disable DNS (everyone counts as started)", "disable_dns"),
            ("Disable DSQ", "disable_dsq"),
        ]
        for label, attr in checks:
            cb = QCheckBox(label)
            cb.setObjectName(attr)
            cb.setChecked(bool(getattr(self._cfg, attr)))
            cb.toggled.connect(lambda v, a=attr: setattr(self._cfg, a, v))
            ly.addWidget(cb)

        row = QHBoxLayout()
        row.addWidget(QLabel("Minimal lap time (sec):"), 1)
        spin = QSpinBox()
        spin.setRange(0, 99999)
        spin.setObjectName("minimal_time_for_lap")
        spin.setValue(self._cfg.minimal_time_for_lap)
        spin.valueChanged.connect(
            lambda v: setattr(self._cfg, "minimal_time_for_lap", v)
        )
        row.addWidget(spin)
        row.addStretch(3)
        ly.addLayout(row)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Time limit (sec, 0=off):"), 1)
        spin2 = QSpinBox()
        spin2.setRange(0, 999999)
        spin2.setObjectName("time_limit")
        spin2.setValue(self._cfg.time_limit)
        spin2.valueChanged.connect(lambda v: setattr(self._cfg, "time_limit", v))
        row2.addWidget(spin2)
        row2.addStretch(3)
        ly.addLayout(row2)

        # auto-refresh
        row_ar = QHBoxLayout()
        self._chk_refresh = QCheckBox("Auto-refresh protocol")
        self._chk_refresh.setChecked(False)
        row_ar.addWidget(self._chk_refresh)
        row_ar.addWidget(QLabel("Interval (sec):"))
        self._spin_refresh = QSpinBox()
        self._spin_refresh.setRange(1, 3600)
        self._spin_refresh.valueChanged.connect(
            lambda v: setattr(self._cfg, "auto_refresh_interval", v)
        )
        self._spin_refresh.setValue(self._cfg.auto_refresh_interval or 30)
        row_ar.addWidget(self._spin_refresh)
        row_ar.addStretch()
        self._chk_refresh.toggled.connect(self._on_refresh_toggled)
        ly.addLayout(row_ar)

        # laps difference check
        row_ld = QHBoxLayout()
        chk_ld = QCheckBox("Check laps difference")
        chk_ld.setObjectName("check_laps_difference")
        chk_ld.setChecked(self._cfg.check_laps_difference)
        chk_ld.toggled.connect(lambda v: setattr(self._cfg, "check_laps_difference", v))
        row_ld.addWidget(chk_ld)
        row_ld.addWidget(QLabel("Max deviation (%):"))
        spin_ld = QSpinBox()
        spin_ld.setObjectName("laps_difference_pct")
        spin_ld.setRange(0, 100)
        spin_ld.setValue(self._cfg.laps_difference_pct)
        spin_ld.valueChanged.connect(
            lambda v: setattr(self._cfg, "laps_difference_pct", v)
        )
        row_ld.addWidget(spin_ld)
        row_ld.addStretch()
        ly.addLayout(row_ld)

        ly.addStretch()
        return w

    def _make_ftp_tab(self) -> QWidget:
        w = QWidget()
        ly = QVBoxLayout(w)

        def _ftp_row(label: str, attr: str, masked: bool = False) -> QHBoxLayout:
            row = QHBoxLayout()
            row.addWidget(QLabel(label), 1)
            edit = self._bind_line_edit(attr, masked)
            row.addWidget(edit, 3)
            return row

        ly.addLayout(_ftp_row("FTP address:", "ftp_path"))
        ly.addLayout(_ftp_row("Login:", "ftp_login"))
        ly.addLayout(_ftp_row("Password:", "ftp_password", masked=True))

        actions_data = [
            ("Start list source:", "start_list_action", "_combo_start_action"),
            ("Group times source:", "group_times_action", "_combo_group_action"),
            ("Finish times source:", "result_times_action", "_combo_result_action"),
            ("Remote points source:", "remote_points_action", "_combo_rp_action"),
        ]
        for label, attr, ivar in actions_data:
            row = QHBoxLayout()
            row.addWidget(QLabel(label), 1)
            combo = QComboBox()
            combo.addItems(DOWNLOAD_ACTIONS)
            combo.setCurrentText(getattr(self._cfg, attr))
            combo.currentTextChanged.connect(lambda t, a=attr: setattr(self._cfg, a, t))
            setattr(self, ivar, combo)
            row.addWidget(combo, 3)
            ly.addLayout(row)

        chk = QCheckBox("Merge by competitor number (ID) only")
        chk.setObjectName("merge_by_id")
        chk.setChecked(self._cfg.merge_by_id)
        chk.toggled.connect(lambda v: setattr(self._cfg, "merge_by_id", v))
        ly.addWidget(chk)

        chk_ug = QCheckBox("Upload Groups Protocol after generate")
        chk_ug.setObjectName("upload_groups")
        chk_ug.setChecked(self._cfg.upload_groups)
        chk_ug.toggled.connect(lambda v: setattr(self._cfg, "upload_groups", v))
        ly.addWidget(chk_ug)

        chk_ua = QCheckBox("Upload Absolute Protocol after generate")
        chk_ua.setObjectName("upload_absolute")
        chk_ua.setChecked(self._cfg.upload_absolute)
        chk_ua.toggled.connect(lambda v: setattr(self._cfg, "upload_absolute", v))
        ly.addWidget(chk_ua)

        self._btn_ftp_download = QPushButton("Download")
        self._btn_ftp_download.clicked.connect(self._on_ftp_download)
        ly.addWidget(self._btn_ftp_download)
        ly.addStretch()
        return w

    def _make_http_tab(self) -> QWidget:
        w = QWidget()
        ly = QVBoxLayout(w)

        def _http_row(label: str, attr: str, masked: bool = False) -> QHBoxLayout:
            row = QHBoxLayout()
            row.addWidget(QLabel(label), 1)
            edit = self._bind_line_edit(attr, masked)
            row.addWidget(edit, 3)
            return row

        ly.addLayout(_http_row("Site URL:", "http_site_url"))
        ly.addLayout(_http_row("Upload token:", "http_upload_token", masked=True))

        row_src = QHBoxLayout()
        row_src.addWidget(QLabel("Start list source:"), 1)
        self._combo_start_source = QComboBox()
        self._combo_start_source.addItems(START_LIST_SOURCES)
        self._combo_start_source.setCurrentText(self._cfg.start_list_source)
        self._combo_start_source.currentTextChanged.connect(
            lambda t: setattr(self._cfg, "start_list_source", t)
        )
        row_src.addWidget(self._combo_start_source, 3)
        ly.addLayout(row_src)

        for label, attr, ivar in (
            ("Group times source:", "group_times_source", "_combo_group_source"),
            ("Finish times source:", "finish_times_source", "_combo_finish_source"),
            ("Remote points source:", "remote_points_source", "_combo_rp_source"),
        ):
            row = QHBoxLayout()
            row.addWidget(QLabel(label), 1)
            combo = QComboBox()
            combo.addItems(TIMING_SOURCES)
            combo.setCurrentText(getattr(self._cfg, attr))
            combo.currentTextChanged.connect(lambda t, a=attr: setattr(self._cfg, a, t))
            setattr(self, ivar, combo)
            row.addWidget(combo, 3)
            ly.addLayout(row)

        chk_il = QCheckBox("Upload as live (polling active on site)")
        chk_il.setObjectName("http_is_live")
        chk_il.setChecked(self._cfg.http_is_live)
        chk_il.toggled.connect(lambda v: setattr(self._cfg, "http_is_live", v))
        ly.addWidget(chk_il)

        for chk_text, attr in (
            (
                "Send group statistics (live, for Garmin) after generate",
                "send_group_statistics",
            ),
            (
                "Send absolute statistics (live, for Garmin) after generate",
                "send_absolute_statistics",
            ),
        ):
            cb = QCheckBox(chk_text)
            cb.setObjectName(attr)
            cb.setChecked(bool(getattr(self._cfg, attr)))
            cb.toggled.connect(lambda v, a=attr: setattr(self._cfg, a, v))
            if attr == "send_absolute_statistics":
                self._chk_send_absolute_statistics = cb
            ly.addWidget(cb)

        pack_row = QHBoxLayout()
        pack_row.addWidget(QLabel("Participant pack max gap (seconds):"), 1)
        pack_gap = QSpinBox()
        self._spin_pack_gap = pack_gap
        pack_gap.setObjectName("pack_gap_seconds")
        pack_gap.setRange(0, 2147483647)
        pack_gap.setValue(self._cfg.pack_gap_seconds)
        pack_gap.setEnabled(self._cfg.send_absolute_statistics)
        pack_gap.valueChanged.connect(
            lambda v: setattr(self._cfg, "pack_gap_seconds", v)
        )
        self._chk_send_absolute_statistics.toggled.connect(pack_gap.setEnabled)
        pack_row.addWidget(pack_gap, 3)
        ly.addLayout(pack_row)

        self._add_guards(ly)

        ly.addLayout(_http_row("Stage label (optional):", "http_stage_label"))

        section_row = QHBoxLayout()
        section_row.addWidget(QLabel("Protocol section on the site:"), 1)
        section = QSpinBox()
        section.setObjectName("http_section")
        section.setRange(FIRST_SECTION, LAST_SECTION)
        section.setValue(self._cfg.http_section)
        section.setToolTip(
            "The protocol section on the event's page on the site: 1 is the event's"
            " own; the organizer adds the others there and shows their numbers"
        )
        section.valueChanged.connect(lambda v: setattr(self._cfg, "http_section", v))
        section_row.addWidget(section, 3)
        ly.addLayout(section_row)

        row_format = QHBoxLayout()
        row_format.addWidget(QLabel("Send protocols to the site as:"), 1)
        self._combo_protocol_format = QComboBox()
        self._combo_protocol_format.setObjectName("http_protocol_format")
        self._combo_protocol_format.addItems(PROTOCOL_FORMATS)
        self._combo_protocol_format.setCurrentText(
            normalize_protocol_format(self._cfg.http_protocol_format)
        )
        self._combo_protocol_format.currentTextChanged.connect(
            lambda t: setattr(self._cfg, "http_protocol_format", t)
        )
        row_format.addWidget(self._combo_protocol_format, 3)
        ly.addLayout(row_format)
        ly.addLayout(
            _http_row("Protocol language (e.g. ru, kk, en):", "protocol_language")
        )

        for label, attr, ivar in (
            (
                "Groups protocol HTTP action after generate:",
                "http_groups_action",
                "_combo_http_groups_action",
            ),
            (
                "Absolute protocol HTTP action after generate:",
                "http_absolute_action",
                "_combo_http_absolute_action",
            ),
        ):
            row = QHBoxLayout()
            row.addWidget(QLabel(label), 1)
            combo = QComboBox()
            combo.addItems(HTTP_ACTIONS)
            combo.setCurrentText(getattr(self._cfg, attr))
            combo.currentTextChanged.connect(lambda t, a=attr: setattr(self._cfg, a, t))
            setattr(self, ivar, combo)
            row.addWidget(combo, 3)
            ly.addLayout(row)

        ly.addStretch()
        return w

    def _add_guards(self, ly: QVBoxLayout) -> None:
        """The delay and the latest gate, beside the live statistics (R10)."""
        row = QHBoxLayout()
        row.addWidget(QLabel("Publish only marks older than (minutes):"), 1)
        delay = QSpinBox()
        delay.setObjectName("publish_delay_minutes")
        delay.setRange(0, MAX_DELAY_MINUTES)
        delay.setValue(self._cfg.publish_delay_minutes)
        delay.valueChanged.connect(
            lambda v: setattr(self._cfg, "publish_delay_minutes", v)
        )
        row.addWidget(delay, 3)
        ly.addLayout(row)
        hide = QCheckBox("Do not show a rider's latest gate")
        hide.setObjectName("hide_latest_gate")
        hide.setChecked(self._cfg.hide_latest_gate)
        hide.toggled.connect(lambda v: setattr(self._cfg, "hide_latest_gate", v))
        ly.addWidget(hide)
        note = QLabel(
            "Both hold back the protocols and the live statistics alike; make the "
            "final results with neither."
        )
        note.setWordWrap(True)
        ly.addWidget(note)

    def _make_logger_tab(self) -> QWidget:
        w = QWidget()
        ly = QVBoxLayout(w)
        self._log_list = QListWidget()
        ly.addWidget(self._log_list)
        row = QHBoxLayout()
        self._log_search = QLineEdit()
        self._log_search.setPlaceholderText("Search log...")
        self._log_search.returnPressed.connect(self._search_log)
        row.addWidget(self._log_search)
        btn = QPushButton("Search")
        btn.clicked.connect(self._search_log)
        row.addWidget(btn)
        ly.addLayout(row)

        for chk_text, attr in [
            ("Show log in window", "use_interface_logger"),
            ("Write log to file", "use_file_logger"),
            ("Errors and warnings only", "errors_warnings_only"),
        ]:
            cb = QCheckBox(chk_text)
            cb.setObjectName(attr)
            cb.setChecked(bool(getattr(self._cfg, attr)))
            cb.toggled.connect(lambda v, a=attr: setattr(self._cfg, a, v))
            ly.addWidget(cb)

        return w

    # ------------------------------------------------------------------
    # slots
    # ------------------------------------------------------------------

    def _ftp_actions_set(self) -> bool:
        return any(
            action in _DOWNLOAD_ACTIONS
            for action in _effective_ftp_actions(self._cfg).values()
        )

    def _ftp_configured(self) -> bool:
        return bool(self._cfg.ftp_path) and self._ftp_actions_set()

    def _set_buttons_enabled(self, enabled: bool) -> None:
        self._btn_generate.setEnabled(enabled)
        if hasattr(self, "_btn_ftp_download"):
            self._btn_ftp_download.setEnabled(enabled)

    def _report_refusal(self, title: str, msg: str, *, by_timer: bool) -> None:
        """Why a run does not start: a dialog, or the log alone when auto-refresh
        asked -- nobody is there to close one, and every tick stacked another."""
        if by_timer:
            self._append_log(f"ERROR: {title}: {msg}")
        else:
            QMessageBox.critical(self, title, msg)

    def _validate_attempt_rules(
        self, *, show_error: bool = True, by_timer: bool = False
    ) -> bool:
        try:
            self._cfg.attempt_rules_json = rules_json(
                parse_attempt_rules(self._cfg.attempt_rules_json)
            )
        except ValueError as exc:
            if not self._cfg.is_number_of_tries():
                self._cfg.attempt_rules_json = "[]"
                self._attempt_rules_editor.set_rules_json("[]")
                self._append_log(
                    f"WARNING: Invalid inactive attempt rules reset to []: {exc}"
                )
                return True
            if show_error:
                self._report_refusal(
                    "Invalid attempt rules", str(exc), by_timer=by_timer
                )
            return False
        return True

    def _on_auto_refresh(self) -> None:
        """A tick of auto-refresh: a run whose errors go to the log alone."""
        self._on_generate(by_timer=True)

    def _on_generate(self, *, by_timer: bool = False) -> None:
        if self._cfg.is_number_of_tries() and not self._validate_attempt_rules(
            by_timer=by_timer
        ):
            return
        if self._worker and self._worker.isRunning():
            return
        if self._ftp_worker and self._ftp_worker.isRunning():
            return
        if self._ftp_actions_set() and not self._cfg.ftp_path:
            self._report_refusal(
                "FTP not configured",
                "Download actions are set but FTP address is empty.",
                by_timer=by_timer,
            )
            return
        self._run_by_timer = by_timer
        self._apply_template()
        self._log_list.clear()
        self._log_file_path = (
            self._init_log_file() if self._cfg.use_file_logger else None
        )
        self._set_buttons_enabled(False)
        need_predownload = (
            self._ftp_configured()
            or self._cfg.start_list_source == START_LIST_SOURCE_SITE
            or self._cfg.group_times_source == TIMING_SOURCE_SITE
            or self._cfg.finish_times_source == TIMING_SOURCE_SITE
            or self._cfg.remote_points_source == TIMING_SOURCE_SITE
        )
        if need_predownload:
            self._ftp_worker = _FTPWorker(self._cfg)
            self._ftp_worker.log_message.connect(self._append_log)
            self._ftp_worker.finished_ok.connect(self._start_generate_worker)
            self._ftp_worker.finished_with_errors.connect(self._start_generate_worker)
            self._ftp_worker.error.connect(self._on_error)
            self._ftp_worker.start()
        else:
            self._start_generate_worker()

    def _start_generate_worker(self) -> None:
        self._worker = _GenerateWorker(self._cfg)
        self._worker.log_message.connect(self._append_log)
        self._worker.time_trial_ready.connect(self._on_time_trial_ready)
        self._worker.finished_ok.connect(self._on_done)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _append_log(self, msg: str) -> None:
        is_err_wrn = "ERROR" in msg.upper() or "WARNING" in msg.upper()
        if self._cfg.use_file_logger and self._log_file_path:
            if not self._cfg.errors_warnings_only or is_err_wrn:
                try:
                    with Path(self._log_file_path).open("a", encoding="utf-8") as f:
                        f.write(msg + "\n")
                except OSError:
                    pass
        if not self._cfg.use_interface_logger:
            return
        if self._cfg.errors_warnings_only and not is_err_wrn:
            return
        self._log_list.addItem(msg)
        self._log_list.scrollToBottom()

    def _on_done(self) -> None:
        self._set_buttons_enabled(True)

    def _on_time_trial_ready(self, entries: object) -> None:
        """Take the schedule a generation just produced and refresh the board."""
        self._time_trial_entries = list(entries)  # type: ignore[call-overload]
        if self._time_trial_window is not None:
            self._time_trial_window.set_entries(self._time_trial_entries)

    def _on_open_time_trial(self) -> None:
        """Show the start board, creating it once and reusing it afterwards.

        Parented to the main window so it is destroyed with it, but carrying the Window
        flag so it is a real separate window rather than an embedded child. Parentage
        alone does not close it -- ``closeEvent`` has to, or the process outlives the
        exit.
        """
        if self._time_trial_window is None:
            self._time_trial_window = TimeTrialWindow(self)
            self._time_trial_window.set_entries(self._time_trial_entries)
        window = self._time_trial_window
        # show() alone leaves a minimized window minimized, so the button would look
        # dead. Clear just that bit rather than calling showNormal(), which would also
        # shrink a board the referee deliberately maximized onto a second screen.
        window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized)
        window.show()
        window.raise_()
        window.activateWindow()

    def _on_ftp_download(self) -> None:
        if self._ftp_worker and self._ftp_worker.isRunning():
            return
        if self._worker and self._worker.isRunning():
            return
        if not self._ftp_actions_set():
            QMessageBox.warning(
                self, "Nothing to download", "No download actions are configured."
            )
            return
        if not self._cfg.ftp_path:
            QMessageBox.critical(
                self,
                "FTP not configured",
                "Download actions are set but FTP address is empty.",
            )
            return
        self._run_by_timer = False
        self._log_list.clear()
        self._log_file_path = (
            self._init_log_file() if self._cfg.use_file_logger else None
        )
        self._set_buttons_enabled(False)
        self._ftp_worker = _FTPWorker(self._cfg)
        self._ftp_worker.log_message.connect(self._append_log)
        self._ftp_worker.finished_ok.connect(self._on_ftp_download_done)
        self._ftp_worker.finished_with_errors.connect(self._on_ftp_download_partial)
        self._ftp_worker.error.connect(self._on_error)
        self._ftp_worker.start()

    def _on_ftp_download_done(self) -> None:
        self._append_log("Download complete.")
        self._set_buttons_enabled(True)

    def _on_ftp_download_partial(self) -> None:
        self._append_log("Download finished with errors (see warnings above).")
        self._set_buttons_enabled(True)

    def _on_error(self, msg: str) -> None:
        self._append_log(f"ERROR: {msg}")
        self._set_buttons_enabled(True)
        # Not for a run auto-refresh started: the dialog's own event loop kept the
        # timer firing, one more dialog per tick (maintainer, 2026-11-26).
        if not self._run_by_timer:
            QMessageBox.critical(self, "Error", msg)

    def _init_log_file(self) -> str:
        log_dir = app_path("temp")
        log_dir.mkdir(exist_ok=True)
        n = 1
        while (log_dir / f"fpg{n}.txt").exists():
            n += 1
        return str(log_dir / f"fpg{n}.txt")

    def _on_scl_toggled(self, checked: bool) -> None:
        self._cfg.use_start_check_list = checked
        self._combo_scl_action.setEnabled(checked)
        self._spin_srp.setEnabled(checked)

    def _on_refresh_toggled(self, checked: bool) -> None:
        self._cfg.auto_refresh_enabled = checked
        if checked:
            # Persist the shown interval: _sync_ui_from_cfg fills the spin box with
            # signals blocked, so cfg.auto_refresh_interval can still be 0 here. Without
            # this the save guard (enabled AND interval > 0) drops RefreshProtocol and
            # the checkbox comes back unchecked on the next launch.
            interval = self._spin_refresh.value()
            self._cfg.auto_refresh_interval = interval
            if self._timer is None:
                self._timer = QTimer(self)
                self._timer.timeout.connect(self._on_auto_refresh)
            self._timer.start(interval * 1000)
        else:
            if self._timer is not None:
                self._timer.stop()

    def _save_race_info_to_path(self, path: str) -> None:  # noqa: C901
        if not self._validate_attempt_rules():
            return
        if self._keep_damaged_file(path):
            return
        cfg = self._cfg
        lines: list[str] = []

        # 13 fixed positional fields (C++ sequential format)
        lines += [
            cfg.sponsor,
            cfg.race_name,
            cfg.race_date,
            cfg.race_place,
            cfg.weather,
            cfg.main_referee,
            cfg.additional_referee,
            cfg.organizer,
            cfg.track_conditions,
            str(cfg.minimal_time_for_lap),
            str(cfg.time_limit),
            str(cfg.n_signs_after_point),
            cfg.race_type,
        ]

        if cfg.show_additional_info:
            lines += ["Info", cfg.additional_info_label]
        if cfg.auto_refresh_enabled and cfg.auto_refresh_interval > 0:
            # C++ stores Timer.Interval in ms; multiply seconds by 1000.
            lines += ["RefreshProtocol", str(cfg.auto_refresh_interval * 1000)]

        # always: referee/secretary labels
        lines += [cfg.referee_label, cfg.secretary_label]

        # optional column tags
        if cfg.show_id:
            lines += ["ID", cfg.id_label]
        if cfg.show_name:
            lines += ["Name", cfg.name_label]
        if cfg.show_age:
            lines += ["Age", cfg.age_label]
        if cfg.show_team:
            lines += ["Team", cfg.team_label]
        if cfg.show_city:
            lines += ["City", cfg.city_label]

        if cfg.show_lap_times:
            lines += [
                "Laps",
                "Lap Name",
                cfg.lap_name,
                "Lap Finish Info",
                cfg.lap_additional_info,
            ]
            if cfg.show_lap_finish:
                lines.append("Lap Finish")
            if cfg.hide_empty_columns:
                lines.append("Hide Empty Columns")

        if cfg.use_buttons:
            lines.append("Buttons")
        if cfg.use_all_buttons:
            lines.append("All Buttons")
        if cfg.upload_groups:
            lines.append("UploadGroups")
        if cfg.upload_absolute:
            lines.append("UploadAbsolute")
        if cfg.send_group_statistics:
            lines.append("SendGroupStatistics")
        if cfg.send_absolute_statistics:
            lines.append("SendAbsoluteStatistics")

        # always: 4 action values and 3 FTP credentials
        lines += [
            cfg.start_list_action,
            cfg.group_times_action,
            cfg.result_times_action,
            cfg.remote_points_action,
        ]
        lines += [cfg.ftp_path, cfg.ftp_login, cfg.ftp_password]

        if cfg.show_finish_time:
            lines.append("Finish")
            if cfg.show_time_difference:
                lines.append("Time Difference")
            if cfg.show_n_finished_laps:
                lines.append("Number Of Laps Finished")

        if cfg.show_group:
            lines += ["Group", cfg.group_label]
        if cfg.show_place:
            lines += ["Place", cfg.place_label]
        if cfg.show_time_shift:
            lines += ["TimeShift", cfg.time_shift_label]

        # "Stratch" is the preserved C++ typo for "Stretch"
        if cfg.stretch:
            lines.append("Stratch")
        if cfg.print_dnf:
            lines.append("Print DNF")
        if cfg.print_dns:
            lines.append("Print DNS")
        if cfg.print_dsq:
            lines.append("Print DSQ")

        # always: 5 file paths
        lines += [
            portable_path(cfg.start_protocol_file),
            portable_path(cfg.group_time_file),
            portable_path(cfg.finish_time_file),
            portable_path(cfg.group_protocol_file),
            portable_path(cfg.absolute_protocol_file),
        ]

        # always: remote points
        lines += [portable_path(cfg.remote_points_path), str(cfg.n_remote_points)]

        if cfg.disable_dnf:
            lines.append("Disable DNF")
        if cfg.disable_dsq:
            lines.append("Disable DSQ")
        if cfg.use_file_logger:
            lines.append("Use File Logger")
        if cfg.use_interface_logger:
            lines.append("Use Interface Logger")
        if cfg.errors_warnings_only:
            lines.append("Err and Wrn only")
        if cfg.check_laps_difference:
            lines += ["Laps Difference Erroros", str(cfg.laps_difference_pct)]
        if cfg.use_start_check_list:
            lines += [
                "UseStartCheckList",
                cfg.start_check_list_action,
                f"{cfg.start_registration_period:g}",
            ]

        # always: bottom text (last C++ field)
        lines.append(cfg.bottom_text)

        # Python-only label extensions (after bottom_text so C++ ignores them)
        if cfg.show_finish_time:
            lines += ["FinishTimeLabel", cfg.finish_time_label]
            if cfg.show_time_difference:
                lines += ["TimeDifferenceLabel", cfg.time_difference_label]
        if cfg.show_n_finished_laps:
            lines += ["NFinishedLapsLabel", cfg.n_finished_laps_label]
        lines += ["TemplateFile", portable_path(cfg.template_file)]
        if cfg.use_buttons:
            lines += ["ButtonsLabel", cfg.use_buttons_label]
        if cfg.use_all_buttons:
            lines += ["AllButtonsLabel", cfg.use_all_buttons_label]
        lines += ["LapRankLabel", cfg.lap_rank_label]
        lines += ["LapFinishRankLabel", cfg.lap_finish_rank_label]
        lines += ["WeatherLabel", cfg.weather_label]
        lines += ["TrackLabel", cfg.track_conditions_label]
        lines += ["OrganizerLabel", cfg.organizer_label]
        lines += ["OverallResultsLabel", cfg.overall_results_label]
        lines += ["HttpSiteUrl", cfg.http_site_url]
        lines += ["HttpUploadToken", cfg.http_upload_token]
        lines += ["StartListSource", cfg.start_list_source]
        lines += ["GroupTimesSource", cfg.group_times_source]
        lines += ["FinishTimesSource", cfg.finish_times_source]
        lines += ["RemotePointsSource", cfg.remote_points_source]
        lines += ["HttpIsLive", "1" if cfg.http_is_live else "0"]
        lines += ["HttpStageLabel", cfg.http_stage_label]
        lines += ["HttpGroupsAction", cfg.http_groups_action]
        lines += ["HttpAbsoluteAction", cfg.http_absolute_action]
        lines += ["PackGapSeconds", str(cfg.pack_gap_seconds)]
        lines += ["AttemptRules", cfg.attempt_rules_json]
        lines += ["HttpProtocolFormat", cfg.http_protocol_format]
        lines += ["ProtocolLanguage", cfg.protocol_language]
        lines += [
            "WriteSeedingProtocol",
            "1" if cfg.write_seeding_protocol else "0",
        ]
        lines += ["SeedingProtocolFile", portable_path(cfg.seeding_protocol_file)]
        lines += ["HttpSection", str(cfg.http_section)]
        # Last: an older version stops reading at the first tag it does not know, and
        # the reader walks the tags in this order, so new ones go on the end.
        lines += ["EliminatorLadderFile", portable_path(cfg.eliminator_ladder_file)]
        lines += ["NotRiddenLabel", cfg.not_ridden_label]
        lines += [
            "EliminatorSmallFinal",
            "1" if cfg.eliminator_small_final else "0",
        ]
        lines += ["EliminatorSeeding", cfg.eliminator_seeding]
        lines += ["EliminatorLaps", str(cfg.eliminator_laps)]
        lines += [
            "ShowQualificationPlace",
            "1" if cfg.show_qualification_place else "0",
        ]
        lines += ["QualificationPlaceLabel", cfg.qualification_place_label]
        lines += ["DisableDNS", "1" if cfg.disable_dns else "0"]
        lines += ["MergeByID", "1" if cfg.merge_by_id else "0"]
        lines += ["PublishDelayMinutes", str(cfg.publish_delay_minutes)]
        lines += ["HideLatestGate", "1" if cfg.hide_latest_gate else "0"]

        try:
            with app_path(path).open("w", encoding="utf-8") as f:
                # One field per physical line is the whole format, so fold any line
                # break a value picked up: writing it raw would split that field in
                # two and shift every field below it on the next load.
                f.write("\n".join(sanitize_config_line(ln) for ln in lines) + "\n")
        except Exception as exc:
            QMessageBox.critical(self, "Error", f"Failed to save: {exc}")

    def _on_save_race_info(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Save race info", "fpg_info.txt", "Text files (*.txt)"
        )
        if not path:
            return
        self._save_race_info_to_path(path)

    def _load_race_info_from_path(self, path: str) -> None:  # noqa: C901
        # Auto-detect encoding and peek at first line to identify format
        text: str | None = None
        for enc in ("utf-8-sig", "cp1251", "latin-1"):
            try:
                text = app_path(path).read_text(encoding=enc)
                break
            except UnicodeDecodeError, OSError:
                continue
        if text is None:
            QMessageBox.critical(
                self, "Error", "Failed to read file (unknown encoding)"
            )
            return

        first_line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
        cfg = self._cfg
        cfg.pack_gap_seconds = 10
        # Off unless the file says on: no format before the tag knew it.
        cfg.disable_dns = False
        cfg.merge_by_id = False
        # A file before the guards never keeps the last race's delay (R10).
        cfg.publish_delay_minutes = 0
        cfg.hide_latest_gate = False
        cfg.attempt_rules_json = "[]"
        # A file saved before sections publishes into the event's own section, never
        # into the one the previous race was set to.
        cfg.http_section = FIRST_SECTION

        if first_line == KEY_VALUE_HEADER:
            # New key=value format written by this application
            kv: dict[str, str] = {}
            for raw_line in text.splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or line == "End":
                    continue
                if "=" in line:
                    key, _, val = line.partition("=")
                    kv[key.strip()] = (
                        val
                        if key.strip() == "AttemptRules"
                        else val.replace("\\n", "\n")
                    )

            def _str(k: str, default: str = "") -> str:
                return kv.get(k, default)

            def _int(k: str, default: int = 0) -> int:
                try:
                    return int(kv[k])
                except KeyError, ValueError:
                    return default

            def _float(k: str, default: float = 0.0) -> float:
                try:
                    return float(kv[k])
                except KeyError, ValueError:
                    return default

            def _bool(k: str, default: bool = False) -> bool:
                return bool(_int(k, int(default)))

            cfg.sponsor = _str("Sponsor", cfg.sponsor)
            cfg.race_name = _str("RaceName", cfg.race_name)
            cfg.race_date = _str("RaceDate", cfg.race_date)
            cfg.race_place = _str("RacePlace", cfg.race_place)
            cfg.weather = _str("Weather", cfg.weather)
            cfg.main_referee = _str("MainReferee", cfg.main_referee)
            cfg.additional_referee = _str("AdditionalReferee", cfg.additional_referee)
            cfg.organizer = _str("Organizer", cfg.organizer)
            cfg.track_conditions = _str("TrackConditions", cfg.track_conditions)
            cfg.referee_label = _str("RefereeLabel", cfg.referee_label)
            cfg.secretary_label = _str("SecretaryLabel", cfg.secretary_label)
            cfg.minimal_time_for_lap = _int(
                "MinimalTimeForLap", cfg.minimal_time_for_lap
            )
            cfg.time_limit = _int("TimeLimit", cfg.time_limit)
            cfg.n_signs_after_point = _int("NSignsAfterPoint", cfg.n_signs_after_point)
            cfg.race_type = _str("RaceType", cfg.race_type)
            cfg.start_protocol_file = _str("StartProtocol", cfg.start_protocol_file)
            cfg.group_time_file = _str("GroupTime", cfg.group_time_file)
            cfg.finish_time_file = _str("FinishTime", cfg.finish_time_file)
            cfg.group_protocol_file = _str("GroupProtocol", cfg.group_protocol_file)
            cfg.absolute_protocol_file = _str(
                "AbsoluteProtocol", cfg.absolute_protocol_file
            )
            cfg.n_remote_points = _int("NRemotePoints", cfg.n_remote_points)
            cfg.remote_points_path = _str("RemotePointsPath", cfg.remote_points_path)
            cfg.start_check_list_file = _str(
                "StartCheckListFile", cfg.start_check_list_file
            )
            cfg.use_start_check_list = _bool(
                "UseStartCheckList", cfg.use_start_check_list
            )
            cfg.start_check_list_action = _str(
                "StartCheckListAction", cfg.start_check_list_action
            )
            cfg.start_registration_period = _float(
                "StartRegistrationPeriod", cfg.start_registration_period
            )
            cfg.auto_refresh_interval = _int(
                "AutoRefreshInterval", cfg.auto_refresh_interval
            )
            # backward compat: old format had no explicit enabled flag
            cfg.auto_refresh_enabled = _bool(
                "AutoRefreshEnabled", cfg.auto_refresh_interval > 0
            )
            cfg.show_place = _bool("ShowPlace", cfg.show_place)
            cfg.show_id = _bool("ShowId", cfg.show_id)
            cfg.show_name = _bool("ShowName", cfg.show_name)
            cfg.show_age = _bool("ShowAge", cfg.show_age)
            cfg.show_team = _bool("ShowTeam", cfg.show_team)
            cfg.show_city = _bool("ShowCity", cfg.show_city)
            cfg.show_group = _bool("ShowGroup", cfg.show_group)
            cfg.show_lap_times = _bool("ShowLapTimes", cfg.show_lap_times)
            cfg.show_finish_time = _bool("ShowFinishTime", cfg.show_finish_time)
            # The Columns tab's headers and the laps' check, which the cycling site's
            # config for an event sets in the organizer's language.
            cfg.place_label = _str("PlaceLabel", cfg.place_label)
            cfg.id_label = _str("IdLabel", cfg.id_label)
            cfg.name_label = _str("NameLabel", cfg.name_label)
            cfg.age_label = _str("AgeLabel", cfg.age_label)
            cfg.team_label = _str("TeamLabel", cfg.team_label)
            cfg.city_label = _str("CityLabel", cfg.city_label)
            cfg.group_label = _str("GroupLabel", cfg.group_label)
            cfg.time_shift_label = _str("TimeShiftLabel", cfg.time_shift_label)
            cfg.additional_info_label = _str(
                "AdditionalInfoLabel", cfg.additional_info_label
            )
            cfg.check_laps_difference = _bool(
                "CheckLapsDifference", cfg.check_laps_difference
            )
            cfg.finish_time_label = _str("FinishTimeLabel", cfg.finish_time_label)
            cfg.show_time_difference = _bool(
                "ShowTimeDifference", cfg.show_time_difference
            )
            cfg.time_difference_label = _str(
                "TimeDifferenceLabel", cfg.time_difference_label
            )
            cfg.show_additional_info = _bool(
                "ShowAdditionalInfo", cfg.show_additional_info
            )
            cfg.show_time_shift = _bool("ShowTimeShift", cfg.show_time_shift)
            cfg.show_n_finished_laps = _bool(
                "ShowNFinishedLaps", cfg.show_n_finished_laps
            )
            cfg.n_finished_laps_label = _str(
                "NFinishedLapsLabel", cfg.n_finished_laps_label
            )
            cfg.show_lap_finish = _bool("ShowLapFinish", cfg.show_lap_finish)
            cfg.hide_empty_columns = _bool("HideEmptyColumns", cfg.hide_empty_columns)
            cfg.stretch = _bool("Stretch", cfg.stretch)
            cfg.use_buttons = _bool("UseButtons", cfg.use_buttons)
            cfg.use_all_buttons = _bool("UseAllButtons", cfg.use_all_buttons)
            cfg.upload_groups = _bool("UploadGroups", cfg.upload_groups)
            cfg.upload_absolute = _bool("UploadAbsolute", cfg.upload_absolute)
            cfg.send_group_statistics = _bool(
                "SendGroupStatistics", cfg.send_group_statistics
            )
            cfg.send_absolute_statistics = _bool(
                "SendAbsoluteStatistics", cfg.send_absolute_statistics
            )
            cfg.pack_gap_seconds = _int("PackGapSeconds", 10)
            cfg.attempt_rules_json = _str("AttemptRules", "[]")
            cfg.http_protocol_format = normalize_protocol_format(
                _str("HttpProtocolFormat", cfg.http_protocol_format)
            )
            cfg.protocol_language = _str("ProtocolLanguage", cfg.protocol_language)
            cfg.write_seeding_protocol = _bool(
                "WriteSeedingProtocol", cfg.write_seeding_protocol
            )
            cfg.seeding_protocol_file = _str(
                "SeedingProtocolFile", cfg.seeding_protocol_file
            )
            cfg.eliminator_ladder_file = _str(
                "EliminatorLadderFile", cfg.eliminator_ladder_file
            )
            cfg.not_ridden_label = _str("NotRiddenLabel", cfg.not_ridden_label)
            # Both come from the race regulations, so a file that does not carry
            # them means the defaults, not whatever the last meeting left on screen.
            # A label carrying over is cosmetic; a seeding scheme carrying over
            # quietly reseeds somebody's championship.
            cfg.eliminator_small_final = _bool("EliminatorSmallFinal", True)
            cfg.eliminator_seeding = normalize_seeding(_str("EliminatorSeeding"))
            cfg.eliminator_laps = max(_int("EliminatorLaps", 1), 1)
            # Not cleared with the other optional columns above: the setting is
            # newer than this file format, so a file without it was written before
            # the column existed rather than with it turned off.
            cfg.show_qualification_place = _bool(
                "ShowQualificationPlace", cfg.show_qualification_place
            )
            cfg.qualification_place_label = _str(
                "QualificationPlaceLabel", cfg.qualification_place_label
            )
            cfg.print_dnf = _bool("PrintDNF", cfg.print_dnf)
            cfg.print_dns = _bool("PrintDNS", cfg.print_dns)
            cfg.print_dsq = _bool("PrintDSQ", cfg.print_dsq)
            cfg.disable_dnf = _bool("DisableDNF", cfg.disable_dnf)
            cfg.disable_dsq = _bool("DisableDSQ", cfg.disable_dsq)
            cfg.disable_dns = _bool("DisableDNS", cfg.disable_dns)
            cfg.merge_by_id = _bool("MergeByID", cfg.merge_by_id)
            cfg.publish_delay_minutes = delay_minutes(_str("PublishDelayMinutes", "0"))
            cfg.hide_latest_gate = _bool("HideLatestGate", cfg.hide_latest_gate)
            cfg.lap_name = _str("LapName", cfg.lap_name)
            cfg.lap_additional_info = _str("LapAdditionalInfo", cfg.lap_additional_info)
            cfg.bottom_text = _str("BottomText", cfg.bottom_text)
            cfg.template_file = _str("TemplateFile", cfg.template_file)
            cfg.use_buttons_label = _str("ButtonsLabel", cfg.use_buttons_label)
            cfg.use_all_buttons_label = _str(
                "AllButtonsLabel", cfg.use_all_buttons_label
            )
            cfg.lap_rank_label = _str("LapRankLabel", cfg.lap_rank_label)
            cfg.lap_finish_rank_label = _str(
                "LapFinishRankLabel", cfg.lap_finish_rank_label
            )
            cfg.weather_label = _str("WeatherLabel", cfg.weather_label)
            cfg.track_conditions_label = _str("TrackLabel", cfg.track_conditions_label)
            cfg.organizer_label = _str("OrganizerLabel", cfg.organizer_label)
            cfg.overall_results_label = _str(
                "OverallResultsLabel", cfg.overall_results_label
            )
            cfg.http_site_url = _str("HttpSiteUrl", cfg.http_site_url)
            cfg.http_upload_token = _str("HttpUploadToken", cfg.http_upload_token)
            cfg.start_list_source = _str("StartListSource", cfg.start_list_source)
            cfg.group_times_source = _str("GroupTimesSource", cfg.group_times_source)
            cfg.finish_times_source = _str("FinishTimesSource", cfg.finish_times_source)
            cfg.remote_points_source = _str(
                "RemotePointsSource", cfg.remote_points_source
            )
            cfg.http_is_live = _bool("HttpIsLive", cfg.http_is_live)
            cfg.http_stage_label = _str("HttpStageLabel", cfg.http_stage_label)
            if "HttpGroupsAction" in kv or "HttpAbsoluteAction" in kv:
                cfg.http_groups_action = normalize_http_action(
                    _str("HttpGroupsAction", cfg.http_groups_action)
                )
                cfg.http_absolute_action = normalize_http_action(
                    _str("HttpAbsoluteAction", cfg.http_absolute_action)
                )
            elif "UploadHttpGroups" in kv or "UploadHttpAbsolute" in kv:
                cfg.http_groups_action, cfg.http_absolute_action = migrate_http_actions(
                    _bool("UploadHttpGroups"), _bool("UploadHttpAbsolute")
                )
        else:
            # Original C++ positional format (load_config_file handles encoding)
            d = load_config_file(path)

            # Anchors first: a shifted file still parses, so say so before its values
            # reach the interface looking like settings somebody chose.
            problems = config_file_problems(d)
            if problems:
                self._warn_config_damaged(path, problems)

            # Reset all optional flags -- C++ clears all controls before parsing,
            # so absent tags mean the feature is OFF, regardless of RaceConfig defaults.
            cfg.show_additional_info = False
            cfg.auto_refresh_interval = 0
            cfg.auto_refresh_enabled = False
            cfg.show_id = False
            cfg.show_name = False
            cfg.show_age = False
            cfg.show_team = False
            cfg.show_city = False
            cfg.show_lap_times = False
            cfg.show_lap_finish = False
            cfg.hide_empty_columns = False
            cfg.use_buttons = False
            cfg.use_all_buttons = False
            cfg.upload_groups = False
            cfg.upload_absolute = False
            cfg.send_group_statistics = False
            cfg.send_absolute_statistics = False
            cfg.show_finish_time = False
            cfg.show_time_difference = False
            cfg.show_n_finished_laps = False
            cfg.show_group = False
            cfg.show_place = False
            cfg.show_time_shift = False
            cfg.stretch = False
            cfg.print_dnf = False
            cfg.print_dns = False
            cfg.print_dsq = False
            cfg.disable_dnf = False
            cfg.disable_dsq = False
            cfg.use_file_logger = False
            cfg.use_interface_logger = False
            cfg.errors_warnings_only = False
            cfg.check_laps_difference = False
            cfg.use_start_check_list = False
            cfg.id_label = ""
            cfg.name_label = ""
            cfg.age_label = ""
            cfg.team_label = ""
            cfg.city_label = ""
            cfg.group_label = ""
            cfg.place_label = ""
            cfg.time_shift_label = ""
            cfg.additional_info_label = ""
            cfg.finish_time_label = "Time"
            cfg.time_difference_label = "(gap)"
            cfg.n_finished_laps_label = "(laps)"
            cfg.use_buttons_label = RaceConfig().use_buttons_label
            cfg.use_all_buttons_label = RaceConfig().use_all_buttons_label
            cfg.weather_label = RaceConfig().weather_label
            cfg.track_conditions_label = RaceConfig().track_conditions_label
            cfg.organizer_label = RaceConfig().organizer_label
            cfg.overall_results_label = RaceConfig().overall_results_label

            def _ds(k: str, default: str = "") -> str:
                return d.get(k, default)

            def _di(k: str, default: int = 0) -> int:
                try:
                    return int(d[k])
                except KeyError, ValueError:
                    return default

            def _df(k: str, default: float = 0.0) -> float:
                try:
                    return float(d[k])
                except KeyError, ValueError:
                    return default

            def _db(k: str, default: bool = False) -> bool:
                return bool(_di(k, int(default)))

            cfg.sponsor = _ds("sponsor", cfg.sponsor)
            cfg.race_name = _ds("race_name", cfg.race_name)
            cfg.race_date = _ds("race_date", cfg.race_date)
            cfg.race_place = _ds("race_place", cfg.race_place)
            cfg.weather = _ds("weather", cfg.weather)
            cfg.main_referee = _ds("main_referee", cfg.main_referee)
            cfg.additional_referee = _ds("additional_referee", cfg.additional_referee)
            cfg.organizer = _ds("organizer", cfg.organizer)
            cfg.track_conditions = _ds("track_conditions", cfg.track_conditions)
            cfg.minimal_time_for_lap = _di(
                "minimal_time_for_lap", cfg.minimal_time_for_lap
            )
            cfg.time_limit = _di("time_limit", cfg.time_limit)
            cfg.n_signs_after_point = _di(
                "n_signs_after_point", cfg.n_signs_after_point
            )
            cfg.race_type = _ds("race_type", cfg.race_type)
            cfg.show_additional_info = _db(
                "show_additional_info", cfg.show_additional_info
            )
            if "additional_info_label" in d:
                cfg.additional_info_label = d["additional_info_label"]
            cfg.auto_refresh_interval = _di(
                "auto_refresh_interval", cfg.auto_refresh_interval
            )
            cfg.auto_refresh_enabled = _db(
                "auto_refresh_enabled", cfg.auto_refresh_enabled
            )
            cfg.referee_label = _ds("referee_label", cfg.referee_label)
            cfg.secretary_label = _ds("secretary_label", cfg.secretary_label)
            cfg.show_id = _db("show_id", cfg.show_id)
            cfg.id_label = _ds("id_label", cfg.id_label)
            cfg.show_name = _db("show_name", cfg.show_name)
            cfg.name_label = _ds("name_label", cfg.name_label)
            cfg.show_age = _db("show_age", cfg.show_age)
            cfg.age_label = _ds("age_label", cfg.age_label)
            cfg.show_team = _db("show_team", cfg.show_team)
            cfg.team_label = _ds("team_label", cfg.team_label)
            cfg.show_city = _db("show_city", cfg.show_city)
            cfg.city_label = _ds("city_label", cfg.city_label)
            cfg.show_lap_times = _db("show_lap_times", cfg.show_lap_times)
            cfg.lap_name = _ds("lap_name", cfg.lap_name)
            cfg.lap_additional_info = _ds(
                "lap_additional_info", cfg.lap_additional_info
            )
            cfg.show_lap_finish = _db("show_lap_finish", cfg.show_lap_finish)
            cfg.hide_empty_columns = _db("hide_empty_columns", cfg.hide_empty_columns)
            cfg.use_buttons = _db("use_buttons", cfg.use_buttons)
            cfg.use_all_buttons = _db("use_all_buttons", cfg.use_all_buttons)
            cfg.upload_groups = _db("upload_groups", cfg.upload_groups)
            cfg.upload_absolute = _db("upload_absolute", cfg.upload_absolute)
            cfg.send_group_statistics = _db(
                "send_group_statistics", cfg.send_group_statistics
            )
            cfg.send_absolute_statistics = _db(
                "send_absolute_statistics", cfg.send_absolute_statistics
            )
            cfg.pack_gap_seconds = _di("pack_gap_seconds", 10)
            cfg.show_finish_time = _db("show_finish_time", cfg.show_finish_time)
            cfg.finish_time_label = _ds("finish_time_label", cfg.finish_time_label)
            cfg.show_time_difference = _db(
                "show_time_difference", cfg.show_time_difference
            )
            cfg.time_difference_label = _ds(
                "time_difference_label", cfg.time_difference_label
            )
            cfg.show_n_finished_laps = _db(
                "show_n_finished_laps", cfg.show_n_finished_laps
            )
            cfg.n_finished_laps_label = _ds(
                "n_finished_laps_label", cfg.n_finished_laps_label
            )
            cfg.show_group = _db("show_group", cfg.show_group)
            cfg.group_label = _ds("group_label", cfg.group_label)
            cfg.show_place = _db("show_place", cfg.show_place)
            cfg.place_label = _ds("place_label", cfg.place_label)
            cfg.show_time_shift = _db("show_time_shift", cfg.show_time_shift)
            cfg.time_shift_label = _ds("time_shift_label", cfg.time_shift_label)
            cfg.stretch = _db("stretch", cfg.stretch)
            cfg.print_dnf = _db("print_dnf", cfg.print_dnf)
            cfg.print_dns = _db("print_dns", cfg.print_dns)
            cfg.print_dsq = _db("print_dsq", cfg.print_dsq)
            cfg.start_protocol_file = _ds(
                "start_protocol_file", cfg.start_protocol_file
            )
            cfg.group_time_file = _ds("group_time_file", cfg.group_time_file)
            cfg.finish_time_file = _ds("finish_time_file", cfg.finish_time_file)
            cfg.group_protocol_file = _ds(
                "group_protocol_file", cfg.group_protocol_file
            )
            cfg.absolute_protocol_file = _ds(
                "absolute_protocol_file", cfg.absolute_protocol_file
            )
            cfg.remote_points_path = _ds("remote_points_path", cfg.remote_points_path)
            cfg.n_remote_points = _di("n_remote_points", cfg.n_remote_points)
            cfg.start_list_action = _ds("start_list_action", cfg.start_list_action)
            cfg.group_times_action = _ds("group_times_action", cfg.group_times_action)
            cfg.result_times_action = _ds(
                "result_times_action", cfg.result_times_action
            )
            cfg.remote_points_action = _ds(
                "remote_points_action", cfg.remote_points_action
            )
            cfg.ftp_path = _ds("ftp_path", cfg.ftp_path)
            cfg.ftp_login = _ds("ftp_login", cfg.ftp_login)
            cfg.ftp_password = _ds("ftp_password", cfg.ftp_password)
            cfg.disable_dnf = _db("disable_dnf", cfg.disable_dnf)
            cfg.disable_dsq = _db("disable_dsq", cfg.disable_dsq)
            cfg.use_file_logger = _db("use_file_logger", cfg.use_file_logger)
            cfg.use_interface_logger = _db(
                "use_interface_logger", cfg.use_interface_logger
            )
            cfg.errors_warnings_only = _db(
                "errors_warnings_only", cfg.errors_warnings_only
            )
            cfg.check_laps_difference = _db(
                "check_laps_difference", cfg.check_laps_difference
            )
            cfg.laps_difference_pct = _di(
                "laps_difference_pct", cfg.laps_difference_pct
            )
            cfg.use_start_check_list = _db(
                "use_start_check_list", cfg.use_start_check_list
            )
            cfg.start_check_list_action = _ds(
                "start_check_list_action", cfg.start_check_list_action
            )
            cfg.start_check_list_file = _ds(
                "start_check_list_file", cfg.start_check_list_file
            )
            cfg.start_registration_period = _df(
                "start_registration_period", cfg.start_registration_period
            )
            cfg.bottom_text = _ds("bottom_text", cfg.bottom_text)
            cfg.template_file = _ds("template_file", cfg.template_file)
            cfg.use_buttons_label = _ds("use_buttons_label", cfg.use_buttons_label)
            cfg.use_all_buttons_label = _ds(
                "use_all_buttons_label", cfg.use_all_buttons_label
            )
            cfg.lap_rank_label = _ds("lap_rank_label", cfg.lap_rank_label)
            cfg.lap_finish_rank_label = _ds(
                "lap_finish_rank_label", cfg.lap_finish_rank_label
            )
            cfg.weather_label = _ds("weather_label", cfg.weather_label)
            cfg.track_conditions_label = _ds(
                "track_conditions_label", cfg.track_conditions_label
            )
            cfg.organizer_label = _ds("organizer_label", cfg.organizer_label)
            cfg.overall_results_label = _ds(
                "overall_results_label", cfg.overall_results_label
            )
            cfg.http_site_url = _ds("http_site_url", cfg.http_site_url)
            cfg.http_upload_token = _ds("http_upload_token", cfg.http_upload_token)
            cfg.start_list_source = _ds("start_list_source", cfg.start_list_source)
            cfg.group_times_source = _ds("group_times_source", cfg.group_times_source)
            cfg.finish_times_source = _ds(
                "finish_times_source", cfg.finish_times_source
            )
            cfg.remote_points_source = _ds(
                "remote_points_source", cfg.remote_points_source
            )
            cfg.http_is_live = _db("http_is_live", cfg.http_is_live)
            cfg.http_stage_label = _ds("http_stage_label", cfg.http_stage_label)
            cfg.http_section = _di("http_section", FIRST_SECTION)
            cfg.http_protocol_format = normalize_protocol_format(
                _ds("http_protocol_format", cfg.http_protocol_format)
            )
            cfg.protocol_language = _ds("protocol_language", cfg.protocol_language)
            if "http_groups_action" in d or "http_absolute_action" in d:
                cfg.http_groups_action = normalize_http_action(
                    _ds("http_groups_action", cfg.http_groups_action)
                )
                cfg.http_absolute_action = normalize_http_action(
                    _ds("http_absolute_action", cfg.http_absolute_action)
                )
            elif "upload_http_groups" in d or "upload_http_absolute" in d:
                cfg.http_groups_action, cfg.http_absolute_action = migrate_http_actions(
                    _db("upload_http_groups"), _db("upload_http_absolute")
                )

        if first_line != KEY_VALUE_HEADER:
            cfg.attempt_rules_json = d.get("attempt_rules_json", "[]")
            cfg.write_seeding_protocol = d.get("write_seeding_protocol", "0") == "1"
            cfg.seeding_protocol_file = d.get("seeding_protocol_file", "")
            cfg.eliminator_ladder_file = d.get(
                "eliminator_ladder_file", cfg.eliminator_ladder_file
            )
            cfg.not_ridden_label = d.get("not_ridden_label", cfg.not_ridden_label)
            cfg.eliminator_small_final = d.get("eliminator_small_final", "1") == "1"
            cfg.eliminator_seeding = normalize_seeding(d.get("eliminator_seeding", ""))
            cfg.eliminator_laps = max(_di("eliminator_laps", 1), 1)
            cfg.show_qualification_place = d.get("show_qualification_place", "1") == "1"
            cfg.qualification_place_label = d.get(
                "qualification_place_label", cfg.qualification_place_label
            )
            cfg.disable_dns = d.get("disable_dns", "0") == "1"
            cfg.merge_by_id = d.get("merge_by_id", "0") == "1"
            cfg.publish_delay_minutes = delay_minutes(
                d.get("publish_delay_minutes", "0")
            )
            cfg.hide_latest_gate = d.get("hide_latest_gate", "0") == "1"
        if not 0 <= cfg.pack_gap_seconds <= 2147483647:
            cfg.pack_gap_seconds = 10
        if not FIRST_SECTION <= cfg.http_section <= LAST_SECTION:
            cfg.http_section = FIRST_SECTION
        self._migrate_qualification_race_type()
        self._fold_cfg_line_breaks()
        if not cfg.is_number_of_tries():
            self._validate_attempt_rules()
        self._apply_template()
        self._sync_ui_from_cfg()
        self._on_refresh_toggled(self._cfg.auto_refresh_enabled)

    def _on_load_race_info(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Load race info", "", "Text files (*.txt)"
        )
        if not path:
            return
        self._load_race_info_from_path(path)

    def _try_auto_load(self) -> None:
        auto_path = app_path("fpg_info.txt")
        if auto_path.exists():
            self._load_race_info_from_path(str(auto_path))
        else:
            self._apply_template()

    def _sync_named_widgets(self, cfg: RaceConfig) -> None:
        for w_le in self.findChildren(QLineEdit):
            name = w_le.objectName()
            if name and hasattr(cfg, name):
                w_le.blockSignals(True)
                w_le.setText(sanitize_config_line(str(getattr(cfg, name) or "")))
                w_le.blockSignals(False)
        for w_sb in self.findChildren(QSpinBox):
            name = w_sb.objectName()
            if name and hasattr(cfg, name):
                w_sb.blockSignals(True)
                w_sb.setValue(int(getattr(cfg, name) or 0))
                w_sb.blockSignals(False)
        for w_dsb in self.findChildren(QDoubleSpinBox):
            name = w_dsb.objectName()
            if name and hasattr(cfg, name):
                w_dsb.blockSignals(True)
                w_dsb.setValue(float(getattr(cfg, name) or 0.0))
                w_dsb.blockSignals(False)
        for w_cb in self.findChildren(QCheckBox):
            name = w_cb.objectName()
            if name and hasattr(cfg, name):
                w_cb.blockSignals(True)
                w_cb.setChecked(bool(getattr(cfg, name)))
                w_cb.blockSignals(False)

    def _sync_ui_from_cfg(self) -> None:
        cfg = self._cfg
        self._sync_named_widgets(cfg)
        self._attempt_rules_editor.set_rules_json(cfg.attempt_rules_json)
        self._attempt_rules_editor.setVisible(cfg.is_number_of_tries())
        self._seeding_row.setVisible(not cfg.is_eliminator_finals())
        self._edit_seeding.setEnabled(cfg.write_seeding_protocol)
        self._btn_seeding.setEnabled(cfg.write_seeding_protocol)
        self._chk_small_final.setChecked(cfg.eliminator_small_final)
        self._combo_seeding.setCurrentText(normalize_seeding(cfg.eliminator_seeding))
        self._spin_laps.setValue(max(cfg.eliminator_laps, 1))
        self._sync_ladders_row()
        if hasattr(self, "_combo_race_type"):
            self._combo_race_type.blockSignals(True)
            self._combo_race_type.setCurrentText(cfg.race_type)
            self._combo_race_type.blockSignals(False)
        if hasattr(self, "_combo_start_source"):
            self._combo_start_source.blockSignals(True)
            self._combo_start_source.setCurrentText(cfg.start_list_source)
            self._combo_start_source.blockSignals(False)
        for ivar, attr in (
            ("_combo_group_source", "group_times_source"),
            ("_combo_finish_source", "finish_times_source"),
            ("_combo_rp_source", "remote_points_source"),
            ("_combo_http_groups_action", "http_groups_action"),
            ("_combo_http_absolute_action", "http_absolute_action"),
            ("_combo_protocol_format", "http_protocol_format"),
        ):
            combo = getattr(self, ivar, None)
            if combo is not None:
                combo.blockSignals(True)
                combo.setCurrentText(getattr(cfg, attr))
                combo.blockSignals(False)
        if hasattr(self, "_spin_refresh"):
            self._spin_refresh.blockSignals(True)
            self._spin_refresh.setValue(cfg.auto_refresh_interval or 30)
            self._spin_refresh.blockSignals(False)
        if hasattr(self, "_chk_refresh"):
            self._chk_refresh.blockSignals(True)
            self._chk_refresh.setChecked(cfg.auto_refresh_enabled)
            self._chk_refresh.blockSignals(False)
        if hasattr(self, "_combo_scl_action"):
            self._combo_scl_action.setEnabled(cfg.use_start_check_list)
        if hasattr(self, "_spin_srp"):
            self._spin_srp.setEnabled(cfg.use_start_check_list)
        if hasattr(self, "_spin_pack_gap"):
            self._spin_pack_gap.setEnabled(cfg.send_absolute_statistics)
        self._sync_ftp_combos_from_cfg(cfg)

    def _sync_ftp_combos_from_cfg(self, cfg: RaceConfig) -> None:
        for ivar, attr in (
            ("_combo_start_action", "start_list_action"),
            ("_combo_group_action", "group_times_action"),
            ("_combo_result_action", "result_times_action"),
            ("_combo_rp_action", "remote_points_action"),
            ("_combo_scl_action", "start_check_list_action"),
        ):
            if hasattr(self, ivar):
                combo = getattr(self, ivar)
                combo.blockSignals(True)
                combo.setCurrentText(getattr(cfg, attr))
                combo.blockSignals(False)

    def _apply_template(self) -> None:
        st = load_template(self._cfg.template_file) if self._cfg.template_file else None
        self._cfg.styles = st if st is not None else HtmlStyles()

    def _search_log(self) -> None:
        term = self._log_search.text().lower()
        if not term:
            return
        count = self._log_list.count()
        start = (
            self._log_list.currentRow() + 1 if self._log_list.currentRow() >= 0 else 0
        )
        for offset in range(count):
            idx = (start + offset) % count
            item = self._log_list.item(idx)
            if item and term in item.text().lower():
                self._log_list.setCurrentRow(idx)
                return
        QMessageBox.information(self, "Search", "No matches found.")
