# How results are worked out

Written from the code (`app/calculator.py`, `app/models.py`, `app/protocol_rows.py`,
`app/attempt_calculator.py`, `app/attempt_rules.py`) on 2026-11-23. Where the code does not say
why, this file does not guess. Eliminator Finals is scored its own way:
[eliminator-finals.md](eliminator-finals.md).

## Race types

| Race type | A rider's start | His result |
| --- | --- | --- |
| Mass/Splitted | His group's start time plus his start delay | Laps ridden, then the time of the last one's finish |
| Mass/Splitted (Spiridonov) | As Mass/Splitted | As Mass/Splitted, every time divided by his age coefficient |
| Custom Start | His earliest mark | As Mass/Splitted |
| Number of Tries | Each attempt's own start mark | Attempts counted, then their summed time |
| Eliminator Finals | His heat's start | His place in the finals ladder |

## Sources with priorities

Before the calculation, of every stream with devices ([files.md](files.md)): a rider's marks at one
point -- his number or his stage line's -- that are not `DSQ` fall into crossings, a mark and every
later one within "Minimal lap time" of that first mark. Of a crossing whose marks come from
sources of different priorities, every mark of the smallest number is kept and each other is a
WARNING naming the number, the point, both times and both sources; a `finish` of a mark set aside
passes to the earliest kept mark, a penalty to the earliest kept mark of its number unless that
one has its own (each said). Of a group's starts from different priorities the smallest number's
are kept, the others a WARNING. With "Minimal lap time" empty, sources of one priority, or a
stream whose devices could not all be read, nothing is set aside: today's run and checks. The
WARNINGs come as one block. Then, as one more block on every mark read: for each rider, point and
pair of devices timing it (each from its first to its last mark there), every crossing of one
with no mark of the other within "Minimal lap time" -- with it empty, counts that differ -- and
every line a device adds that the stream's file lacks ("the file has no mark of ..."); the file's
own lines are compared with no device. Number of Tries and Eliminator Finals read the file alone, say once
which devices' added lines they leave out, and say once that the priorities are not applied where
the sources differ.

## The delay and the latest gate

Two settings hold back what a run publishes during a race, the protocols and the live statistics
alike; the final results are made with neither.

- **"Publish only marks older than (minutes)"**, none by default: a run keeps only the finish
  line's and the control points' marks, `DSQ` marks too, whose moment is earlier than now less the
  delay, before the choice by priority: it publishes what a run at now less the delay would have, so
  a `finish` set aside within the delay passes to no kept mark yet. A mark's time is read as this computer's standard time -- its zone's offset without the
  summer hour -- and brought to UTC, as the clock is, so the delay is the same before and after
  summer time ends; a mark written in summer wall time is held back up to an hour longer, never
  released early. A mark with no day cannot be placed in time: it is held back and named
  (WARNING); the others held back are counted a point (INFO). Group starts are not held back, but
  for Eliminator Finals' heats: a heat's start is held back with its marks, so a heat ridden within
  the delay reads as not ridden yet, not as a heat of DNFs. The heat list for the chronometer is
  the ladders' names and does not change.
- **"Do not show a rider's latest gate"**, off by default, after the delay: a first calculation on
  what the delay left, with "Disable DNF" off, says who has finished. A rider still riding loses
  his latest gate -- at the finish line every mark within "Minimal lap time" of his latest (with it
  empty, that mark alone), at a control point every mark of his there since his last finish line
  crossing -- and his DSQ reasons lose their point; a finished rider keeps his marks to his finish
  and loses those after it. `DSQ` marks always stay. The marks the priorities set aside are cut the
  same way, so no track sign tells of a mark held back. The run says how many riders' latest gate
  is not shown (INFO). Number of Tries and Eliminator Finals do not hide it -- their crossings are
  attempts and heats, not gates on a course -- and say so once (WARNING).

## Laps

Mass/Splitted, its Spiridonov variant and Custom Start:

