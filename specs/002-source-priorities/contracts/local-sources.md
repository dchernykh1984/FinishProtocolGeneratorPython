# Contract: a stream's devices on the disk

Shared by FinishProtocolGeneratorPython (reads and writes it), the chronometers (ChronometerPython,
ChronometerAndroid) and PhotoFinish (write the sidecar beside their own files). Every file is UTF-8, lines end
with a line break, and an older tool that knows nothing of this reads every file it read before.

## The sidecar

Beside a file of lines `<stem>.txt` a device writes `<stem>.source.txt`, `key=value` a line:

```text
device_id=chrono-5f1c0d2e
priority=50
stream=crossings
point=0
```

- `device_id`: the device's own id, as it sends it to the site; up to 64 characters, no `#` and no line break.
- `priority`: a whole number 1-99, a smaller one the more trusted.
- `stream`: `crossings` for `number#time#action#` lines, `groups` for `group#time#` lines.
- `point`: for `crossings`, the point the lines are of: 0 the finish line, n a control point.
- A key not known is ignored; a value that cannot be read leaves that key at its default (`priority` 50) and is a
  WARNING in the reader's log.

A device writes its sidecar when it starts and again when its priority, its point or its device id changes; the
sidecar of a results file named `results.txt` is `results.source.txt`, next to it.

## The folder beside a stream's file

For a stream read from `X.txt` -- the finish file, the groups file, `results_<n>.txt` of control point n -- the
generator reads devices from `X.sources/`:

```text
results.txt
results.sources/
  written.txt                      the checksum of results.txt as the generator last wrote it
  chrono-5f1c0d2e/
    results.txt                    a chronometer's own file, copied as it is
    results.source.txt             its sidecar
  online-judge/
    lines.txt                      written by the generator from the site's answer
    lines.source.txt
```

- A device is a sub-folder holding a pair `<stem>.txt` and `<stem>.source.txt`; any other file in it is
  ignored (a chronometer's chip reads, its backups). A sub-folder with no pair, or with two, is a WARNING and is
  not read.
- A device whose sidecar names another stream, or another point, than the folder's is an ERROR in the log and is
  not read.
- When the folder is read and when the stream's own file is read instead: the plan's research, R4.
- Over FTP the same folder, beside the same file name, on the server.
