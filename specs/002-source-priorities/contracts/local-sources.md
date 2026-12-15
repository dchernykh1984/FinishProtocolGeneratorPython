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
- A key not known is ignored; a `priority` that is no whole number of 1-99, or another value that cannot be read,
  makes the sidecar one that cannot be read: an ERROR, and the stream's priorities are not applied (the plan's
  research R4, rule 4) -- a typo never raises a device above the others.

A device writes its sidecar when it starts with a file and again when its priority, its point or its device id
changes.

## The folder beside a stream's file

Beside a stream's file -- the finish file, the groups file, `results_<n>.txt` of control point n -- the generator
reads devices from a folder named as `side_file` names a file, with `sources` and no ending: `results.txt` gives
`results.sources/`, `RESULTS.TXT` gives `RESULTS.sources/`, `finish.day1` gives `finish.day1.sources/`, `finish`
gives `finish..sources/`.

```text
results.txt
results.source.txt                 the sidecar of a chronometer writing results.txt itself, if one does
results.sources/
  site-chrono-5f1c0d2e-3fa9c1b2/   written by a fetch from the site
    lines.txt
    lines.source.txt
  finish-laptop/                   made by the referee: a chronometer's own files, copied as they are
    results.txt
    results.source.txt
```

- A device is a sub-folder holding a sidecar and its data file. The data file of a sidecar `<S>.source.txt` is
  `<S>.txt` (its ending in any case), else `<S>`, else, for `<S>` ending with a dot, `<S>` without it -- the inverse
  of the name above. Any other file in it is ignored (a chronometer's chip reads, its backups). A sub-folder with
  one data file and no sidecar is that device at the default priority (a WARNING), and one with two such files
  cannot be read; one that cannot be read -- two pairs, a sidecar or a file that cannot be read -- is an ERROR, and
  that stream is read with the devices that could be read, with no priorities (the plan's research R4, rule 4).
- A device whose sidecar names another stream than the folder's is an ERROR in the log and is not read; one whose
  sidecar names another point is read as the folder's point, with a WARNING naming both -- the referee's placing it
  there is the newer word.
- **How a stream is read**: the stream's file is its list, every line in its order, as before; each line is a mark
  of the device whose data file holds it (lines compared decoded, without their line ends); a line in no device's
  file is of the device the file's own sidecar names, else the file's, at the default priority; then all the lines
  of a device none of whose lines is in the file -- the referee's, or an FTP action's while the stream comes from
  FTP --, in the sub-folders' order by name; with no file, every device's lines. A fetch writes its devices' lines
  into the file itself, so the file decides what of them is read.
- **Names of the fetch's pattern are the fetch's, `ftp-` ones an FTP action's**: the fetch removes only names of its
  own pattern below, an FTP "Download" makes the `ftp-` ones the server's (the server's name made safe as an id is,
  with its hash); a referee names their own sub-folders otherwise. A fetch's sub-folder is named `site-`, the device
  id with every character but letters, digits, `.`, `_` and `-` made `_`, cut to 40 characters, then `-` and the
  first 8 hex digits of the SHA-256 of the whole id: no id can reach outside the folder, name a reserved file, or
  meet another id on a disk that does not tell capitals apart. The id itself is in the sidecar.
- Over FTP the same folder, beside the same file name, on the server, its sub-folders kept locally under `ftp-`
  with their pair named `lines.txt` and `lines.source.txt`, and the server's `X.source.txt` beside `X.txt`; a
  sidecar is copied, never merged.
