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
  A `DSQ` mark is never grouped and never set aside (FR-010).
- **A decision a mark carries is kept**: a `finish` mark -- a rider pulled as a finisher in Finish mode -- or a
  penalty in a mark's fourth field, set aside for its time, passes to the earliest kept mark of its group -- a
  `finish` to one of any number of the rider's stage line, as the calculation takes a finish, a penalty to one of
  the same number, as the control-point loop counts it --, whose time stays the more trusted source's: to one mark
  only, so nothing is doubled; a kept mark with a penalty of its own keeps it and the set-aside one is dropped; the
  WARNING says each, and says it when no kept mark takes it. A
  judge's decision is not a crossing (FR-010's reason), and no time is made up (FR-009). Confirmed by the
  maintainer (2026-12-14, fourth round).
- **A group**: a mark and every later mark within "Minimal lap time" of that first mark -- measured from the
  group's first mark, not from mark to mark; the next mark after the window begins the next group (FR-003).
- **The choice**: of a group, every mark of the smallest priority number present is kept; every mark of a larger
  number is set aside, one WARNING each naming the number, the point, both times and both sources (FR-006), every
  one of them, in every run's log -- each run, an auto-refresh's too, begins its log anew (`_on_generate`), so each
  holds all its own WARNINGs --, written in one block rather than a line at a time. So marks of one priority are all
  kept, and today's checks see them as today -- a backup at the same number still gives today's ERROR of a crossing
  recorded twice, whatever a less trusted source adds (FR-004).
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
  Finals and Number of Tries read the stream's file alone, as today, and say once in the log which devices' lines
  they leave out: the lines a device adds (R4, rule 2) are not
  theirs -- a main chronometer and its backup would break Number of Tries' pairing of a start and a finish --, and
  a stream that has only a folder gives them nothing, said once. The heat list Eliminator Finals write for the
  chronometer is the ladders' heat names, which no mark changes: the delay holds back what is published, not the
  next round, and the brackets are built once, from what the delay leaves.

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
   `X.sources/` holds that line -- lines compared as the program reads them, decoded and without their line ends,
   so a device's file in cp1251 with CRLF meets the file's UTF-8 with LF; counted by how many times each holds it,
   so two identical lines of two devices are one each, the earlier sub-folder by name first --; a line in no
   device's file is of the device the file's
   own sidecar names (`X.source.txt`, a chronometer writing `X.txt` itself), else of the file, at the default
   priority, 50, as any source that names none (FR-014): a line typed or corrected by hand competes as such, and
   the log says how many lines are the file's own (INFO; a WARNING where the folder holds a fetch's devices, so a
   fetch broken half-way is seen). The file's own lines time their point as any source does for the track's mark
   (R6); they are no device, so R11 compares them with none.
2. **A device none of whose lines is in the file** -- a sub-folder the referee made, or an FTP action's while the
   stream is downloaded from FTP -- adds all its lines after the file's, in the sub-folders' order by name, each in
   its file's order: a backup's marks copied in beside the main's. A device some of whose lines are in the file is
   taken as written into it: the file decides its lines, so a line the referee changed there stays so. Each
   device's verdict is a WARNING naming it and its counts -- one identical line by chance is seen there. To take a
   device out, its sub-folder is removed: lines of it all taken out of the file come back by this rule. A fetch's
   sub-folders never add, their lines being written into `X.txt` itself; nor do `ftp-` ones while the stream comes
   from the site -- left over from an earlier FTP stream, they are named in a WARNING and not read; with the
   stream's FTP action set to none they are read, as a Merge+Remove may have left the only copy there.
3. **No file**: the lines of every device in the folder that rule 2 reads, the fetch's too -- a meeting built from
   the devices' files, or a fetched stream whose `X.txt` is gone.