- From the start on, the rider's next mark later than his previous crossing ends the lap, up to
  the laps of his start line. Every mark but a disqualification counts, from any of his numbers.
- A mark sooner than "Minimal lap time" after the previous crossing is dropped with an ERROR
  ("lap faster than minimal time"); with a "Time limit", so is a mark more than the limit after
  the start ("crossed after time limit").
- A control point mark of the rider's own number between two crossings adds its penalty seconds
  to that lap; with a time limit the lap's crossing is never later than the one before plus the
  limit. A mark before the start is logged as a WARNING.
- In Custom Start the earliest mark is the start, a disqualification mark included, and the
  first lap is ridden from it.

## Finishers, DNF, DNS, DSQ

- A rider who rode all his laps, or who has a `finish` mark later than his own start -- his
  group's start plus his start delay, in Custom Start his earliest mark -- is a finisher; a
  second such mark is a WARNING. A `finish` mark at or before his start (a warm-up pass with the
  chronometer in Finish mode, one results file for several waves) finishes nothing: he counts as
  a rider without it -- short of his laps he is DNF, and the log says "lap N not found"
  (maintainer, 2026-11-26). Number of Tries decides it by its rules (below). With "Disable DNF
  (everyone counts as finished)" everyone is, and is ranked by the laps he rode.
- A rider whose group has no start time rides no lap, and a `finish` mark does not make him a
  finisher unless "Disable DNF" makes everyone one.
- One who is not a finisher is DNF once he has started -- in the mass start types once his group
  has a start time ([files.md](files.md)), in Custom Start and Number of Tries once he has a
  mark -- and DNS otherwise.
- A `DSQ` or `DSQ: <reason>` mark in the finish marks or at a control point disqualifies, unless
  "Disable DSQ"; a reason is kept as `finish: <reason>` or `CP <n>: <reason>`.
- With the start check list on and holding any mark, a rider whose start was seen and who has no
  mark in it later than that start minus the registration period is DNS, and keeps the laps and
  the time he rode ([specs/001-start-check-dns](../001-start-check-dns/spec.md)); a DSQ mark
  still makes him DSQ. The log says that he did not pass start registration.
- "Disable DNS (everyone counts as started)": nobody is DNS. The start check makes nobody DNS,
  the log still naming who missed it, and a rider who did not finish counts as started, so he is
  DNF and is printed as a DNF row is. In Custom Start and Number of Tries his start column still
  says `NOT STARTED`: it shows his first mark, and he has none.
- Who is printed: one who is not a finisher only with "Print DNF"; one who rode no lap only with
  "Print DNS", or with "Print DNF" once he has started; a disqualified one only with "Print
  DSQ"; a DNS of the start check, whatever he rode, only with "Print DNS" -- and "Print DNF" too
  when he did not finish, as every rider who did not finish needs.

## The order

The statuses first ([specs/001-start-check-dns](../001-start-check-dns/spec.md)), then a port of
the C++ comparison (`_first_better`); one rule is tried after another until two riders
differ:

1. The status: finishers, then DNF, then DNS, then DSQ, whatever each rode; inside one status a
   rider who finished goes first.
2. Number of Tries: rule by rule (below); with no rules, more counted attempts, then the smaller
   sum of them, to the recorded millisecond; then the number.
3. More laps first.
4. In Custom Start, a rider with a first mark before one without.
5. Two riders with no lap and no control point passed: one who started before one who did not,
   then the smaller start delay, then the number.
6. On the lap in progress, more control points passed in a row.
7. With no point passed on that lap, the shorter time from his start to the finish of his last
   lap; otherwise the shorter time from his start to the last point passed -- both compared to
   the recorded millisecond.
8. The lower number: as whole numbers when both are, otherwise as text.

## Places and times

