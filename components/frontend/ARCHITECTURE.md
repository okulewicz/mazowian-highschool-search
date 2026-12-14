# Browser-local school comparison frontend

Status: a local point-to-point map and routing interface exists. A regional
map and walking route have been exercised locally; access from another LAN
device has not been verified. A school classes view with filters, profile tags,
class comparison and "set as point B" exists on synthetic data; comparison
projects and persistence remain unimplemented.
Read [the main architecture](../../ARCHITECTURE.md) first.

The first milestone is a LAN-accessible map using self-hosted OSM tiles and
point-to-point routing against the local OTP process. School selection and
comparison projects remain later work. The interface must disclose that
selected coordinates are sent to the local routing service.

## Responsibility and boundary

Provide school selection/comparison projects, JSON import/export, simple map
visualization, and fast routing between a clicked home point and school.
Serve a static client application and catalog artifacts from this component.
No project backend, accounts, or server-side project storage.

## Inputs and outputs

- Inputs: versioned discovery/details/ranking artifacts and the documented
  OTP v2.10 routing interface. Join catalogs on stable `school_id`.
- Map tiles: read the versioned local OSM PMTiles artifact produced by
  `transport-data` from `current/manifest.json` and `current/map.pmtiles`.
  The manifest declares PMTiles v3/Mapbox Vector Tiles, zooms 5–14, source
  checksum, renderer/configuration identity, and attribution. Consume with a
  PMTiles-capable vector-tile renderer and a frontend-owned style. The local
  deployment serves tiles through the frontend; never fall back to bulk
  requests to the public OSM tile service.
- The `poi` layer holds OSM points only: `class` is `school` (`amenity=school`,
  from z11) or `stop` (`highway=bus_stop`, `railway=tram_stop|halt|station`,
  from z13) with an optional `name`; areas become centroids. The style draws
  schools as large red and stops as small blue circles, with name labels from
  z13 (schools) and z15 (stops), and a legend marks both as OSM. These are map
  features, not the school catalog: catalog schools (stable `school_id`) must
  use a separate frontend layer with a visibly different marker. Stops are
  OSM, not GTFS stop IDs. Tiles generated before this layer existed lack it
  and simply show no markers until the update job regenerates them.
- The frontend-owned `src/map-style.ts` can be changed independently of the
  tile generator; its source layers and properties must match the existing
  tile schema. MapLibre 5.24 generates glyphs locally when the style omits a
  glyph URL, using the browser's sans-serif font; appearance depends on the
  device. No external font or tile service is contacted.
- The client fetches the tile manifest at page load and requests the
  immutable versioned archive with its output SHA-256 in the URL. HTML and
  the legacy `current` archive are not stored, while Vite's content-hashed assets
  and versioned archives are cacheable for one year. If the manifest is
  unavailable or invalid, a visible warning accompanies fallback to the
  uncached `current` archive. Existing tiles need not be rebuilt for style
  changes. Version directories must remain available to clients while in use.
  Nginx gzip-compresses JavaScript, CSS, JSON and HTML for clients that accept
  it; PMTiles range responses remain uncompressed.
