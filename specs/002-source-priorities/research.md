# Research: decisions of the plan and their reasons

Facts about the program are from its code on 2026-12-14 (main fe33b3b).

## R1. Where the priorities are resolved

- **Decision**: a step of its own, `app/sources.py`, between reading the streams and `calculate_protocol`. It
  takes each stream's marks with their sources and the start list (to know a stage rider's numbers), and hands
  the calculation the lists it takes today -- `finish_list`, `remote_points`, `group_list` -- with the marks set
  aside left out.
- **Why**: the calculation (`app/calculator.py`), the checks, the protocols and the live statistics then stay as
  they are, and a run with one source, or sources of one priority, is byte for byte today's (SC-003,
  constitution IV).
- **Weighed**: priorities inside the lap loop of `calculate_protocol` -- one rule spread over the calculation,
  the double-marks report and the start-check list.

## R2. The rule of choice

- **Which marks**: within one stream (the finish line, a control point), the `finish` and `nextLap` marks of one
  rider -- his number, or any number of his stage line (`is_same_competitor`) -- in time order. `DSQ` and
  `nextStage` marks are never grouped and never set aside (FR-010), as the double-marks report compares
  `finish` and `nextLap` alone (`calculator.report_double_marks`).
- **A group**: a mark and every later mark within "Minimal lap time" of that first mark -- measured from the
  group's first mark, not from mark to mark; the next mark after the window begins the next group (FR-003).
- **The choice**: of a group, every mark of the smallest priority number present is kept; every mark of a
  larger number is set aside, one WARNING each naming the number, the point, both times and both sources
  (FR-006). So marks of one priority are all kept, and today's checks see them as today -- a backup at the same
  number still gives today's ERROR of a crossing recorded twice, whatever a less trusted source adds (FR-004).
- "Minimal lap time" empty or 0: no group has two marks, nothing is set aside -- today's run.
- **Groups' starts**: of one group's lines from sources of different priorities the smallest number's are kept,
  the others a WARNING (FR-005); lines of one priority stay as today, two of them the ERROR they are today.
- **Number of Tries and Eliminator Finals** keep today's run: in Number of Tries "Minimal lap time" is the
  shortest attempt, not a window of one crossing, and a start and a finish of two attempts may fall inside it;
  Eliminator Finals read their files by a way of their own. A run of either with sources of different
  priorities says once in the log that the priorities were not applied (WARNING). The spec's assumptions say so.

## R3. Where a source's device and priority live, without the site

- **Decision**: beside a stream's file `X.txt` (the finish file, the groups file, a control point's
  `results_<n>.txt`) a folder `X.sources/` may hold one sub-folder a device, holding the device's lines and,
  beside them, its sidecar naming its device, priority and stream (contract:
  [local-sources.md](contracts/local-sources.md)). The chronometers and the photo finish write that sidecar beside
  their own files, so a referee who has no site copies a device's file and its sidecar into a sub-folder of their
  own naming -- no renaming, no editing.
- **Why**: no line format changes (constitution II), so every older tool and version reads every file as before;
  a sub-folder a device keeps two chronometers' `results.txt` apart.
- **Weighed**: a fifth field on every line naming the source -- a contract change for every tool of the set; a
  list of files a stream in the settings -- one more list per stream, per control point too, in `fpg_info.txt`.

## R4. A stream's file and its folder together

The run reads; it never writes a stream's file from the folder (constitution II: the program writes into an input
file only where the referee chose to download or merge into it).

1. A stream whose folder is absent or holds no device is read from its file, as today.
2. A stream whose folder holds devices is read from the folder when the file is absent or empty, or when the file
   is exactly what the last download wrote -- a fetch from the site or an FTP action on the stream, each of which
   writes the file as today and records its checksum in `X.sources/written.txt`.
3. Otherwise -- the referee changed the file by hand since, or put lines there no download wrote -- the file is
   read, as today, and the log says that the priorities of that stream were not applied and why (WARNING).

Where the devices read all have one priority, their lines are taken in the order the file has them (2, after a
download) or in their folders' order by name (a folder the referee made): today's order, so a run with equal
priorities is today's run.

## R5. The site's answers

- **Decision**: `http_io` keeps, for every stream, each device's id, lines and priority from the answer's
  `devices` -- and for the control points from each point's `devices`, where today only the point's joined `items`
  are read (contract: [site-streams.md](contracts/site-streams.md)). A device without `priority` (a site before
  the field) has the default, 50. The devices' order is the site's, as today; the download writes it into
  `written.txt`.
