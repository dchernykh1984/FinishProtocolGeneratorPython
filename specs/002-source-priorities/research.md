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

- **Which marks**: within one stream (the finish line, a control point), every mark of one rider -- his number,
  or any number of his stage line (`is_same_competitor`) -- that the lap loop counts as a crossing: every mark
  but `DSQ` -- `finish`, `nextLap`, `nextStage` and a line with no action (`calculator.py`, the lap loop; `files.md`).
  A `DSQ` mark is never grouped and never set aside (FR-010). A `finish` or `nextStage` mark set aside is named
  with its action in its WARNING.
- **A group**: a mark and every later mark within "Minimal lap time" of that first mark -- measured from the
  group's first mark, not from mark to mark; the next mark after the window begins the next group (FR-003).
- **The choice**: of a group, every mark of the smallest priority number present is kept; every mark of a
  larger number is set aside, one WARNING each naming the number, the point, both times and both sources
  (FR-006) -- at most 50 such lines a run, then their count. So marks of one priority are all kept, and today's
  checks see them as today -- a backup at the same number still gives today's ERROR of a crossing recorded twice,
  whatever a less trusted source adds (FR-004).
- **The order**: the groups are found on a copy sorted by time; the calculation gets the marks in the order they
  were read (R4) with those set aside taken out, since the order decides results today -- a control point takes
  the first mark in the list inside its lap's window, a group its first line, and the groups' tables print in the
  lines' order.
- "Minimal lap time" empty or 0: no group has two marks, nothing is set aside -- today's run.
- **Groups' starts**: of one group's lines from sources of different priorities the smallest number's are kept,
  the others a WARNING (FR-005); lines of one priority stay as today, two of them the ERROR they are today.
- **Number of Tries and Eliminator Finals** keep today's run: in Number of Tries "Minimal lap time" is the
  shortest attempt, not a window of one crossing, and a start and a finish of two attempts may fall inside it;
  Eliminator Finals read their files by a way of their own. A run of either with sources of different
  priorities says once in the log that the priorities were not applied (WARNING). The spec's assumptions say so.
  The delay (R7) holds for them as for every run; "do not show a rider's latest gate" (R8) does not -- their
  crossings are attempts and heats, not gates on a course -- and the log says so once when it is on. Eliminator
  Finals read the stream's file alone: a stream that has only a folder (R4) gives them nothing, said once.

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

The stream's file stays the stream's list, as today; its folder says who made each line and adds what the file
lacks. The run reads; it never writes a stream's file (constitution II: the program writes into an input file only
where the referee chose to download or merge into it).

1. **The file's lines**, every one, in the file's order, as today. Each is a mark of the device whose data file in
   `X.sources/` holds that line -- counted by how many times each holds it, so two identical lines of two devices
   are one each --; a line in no device's file is the file's own: of the device its own sidecar names
   (`X.source.txt`, a chronometer writing `X.txt` itself), else of the file, at the default priority 50.
2. **Lines a device has that the file lacks** follow, in the sub-folders' order by name, each in its file's
   order -- from the sub-folders the referee made or an FTP action wrote. Not from the site's (`site-` names): a
   fetch writes their lines into `X.txt` itself, so a line the referee took out of `X.txt` stays out, and an
   emptied `X.txt` brings no fetched mark back. The log says how many lines each device added (INFO).
3. **No file**: the devices' lines alone, by rule 2 -- a meeting the referee builds from the devices' files.

So a stream with no folder is read as today, a fetched stream is read in the file's order whatever its devices,
and a hand correction of the file is kept: a line changed by hand is the file's own, a line removed stays out.

## R5. The site's answers

- **Decision**: `http_io` keeps, for every stream, each device's id, lines and priority from the answer's
  `devices` -- and for the control points from each point's `devices`, where today only the point's joined `items`
  are read (contract: [site-streams.md](contracts/site-streams.md)). A device without `priority` (a site before
  the field) has the default, 50.
- **A fetch** writes the stream's file as today -- the devices' lines joined in the site's order, which is the
  joined `items` the site gives -- and each device's lines with its sidecar into `X.sources/site-<safe id>/`
  (the contract's name). It replaces every sub-folder whose name begins with `site-` -- a device no longer on the
  site loses its own -- and leaves every other; the contract keeps names beginning with `site-` for the fetch.
- **The online judge** is the device whose id is `online-judge`, the site's own (cycling-site
  `specs/447-online-judge/contracts/timing-streams.md`).

## R6. A track's time in the protocols

- **Decision**: a crossing keeps its source through the calculation (`FinishCompetitorElement.source`, and the
  crossing and split arrays of `FinishProtocolElement` beside them). Every cell that shows a time made from a
  crossing -- a lap (`lap_parts`), a split (`split_text`), the result (`result_parts`) and Custom Start's start
  (`time_shift_text`) -- is marked `from_track` when that crossing is the online judge's while another source
  timed the same point in the run (FR-007). The HTML and the document show the time followed by ` *` and, under
  the table, "* the time is taken from the rider's track" in the protocol's language; an event timed by the
  online judge alone shows no sign and one line saying its times come from tracks.
