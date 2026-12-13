# Browser-local school comparison frontend

Status: a local point-to-point map and routing interface exists. A regional
map and walking route have been exercised locally; access from another LAN
device has not been verified. School comparison and project persistence remain
unimplemented.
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
