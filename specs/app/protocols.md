# What the protocols show

Written from the code (`app/html_writer.py`, `app/protocol_rows.py`, `app/protocol_document.py`)
on 2026-11-23. Where the code does not say why, this file does not guess. The Eliminator Finals
protocol is in [eliminator-finals.md](eliminator-finals.md).

## The page

- HTML in UTF-8, titled "Protocol <race name>". At the top: the sponsor as written (HTML
  allowed), the race name, "<date>, <place>" when both are set, "<track label>: <track
  conditions>" and "<weather label>: <weather>", each only when set.
- At the bottom, right-aligned and each only when set: "<organizer label>: <organizer>",
  "<referee label>: <main referee>", "<secretary label>: <additional referee>"; then the bottom
  text as written.
- The styles come from the styles template ([files.md](files.md)); "Stretch table to page width"
  widens the tables to the page.

## The group protocol (`gr.html`)

- A table per line of the group times file ([files.md](files.md)), headed "<group label>
  <group>", with that group's riders in the order of [scoring.md](scoring.md).
- Columns, each behind its "Show ..." setting and headed by its label, in this order: place,
  number, name, year of birth, team, city, one column per lap, the result, additional info,
  start time.
  - **Place**: the place, or DNF, DNS, DSQ. A rider who missed the start check reads DNS and
    keeps his laps and his result in their columns.
  - **Number**: a line of N stages lists all N numbers, one under the other.
  - **Name**, **year of birth**, **team**, **city** and **additional info** are text, whatever
    was typed; only the `<BR>` between a relay team's members breaks a line.
  - **Lap** "<lap label> <n>", with the lap additional info label under it when "Show lap finish
    cumulative time" is on: the lap's time; for a stage line the number that rode it, in
    brackets; with that setting the time since the start, in brackets. A lap in progress is
    empty, or `UNKNOWN` once a control point of it is passed.
  - **Result**: the time; the gap to the table's leader in brackets ("Show time difference");
    the laps ridden in brackets ("Show number of finished laps"). A disqualified rider's
    reasons take its place, one per line. The leader is the table's first finisher; a rider who
    missed the start check is never the leader, and keeps his time, with no gap, even when
    nobody finished.
  - **Start time**: the start delay; in Custom Start and Number of Tries the first mark with its
    date, or `NOT STARTED`.
- Up to two more rows per rider sit under the lap columns, so they too need "Show lap times".
  With "Show lap stats button": each completed
  lap's gap to the fastest rider of the group on that lap (of everyone, in the absolute
  protocol), whatever their status, and its rank there, shared by laps equal to the recorded
  millisecond and bold for the fastest, and
  with "Show lap finish cumulative time" the same for the time since the start. With control
  points: one cell per segment of each lap -- start to point 1, ..., last point to the finish --
  holding its time, `ERR` when the point before it was missed, or `UNKNOWN` when its own point
  was missed on a completed lap or a lap that has passed another point. The cells are headed
  "(1 split)", "(2 split)" and so on, in Russian or Kazakh with the protocol language `ru` or
  `kk`.
- Lap columns, which need "Show lap times": with "Hide empty lap columns" as many as anyone of
  the table has ridden -- in a group table a lap in progress counts once a control point of it
  is passed -- otherwise as many as the first rider of the table with at least one lap has. A
  table has none when its riders have one lap, the finish time is shown and there are no
  control points.
- "Show intermediate splits button" (with control points) and "Show lap stats button", with
  "Show lap times", put a button above the tables that shows and hides those rows; their labels
  default to "Show/Hide CP Splits By Lap" and "Show/Hide Additional Statistics By Lap".

## Number of Tries in a table

- A lap column is an attempt. The attempts the first rule counts are bold, and each attempt's
  penalties follow its time as `<action>:<seconds>sec`. A closed attempt without a finish says
  `DNF`.

## The absolute protocol (`abs.html`)

- One table, headed by "Absolute protocol title" ("Overall results" by default), of every rider
  in one order. The same columns as a group table with the group after the year of birth, which
  gives a finisher's place in his group in brackets; as many lap columns as the most laps anyone
  has, or with "Hide empty lap columns" as the most laps anyone has ridden.
- Eliminator Finals writes none.

## Times taken from a track

A crossing of the site's online judge (the device `online-judge`, counted from riders' tracks)
at a point another source timed in the run -- a device, or the stream file's own lines, on every
mark read, those the priorities set aside too -- is a track's time (specs/002-source-priorities).
Each time made from it is followed by ` *`: a lap's time and its running total (each on its own),
a split, the result, Custom Start's start; a time of two crossings when either is, and every time
from a group's start taken from the judge where another source gave starts. Under the tables the
line "* the time is taken from the rider's track" (Russian or Kazakh with the protocol language
`ru` or `kk`). An event every crossing mark of which is the judge's shows no sign and the line
"The times are taken from the riders' tracks". Each marked crossing is an INFO line of the log.
In the site document the cell's text stays a plain time and the sign is the first line of its
sub -- `* lap`, `* total` or both for a lap cell, `*` otherwise -- and the line is a plain line
of the footer. Number of Tries and Eliminator Finals mark nothing.

## The site document

- When protocols are sent to the site as "HTML + Data" or "Data", each one is also built as a
  document of the site's schema 1 (`tests/fixtures/protocol-document-v1.json` is a copy of the
  site's): the same tables, columns and cells as the HTML, from the same calculations in
  `app/protocol_rows.py`. The names, years and cities of a relay team, which the site joins by
  `<BR>`, are one text there, joined by commas, a member with nothing given shown as `-`.
- It holds the generator's name and version, the race name as its title, the protocol language
  when it is a code the site understands (two or three letters, optionally a dash and two to
  eight letters or digits), the header and footer lines, the groups, the toggles of the two
  buttons, and the tables. A group's id is its name; a name longer than 100 characters, or one
  ending like a hashed id, becomes its first characters, `~` and eight hex digits of its SHA-1.
  Each column carries a priority that tells a narrow screen what it may hide.
- A document is built only when it will be sent -- a site URL and an Upload action -- and a
  build that fails is a WARNING: the HTML goes alone ([site-exchange.md](site-exchange.md)).