4. **A sub-folder that cannot be read** -- two pairs in it, a sidecar that cannot be read, a data file that cannot
   be opened -- is an ERROR naming it; that stream is read by rules 1-3 with the devices that could be read, and
   its priorities are not applied, every mark kept as at equal priorities: a device that failed is never raised
   above the others, and no stream is emptied by it. A sub-folder with no sidecar is one device at the default
   priority (a WARNING) when it holds one data file: the `.txt` file every other file there is a side file of
   (`side_file`'s `<S>.<kind>.<ending>`, an older chronometer's chip reads and beam breaks beside its results); with
   two such files it cannot be read (the ERROR above).

So a stream with no folder is read as today, a fetched stream is read in the file's order whatever its devices,
and a line the referee changed in the file stays so.

## R5. The site's answers

- **Decision**: `http_io` keeps, for every stream, each device's id, lines and priority from the answer's
  `devices` -- and for the control points from each point's `devices`, where today only the point's joined `items`
  are read (contract: [site-streams.md](contracts/site-streams.md)). A device without `priority` (a site before
  the field) has the default, 50.
- **A fetch** writes the stream's file as today -- the devices' lines joined in the site's order, which is the
  joined `items` the site gives -- and each device's lines with its sidecar into `X.sources/site-<safe id>/`
  (the contract's name): each device's files first, each in one step, then `X.txt` in one step, then the fetch's
  sub-folders of devices no longer on the site are removed -- only names of the fetch's own pattern, `site-`, the
  safe id and the 8 hex digits; any other name, `site-start/` too, is a referee's and is left. An `X.txt` the last
  fetch did not write itself, the start list's too, is copied to `temp/` before it is replaced and the log names the
  copy; if it cannot be copied, it is not replaced (the maintainer, 2026-12-24).
- **The online judge** is the device whose id is `online-judge`, the site's own (cycling-site
  `specs/447-online-judge/contracts/timing-streams.md`).

## R6. A track's time in the protocols

- **Decision**: a crossing keeps its source through the calculation (`FinishCompetitorElement.source`, and the
  crossing and split arrays of `FinishProtocolElement` beside them). Every cell that shows a time made from a
  crossing -- a lap (`lap_parts`), a split (`split_text`), the result (`result_parts`) and Custom Start's start
  (`time_shift_text`) -- is marked `from_track`, each time of a cell on its own (a lap cell's lap time and its
  running total are two flags: the ` *` follows the time it marks, and in the document the sub's first line says
  which, `* lap` or `* total`), when that crossing is the online judge's while another source -- a
  device, or the file's own lines -- timed the same point, on the marks read, kept and set aside alike, that the
  delay and the latest gate leave -- a hidden latest gate takes away every mark of its crossing, those the
  priorities set aside included --: a crossing held back changes no sign on others' times, so the sign tells of no
  recent crossing (SC-005). The HTML shows the time followed by ` *`; the document keeps the cell's `text` a plain
  time -- CupProtocolGenerator parses it as one -- and carries the sign in the cell's `sub`, as a plain string and
  its first line, so the sub's limit of ten lines (`_fit_lines`) never folds it into a joined line. Under the table,
  "* the time is taken from the rider's track" in the protocol's language; an event timed by the online judge alone --
  every crossing mark of the run the judge's, group starts aside -- shows no sign and one line saying its times come
  from tracks. A source times a point by its crossing marks: a mark that is only a `DSQ` is a decision and times
  nothing, here and in R11. Each crossing so marked is a line of the run's log
  too, naming the rider, the point and the time (FR-007, US4 scenario 1).
- **A time of two crossings** -- a lap, a control point's segment, a Custom Start result -- is marked when either
  of them is the online judge's under that rule. A group's start taken from the online judge's line, where
  another source gave starts in the run, is one of the two moments of every time computed from it -- the first lap,
  its first split, every running total from the start shown in a lap's cell, the result --, each marked so; the
  protocols print no start of their own.
