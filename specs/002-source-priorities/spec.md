# Feature Specification: Timing sources with priorities, and marks that came from a track

**Feature Branch**: `docs/source-priorities-spec`

**Created**: 2026-12-14

**Status**: Draft. A specification only: nothing is built until the maintainer says so.

**Input**: The maintainer, 2026-12-14, in cycling-site issue
[#447](https://github.com/dchernykh1984/cycling-site/issues/447) ("Online judge"): the site will count the
crossings of gates from the tracks the riders' phones send, and write them into the event's timing streams as one
more timing device. The data of several timing sources then meet in this program, and each source needs a
priority: with several judges, whom to believe first and who is the backup; a track is believed less than a hand
mark, a photo finish or chips -- when two marks of a rider come close together, one from a track and one from
chips, the chips' is the one to keep, the error of a track being much the larger; between chips and a light beam,
the beam's almost always. The user sets the priorities, a smaller number the more trusted. A result completed
from a track where a chip failed or a judge missed a rider must say the mark came from a track. The site's part
is specified in cycling-site, `specs/447-online-judge/`.

## What the program does today

From `specs/app/site-exchange.md`, `specs/app/scoring.md` and `README.md`:

- "Get data from site" joins the lines of every device of the event in the order the site lists the devices: a
  mark does not say which device made it.
- Of two crossings of one number closer together than "Minimal lap time" the later one is dropped, whichever
  device made it, and the pair is reported as one crossing recorded twice. With the setting empty nothing is
  dropped.
- A control point missed on a lap already reads `UNKNOWN` in the splits (`specs/app/protocols.md`): what the
  maintainer's "experimental start" asks for riders without the app.

## User Scenarios & Testing

### User Story 1 - Of two marks of one crossing the more trusted source's is kept (Priority: P1)

A finish line, or a control point, is timed by more than one source: a chronometer and its backup, chips and a
light beam, any of them and the online judge. Where two sources marked one rider's crossing, the result is made
from the mark of the source with the smaller priority number, wherever it stands in the file; the other is not an
error. Where one source alone marked it, that mark is used.

**Why this priority**: It is what lets a backup source run beside the main one, which today doubles every
crossing.

**Independent Test**: Chips (priority 2) mark a rider at 10:00:00.0 and the online judge (priority 9) at
10:00:03.5: the lap ends at 10:00:00.0. Swap the priorities: it ends at 10:00:03.5. Remove the chips' mark: it
ends at 10:00:03.5 with the priorities as they were.

**Acceptance Scenarios**:

1. **Given** two sources' marks of one number at one point within the same-crossing window, **Then** the mark
   of the smaller priority number is the crossing and the other is set aside without an error.
2. **Given** equal priorities, **Then** the earlier mark is the crossing, as today.
3. **Given** marks of one source alone, **Then** the result is what it is today.
4. **Given** two marks further apart than the window, **Then** they are two crossings, as today.
5. **Given** a site that names no priorities, or local files, **Then** the run is what it is today.

---

### User Story 2 - A race timed by tracks alone needs nothing set (Priority: P1)

An event whose only source is the online judge -- a brevet -- is read with "Get data from site" like an event
timed by one chronometer: its start gate's marks, its control points' and its finish gate's make the protocol.

**Why this priority**: The first scenario the maintainer names; it must work before priorities do.

**Independent Test**: With the online judge's streams alone and Custom Start, a rider's earliest mark is his
start, his control points fill the splits and his finish mark ends his ride.

**Acceptance Scenarios**:

1. **Given** the online judge as the only device, **Then** the protocols are made as from a chronometer's files.
2. **Given** a rider whose track gave no mark at a control point, **Then** his split there reads `UNKNOWN`.

---

### User Story 3 - A time taken from a track says so (Priority: P2)

Where a rider's crossing was made from the online judge's mark while other sources timed the same point for
other riders -- a chip that failed, a rider a judge missed -- the protocol and the log say the time came from a
track.

**Why this priority**: The backup scenario: a completed result must not pass for a measured one.

**Independent Test**: Chips mark nine riders at a control point and the online judge the tenth: his split is
shown and marked as taken from a track, the nine are not; the log lists him.

**Acceptance Scenarios**:

1. **Given** a crossing made from a less trusted source at a point more trusted sources timed, **Then** the
   protocol marks it and the log lists it as a WARNING.
2. **Given** an event timed by tracks alone, **Then** nothing is marked: every time is a track's, and the
   protocol says so once.
3. **Given** the mark the site gives as estimated across a hole in the track, **Then** the protocol says
   "estimated" with it.

---

### User Story 4 - The referee is told where the sources disagree (Priority: P2)

After a run the log lists what the sources say differently of one rider: marks of one crossing further apart
than the tolerance, a rider one source saw at a point and another, which was timing that point, did not.

**Why this priority**: The issue asks the track to guard against missed chips, swapped numbers and riders not
marked, "and give errors about it".

**Independent Test**: Chips mark number 15 at 10:00:00 and the online judge at 10:00:25, tolerance 10 s: the log
names the number, both times and both sources.

**Acceptance Scenarios**:

1. **Given** two sources' marks of one crossing further apart than the tolerance, **Then** the log names the
   number, the point, the times and the sources (WARNING); the result is the more trusted source's.
2. **Given** a number the chips marked at a point and a track of another rider's alone passing there then,
   **Then** the log names both as a possible swap of numbers.

### Edge Cases

- A rider rides on after his finish through a gate: a track's mark after his last lap must add no lap, no
  control point and no error of "more crossings than the laps allow".
- Three sources mark one crossing.
- The more trusted source's mark is a false one (a beam broken by a spectator): the referee deletes it at its
  source, and the next run takes the next source's.
- A hand mark with a wrong number beside a chip's with the right one.
- One device sends both the finish line and control points.
- A `DSQ` mark of a less trusted source.

## Requirements

### Functional Requirements

- **FR-001**: Fetching a stream from the site MUST keep, for every mark, the device that made it and that
  device's priority as the site gives it.
- **FR-002**: Of marks of one number at one point within the same-crossing window, the crossing MUST be the mark
  of the smallest priority number; among equal priorities the earliest.
- **FR-003**: A mark set aside by FR-002 MUST NOT be reported as a crossing recorded twice.
- **FR-004**: The same-crossing window MUST be [NEEDS CLARIFICATION: a setting of its own, in seconds, or
  "Minimal lap time" as today? A track's mark may be several seconds from a chip's, and "Minimal lap time" is
  empty by default. Assumed: a setting of its own, used only between different sources].
- **FR-005**: A site's answer without priorities, and local files, MUST give the run it gives today.
- **FR-006**: A crossing made from a source less trusted than one that timed the same point in the same run MUST
  be marked in the protocols and listed in the log; [NEEDS CLARIFICATION: is such a crossing used in the result
  by itself, or only offered to the referee until a setting allows it? The issue says "options". Assumed: used,
  marked, with a setting that turns the use off].
- **FR-007**: A mark the site gives as estimated MUST be shown as estimated.
- **FR-008**: The log MUST list marks of one crossing by different sources further apart than a tolerance the
  referee sets, and the riders one source saw at a point where another, timing it, did not.
- **FR-009**: A `DSQ` mark MUST disqualify whatever its source's priority: a judge's decision is not a
  crossing.
- **FR-010**: Marks of a rider after his last lap's finish MUST count for nothing and raise no error when their
  source is the online judge.
- **FR-011**: The live statistics MUST be made from the crossings chosen by FR-002.
- **FR-012**: How a track's time is marked in a protocol MUST be [NEEDS CLARIFICATION: a sign beside the time
  with a line under the table saying what it means, or a column of its own? Assumed: a sign and a line].

### Key Entities

- **Source**: a timing device of the event as the site lists it -- its id, its priority.
- **Mark**: a number, a time, an action, a point -- and now its source, and whether estimated.
- **Crossing**: the mark chosen of those the sources made of one passing.

## Success Criteria

- **SC-001**: With a backup chronometer on the finish line beside the main one, a run gives the results it
  gives without the backup, and no error of a doubled crossing.
- **SC-002**: With chips failing for one rider in ten at a control point and every rider's track sent, every
  rider has a split there, and each of the tenth's is marked.
- **SC-003**: A run over an event timed by one source gives, byte for byte, the protocols it gives today.
- **SC-004**: A referee finds every disagreement of the sources in the log without opening the marks' files.

## Assumptions

Each stands until the maintainer answers its question (asked 2026-12-14).

- A priority belongs to a device, is set on the site's page of the event and comes with the streams; this
  program has no setting of priorities of its own.
- The site, not this program, reads the tracks: this program sees the online judge as a device.
- The timing programs' line stays `number#time#action#`; what a mark's source is travels beside the lines, in
  the site's answer, and in the local files in a way the plan chooses that an older version still reads.
- Local files and FTP know no sources: a run from them is today's.
