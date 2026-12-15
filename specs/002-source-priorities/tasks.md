# Tasks: Timing sources with priorities, marks that came from a track, and a delay

**Input**: [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md),
[contracts/](contracts/), [quickstart.md](quickstart.md)

Each task is one commit or a few; tests go with the code they prove. `[P]` marks a task that touches files no
other open task touches.

## Slice 1 -- sources with priorities (US1, US2, US3, US5 part; FR-001..FR-006, FR-009, FR-010, FR-014)

- [ ] T001 `app/models.py`: a mark's and a group start's `source` (none by default), so every reader of today
  keeps working.
- [ ] T002 `app/sources.py`: `Source`; the names `side_file` gives (`X.source.txt`, `X.sources/`, a sidecar's
  data file); reading a sidecar (contract local-sources.md); tests.
- [ ] T003 `app/sources.py`: reading a stream by R4 -- the file's lines and whose each is, a device that adds,
  no file, a sub-folder that cannot be read (priorities off), `site-` and `ftp-` sub-folders; tests.
- [ ] T004 `app/sources.py`: the choice by priority (R2) -- groups within "Minimal lap time", the smallest number
  kept, a `finish` or a penalty passed to the earliest kept mark, `DSQ` never grouped, the WARNINGs in one block;
  the groups' starts (FR-005); tests.
- [ ] T005 `app/main_window.py`: the run reads the finish line, the control points and the groups through
  `sources.py` and hands the calculation what the choice kept; Number of Tries and Eliminator Finals read the file
  alone and say what they leave out and that priorities are not applied.
- [ ] T006 `app/http_io.py`, `app/main_window.py`: each device's id, lines and priority from the site's answers,
  the points' devices too; a fetch writes `X.sources/site-<safe id>-<8 hex>/` first, then `X.txt`, then removes
  its own sub-folders of devices no longer listed; tests.
- [ ] T007 `app/ftp_io.py`, `app/main_window.py`: the server's `X.source.txt` and `X.sources/` sub-folders kept
  as `ftp-<safe name>-<8 hex>/` (R9); tests.
- [ ] T008 `specs/app/files.md`, `site-exchange.md`, `scoring.md`: the folder, the sidecar, the choice.

## Slice 2 -- a track's time marked; the disagreements (US4, US5; FR-007, FR-008)

- [ ] T009 `app/calculator.py`: a crossing keeps its source beside its time (the finish line and each control
  point).
- [ ] T010 `app/protocol_rows.py`: `from_track` of a lap's time and total, a split, the result and Custom Start's
  start (R6); the run's line per marked crossing; tests.
- [ ] T011 `app/html_writer.py`, `app/protocol_document.py`: ` *` after a marked time, the sub's first line, the
  line under the table, the judge-alone line; the golden protocols unchanged; tests.
- [ ] T012 `app/sources.py`: the disagreements of R11, in one block; tests.
- [ ] T013 `specs/app/protocols.md`: the sign and the line.

## Slice 3 -- the delay and "do not show a rider's latest gate" (US6; FR-011..FR-013, FR-015)

- [ ] T014 `app/config.py`, `app/main_window.py`: `PublishDelayMinutes` and `HideLatestGate`, appended to
  `fpg_info.txt`, reset before a race's settings load, on the HTTP tab with their line; tests.
- [ ] T015 `app/sources.py`: the delay (R7) -- a mark's moment as the computer's standard time, to UTC; a mark
  with no day held back; tests.
- [ ] T016 `app/main_window.py`, `app/sources.py`: the latest gate (R8) -- a first calculation to learn who has
  finished, the latest gate of each rider still riding set aside, a DSQ's reasons without their point, a
  finished rider's marks after his finish left out; tests.
- [ ] T017 `app/eliminator.py`, `app/main_window.py`: the brackets built twice under a delay (the heat list from
  every mark, what is published from the delayed ones), heats' starts held back with their marks; tests.
- [ ] T018 `specs/app/*.md`, `README.md`: the two settings.

## Done when

`uv run pre-commit run --all-files` and `uv run pytest` pass (coverage 90% or more); the golden protocols are
unchanged; quickstart.md's checks hold.