- **SC-003** is for runs without the online judge's marks: with them the sign and the line appear even at equal
  priorities, as FR-007 and US4 ask.
- **Why**: one place works the flag out for both outputs (constitution IV); an asterisk is used by no cell of
  the protocols today (checked in `protocol_rows.py`, `html_writer.py`, `protocol_document.py`).

## R7. The delay, counted in UTC

- **Decision**: a setting in whole minutes, none by default. A run with it keeps only the crossing streams' marks
  -- of the finish line and the control points, `DSQ` marks too, as a judge's mark says where a rider was --
  whose moment is earlier than now less the delay, both in UTC, before the choice by priority (R2): a run
  publishes what one at now less the delay would have, so a `finish` set aside within the delay passes to no
  kept mark yet (code review, cycle 3). Group starts are not held back: a start says
  nothing of where a rider is -- but for Eliminator Finals' heats, whose starts are held back with their marks in
  what is published, so a heat ridden within the delay reads as not ridden yet, not as a heat of DNFs.
- **A mark's moment**: a mark's `D H:M:S.mmm` is read as the computer's local standard time -- its zone's offset
  without the summer hour -- and brought to UTC by that offset. The desktop chronometer writes standard time
  unless its referee ticks "Summer time (+1h)", which is unticked at every start (WindowsChronometerPython
  `models.format_time`); a standard reading has no hour that happens twice or is skipped, so the delay is the same
  before and after summer time ends (US6 scenario 5).
- **Marks in summer wall time** -- the online judge's, which the site writes in the event's zone, and a
  chronometer's with the box ticked -- are held back up to an hour longer in summer, never released early
  (SC-005); they sit an hour from a standard-time chronometer's and do not group (R11 lists them). In a zone with no
  summer time the two are one. The maintainer agreed (2026-12-14, fourth round).
- **A mark with no day** (an older file, a line typed by hand) cannot be placed in time: with a delay on it is held
  back and named in the log (WARNING).

## R8. "Do not show a rider's latest gate"

- **Decision**: a setting, off by default. A run with it:
  1. applies the delay (R7) to every mark, after the priorities;
  2. calculates once on what the delay leaves, its log not kept, to learn who has finished -- by the calculation's
     own rule with "Disable DNF" left out: all his laps completed by counted crossings, or a `finish` mark after
     his start (`calculator.py`, `scoring.md`);
  3. of each rider who has not finished, sets aside his latest gate among those marks: the point of his latest
     crossing (his latest mark but `DSQ`) and every mark of his there that belongs to that crossing -- at a control
     point every mark of his there since his last crossing of the finish line, the lap the calculation matches it
     to; at the finish line every mark within "Minimal lap time" of the latest (with it 0, the latest alone: two
     marks at the line are two laps then, as today); `DSQ` marks stay, but while a rider has a hidden latest gate
     every reason of his DSQ is printed without its point ("CP n: ..." would tell where he is or has got to);
  4. and calculates again.
  A finished rider keeps every mark the delay leaves up to his finish, and his marks after it are left out while the
  guard is on (FR-012: "everything of his up to the finish") -- a pulled rider's phone crossing CP1 as he rides on
  fills no split. With a rider who passed point 1 an hour ago, point 2
  forty minutes ago and point 3 ten minutes ago, and a delay of thirty: point 3 is held back by the delay, point 2
  is the latest of what is left and is set aside, point 1 is shown (spec, US6 scenario 3). No gate appears the
  moment a rider crosses the next one: what the run shows changes only as the delay releases marks (SC-005).
- **Why**: the maintainer's order of the two guards (2026-12-14, fourth round): the delay first, then the latest
  gate.

## R9. FTP

