# Feature Specification: Timing sources with priorities, marks that came from a track, and a delay

**Feature Branch**: `docs/source-priorities-spec`

**Created**: 2026-12-14

**Status**: Draft. A specification only. The maintainer, 2026-12-14: "we only analyse, clarify and write the
specification now; then a plan, and only then the building. Do not go on to building without my direct word."

**Input**: The maintainer, 2026-12-14, in cycling-site issue
[#447](https://github.com/dchernykh1984/cycling-site/issues/447) ("Online judge") and their answers of the same
day. The site will count the crossings of gates from the tracks the riders' phones send and write them into the
event's timing streams as one more timing device. The data of several timing sources then meet in this program,
and each source has a priority: with several judges, whom to believe first and who is the backup; when two marks
of a rider come close together from two sources, the more trusted source's is the one to keep. A result that
has a track's mark where a chip failed or a judge missed a rider says the mark came from a track. The site's
part is specified in cycling-site, `specs/447-online-judge/`.

## Decisions taken (the maintainer's answers, 2026-12-14)

- **Every source's priority is set by the organizer or judge**, a smaller number the more trusted, each with a
  default: the tracks' on the event's page on the site, every other source's in the program that makes its marks
  -- the chronometers, the photo finish. Which source is trusted more is the user's to say: chips may be poor and
  positioning exact.
- **Equal priorities work as today.**
- **The checks stay.** A rider may pass a gate before the start and after the finish; the crossings too many,
  those before the group's start and those closer than the least lap are found by this program as they are
  today, whatever the source.
- **A list of where the sources disagree**, as warnings, and warnings and errors in the log, is enough: the
  choice between two marks is always the priority's.
- **Only raw data.** Where no mark came, nothing is filled in or supposed.
- **A delay.** A setting says how long ago a mark must be to count: only marks earlier than now less the delay
  are used, so that the published results do not say where a rider is now -- races of days pass through wild
  places, and one who knows where the gates stand could wait for a rider there.
- **No protocol is made by the site.** This program makes it, as today; with no marks yet it makes an empty one.

## What the program does today

From `specs/app/site-exchange.md`, `specs/app/scoring.md` and `README.md`:

- "Get data from site" joins the lines of every device of the event in the order the site lists the devices: a
  mark does not say which device made it.
- Of two crossings of one number closer together than "Minimal lap time" the later one is dropped, whichever
  device made it, and the pair is reported as one crossing recorded twice. With the setting empty nothing is
  dropped.
- A group the group times list more than once is an ERROR.
- A control point missed on a lap reads `UNKNOWN` in the splits (`specs/app/protocols.md`): what the
  maintainer's "experimental start" asks for riders without the app.

## User Scenarios & Testing

### User Story 1 - Of two marks of one crossing the more trusted source's is kept (Priority: P1)

A finish line, or a control point, is timed by more than one source: a chronometer and its backup, chips and a
light beam, any of them and the online judge. Where two sources marked one rider's crossing, the result is made
from the mark of the source with the smaller priority number, wherever it stands in the file. Where one source
alone marked it, that mark is used like any other.

**Why this priority**: It is what lets a backup source run beside the main one, which today doubles every
crossing.

**Independent Test**: Chips (priority 2) mark a rider at 10:00:00.0 and the online judge (priority 9) at
10:00:03.5: the lap ends at 10:00:00.0. Swap the priorities: it ends at 10:00:03.5. Remove the chips' mark: it
ends at 10:00:03.5 with the priorities as they were. Make the priorities equal: the run is today's.

**Acceptance Scenarios**:

1. **Given** two sources' marks of one number at one point within the same-crossing window, **Then** the mark
   of the smaller priority number is the crossing and the other is set aside, listed as a WARNING.
2. **Given** equal priorities, **Then** the run is what it is today.
3. **Given** marks of one source alone, **Then** the run is what it is today.
4. **Given** two marks further apart than the window, **Then** they are two crossings, and today's checks say
   of them what they say today.
5. **Given** a site that names no priorities, **Then** the run is what it is today.

---

### User Story 2 - A race timed by tracks alone needs nothing set (Priority: P1)

An event whose only source is the online judge -- a brevet nobody stands at -- is read with "Get data from
site" like an event timed by one chronometer: its start gate's marks, its control points' and its finish gate's
make the protocol; with no marks yet the protocol is empty.

**Why this priority**: The first scenario the maintainer names.

**Independent Test**: With the online judge's streams alone and Custom Start, a rider's earliest mark is his
start, his control points fill the splits and his finish mark ends his ride.

**Acceptance Scenarios**:

1. **Given** the online judge as the only device, **Then** the protocols are made as from a chronometer's files.
2. **Given** a rider whose track gave no mark at a control point, **Then** his split there reads `UNKNOWN`, and
   nothing is supposed in its place.
3. **Given** a rider's marks before his group's start, after his last lap or closer than the least lap,
   **Then** today's checks report them as they do a chronometer's.

---

### User Story 3 - The starts of groups come from the more trusted source (Priority: P1)

A group's start may be given by a judge's chronometer and by a start gate of the online judge. The group starts
at the time the source with the smaller priority number gives.

**Why this priority**: Without a start there is no result; an event nobody stands at has only the gate's.

**Independent Test**: A chronometer (priority 1) starts group M40 at 10:00:00 and the online judge (priority 9)
at 10:00:04: the group's start is 10:00:00. Without the chronometer's line it is 10:00:04.

**Acceptance Scenarios**:

1. **Given** one group's start from two sources of different priorities, **Then** the smaller number's is the
   start and the other a WARNING.
2. **Given** one group's start twice from one source, or from sources of equal priority, **Then** it is the
   ERROR it is today.

---

### User Story 4 - A time taken from a track says so (Priority: P2)

Where a rider's crossing is made from the online judge's mark at a point that other sources timed for other
riders -- a chip that failed, a rider a judge missed -- the protocol and the log say the time came from a track.

**Why this priority**: The backup scenario: a track's time must not pass for a chip's.

**Independent Test**: Chips mark nine riders at a control point and the online judge the tenth: his split is
shown and marked as taken from a track, the nine are not; the log lists him.

**Acceptance Scenarios**:

1. **Given** a crossing made from the online judge's mark at a point another source timed in the same run,
   **Then** the protocol marks it and the log lists it as a WARNING.
2. **Given** an event timed by tracks alone, **Then** no time is marked, and the protocol says once that its
   times come from tracks.

---

### User Story 5 - The referee is told where the sources disagree (Priority: P2)

After a run the log lists, as warnings, what the sources say differently of one rider: the mark set aside for a
more trusted one, with both times; a rider one source marked at a point and another, which timed that point for
others, did not.

**Why this priority**: The issue asks the track to guard against missed chips, swapped numbers and riders not
marked, "and give errors about it".

**Independent Test**: Chips mark number 15 at 10:00:00 and the online judge at 10:00:07: the log names the
number, the point, both times and both sources.

**Acceptance Scenarios**:

1. **Given** a mark set aside by the priorities, **Then** the log names the number, the point, the times and
   the sources.
2. **Given** a number one source marked at a point and another source, timing that point, did not, **Then** the
   log names it.

---

### User Story 6 - The results are published late enough to say nothing of where a rider is (Priority: P2)

The referee sets a delay. A run then uses only the marks earlier than now less the delay: the protocols and the
live statistics it publishes are those of that earlier moment.

**Why this priority**: The riders' safety in a race of days through wild places.

**Independent Test**: With a delay of 30 minutes, a mark made 10 minutes ago is in no protocol and no live
statistics of this run; in a run 25 minutes later it is. With no delay the run is today's.

**Acceptance Scenarios**:

1. **Given** a delay, **Then** no mark later than now less the delay is in what the run writes and sends.
2. **Given** no delay, **Then** the run is today's.
3. **Given** a delay and the race over for longer than it, **Then** the run holds everything.

### Edge Cases

- Three sources mark one crossing.
- The more trusted source's mark is a false one (a beam broken by a spectator): the referee deletes it at its
  source, and the next run takes the next source's.
- A hand mark with a wrong number beside a chip's with the right one.
- One device sends both the finish line and control points.
- A `DSQ` mark of a less trusted source.
- A delay longer than the race.
- The computer's clock is wrong: the delay is counted on it.

## Requirements

### Functional Requirements

- **FR-001**: Fetching a stream from the site MUST keep, for every mark and every group's start, the device
  that made it and that device's priority as the site gives it.
- **FR-002**: Of marks of one number at one point within the same-crossing window, from sources of different
  priorities, the crossing MUST be the mark of the smallest priority number.
- **FR-003**: The same-crossing window MUST be [NEEDS CLARIFICATION: a setting of its own, in seconds, or
  "Minimal lap time" as today? A chip marks a rider at 10:00:00 and his track at 10:00:07: to know them for one
  crossing a window is needed. "Minimal lap time" is that window today, is empty by default, and also says how
  short a lap may be. Assumed: a setting of its own, used only between sources of different priorities].
- **FR-004**: Marks of sources of equal priority, a site's answer without priorities, and every check the
  program makes today -- crossings too many, before the group's start, closer than the least lap, a rider's own
  marks out of their order -- MUST be what they are today.
- **FR-005**: Of one group's starts from sources of different priorities the start MUST be the smallest
  priority number's.
- **FR-006**: A mark, or a group's start, set aside by the priorities MUST be listed in the log as a WARNING with
  both times and both sources, and MUST NOT be the error of a crossing recorded twice.
- **FR-007**: A crossing made from the online judge's mark at a point another source timed in the same run MUST
  be marked in the protocols and listed in the log.
- **FR-008**: The log MUST list the riders one source marked at a point where another source, timing that point
  in the same run, did not.
- **FR-009**: Nothing MUST be filled in or supposed where no mark came.
- **FR-010**: A `DSQ` mark MUST disqualify whatever its source's priority: a judge's decision is not a
  crossing.
- **FR-011**: A delay MUST be a setting, none by default; with it a run MUST use only [NEEDS CLARIFICATION: the
  marks whose own time is earlier than now less the delay -- or those that reached the site earlier than that?
  A mark of an hour ago that a phone sends now tells where the rider was an hour ago. Assumed: by the mark's
  own time], in the protocols and in the live statistics alike.
- **FR-012**: The priorities MUST work [NEEDS CLARIFICATION: only with "Get data from site", where the site
  names each device's priority, or with local files and FTP too -- then a program's priority must travel in
  the files it writes, and how? Assumed: with the site only; local files and FTP give today's run].

### Key Entities

- **Source**: a timing device of the event as the site lists it -- its id, its priority.
- **Mark**: a number, a time, an action, a point -- and now its source.
- **Crossing**: the mark chosen of those the sources made of one passing.
- **Delay**: how long ago a mark must be to count in a run.

## Success Criteria

- **SC-001**: With a backup chronometer of a larger priority number on the finish line, a run gives the results
  it gives without the backup, and no error of a doubled crossing.
- **SC-002**: With chips failing for one rider in ten at a control point and every rider's track sent, every
  rider has a split there, and each of the tenth's is marked as a track's.
- **SC-003**: A run over an event timed by one source, or by sources of equal priority, with no delay, gives
  byte for byte the protocols it gives today.
- **SC-004**: A referee finds every disagreement of the sources in the log without opening the marks' files.
- **SC-005**: With a delay of N minutes nothing a run publishes tells of a crossing made in the last N minutes.

## Assumptions

Each stands until the maintainer confirms it (asked 2026-12-14).

- This program has no setting of priorities of its own: each comes with its device from the site.
- A track's time is marked in a protocol by a sign beside it and a line under the table saying what it means.
- The timing programs' line stays `number#time#action#`; what a mark's source is travels beside the lines, in
  the site's answer.
- The delay is for what is published; a final run is made with none.
