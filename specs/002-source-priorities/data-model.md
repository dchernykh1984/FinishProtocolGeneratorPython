# Data model

The program keeps no database: these are the shapes the run works with and the files that hold them.

## Source -- one timing device of a stream

| Field | Type | Rule |
| --- | --- | --- |
| device_id | text | from the site's answer, or the sidecar; a sub-folder's name when its sidecar names none |
| priority | int 1-99 | smaller is more trusted; 50 when the site or the sidecar names none |
| origin | site / folder | where its lines were read |
| online_judge | bool | its id is `online-judge` (R5) |

## Mark -- a line of a crossing stream (finish, control point)

`FinishCompetitorElement` as today -- number, time, action, penalty -- and its `source` (Source, or none for a
stream read from its file alone).

## GroupStart -- a line of the groups stream

`GroupStartElement` as today and its `source`.

## Crossing -- a mark the calculation counted

The arrays of `FinishProtocolElement` that hold a rider's crossings of the finish line and of each control point
gain, beside each time, the source of the mark it came from. `from_track` of a lap or a split is worked out from
it (R6).

## Set aside -- a mark the step left out

Not kept: each is one WARNING in the run's log -- number, point, its time and source, and the kept mark's time and
source; for the delay and the latest gate, a count a stream.

## Settings (`fpg_info.txt`, appended)

| Tag | Value | Meaning |
| --- | --- | --- |
| `PublishDelayMinutes` | whole number, 0 | the delay (R7) |
| `HideLatestGate` | 0 / 1 | do not show a rider's latest gate (R8) |

## Files

- `X.sources/<device>/<stem>.txt` and `<stem>.source.txt`: a device's lines and its sidecar
  ([local-sources.md](contracts/local-sources.md)).
- `X.sources/written.txt`: the checksum of the joined `X.txt` this program last wrote (R4).