- A table's finishers are numbered in its order. Two with the same result to the recorded
  millisecond over the same laps share the first of their places, and the next rider takes his
  own count: 1, 2, 2, 4. In Number of Tries the counted attempts must match as well, and so must
  every later rule: a tie-break parts the place it breaks, and riders equal on every rule share
  one, the number only listing them (maintainer, 2026-11-24). The place column of a rider who is
  not a finisher says DNF or DNS, of a disqualified one DSQ. A DNS of the start check takes no
  place: none in his group, none in brackets in the absolute protocol.
- A time prints as `HH:MM:SS` with "Digits after decimal" decimals (0-4), with `N day(s)` in
  front past 24 hours and as `UNKNOWN` past 356 days. A half rounds to the even digit, counted
  from the millisecond the chronometer wrote when the time is a recorded one and from the time
  as it stands when it is worked out (a Spiridonov time, a penalty).
- The result is the time from the start to the finish of the last lap ridden; the gap is the
  result minus the table leader's time over the same laps, and a dead heat to the recorded
  millisecond has none: it prints `(00:00:00)`, with no sign.

## Spiridonov

The coefficient is `(0.02266 a^2 - 1.25437 a + 117.37067) / 100`, `a` this year minus the year
of birth, and 1.0 when the year of birth is not a number. Every crossing time is divided by it
and the rider's additional info shows it to four decimals. With control points the log warns
that the split times will be incorrect.

## Number of Tries

- The laps of a start line are the rider's attempts. A count that is negative or not a whole
  number (`abc`, `1.5`) is 0 attempts, with an ERROR naming the rider and the value: no attempt
  of his counts, and he is DNF once he has a mark (maintainer, 2026-11-26); empty and 0 are 1
  attempt, as in every race type ([files.md](files.md)). Without control points his finish marks
  alternate start, finish; with N control points the finish marks are the starts, points
  1..N-1 the intermediate marks and point N the finishes, and the run stops unless all N streams
  are read.
- A start opens an attempt that ends at the next start. Its finish is the earliest finish mark
  inside that window at least "Minimal lap time" after the start -- without control points, the
  mark paired with the start -- and the penalties of the attempt are added to its time, which a
  time limit caps. An attempt without a finish stays unfinished -- DNF once a
  later start closes it -- and the attempts after it keep their numbers. Disqualification marks
  are no attempt marks but still disqualify.
- The rules ("AttemptRules", JSON): an ordered list of `label`, `attempts`, `attempt_numbers`,
  `sort` (`asc` or `desc`). A rule counts the fastest `attempts` completed attempts among
  `attempt_numbers`, the earlier one winning a tie, and sums them. Riders are compared rule by
  rule: more counted attempts first, then the sum in the rule's direction, to the recorded
  millisecond, then the number. The first rule alone gives the printed result and decides who
  finished; its counted attempts are printed bold.
- With no rules (`[]`) every rider's comment holds the legacy rule `N:a,b,...`: the best N of
  the listed attempts. A rider whose comment is not that rule, or lists an attempt twice, is an
  ERROR ("invalid NumberOfTries format") and counts no attempt. A rider is then a finisher once
  all his attempts are completed, or once a completed one ended on a `finish` mark.

## Checks

After the protocols are written the log reports:

- riders of one group printed with the same time and counted laps without riding the same
  millisecond (WARNING);
- a number with two `finish` or `nextLap` marks closer than "Minimal lap time" -- one crossing
  recorded twice, likely by a second device on the line (ERROR; not in Number of Tries);
- a mark, at the finish or a control point, of a number the start protocol does not have, a
  number the start protocol has twice, and a group the group times file lists more than once
  (ERROR);
- more crossings than the laps allow (ERROR): laps, one more in Custom Start, twice the
  attempts in Number of Tries without control points;
- with "Check laps difference" and a "Max deviation (%)" p above 0, for a rider with two laps or
  more, a lap longer than his average lap times (1 + p/100) or shorter than it divided by
  (1 + p/100) (ERROR).
