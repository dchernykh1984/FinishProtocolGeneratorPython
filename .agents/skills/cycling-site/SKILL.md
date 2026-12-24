---
name: cycling-site
description: How this app reads from and writes to the cycling website - start lists, timing data, protocol upload/delete, and live stats. Use when working on HTTP sync or the live-stats feature. Contains no secrets.
---

# Cycling-site integration

The site is a REST API configured per race on the HTTP tab: a base site URL and
an upload token. The token is a SECRET tied to the competition (found on the competition
detail page when logged in) - never hardcode, log, or commit it. Networking code is in
`app/http_io.py`; UI wiring and worker threads are in `app/main_window.py`.

## Endpoints (base = the configured site URL)

- `GET  /api/v1/start-list/?...`     fetch the merged start list
- `GET  /api/v1/group-times/?...`    fetch group start times
- `GET  /api/v1/finish-times/?...`   fetch finish crossings
- `GET  /api/v1/remote-points/?...`  fetch intermediate control-point crossings
- `POST /api/v1/protocols/upload/`   multipart HTML upload of one protocol (+ token)
- `POST /api/v1/protocols/delete/`   remove a protocol (idempotent)
- `POST /api/v1/live-stats/`         push per-competitor live standings
- `GET  /api/v1/live-stats/{competition_id}/{bib}`  public read for the Garmin field

## Input sources

Each stream (start list / group times / finish times / remote points) has a source:
"Use local data" or "Get data from site". When set to site, the app fetches that stream
and writes it into the local file before generating, so generation always reads from
disk. A failed fetch leaves the local file untouched and generation continues with
whatever is on disk. A file the last fetch did not write itself is copied to `temp/`
before it is replaced, and the log names the copy (`sources.replace_from_site`).

## Publishing and editing protocols

Groups and absolute protocols each have an independent HTTP action: Nothing, Upload, or
Delete. Any stored value that is not exactly `Upload` or `Delete` is treated as
`Nothing` (safe default). There is no separate edit call: re-uploading with the same
competition token overwrites the stored protocol; `delete` removes it.

Both calls carry `section` (`http_section`, cycling-site #452): the number of the event's
protocol section on the site, 1 being the event's own. The site keeps one protocol of
each type per section and refuses a section the event does not have. In `fpg_info.txt`
the `HttpSection` tag is the last line, so an older version still reads every tag
before it; a file without it, or with a value below 1, loads as section 1.

## Protocols as data (issue #310)

An upload carries the HTML, the structured document (`app/protocol_document.py`), or
both -- `http_protocol_format` (`HttpProtocolFormat`): `HTML + Data` (default), `HTML`,
`Data`. The site draws a document in its own look (phone, desktop, skins) and keeps the
HTML of the same upload as the original; the last upload wins.

- The document is built from `app/protocol_rows.py`, the same calculations the HTML
  writer uses, after `prepare_statuses`; never compute a protocol value in one of them
  only. `tests/test_protocol_document.py` checks every value of the HTML appears in the
  document, for every scenario in `tests/protocol_scenarios.py`.
- Schema: `tests/fixtures/protocol-document-v1.json`, a copy of the site's
  `protocols/schema/protocol-document-v1.json` -- refresh it when the site's schema
  changes. A new column or header line needs only the builder.
- A document the site refuses comes back as `document_error`: logged as a warning, the
  HTML is still shown. A failing build is logged and the HTML still goes out.
- `protocol_language` (`ProtocolLanguage`) tells the site the labels' language.
- `tests/fixtures/golden/` pins the HTML byte for byte; regenerate
  (`REGENERATE_GOLDEN=1`) only for a change to the HTML that is meant.

## Live stats (Garmin data field)

When "Send group statistics" / "Send absolute statistics" is on, every regeneration also
POSTs a `bib -> {key: value}` snapshot (place, qty, gap_prev/gap_next/gap_leader, their
per-lap deltas, laps) to `/live-stats/`. The site stores the dict opaquely, so new keys
can be added on this side with no site change. Gap sign is from the reader's point of
view: a rider ahead of you is `+`, a rider behind you is `-`, and a dead heat to the
recorded millisecond has no gap, `+0:00` either way; the delta keeps its own meaning
(`+` grew, `-` shrank).

## Network gotcha

`urlopen(timeout=...)` does NOT bound DNS resolution (`getaddrinfo`). A stuck lookup can
keep an upload worker running indefinitely. The UI must stop and wait its QThread workers
on close (`closeEvent` -> `_stop_workers`), otherwise Qt destroys a still-running QThread
during teardown and aborts the process with "QThread: Destroyed while thread is still
running".
