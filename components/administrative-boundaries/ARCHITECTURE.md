# administrative-boundaries

Batch connector (container job `boundaries`, compose profile `jobs`) that keeps
the map's school-coverage outline up to date. Decision: owner, 17 Dec 2026,
issue #180 (root brief, open-questions table).

## Responsibility and boundary

- Computes which powiaty already have downloaded school data from
  `school-data/current/schools.json`, and fetches their official boundaries.
- Publishes one GeoJSON outline of the union of those powiaty. It does not
  decide how the frontend styles it and does not serve HTTP itself.
- The browser never contacts geoportal.gov.pl; only this job does.

## Inputs and outputs

Input: `schools.json` (`powiat`, `city`; no TERYT code, so matching is by
normalized name; records with city Warszawa and no powiat count as
`warszawa`), and the PRG WFS 2.0.0
`https://mapy.geoportal.gov.pl/wss/service/PZGIK/PRG/WFS/AdministrativeBoundaries`,
type `ms:A02_Granice_powiatow`, filtered to Mazowieckie (`JPT_KOD_JE` 14*),
GML 3.2 with `urn:ogc:def:crs:EPSG::4326` (lat-first axis order, swapped to
GeoJSON lon/lat).

Output: `<data-root>/boundaries/versions/<id>/coverage.geojson`, with
`boundaries/current` atomically switched. The file has one `MultiLineString`
feature (shared edges between adjacent powiaty are cancelled, so only the outer
outline remains) and top-level `source` (service URL, layer, `retrieved_at`,
attribution), `powiaty` (teryt, name) and `unmatched_powiaty` (names in
`schools.json` that match no boundary; they are reported, never guessed).
The frontend serves it at `/boundaries/coverage.geojson`.

## Rules

- HTTPS only, response size capped, GML with DOCTYPE/ENTITY rejected.
- Idempotent: skipped when the set of covered powiaty is unchanged; a
  fetch/parse failure keeps the current version. An empty or fully unmatched
  school set publishes an empty outline (the frontend then shows "brak"), not
  a stale one. Runs are serialized with a lock file, so an older run cannot
  overwrite a newer result.
- Refresh is run after school data changes (`docker compose run boundaries`).
  The `school-data` job that publishes `schools.json` is itself a manual
  compose job, so this one is run as the step right after it; both are
  idempotent and neither is part of the weekly transport scheduler.
- Redirects are followed only to the same HTTPS host; coordinates must be
  finite numbers.
- The owner confirmed (17 Dec 2026) that PRG boundaries may be redistributed
  publicly; the source, retrieval time and GUGiK attribution are always kept
  with the output.
- The release bundle (`transport-data`) packs `boundaries/current/coverage.geojson`
  and fails when it is missing or lacks provenance, so run this job after the
  school-data job and before packing a release.

## Acceptance checks

`python3 -m unittest discover -s components/administrative-boundaries -p 'test_*.py'`
uses synthetic GML only; CI never downloads real boundaries.