- **Decision**: where a stream is downloaded from FTP, the server's `X.source.txt` comes with `X.txt` -- replaced by
  the server's on Download, Merge and Merge+Remove alike, never merged, and left on the server by Merge+Remove as a
  sub-folder's sidecar is; removed only when a listing that succeeded shows the server has none, a refused or failed
  download leaving the local one with an ERROR -- and the server's `X.sources/` sub-folders are kept locally as
  `X.sources/ftp-<safe name>/` -- the server's name made safe as a fetch's id is (characters but letters, digits,
  `.`, `_` and `-` made `_`, cut to 40, then `-` and the first 8 hex digits of the SHA-256 of the whole name), so no
  name reaches outside the folder, names a file Windows refuses, or meets another on a disk that does not tell
  capitals apart. Of a server sub-folder only its pair is copied, under the fetch's own names, `lines.txt` and
  `lines.source.txt` -- a data file with no sidecar as `lines.txt` alone (R4 rule 4 reads it at 50), a sidecar with
  no data file yet (Merge+Remove's) as the sidecar alone, read as no device until its data comes, a Download keeping
  the local `lines.txt` the server no longer has (the only copy after a Merge+Remove) --; one with two pairs is an
  ERROR (R4 rule 4) and is not copied. The stream's action handles them as the stream's file: "Download" makes the
  `ftp-` sub-folders the server's, removing those the server no longer has -- all of them when a listing of the
  server's folder succeeded and shows no `X.sources/`; a listing refused leaves them and is an ERROR; a sub-folder a
  Merge+Remove wrote into is marked (`lines.kept.txt` in it, a side file of `lines.txt`, so the sub-folder
  still reads as one device) and never removed by a Download, its lines being the only
  copy, until the referee removes it --; "Merge"
  adds the server's lines to the local data file of the same sub-folder and replaces its sidecar with the server's
  (a sidecar is never merged line by line); "Merge+Remove" also deletes the server's data files once the local ones
  are written, leaving their sidecars, so the next data file there is paired. A server sub-folder with a data file
  and no sidecar is read as R4 rule 4 says. The sub-folders are written first, each file in one step, then the
  stream's file, as a fetch does. The referee's own sub-folders and the fetch's are never touched.
- **Why**: FR-014: priorities with FTP as with the site. Today no timing program uploads to FTP; a server's
  folder is put there by other means.

## R10. Settings

- **Decision**: two new tags appended after the last tag of `fpg_info.txt` (`MergeByID` today; constitution
  III): `PublishDelayMinutes` (a whole number, 0 for none) and `HideLatestGate` (0 or 1), both reset to their
  defaults before a race's settings are loaded, as `DisableDNS` and `MergeByID` are, so an older file never keeps
  the last race's delay. On the HTTP tab,
  beside the live statistics, with a line saying that they hold back the protocols and the statistics alike and
  that a final run is made with neither.

## R11. Where the sources disagree (FR-008)

- **Decision**: besides the WARNING of each mark set aside (R2), for each rider, point and pair of sources timing
  that point -- a source times a point from its first to its last mark there in the run, so a backup switched on
  late is compared only from when it began --: with "Minimal lap time" set, every crossing of one source with no
  mark of the other within that window is a WARNING naming the rider, the point, both sources and its time, the
  counts equal or not -- the chips' missed lap 2 and the judge's missed lap 4 of one rider are two lines; with it
  empty, no two marks are one crossing (FR-003), and the counts of the two are compared instead, a line where they
  differ. Every disagreement is written in every run's log (SC-004), in one block as R2's WARNINGs are. R11 is
  worked out on every mark read, kept and set aside alike, before the delay and the latest gate: the log is the
  referee's, and a mark held back at the delay's edge makes no false disagreement. The sources compared are
  timing devices -- the site's, the sub-folders', the one `X.source.txt` names --; the file's own lines (R4) are
  no device and are compared with none, but each line a device adds that the file lacks (R4 rule 2) is a line of
  its own -- "the file has no mark of rider 7 at the finish near 10:05:02; <device> has" --, so a main chronometer
  writing the file with no sidecar is still seen missing a rider.
