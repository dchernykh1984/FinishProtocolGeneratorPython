# Contract: a stream's devices on the disk

Shared by FinishProtocolGeneratorPython (reads and writes it), the chronometers (ChronometerPython,
ChronometerAndroid) and PhotoFinish (write the sidecar beside their own files). Every file is UTF-8, lines end
with a line break, and an older tool that knows nothing of this reads every file it read before.

## The sidecar

Beside a file of lines a device writes its sidecar, named as the chronometer's `side_file` names a file beside its
results file: `results.txt` gives `results.source.txt`, `finish.day1` gives `finish.day1.source.txt`, a name with no
ending such as `finish` gives `finish..source.txt`. Its content, `key=value` a line:

```text
device_id=chrono-5f1c0d2e
priority=50
stream=crossings
point=0
```

- `device_id`: the device's own id, as it sends it to the site; up to 64 characters, no `#` and no line break -- a
  writer drops both from what it writes.
- `priority`: a whole number 1-99, a smaller one the more trusted.
- `stream`: `crossings` for `number#time#action#` lines, `groups` for `group#time#` lines.
- `point`: for `crossings`, the point the lines are of: 0 the finish line, n a control point.
- A key not known is ignored; a value that cannot be read leaves that key at its default (`priority` 50) and is a
  WARNING in the reader's log.

A device writes its sidecar when it starts with a file and again when its priority, its point or its device id
changes.

## The folder beside a stream's file

For a stream read from `X.txt` -- the finish file, the groups file, `results_<n>.txt` of control point n -- the
generator reads devices from `X.sources/`:

```text
results.txt
results.sources/
  written.txt                      the checksum of results.txt as the last download wrote it, and its devices' order
  site-chrono-5f1c0d2e-3fa9c1b2/   written by a download from the site
    lines.txt
    lines.source.txt
  finish-laptop/                   made by the referee: a chronometer's own files, copied as they are
    results.txt
    results.source.txt
```

- A device is a sub-folder holding a sidecar and its data file. The data file of a sidecar `<S>.source.txt` is
  `<S>.txt`, else `<S>`, else, for `<S>` ending with a dot, `<S>` without it -- the inverse of the name above. Any
  other file in it is ignored (a chronometer's chip reads, its backups). A sub-folder with no pair, or with two, is
  a WARNING and is not read.
- A device whose sidecar names another stream than the folder's is an ERROR in the log and is not read; one whose
  sidecar names another point is read as the folder's point, with a WARNING naming both -- the referee's placing it
  there is the newer word.
- A sub-folder the generator writes from the site is named `site-`, the device id with every character but
  letters, digits, `.`, `_` and `-` made `_`, cut to 40 characters, then `-` and the first 8 hex digits of the
  SHA-256 of the whole id: no id can reach outside the folder, name a reserved file, or meet another id on a disk
  that does not tell capitals apart. The id itself is in the sidecar.
- When the folder is read and when the stream's own file is read instead: the plan's research, R4.
- Over FTP the same folder, beside the same file name, on the server.
