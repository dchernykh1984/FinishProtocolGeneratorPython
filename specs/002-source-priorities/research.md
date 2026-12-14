# Research: decisions of the plan and their reasons

Facts about the program are from its code on 2026-12-14 (main fe33b3b).

## R1. Where the priorities are resolved

- **Decision**: a step of its own, `app/sources.py`, between reading the streams and `calculate_protocol`. It
  takes each stream's marks with their sources and hands the calculation the lists it takes today --
  `finish_list`, `remote_points`, `group_list` -- with the marks set aside left out.
- **Why**: the calculation (`app/calculator.py`), the checks, the protocols and the live statistics then stay as
  they are, and a run with one source, or sources of one priority, is byte for byte today's (SC-003,
  constitution IV).
- **Weighed**: priorities inside the lap loop of `calculate_protocol` -- the loop takes the first mark after the
  previous crossing and drops the next one inside "Minimal lap time"; teaching it sources would spread one rule
  over the calculation, the double-marks report and the start-check list.

## R2. The rule of choice

- Within one stream (the finish line, a control point), the marks of one number are taken in time order and
  grouped: a mark and those after it closer than "Minimal lap time" are one crossing (FR-003). Of a group whose
  marks come from sources of different priorities, the smallest number's mark is kept -- the earliest among its
  equals -- and the others are set aside, each a WARNING naming the number, the point, both times and both
  sources (FR-006). Marks of one priority are all kept, so today's checks see them as today (FR-004).
- "Minimal lap time" empty or 0: no group has two marks, nothing is set aside -- today's run (FR-003).
- `DSQ` marks are never set aside, whatever their source (FR-010).
- **Groups' starts**: of one group's lines from sources of different priorities the smallest number's is kept,
  the others are a WARNING (FR-005); lines of one priority stay as today, two of them the ERROR they are today.

## R3. Where a source's device and priority live, without the site

- **Decision**: beside a stream's file `X.txt` (the finish file, the groups file, a control point's
  `results_<n>.txt`) a folder `X.sources/` may hold one sub-folder a device. A device's sub-folder holds its lines
  in `<stem>.txt` and, beside it, `<stem>.source.txt`: `key=value` lines naming the device, its priority and
  which stream its lines are (contract: [local-sources.md](contracts/local-sources.md)). The chronometers and
  the photo finish write that sidecar beside their own files, so a referee who has no site copies a device's
  results file and its sidecar into a sub-folder of their own naming -- no renaming, no editing.
- **Why**: no line format changes (constitution II), so every older tool and version reads every file as
  before; a sub-folder a device keeps two chronometers' `results.txt` apart.
- **Weighed**: a fifth field on every line naming the source -- the chronometers, the photo finish and older
  versions of this program read those lines, and a field more is a contract change for all of them; a list of
  files a stream in the settings -- one more list per stream to keep in `fpg_info.txt`, per control point too.

## R4. A stream's file and its folder together

- **Decision**:
  1. a stream whose folder is absent or holds no device is read from its file, as today;
  2. a stream whose folder holds devices is read from the folder when its file is absent, empty, or exactly what
     this program last wrote from that folder -- its checksum is kept in `X.sources/written.txt` --, and the file
     is then written anew as all devices' lines joined, for an older version and for the eye;
  3. otherwise -- the referee changed the file by hand since, or put lines there this program did not write --
     the file is read, as today, and the log says that the priorities of that stream were not applied and why
     (WARNING).
- **Why**: a referee's correction typed into the file is never overwritten by a join (constitution V); the
  folder is used only where the file says nothing else.
- **A fetch from the site** writes the folder (one sub-folder a device, replaced as a whole) and the joined file
  as today, and records the file's checksum.

## R5. The site's answers

- **Decision**: `http_io` keeps, for every stream, each device's id, lines and priority from the answer's
  `devices` -- and for the control points from each point's `devices`, where today only the point's joined
  `items` are read (contract: [site-streams.md](contracts/site-streams.md)). A device without `priority` (a site
  before the field) has the default, 50.
- **The online judge** is the device whose id is `online-judge`, the site's own (cycling-site
  `specs/447-online-judge/contracts/timing-streams.md`).

## R6. A track's time in the protocols

- **Decision**: a crossing keeps its source through the calculation (`FinishCompetitorElement.source`, and the
  crossing and split arrays of `FinishProtocolElement` beside them). `protocol_rows.lap_parts` and `split_text`
  report `from_track` for a lap or a split whose closing crossing is the online judge's while another source
  timed the same point in the run (FR-007). The HTML and the document show the time followed by ` *` and, under
  the table, "* the time is taken from the rider's track" in the protocol's language; an event timed by the
  online judge alone shows no sign and one line saying its times come from tracks.
- **Why**: one place works the flag out for both outputs (constitution IV); an asterisk is used by no cell of
  the protocols today (checked in `protocol_rows.py`, `html_writer.py`, `protocol_document.py`).

## R7. The delay, counted in UTC

- **Decision**: a setting in whole minutes, none by default. A run with it reads every crossing mark -- of the
  finish line and the control points, `DSQ` marks too, as a judge's mark says where a rider was -- and keeps
  only those whose moment is earlier than now less the delay. A mark's `D H:M:S.mmm` is the computer's local
  time (the maintainer, 2026-12-14: the timing programs write in the generator's zone, the site writes the
  online judge's in the event's); it is brought to UTC by the computer's zone at that moment, and compared with
  the clock's UTC, so summer time changing in the middle of a race does not shift the delay. Group starts are
  not held back: a start says nothing of where a rider is.
- **A mark with no day** (an older file, a line typed by hand) cannot be placed in time: with a delay on it is
  held back and named in the log (WARNING).
- **Weighed**: comparing local times as they are -- an hour off on the night summer time ends.

## R8. "Do not show a rider's latest gate"

- **Decision**: a setting, off by default. A run with it calculates once as it would without it, to learn who
  has finished; it then sets aside, of each rider who has not, the latest of their crossing marks of any point,
  and calculates again. A finished rider keeps every mark (the maintainer, 2026-12-14). With the delay on as
  well, the delay is applied first.
- **Why**: "finished" is the calculation's to say (laps, the finish mark, the race type); two passes keep that
  in one place.

## R9. FTP

- **Decision**: where a stream is downloaded from FTP, the server's `X.sources/` folder, when it has one, is
  downloaded into the local one by the stream's action -- "Download" replaces the local folder, "Merge" adds the
  server's device sub-folders, replacing those of the same name.
- **Why**: FR-014: priorities with FTP as with the site.

## R10. Settings

- **Decision**: two new tags appended after the last tag of `fpg_info.txt` (constitution III):
  `PublishDelayMinutes` (a whole number, 0 for none) and `HideLatestGate` (0 or 1). On the HTTP tab, beside the
  live statistics, with a line saying that they hold back the protocols and the statistics alike and that a
  final run is made with neither.
