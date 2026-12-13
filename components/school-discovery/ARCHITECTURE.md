# School website and location discovery process

Status: the shared `school_id` function and a Photon-based coordinate lookup exist
(issue #103, Warsaw); no catalog extraction or RSPO import yet.
Read [the main architecture](../../ARCHITECTURE.md) first.

## Responsibility and boundary

Discover high schools in the agreed coverage, their official websites, and
locations. This is a containerized extraction process. Profile/admission/fee
parsing belongs to `school-details`, rankings to `school-rankings`.

## Inputs and outputs

- Inputs: owner-approved school registry/source exports, coverage/school-type
  filters, and any approved geocoding configuration.
- Output: versioned base school catalog for details, rankings, and frontend.
- Each record: stable `school_id`, source identifiers, official name, aliases,
  website URL, address, WGS84 latitude/longitude when known, and provenance.
- Preserve unresolved websites/locations as unknown with diagnostic status;
  do not invent coordinates or identify schools solely by normalized names.

## School identity (owner decisions, issue #41)

The full file format is in the [data contract](../school-data-format/ARCHITECTURE.md).

- `school_id` is ours and stable; `rspo_id` is a separate nullable column filled
  when RSPO data is available. Published as static `schools.json` (the shared
  envelope with its rows in `records`;
  "table" does not mean a database table).
- An id is created once, from district and normalized name, and then frozen in
  `schools.json`; it is never recomputed. A name missing from the registry
  creates a new id flagged "possible rename" for review. Confirmed renames and
  mergers are recorded as aliases of the existing id.
- Matching in later runs uses the address together with the school type (one
  complex can share an address), then the name. Ambiguous matches go to review;
  nothing is guessed. Warsaw admission-point files carry no street, so address
  matching needs the admission plan (`Plan naboru`) or RSPO.
- Ids are assigned here, through one shared function; `school-details` and the
  parsers must not invent their own scheme.

## Implemented (issue #103)

- `school_id.py`: `IdRegistry(existing_records).resolve(district, name, street=None,
  school_type=None)` returns the `school_id`, `flags` and whether the id was created.
  Ids are `<district-slug>-<name-slug>` (diacritics folded). The registry is loaded
  from the previous `schools.json`, so ids are frozen and aliases match. Rules:
  same key with known equal street and type is the same school (an identical
  repeat, including both unknown, too); a different known street or type gets a
  numeric suffix (`-2`); a match with an unknown street or type on one side is kept
  and flagged `ambiguous_key` (never merged silently; the candidates are reported);
  a name missing from a non-empty registry is a new id flagged `possible_rename`
  (an empty registry flags nothing). Confirming a rename means adding the old name
  to `aliases` of the record; that is a manual review step. The Warsaw writer
  (`school-details/warsaw_artifacts.py`) uses it; other adapters must too.
- `geocode_schools.py`: coordinates from the self-hosted Photon of
  `components/geocoder` (OpenStreetMap, ODbL; attribution kept in
  `geocode_source`; no external geocoder). Query `<name> Warszawa`; accepts only
  `amenity=school|college` features in Warsaw with a matching name (and street when
  both are known). One place (candidates within 150 m are one) gives `matched`,
  `lat`, `lon`, `geocode_precision: "poi"`; several places give `ambiguous`
  without coordinates; none gives `unknown`. Nothing is derived from a street name,
  so schools missing in OSM or named differently stay without coordinates (the
  UI says "brak współrzędnych"). Offline tests use a fake fetcher. Manual run:
  `docker compose --profile jobs run --rm school-data` does it as part of the local
  publication (see the school-details brief); standalone, from a container on the
  compose network with the geocoder running:
  `python geocode_schools.py schools.json --photon http://geocoder:2322` (updates
  the file in place; `--force` redoes matched schools). Queries are not logged.
- Tests: `python3 -m unittest discover -s components/school-discovery -p 'test_*.py'`.

## Implementation round

1. Confirm authoritative sources, school types, coverage, and permitted usage.
2. Define the shared school identity/schema contract with its consumers.
3. Extract and normalize records, deduplicate by authoritative identifiers,
   validate URLs and coordinates, and record uncertain matches for review.
4. Provide an idempotent extraction command, container, versioned artifacts,
   and documented correction/reconciliation behavior across refreshes.

## Acceptance checks

Fixture tests cover Polish diacritics, duplicate names at different addresses,
renamed schools, missing websites, ambiguous geocoding, out-of-coverage records,
and stable IDs across repeated runs. Validate discovered URLs before fetching;
honor source/geocoder rate limits and licenses.
