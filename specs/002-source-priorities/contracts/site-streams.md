# Contract: what the generator reads of the site's timing streams

The site's side is cycling-site `specs/447-online-judge/contracts/timing-streams.md`; this is what this program
takes from it.

- `GET /api/v1/group-times/` and `/finish-times/`: `devices`, each with `device_id`, `items` and `priority`. The
  joined `items` are not read for these two: the program already joins the devices' lines itself
  (`http_io._device_lines`); only the remote points' joined `items` are read today.
- `GET /api/v1/remote-points/`: `points`, each with `point_number` and `devices` as above. A point listed twice,
  or a point number that is no whole number, is refused as today.
- A device without `priority` has 50. A device with a priority outside 1-99 is refused with the rest of the
  answer, as an answer that is not lines is today.
- `online-judge` is the site's device for the crossings it counts from riders' tracks; its lines are
  `bib#D H:M:S.mmm#nextLap#`, in the event's time zone.
- Each device's lines go into `X.sources/site-<safe id>/lines.txt` with its sidecar, and the joined lines into
  `X.txt` as today, in the site's order; the fetch replaces the `site-` sub-folders it wrote before
  ([local-sources.md](local-sources.md)).
