# Quickstart: how to prove it works

`uv run pytest` with fixtures of several devices; the golden protocols must not change.

1. **Today's run is today's** (SC-003): every golden fixture, run with no folder of devices and no guard, gives
   its protocols byte for byte.
2. **Two sources** (US1): a finish file folder with a chronometer at 1 and the online judge at 9, the same riders
   a few seconds apart: the laps end at the chronometer's marks, each of the judge's set aside as a WARNING; swap
   the priorities and the judge's win; give both 50 and the run is today's, the doubles reported as today.
3. **A hand correction wins** (R4): fetch from a test site, change a line of `results.txt` by hand, run: the
   file is read, the log says the priorities of the finish were not applied.
4. **Tracks alone** (US2): the online judge's streams only, Custom Start: protocols as from a chronometer's
   files; a missed control point reads `UNKNOWN`.
5. **Groups' starts** (US3): a chronometer and the online judge start group M40 four seconds apart: the
   chronometer's start is the group's.
6. **A track's time marked** (US4): chips mark nine riders at control point 1, the judge the tenth: his split
   carries the sign and the line under the table, in the HTML and in the document.
7. **The delay** (US6): with 30 minutes, a mark of ten minutes ago is in no protocol and no live statistics;
   with "do not show a rider's latest gate" a rider who passed points 1, 2 and 3 shows 1 and 2; with both, and
   point 2 ten minutes ago, 1 alone; a finished rider shows all; a mark with no day is held back and named.
8. **Old files** (constitution III): a `fpg_info.txt` written by the previous version loads, and one written by
   this version loads in the previous one.
