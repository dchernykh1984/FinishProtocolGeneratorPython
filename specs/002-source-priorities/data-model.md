# Data model

The program keeps no database: these are the shapes the run works with and the files that hold them.

## Source -- one timing device of a stream

| Field | Type | Rule |
| --- | --- | --- |
| device_id | text | from the site's answer, or the sidecar; the sub-folder's name when its sidecar names none; the file's name for the file's own lines |
| priority | int 1-99 | smaller is more trusted; 50 when the site or the sidecar names none, and for the file's own lines |
| origin | site / ftp / folder / file | a fetch's sub-folder (`site-`), an FTP one (`ftp-`), the referee's, or the stream's file itself (R4) |
| online_judge | bool | its id is `online-judge` (R5) |

## Mark -- a line of a crossing stream (finish, control point)

`FinishCompetitorElement` as today -- number, time, action, penalty -- and its `source` (Source; none for a stream
with no folder and no `X.source.txt`; the file's own, at 50, for a line in no device's file, R4). The marks reach the
calculation in the order read (R4), less those set aside.

## GroupStart -- a line of the groups stream

`GroupStartElement` as today and its `source`.

## Crossing -- a mark the calculation counted

The arrays of `FinishProtocolElement` that hold a rider's crossings of the finish line and of each control point
gain, beside each time, the source of the mark it came from. `from_track` of a lap or a split is worked out from
it (R6).

## Set aside -- a mark the step left out

Not kept: each is one WARNING in the run's log -- number, point, its time and source, and the kept mark's time and
source; for the delay and the latest gate, a count a stream, a mark with no day named.

## Settings (`fpg_info.txt`, appended)

| Tag | Value | Meaning |
| --- | --- | --- |
| `PublishDelayMinutes` | whole number, 0 | the delay (R7) |
| `HideLatestGate` | 0 / 1 | do not show a rider's latest gate (R8) |

## Files

- `X.sources/<device>/`: a device's data file and its sidecar ([local-sources.md](contracts/local-sources.md));
  names of the fetch's pattern (`site-<safe id>-<8 hex>`) are the fetch's, `ftp-<safe name>-<8 hex>` an FTP
  action's.
- `X.source.txt` beside `X.txt`: the sidecar of a device writing the stream's file itself, if one does.