- Address search (issue #24, implemented): the client queries the self-hosted
  `geocoder` through the same-origin `/geocode/` proxy only (nginx rewrites it
  to `http://geocoder:2322/api`, GET only, rate limited, 10 s timeout, access
  and error logging disabled for it because the request line carries the typed
  text; the upstream is resolved per request so nginx starts without the
  geocoder container). Never an external geocoder. `src/geocode.ts` sends
  `q`, `limit=5`, `lang=default` and a Mazovia `lat`/`lon` bias, and parses
  Photon GeoJSON `[lon, lat]` points, dropping invalid features. The UI
  debounces typing (500 ms, at least 3 characters, 200 maximum), cancels
  obsolete requests and lists up to five results as buttons; the user picks
  one (also when there is a single result) and it sets the point whose search
  box was used: point A (the browser-local home point) or point B. Both boxes
  accept addresses and named places (POI, e.g. a school or stop), because
  Photon indexes OSM names as well as addresses. This is a user-facing lookup
  of OSM places for choosing route points; it does not geocode the school
  catalog, which stays with `school-discovery` (no change of boundary).
  Empty, error and unavailable (network, 404, 502-504)
  outcomes show a message pointing to manual coordinates, which stay fully
  usable. Result text is set with `textContent` only. The page discloses that
  the typed address or place name goes to the local geocoder; queries are not stored.
  Reverse geocoding is not used. The e2e tests mock `/geocode/`, so CI needs
  no index.
- Project: `schema_version`, school/profile comparison entries, home point,
  comparison and travel preferences. Each entry references a `school_id` and
  profile/program identity (or unresolved raw profile text). Multiple profiles
  at one school must remain separate choices. Define migration/version
  compatibility at implementation.
- Private annotations: reviewer labels, opinions, preference/fallback notes,
  and manual overrides with provenance. These belong only to the project;
  never upload them to shared school catalogs or telemetry.
- Show open-door events and important admissions deadlines with event venues,
  admission cycles, source links, precision, and update/cancellation status
  alongside non-point requirements, profile/threshold, ranking, and fee data.
  Keep upcoming and historical dates distinct and flag stale/uncertain notices.
- Keep user-entered transit/bike/mixed travel estimates and route notes
  distinguishable from computed OTP results. Preserve uncertain raw values;
  never silently replace a manual estimate with a computed duration.
- Persistence: browser-local storage only, plus user-triggered JSON files.
  Document whether home location is included in exports after owner decision.
- Display source years/editions, stale data, and unknown fields. Historical
  cutoffs and rankings are context, not admission predictions.

## School classes view (issue #38, first slice)

- Scope: the school details/classes list for the published data (Warsaw and
  other sources such as Omikron, powiat piaseczynski) in the side panel
  ("Szkoły i klasy"); the "Dzielnica" filter lists districts of Warsaw schools
  and the city of schools elsewhere; `src/school-classes.ts` is the pure model
  (validation, join, filters, threshold text), `src/classes-view.ts` the DOM.
  Also: side-by-side comparison, selecting a school as point B and the profile
  filters (see below). Not yet: EWD, a map layer of catalog schools, saving a
  comparison in a project.
- Input: `/data/schools.json` and `/data/classes.json` (envelope and fields in
  the [data contract](../school-data-format/ARCHITECTURE.md); nginx serves them
  from `/data/school-data/current/` of the data volume with `no-cache`). The
  client rejects other `schema_version`s, skips records without `school_id`
  (and reports how many), ignores unknown fields and lists only the newest
  school year per school. A missing `classes.json` shows "Brak opublikowanych
  danych"; a missing `schools.json` shows `school_id` instead of names.
  The publisher is `school-details/publish_school_data.py` (local use only); the
  demo stack (`docker-compose.demo.yml`, see the README) publishes the synthetic
  files from `school-details/demo/`. Development and e2e use the synthetic
  fixtures in `tests/fixtures/` (fictional schools, no real data).
- Transparency: a prototype banner, a permanent data label from
  `/data/manifest.json` (`demo: true` = "Dane demonstracyjne (syntetyczne)";
  `distribution: local-only` = real data for local use only), a "Źródła danych"
  panel (one card per `source_details` entry: publisher, source URL, retrieval
  date, edition, kind, terms status, distribution; plus the transport feeds and
  OSM) and per-class "Źródło: ..., pobrano ..." in the class view and the
  comparison (`src/provenance.ts`, `src/provenance-view.ts`). Unknown values read
  "brak danych".
- Each class shows type, profile/profession (technikum: `profession` or
  `profession_raw`; liceum: `profile_name` or extended subjects), language,
  bilingual flag and language, groups, seats, school year, retrieval time and
  an http(s)-only source link. Records with a provisional id or the
  `ambiguous_key` flag carry a visible "niezweryfikowane" warning.
- Thresholds (owner decisions, issue #38): a missing threshold is `null` and
  reads "Oficjalnych progów nie ma - nie znaleziono źródła oficjalnych progów.
  Znasz je? Zgłoś w issue" with a link (new tab, `rel=noopener`) to issue #121,
  in the class view, the comparison and the sources panel; a published `0` is
  treated as missing, never shown. "Zakwalifikowanych" and "przyjętych" thresholds
  (`points_kind`) are labelled separately; an unknown kind says so. Texts such as
  `Laureat` are shown as a source note. Thresholds are context, not a
  prediction.
- Filters (owner decision): school type, profile/profession and language
  (case- and diacritics-insensitive substring over the shown profile/language
  and raw label), bilingual only, district, name/street, "my points" (shows
  classes with a threshold up to that value; classes without a threshold stay
  unless "hide classes without an official threshold" is ticked) and maximum
  travel time. The profile/profession filter stays a plain text search; the
  tag filters below are separate controls.
- Profile tags (issue #45; the model follows the recommendations in the issue,
  the owner has not yet confirmed them - see the open-questions table in the
  main architecture). A flat filter by extended subjects plus category tags
  (`humanistyczne`, `ścisłe`, `przyrodnicze`, `językowe`, `sportowe`,
  `artystyczne`, `inne`); a class can have several tags. The mapping subject ->
  tags and class type -> tags is configuration, not code:
  `config/profile-tags.json` (bundled by Vite; keys are `extended_subjects`
  codes compared without case and diacritics; maintained in the repository by
  the owner, changes are reviewed like data). An extended subject missing from the
  mapping gets the tag `inne`. `src/profile-tags.ts` is the pure model and
  `src/profile-tags.test.ts` validates the shipped file. Several selected tags or
  subjects combine with "any" (LUB, default) or "all" (I). A class whose
  `extended_subjects` is `null` is never excluded by the tag/subject filters
  (null is not a mismatch) and shows "brak danych". Sport classes come from
  `class_type` (`sportowy`, `mistrzostwa sportowego`) through the same mapping;
  a separate "Typ oddziału" filter selects any `class_type` (a `null` type is
  not excluded; bilingual stays its own checkbox). Technika have a separate
  "Zawód" filter over `profession`/`profession_raw` (technikum and branżowa
  classes; liceum classes are skipped when it is set). The data contract is
  unchanged: no new fields were needed. Real profile counts are not stored in
  the repository.
- Comparison: each class has a "Porównaj" checkbox (up to 4 classes, also from
  different schools; the selection survives filtering). `src/compare.ts` builds
  the table (rows: school, district, class, type, profile/profession, profile
  categories, language, bilingual, groups, seats, threshold, commute, school
  year). The threshold row reuses the labelled threshold text, so
  "zakwalifikowanych" and "przyjętych" stay separate, a missing threshold reads
  the "Oficjalnych progów nie ma ... Zgłoś w issue" notice and unknown values read
  "brak danych", never 0. The table warns when the compared thresholds are of
  different kinds (or unknown kind) or years, and when data is unverified.
  The commute row shows the OTP estimate if computed (see travel time).
- Point B: a school with coordinates has "Ustaw jako punkt B"; it fills the
  existing point B fields of the route form, sets the marker and flies the map
  there (same code path as picking a search result), after which "Wyznacz trasę"
  uses the existing routing query and UI. Schools without coordinates have no
  button (the travel line already says so).
- Travel time (issue #39, first slice): the button sends one existing
  `planConnection` request (`route.ts`, same mode/departure as the route form)
  from point A to each visible school that has coordinates, one at a time
  (250 ms gap, at most 20 schools per click, within the proxy rate limit) and
  shows the OTP duration. The maximum-time filter hides only schools whose
  computed time is higher; schools without coordinates, without a route or not
  yet computed stay visible and say so. Changing point A, date or mode clears
  the estimates. No transfers/margin ranking, EWD or combined comparison yet.
  School coordinates need `lat`/`lon` in `schools.json` (the Warsaw files have
  none; geocoding is `school-discovery` work).

## Implementation round

1. The TypeScript client renders locally generated tiles, lets the user choose
   points by map or coordinates, and requests routes through the local proxy.
   Source attribution and coordinate disclosure are displayed.
2. Later, add create/edit/delete projects, school selection/comparison, browser
   persistence, and validated import/export. Imported files are data, not code.
3. Later, add clickable school and home points. Current point-to-point routes
   have mode/time controls, geometry, duration and coordinate inputs.
4. Cancel obsolete routing requests and ignore stale responses when clicks
   change. Show loading, no-route, error, and unsupported-mode states.
5. Add a static serving container, focused CI checks, and attribution. Disclose
   coordinate transmission to routing/map/geocoding services; never send whole
   projects or store home points in telemetry, server logs, or shared caches.
   Show the linked OpenStreetMap contributor attribution visibly on the map;
   preserve any source processing credit from tile metadata.

For transit the client requests a 120-second additional transfer cost and
five-minute transfer slack, then ranks returned transit alternatives by OTP
generalized cost plus the time before itinerary start. The choice is a
provisional general trade-off, not a learned preference or reliability
guarantee; see the README for default boarding cost, search limitations and
synthetic-test assumptions. GTFS alone does not establish early boarding,
heating or shelter at a first stop.

## Acceptance checks

Test project export/import round trips, reload persistence, invalid/oversized
JSON, unsupported schema versions, removed school IDs, storage failure, and
explicit deletion. Validate coordinates and never render imported raw HTML.
Use synthetic report-like fixtures for multiple profiles at one school,
private reviewer notes, partial addresses, unknown/approximate ranking and fee
values, open days without a year, and `HH:MM`/`HH:MM:SS` duration estimates.
Cover upcoming/past deadlines, profile-specific dates, changed/cancelled events,
and uncertain dates without presenting them as confirmed current deadlines.
Spreadsheet/TSV ingestion is an open owner decision, not an implemented import.
Test rapid repeated clicks, stale responses, routing outages, missing rankings,
and keyboard-accessible comparison. No network request may upload a project;
do not claim offline operation merely because storage is local.