- **The online judge** is the device whose id is `online-judge`, the site's own (cycling-site
  `specs/447-online-judge/contracts/timing-streams.md`).
- **A fetch** replaces the sub-folders it wrote before (named `site-<id>`) and leaves the referee's own; a device
  no longer on the site loses its sub-folder.

## R6. A track's time in the protocols

- **Decision**: a crossing keeps its source through the calculation (`FinishCompetitorElement.source`, and the
  crossing and split arrays of `FinishProtocolElement` beside them). Every cell that shows a time made from a
  crossing -- a lap (`lap_parts`), a split (`split_text`), the result (`result_parts`) and Custom Start's start
  (`time_shift_text`) -- is marked `from_track` when that crossing is the online judge's while another source
  timed the same point in the run (FR-007). The HTML and the document show the time followed by ` *` and, under
  the table, "* the time is taken from the rider's track" in the protocol's language; an event timed by the
  online judge alone shows no sign and one line saying its times come from tracks.
- **Why**: one place works the flag out for both outputs (constitution IV); an asterisk is used by no cell of
  the protocols today (checked in `protocol_rows.py`, `html_writer.py`, `protocol_document.py`).

## R7. The delay, counted in UTC

- **Decision**: a setting in whole minutes, none by default. A run with it keeps only the crossing streams' marks
  -- of the finish line and the control points, `DSQ` marks too, as a judge's mark says where a rider was --
  whose moment is earlier than now less the delay. A mark's `D H:M:S.mmm` is the computer's local time (the
  maintainer, 2026-12-14: the timing programs write in the generator's zone, the site writes the online judge's
  in the event's); it is brought to UTC by the computer's zone, and compared with the clock's UTC. In the hour
  that happens twice when summer time ends, the later of its two readings is taken, and a time in the hour that
  is skipped when it begins is read as after the jump -- each the reading that holds a mark back longer. Group
  starts are not held back: a start says nothing of where a rider is.
- **A mark with no day** (an older file, a line typed by hand) cannot be placed in time: with a delay on it is held
  back and named in the log (WARNING).

## R8. "Do not show a rider's latest gate"

- **Decision**: a setting, off by default. A run with it:
  1. calculates once on every mark (after the priorities, before the delay) to learn who has finished -- a rider
     whose laps are all completed by counted crossings (`lap_completed` of his last lap), not the `finished`
     flag, which "Disable DNF" sets for everyone;
  2. of each rider who has not finished, sets aside his latest gate: the point (the finish line or a control
     point) of his latest `finish` or `nextLap` mark, and every mark of his at that point within "Minimal lap
     time" of it -- one gate, however many devices marked it; `DSQ` and `nextStage` marks stay;
  3. then applies the delay (R7) to what is left;
  4. and calculates again.
  A finished rider keeps every mark, held back by the delay alone (FR-012). With a rider who passed points 1, 2
  and 3, point 2 ten minutes ago and a delay of thirty: point 3 is his latest gate, point 2 is held back by the
  delay, point 1 is shown (spec, US6 scenario 3).
- **Why**: the maintainer's two guards, in their order (2026-12-14): the latest gate first, the delay on the
  gates before it.

## R9. FTP

- **Decision**: where a stream is downloaded from FTP and the server has `X.sources/`, its device files are
  handled by the stream's action as the stream's file is -- "Download" replaces each local device file with the
  server's, "Merge" adds the server's lines to the local device file of the same sub-folder, "Merge+Remove" also
  deletes the server's device files once the local ones are written -- and the stream's file, written as today,
  has its checksum recorded (R4, rule 2).
- **Why**: FR-014: priorities with FTP as with the site. Today no timing program uploads to FTP; a server's
  folder is put there by other means.

## R10. Settings

- **Decision**: two new tags appended after the last tag of `fpg_info.txt` (`MergeByID` today; constitution
  III): `PublishDelayMinutes` (a whole number, 0 for none) and `HideLatestGate` (0 or 1). On the HTTP tab,
  beside the live statistics, with a line saying that they hold back the protocols and the statistics alike and
  that a final run is made with neither.

## R11. Where the sources disagree (FR-008)

- **Decision**: besides the WARNING of each mark set aside (R2), the log lists the riders one source marked at a
  point where another source was timing that point and did not -- a source times a point from its first to its
  last mark there in the run, so a backup switched on late lists nothing from before it began. One WARNING a
  rider and point, naming both sources; at most 50 such lines a run, then their count.
