# Implementation Plan: Timing sources with priorities, marks that came from a track, and a delay

**Branch**: `docs/source-priorities-spec` | **Date**: 2026-12-14 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/002-source-priorities/spec.md`

**Status**: A plan only, made at the maintainer's word of 2026-12-14. No code is written until they say so.

## Summary

Every mark a run reads now knows its source -- a timing device and that device's priority, a smaller number the
more trusted. A new step between reading the streams and the calculation resolves them: of two marks of one
rider at one point closer than "Minimal lap time" from sources of different priorities it keeps the smaller
number's and sets the other aside with a WARNING; of one group's starts likewise. It also applies the two guards
for what is published -- the delay and "do not show a rider's latest gate". The calculation, the checks, the
protocols and the live statistics then run as today on what the step kept (constitution IV: one calculation).
The sources come from the site's answers -- each device's lines and priority -- and, without the site, from a
folder of device files beside each stream's file, which the chronometers and the photo finish fill with a
sidecar naming their device and priority. A crossing of the site's online judge, the device `online-judge`, is
marked in the protocols where other sources timed the same point. Decisions in [research.md](research.md), the
entities in [data-model.md](data-model.md), the files and the site's answers in [contracts/](contracts/), the
proofs in [quickstart.md](quickstart.md).

## Technical Context

**Language/Version**: Python 3.14, PySide6, run through `uv` (the program as it is).

**Primary Dependencies**: none new; the standard library for HTTP, `ftplib` for FTP.

**Storage**: the race's files next to the program (constitution I); new: a folder of device files beside a
stream's file, and two settings appended to `fpg_info.txt`.

**Testing**: pytest with the 90% gate; the golden protocols (`data/*.html`, `tests/fixtures/golden/`) must not
change for a run with one source and no guard (SC-003).

**Target Platform**: Windows (x64, ARM64), macOS (Apple Silicon), Linux (x86_64, ARM64), portable builds.

**Project Type**: desktop application.

**Performance Goals**: a run with ten sources of a thousand marks each takes no perceptibly longer than today;
its WARNINGs go to the run's log in one block.

**Constraints**: older versions of the program and of the other tools read every file this one writes (constitution
II and III); the line formats `number#time#action#` and `group#time#` do not change.

**Scale/Scope**: a race of up to a few thousand riders, a few sources a point.

## Constitution Check

*GATE: passed before Phase 0; re-checked after Phase 1 -- no violations.*

| Principle | How the plan keeps it |
| --- | --- |
| I. Offline first | Sources fetched from the site are written into local files -- the stream's file as today and a folder of device files -- and the run reads the files only. |
| II. The input files are shared contracts | No line format changes; a source's device and priority travel in a sidecar file beside its lines. |
| III. Old files stay readable | The joined stream file is still written for an older version; the two new settings are appended as the last tags of `fpg_info.txt`. |
| IV. One calculation for every view | Priorities and guards are resolved before the calculation; `protocol_rows.py` stays the one place a cell is worked out, with one more flag. |
| V. Report, do not guess | Every mark set aside, every disagreement, and every run of Number of Tries or Eliminator Finals whose priorities were not applied is written to the log; nothing is filled in. |
| VI. A failure is reported, not fatal | An unreadable sidecar or device file is an ERROR; that stream is read with the devices that could be read, without priorities (R4 rule 4); the run goes on. |
| VII. Behaviour is proven by tests | Each slice names its tests; the golden protocols prove that a run without priorities or guards is byte for byte today's. |
| VIII. Plain, attributable history | One-line commits, a pull request a slice, no AI credit. |

## Project Structure

### Documentation (this feature)

```text
specs/002-source-priorities/
  spec.md
  plan.md               this file
  research.md
  data-model.md
  quickstart.md
  contracts/
    local-sources.md    the folder of device files, the sidecar, what the other tools write
    site-streams.md     what the program reads of the site's answers
  checklists/requirements.md
```

### Source Code (repository root)

```text
app/sources.py          new: a stream's marks and who made each -- the file's lines, its folder's devices, the lines
                        a device adds --, their sidecars; the choice by priority; the delay; the latest gate; the
                        disagreements
app/http_io.py          + each device's lines and priority from every stream, the points' devices too
app/ftp_io.py           + a stream's folder of device files, when the server has one
app/models.py           + a mark's and a group start's source
app/calculator.py       + a crossing keeps its source; the run's second pass for the latest gate
app/protocol_rows.py    + a lap's and a split's "from a track" flag; the line that explains it
app/html_writer.py, app/protocol_document.py   + the sign and the line, in the HTML and the document
app/live_stats.py       nothing: it is made from what the step kept
app/eliminator.py       nothing: the brackets are built once, from what the delay leaves; the heat list for the
                        chronometer is the ladders' names, which no mark changes
app/config.py, app/file_io.py, app/main_window.py   + the two settings; the run reads streams through sources.py;
                        a fetch writes the folder beside the file
specs/app/              files.md, scoring.md, site-exchange.md, protocols.md updated
tests/                  test_sources.py; fixtures with several devices; the golden protocols unchanged
```

**Structure Decision**: one new module holds the feature's rules; the existing modules gain a field or a call
where the sources enter them. The calculation's code does not learn about priorities.

## The order of work

| # | Slice | Proves | Needs |
| --- | --- | --- | --- |
| 1 | Sources with priorities: the site's devices, the local folder, the sidecar, the choice of marks and of group starts, the log | US1, US2, US3, US5 part; FR-001..FR-006, FR-009, FR-010, FR-014 | The site's priorities on the timing streams (cycling-site 447, slice 1); before that every device has the same priority and the run is today's |
| 2 | A track's time marked; the disagreements in the log | US4, US5; FR-007, FR-008 | The site's online judge (cycling-site 447, slice 4) to try it with real data; tests use fixtures |
| 3 | The delay and "do not show a rider's latest gate"; the live statistics under both | US6; FR-011..FR-013, FR-015 | -- |

The chronometers and the photo finish write the sidecar in their own pull requests (ChronometerPython
`specs/004-source-priority/`, ChronometerAndroid `specs/002-source-priority/`, PhotoFinish
`specs/015-site-upload/`); a device file without one is read at the default priority (R4 rule 4).

## Complexity Tracking

No violations to justify.