- **A time of two crossings** -- a lap, a control point's segment, a Custom Start result -- is marked when either
  of them is the online judge's under that rule. A group's start taken from the online judge's line, where
  another source gave starts in the run, is marked where the protocol shows that start.
- **SC-003** is for runs without the online judge's marks: with them the sign and the line appear even at equal
  priorities, as FR-007 and US4 ask.
- **Why**: one place works the flag out for both outputs (constitution IV); an asterisk is used by no cell of
  the protocols today (checked in `protocol_rows.py`, `html_writer.py`, `protocol_document.py`).

## R7. The delay, counted in UTC

- **Decision**: a setting in whole minutes, none by default. A run with it keeps only the crossing streams' marks
  -- of the finish line and the control points, `DSQ` marks too, as a judge's mark says where a rider was --
  whose moment is earlier than now less the delay, both in UTC. Group starts are not held back: a start says
  nothing of where a rider is.
- **A mark's moment**: a mark's `D H:M:S.mmm` is read as the computer's local standard time -- its zone's offset
  without the summer hour -- and brought to UTC by that offset. The desktop chronometer writes standard time
  unless its referee ticks "Summer time (+1h)", which is unticked at every start (WindowsChronometerPython
  `models.format_time`); a standard reading has no hour that happens twice or is skipped, so the delay is the same
  before and after summer time ends (US6 scenario 5).
- **Marks in summer wall time** -- the online judge's, which the site writes in the event's zone, and a
  chronometer's with the box ticked -- are held back up to an hour longer in summer, never released early
  (SC-005); they sit an hour from a standard-time chronometer's and do not group (R11 lists them). In a zone with no
  summer time the two are one. **Asked of the maintainer**: which of the two the timing programs and the site
  keep in a zone with summer time.
- **A mark with no day** (an older file, a line typed by hand) cannot be placed in time: with a delay on it is held
  back and named in the log (WARNING).

## R8. "Do not show a rider's latest gate"

- **Decision**: a setting, off by default. A run with it:
  1. calculates once on every mark (after the priorities, before the delay), its log not kept, to learn who has
     finished -- by the calculation's own rule with "Disable DNF" left out: all his laps completed by counted
     crossings, or a `finish` mark after his start (`calculator.py`, `scoring.md`);
  2. of each rider who has not finished, sets aside his latest gate: the point of his latest crossing (his latest
     mark but `DSQ`) and every mark of his there that belongs to that crossing -- at a control point every mark of
     his there since his last crossing of the finish line, the lap the calculation matches it to; at the finish
     line every mark within "Minimal lap time" of the latest (with it 0, the latest alone: two marks at the line
     are two laps then, as today); `DSQ` marks stay;
  3. then applies the delay (R7) to what is left;
  4. and calculates again.
  A finished rider keeps every mark, held back by the delay alone (FR-012). With a rider who passed points 1, 2
  and 3, point 2 ten minutes ago and a delay of thirty: point 3 is his latest gate, point 2 is held back by the
  delay, point 1 is shown (spec, US6 scenario 3).
- **Why**: the maintainer's two guards, in their order (2026-12-14): the latest gate first, the delay on the
  gates before it.
- **Asked of the maintainer**: in that order the gate before the latest appears the moment the rider crosses the
  next one -- point 2, passed forty minutes ago with a delay of thirty, appears when he crosses point 3 -- so an
  observer learns that he has just crossed a gate: US6 scenario 3 and SC-005 cannot both hold. The other order --
  the delay first, then the latest of what it leaves -- never tells of a recent crossing, but shows this rider
  nothing until point 2 is older than the delay. The plan follows US6 scenario 3 until they answer.

## R9. FTP

- **Decision**: where a stream is downloaded from FTP and the server has `X.sources/`, each of its sub-folders is
  handled by the stream's action as the stream's file is -- "Download" replaces the local sub-folder of that name
  with the server's, "Merge" adds the server's lines to the local device file of the same sub-folder and replaces
  its sidecar with the server's (a sidecar is never merged line by line), "Merge+Remove" also deletes the server's
  device files once the local ones are written. Sub-folders whose names begin with `site-` are the fetch's and are
  left alone. The stream's file is written as today, and R4 reads the two together.
- **Why**: FR-014: priorities with FTP as with the site. Today no timing program uploads to FTP; a server's
  folder is put there by other means.

## R10. Settings

- **Decision**: two new tags appended after the last tag of `fpg_info.txt` (`MergeByID` today; constitution
  III): `PublishDelayMinutes` (a whole number, 0 for none) and `HideLatestGate` (0 or 1). On the HTTP tab,
  beside the live statistics, with a line saying that they hold back the protocols and the statistics alike and
  that a final run is made with neither.

## R11. Where the sources disagree (FR-008)

- **Decision**: besides the WARNING of each mark set aside (R2), for each rider, point and pair of sources timing
  that point -- a source times a point from its first to its last mark there in the run, so a backup switched on
  late is compared only from when it began --, the marks of each within the other's span are counted; where the
  counts differ, one WARNING names the rider, the point, both sources and both counts, and, with "Minimal lap
  time" set, the times of the crossings one source has and the other has no mark within that window of. At most 50
  such lines a run, then their count.
