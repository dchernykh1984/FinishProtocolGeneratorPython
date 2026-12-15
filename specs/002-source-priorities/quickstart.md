# Quickstart: how to prove it works

`uv run pytest` with fixtures of several devices; the golden protocols must not change.

1. **Today's run is today's** (SC-003): every golden fixture, run with no folder of devices and no guard, gives its
   protocols byte for byte; so does each fixture with its stream split into two devices of one priority, fetched
   or in folders, read in the file's order.
2. **Two sources** (US1): a finish folder with a chronometer at 1 and the online judge at 9, the same riders a few
   seconds apart: the laps end at the chronometer's marks, each of the judge's set aside as a WARNING; swap the
   priorities and the judge's win; with two chronometers at 1 and the judge at 9, the chronometers' doubles give
   today's ERROR and the judge's marks are set aside; a chronometer's `nextStage` and the judge's `nextLap` of one
   crossing: the judge's is set aside.
3. **The file decides** (R4): after a fetch, change a line of `results.txt` by hand: the changed line is the file's
   own, at 50; remove one: it stays out; empty the file: no fetched mark comes back. With an FTP device some of
   whose lines are in the file, delete 60 of its 100 doubles: they stay deleted. A backup's files copied into a
   sub-folder of the referee's: its marks are added, once. A device removed from the FTP server, or the server's
   whole folder gone: gone after the next Download. A sub-folder with two pairs: an ERROR, the stream read with the
   other devices and no priorities, with no `X.txt` too; an older chronometer's folder copied whole (its results,
   chip reads, beam breaks): read at 50. The stream switched from FTP to the site: the `ftp-` devices are named and
   not read; to none after a Merge+Remove: still read. The server's `results.source.txt` at 1: the main's lines keep
   1 locally. Under auto-refresh every run's log lists its set-aside marks. A server sub-folder named `../x` or
   `Chips` beside `chips`: kept apart, inside the folder. A device's file in cp1251 with CRLF: its lines found in
   the UTF-8 file.
4. **The run writes no input file** (R4): a stream with no file and a folder the referee made: the devices' lines
   are read, and no file appears.
5. **Tracks alone** (US2): the online judge's streams only, Custom Start: protocols as from a chronometer's files;
   a missed control point reads `UNKNOWN`. Custom Start from tracks alone needs the course's start and finish on one
   gate: the site writes a start gate's crossings into the finish stream only then (its FR-024, R7); with separate
   gates the start gate gives group starts.
6. **Groups' starts** (US3): a chronometer and the online judge start group M40 four seconds apart: the
   chronometer's start is the group's.
7. **A track's time marked** (US4) -- in the document the cell's `text` stays a plain time, the sign in its `sub`,
   and CupProtocolGenerator reads the result; each marked crossing a line of the log: chips mark nine riders at
   control point 1, the judge the tenth: his split carries the sign and the line under the table, in the HTML and in
   the document; a one-lap race whose finish the judge alone marked for one rider shows the sign in his result; a
   lap opened by the judge's crossing too.
8. **The guards** (US6): with 30 minutes, a mark of ten minutes ago is in no protocol and no live statistics; with
   "do not show a rider's latest gate" a rider who passed points 1, 2 and 3 shows 1 and 2, also with chips and the
   judge both at control point 3 and "Minimal lap time" 0; with both, points 1, 2 and 3 an hour, forty and ten
   minutes ago and a delay of thirty: 1 alone, and point 2 appears only as the delay releases point 3, never the
   moment he crosses it; a finished rider shows all once the delay has passed his finish, also with "Disable DNF" on
   and a rider stopped by a `finish` mark with laps left; a mark with no day is held back and named; a chronometer's
   mark is read as standard time, the same before and after summer time ends.
9. **The disagreements** (R11): chips miss lap 2 and the judge lap 4 of one rider: two lines, each with its time;
   a backup at 2 beside chips at 1 for 200 riders: every mark set aside is a line. A hand chronometer at 2 in
   Finish mode pulls a lapped rider whose chip at 1 marked `nextLap`: he finishes, at the chip's time.
10. **Number of Tries** (R2): with two sources of different priorities the run is today's and the log says the
    priorities were not applied; the delay holds back its marks.
11. **Old files** (constitution III): a `fpg_info.txt` written by the previous version loads, and one written by this
    version loads in the previous one.
