# Browser-local school comparison frontend

Status: a local map and school commute interface exists. A school classes view
with filters, profile tags, browser-local comparison selections, XLSX export,
and transit and bicycle estimates exists on synthetic data. Named comparison projects and JSON
import/export remain unimplemented.
Read [the main architecture](../../ARCHITECTURE.md) first.

The map uses self-hosted OSM tiles and routes to schools against the local OTP
process. The interface discloses that coordinates are sent to that service.

## Responsibility and boundary

Provide school selection/comparison projects, comparison XLSX export, JSON
import/export, simple map visualization, and fast routing between a clicked
home point and school.
Serve a static client application and catalog artifacts from this component.
No project backend, accounts, or server-side project storage.

## Inputs and outputs

- Inputs: versioned discovery/details/ranking artifacts and the documented
  OTP v2.10 routing interface. Join catalogs on stable `school_id`.
- The experimental [release bundle](../transport-data/ARCHITECTURE.md#release-bundle-prototype)
  restores the same read-only transport, tile and school paths. It is not yet
  wired into release Compose and requires reviewed source rights. Its school
  manifests require source-specific license and attribution; the school-source
  view does not yet display those fields, so required attribution must be made
  visible before deploying a catalog.
- Map tiles: read the versioned local OSM PMTiles artifact produced by
  `transport-data` from `current/manifest.json` and `current/map.pmtiles`.
  The manifest declares PMTiles v3/Mapbox Vector Tiles, zooms 5–16, source
  checksum, renderer/configuration identity, and attribution. Consume with a
  PMTiles-capable vector-tile renderer and a frontend-owned style. The local
  deployment serves tiles through the frontend; never fall back to bulk
  requests to the public OSM tile service.
- The `poi` layer holds OSM points only: `class` is `school` (`amenity=school`,
  from z11) or `stop` (`highway=bus_stop`, `railway=tram_stop|halt|station`,
  from z13) with an optional `name`; areas become centroids. The basemap omits
  OSM school points and labels; it draws stops as small blue circles with name
  labels from z15 and shows only stops as OSM in the map legend. These are map
  features, not the school catalog: catalog schools (stable `school_id`) use a
  separate frontend layer with a visibly different marker. Stops are OSM, not
  GTFS stop IDs. Tiles generated before this layer existed lack it and simply
  show no stop markers until the update job regenerates them.
- The frontend-owned `src/map-style.ts` can be changed independently of the
  tile generator; its source layers and properties must match the existing
  tile schema. Road classes use graded casing/fill widths through zoom 19;
  footways and paths appear as a thin dashed hint from zoom 15. Bridges and
  tunnels use ordinary road-class styling without feature-specific casing,
  colors or dashes. Explicit one-way tags show direction arrows from zoom 15.
  Place labels use the existing OSM `place` class for hierarchy: cities and
  towns get larger zoom-scaled text and placement priority over villages and
  smaller settlements. Population data is not used; this styling needs no tile
  regeneration.
  OSM school points and labels are omitted from the basemap; catalog school
  markers and OSM stop markers remain. MapLibre 5.24 generates glyphs locally
  when the style omits a glyph URL, using the browser's sans-serif font;
  appearance depends on the device. No external font or tile service is
  contacted.
- Raster basemap: the browser does not decode PMTiles. The frontend image also
  runs tileserver-gl (loopback port 8082, started by `frontend-entrypoint` next
  to nginx; image base is tileserver-gl on Ubuntu with Ubuntu's nginx). It uses the
  `src/map-style.ts` style baked at build time and Noto Sans Regular glyphs
  (OFL) to render 256 px PNG tiles (xyz zooms 1–17; each is cropped by the internal `tile-padder` from a larger render, so labels crossing tile edges are not cut) from the manifest's current archive, once per
  tile. It serves only the version it loaded at start (other versions give 404).
  Nginx caches rendered tiles in the `tile-cache` volume, keyed by version + z/x/y,
  and serves geometry-only `/tiles/raster/<version>/<z>/<x>/<y>.png?style=<rev>` (labels are drawn by the browser from PMTiles, glyphs via `/fonts/`) with immutable headers
  (`X-Tile-Cache` MISS/HIT). The renderer polls `tiles/current` and reloads itself (SIGHUP) when a
  data update publishes a new archive; the cache key includes the archive version and `style` revision.
  `docker volume rm` the tile cache to free space; old entries otherwise expire. If the renderer cannot start (no manifest), tiles answer 502.
  stops, county boundaries and WTP coverage stay client-side GeoJSON. If the
  manifest is invalid the UI warns and shows no basemap; there is no fallback.
- The client fetches the tile manifest at page load and builds the raster URL
  from its version. HTML and the manifest are not stored, while Vite's
  content-hashed assets and raster tiles are cacheable for one year. Nginx
  gzip-compresses JavaScript, CSS, JSON and HTML for clients that accept it.
- The footer shows the app version on the right, from `git describe --tags
  --long` passed as the `APP_VERSION` build argument: `1.3.4` for a clean tag,
  `1.3.4+7 (abc1234)` after commits, `, zmiany lokalne` when dirty, `dev` when
  unknown.
- Nginx serves only `/.well-known/pki-validation/C6AD70B2815C674175A9DF2B604E7FA4.txt`
  from the host directory `PKI_VALIDATION_DIR` (default
  `/run/secrets/pki-validation`), mounted read-only at `/var/www/pki-validation`.
  Keep the validation file outside Git and place it directly in that directory;
  no other mounted files have a URL. The public HTTP endpoint must route this
  request to the frontend.
- The frontend image includes an empty `/etc/nginx/tls.conf` by default, so
  existing HTTP deployments are unchanged. Mount `nginx-tls.conf` at that path
  to enable HTTPS on port 8443, and mount the certificate chain and private key
  as `/run/secrets/tls_certificate` and `/run/secrets/tls_private_key`.
  Neither secret belongs in an image, Git, or an Actions log. Publish only the
  HTTPS port for TLS deployments; Nginx still listens on 8080 internally.
  `docker-compose.release.yml` connects the GHCR images, runtime secrets and
  the existing read-only data volume without exposing the HTTP port.
  It masks the volume's school catalog with an empty read-only tmpfs by default.
  The Node, Go, Playwright and Nginx build stages use digest-pinned base images.
  The image labels the public code repository with
  `org.mazowian.source_repository` and the commit with
  `org.opencontainers.image.revision`. It omits `org.opencontainers.image.source`
  to avoid automatically inheriting access from the public repository.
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
- Persistence: selected comparison IDs are stored in browser IndexedDB only.
  Selection changes, removals, and clearing update the saved state. This is not
  full project persistence; named projects and user-triggered JSON import/export
  remain future work. Document whether home location is included in project
  exports after owner decision.
- Display source years/editions, stale data, and unknown fields. Historical
  cutoffs and rankings are context, not admission predictions.

## School classes view (issues #38, #39, #45, #103)

Designed for a teenager choosing a school on a desktop: many options while
browsing, a short readable comparison once chosen.

- Layout (`index.html`, `src/style.css`): a compact yellow prototype and data
  notice and a separate voluntary author-support banner with a BuyCoffee link
  above the header; support must not be presented as a transaction. On
  narrow screens the banner is a sticky button-only bar that slides away while
  scrolling down; on desktop `src/support-nudge.ts` highlights the button once
  after 100 s with a spiralling arrow, glow and scale (once per tab session via `sessionStorage`, deferred while the tab is hidden; skipped
  with reduced motion or once the link was clicked, remembered in browser
  `localStorage` key `support-link-clicked`; no telemetry, #196). The footer
  links to sources and retains OSM attribution. The
  data notice distinguishes synthetic data and explicit local-only restrictions.
  Unknown source terms do not get a banner label; detailed terms, source names
  and provenance remain in the sources panel. The exact obsolete owner-decision
  notice is treated as unknown without changing the existing manifest. Source
  processing is shown when supplied. The header has the app title, "Skąd
  dojeżdżasz?" (point A search) and arrival time; the
  arrival date is the oldest Tuesday within the current WTP feed's service
  bounds and is shown beside the time. Three columns that scroll
  independently: filters (left), schools (middle, tabs "Lista szkół" and
  "Porównanie"), and the side column (right) with the auxiliary map, the
  comparison tray and sources. The left and right columns collapse
  independently via buttons in two fixed rails beside the columns (`src/columns.ts`; `.filters-collapsed` /
  `.side-collapsed` on `.layout`); the choice is stored only in this browser's
  localStorage (`mazowian-columns`), both expanded by default, and the buttons
  are hidden in the stacked layout below 760 px (issue #163). School names in the
  comparison header and tray are buttons (schoolButton) that call map.focus:
  expand the right column, fly to the school at zoom 15 and open a name popup
  (issue #165); schools without coordinates stay plain text. In the compact map,
  school popups show only names and a "Pokaż klasy" action; the expanded map
  retains school details. The comparison tray list grows to its full height at
  all viewport sizes, leaving vertical scrolling to its containing page or
  panel. Schedule validity and privacy disclosures are
  inside the sources panel; the owner confirmed that the address and coordinate
  transmission disclosure remains there rather than beside the origin field.
  "Powiększ mapę" expands the map to a full
  overlay (`body.map-expanded`, Escape closes it). Below 1100 px the side column
  narrows to preserve space for the filters; below 760 px everything is one
  column.
- Scope: `src/school-classes.ts` is the pure model (validation, join, plan/points
  deduplication, filters, sorting, threshold and travel text),
  `src/profile-tags.ts` the classification, `src/specialization.ts` the school
  profile, `src/compare.ts` the comparison table, `src/classes-view.ts` the DOM.
  The selected comparison IDs are persisted locally in IndexedDB and the
  current comparison can be exported to `.xlsx`; named projects and JSON
  import/export are not yet implemented. EWD is also not implemented.
- Input: `/data/schools.json` and `/data/classes.json` (envelope and fields in
  the [data contract](../school-data-format/ARCHITECTURE.md); nginx serves them
  from `/data/school-data/current/` of the data volume with `no-cache`). The
  client rejects other `schema_version`s, skips records without `school_id`
  (and reports how many), ignores unknown fields and lists only the newest
  school year per school. When rows of that year carry a `class_code` (the
  Warsaw points table, Omikron offers), only those per-class rows are shown and
  the aggregate plan rows (no `class_code`) are summed into "Plan naboru: N
  miejsc, M oddziałów"; otherwise the plan rows are the classes. A missing
  `classes.json` shows "Brak opublikowanych danych"; a missing `schools.json`
  shows `school_id` instead of names. The publisher is
  `school-details/publish_school_data.py` (local use only); development and e2e
  use the synthetic fixtures in `tests/fixtures/` (fictional schools).
- School list: one row per school (`details`), a table-like summary with name,
  type, district and address, school profile with direction chips, threshold
  range ("min-max pkt", plus a bar on the 0-200 scale with one dot per class and
  the user's points; values above 200 from extra tests are clamped to the end of
  the bar), class count and commute. Sort by name, highest or lowest threshold, or
  commute time (unknown values last). Rows open automatically when at most 5
  schools match; at most 60 rows are rendered. The opened row shows the website,
  the plan summary and a class table: "Porównaj"
  checkbox, code and label, directions, extended subjects (readable names) or
  profession, languages ("angielski (kontynuacja), niemiecki (od podstaw)"),
  threshold "min · mediana · max" (the full labelled text in the tooltip), a "wyraźnie wyżej niż reszta szkoły" badge, the margin to "my points", seats and the
  source link. Records with a provisional id or the `ambiguous_key` flag carry a
  visible "niezweryfikowane" warning.
- Locations: `geocode_precision` `poi` and `source` are exact; `poi_street`
  (school complex building on the same street) and `street` (street centre) show
  "lokalizacja przybliżona" with an explanation, also in the commute text. An
  address whose number/postcode came from OpenStreetMap (`address_source:
  geocoder`) says so in its tooltip. Schools without coordinates read "brak
  lokalizacji".
- Thresholds (owner decisions, issue #38): a missing threshold is `null` and
  reads "Oficjalnych progów nie ma - nie znaleziono źródła oficjalnych progów.
  Znasz je? Zgłoś w issue" with a link (new tab, `rel=noopener`) to issue #121; a
  published `0` is treated as missing, never shown. "Zakwalifikowanych" and
  "przyjętych" thresholds (`points_kind`) are labelled separately; `Laureat` is
  a source note. Thresholds are context, not a prediction.
- Older, confirmed records with official thresholds are shown separately in
  "Progi archiwalne" on the school row, with the intake year, threshold kind
  and original source. Records from `piaseczno-thresholds-*` stay in the archive
  even when the school has no published offer. They can be selected in the
  comparison without affecting current-offer thresholds. Highest/lowest
  threshold sorting falls back to the newest archive when the current offer has
  no numeric minimum, using only the same comparable minima as the "Moje punkty"
  filter; the collapsed school row shows that exact range and year, marking
  unknown-scale values as approximate.
  Schools that have only archival records remain visible when no class filter is active.
- The "Moje punkty" filter falls back to the newest historical threshold at
  school level only when the current offer has no numeric minimum. It does not
  assign that threshold to a current class; the archive stays separately
  labelled with its full year, threshold kind and source link. Keep multiple
  thresholds from the newest cycle separate. Compare records with a known kind
  and a scale of 200 or null; a null scale is an approximate raw comparison,
  never a conversion. Warn beside the filter results that it can wrongly exclude
  schools, even when the affected school is hidden. Known non-200 scales and
  unknown kinds remain incomparable. If the newest archive cannot be compared, keep the school visible and
  explain why. This includes schools with no current offer, without presenting
  their archive as one. Comparison rows use yearless "Próg min/med/max" labels
  and show every selected threshold value. Older or unknown years are marked
  with an asterisk and explained with the source year below the table; their
  values remain raw and are not coloured as comparable when the scale is
  unknown.
- Directions (issue #45, classification v2; a proposal awaiting the owner, see
  the open-questions table). `config/profile-tags.json` (version 2, bundled by
  Vite, reviewed like data) holds:
  - `subjects`: canonical codes with names and aliases, so the Warsaw
    abbreviations (`mat`, `hszt`, `wło`, `hisz` = hiszpański) and Omikron full
    names (`język angielski`) resolve to the same code. The abbreviation
    dictionary was drafted with a small LLM from the real vocabulary and
    reviewed by hand; no model is called at run time.
  - `directions` in display order, each with rules over subject combinations
    (`all`, `any`, `none`, `min_any`) and class types: politechniczny (mat+fiz),
    informatyczny (mat+inf), medyczny (biol+chem), przyrodniczy, ekonomiczny,
    matematyczny, humanistyczny, społeczno-prawny (his+wos), językowy (two
    foreign languages extended, bilingual and international classes),
    artystyczny, sportowy, mundurowy, usługi i turystyka. Directions marked
    `fallback` (przyrodniczy) apply only when no specific rule matched.
    matematyczny applies to mat alone and to mat+fiz (besides politechniczny),
    but not when inf, geo, wos, biol or chem is also extended (#166).
  - `label_keywords` (folded keyword in the class label -> direction:
    artystyczn, matex, mundurow, sportow) add a direction on top of the
    subject rules, case and diacritics insensitive (#166).
  - `professions_map` (exact profession -> directions) plus keywords per
    direction for professions not in the map (each comma-separated part is
    matched).
  - `languages` and `language_markers` ("(K)" kontynuacja, "(P)" od podstaw).
  A class with known but unmatched subjects or profession gets "inny / ogólny";
  a class with no subjects, profession or type gets no direction and is never
  excluded by direction or subject filters (null is not a mismatch). Several
  selected directions or subjects combine with "any" (default) or "all".
  "Typ oddziału" (`class_type`; `null` is not excluded), bilingual only,
  language and "Zawód" (technikum and branżowa classes only) are separate
  filters. `src/profile-tags.test.ts` validates the shipped file.
- School profile (`src/specialization.ts`), from last round's class minimums,
  needs at least two classes with a threshold: spread below 15 points reads
  "Progi wyrównane"; otherwise the direction whose classes average at least 10
  points above the other classes (largest gap) is the "Specjalność"; otherwise
  "Duży rozrzut progów" names the highest class. Classes at least 10 points
  above the school median get the "wyraźnie wyżej niż reszta szkoły" badge. Context, not a
  prediction.
- Filters: name/street, district (city outside Warsaw), school type, "my
  points" (shows classes with a threshold up to that value; classes without one
  stay unless "hide classes without an official threshold" is ticked), maximum
  travel time, directions in a collapsed "Kierunek / profil" section;
  "Więcej filtrów" holds subjects and any/all,
  language, bilingual, class type, profession and a free-text profile search
  (case- and diacritics-insensitive).
- Tray and comparison: "Porównaj" adds a class to the tray in the side column
  (no fixed selection limit; also from different schools; numbered colours
  shared by the tray, the map markers and the route lines; the selection
  survives filtering and reloads from browser IndexedDB). Removing an entry or
  clearing the tray updates the saved selection. The tray list grows to its
  full height, leaving vertical scrolling to its containing page or panel; the
  schools panel scrolls vertically while the comparison table scrolls
  horizontally with visible left/right controls.
  "Porównaj obok siebie" opens the "Porównanie" tab: `src/compare.ts` builds rows school,
  district, class, direction, extended subjects/profession, class type,
  language, bilingual, seats, three yearless threshold rows "Próg min/med/max",
  "your points vs threshold" (when entered), school profile, commute, school
  year and source, with a link to the class record's source URL when available.
  The threshold rows hold numbers only (Polish decimal comma):
  "—" when a value is missing (never 0) and "*" when a footnote below the table
  explains it. The newest identifiable threshold year among compared classes
  with numbers provides context, but values stay in their own columns and are
  never moved, hidden, or normalized. Older or unknown-year values keep their
  raw numbers with an asterisk and a footnote giving the source year or stating
  that it cannot be established; a missing number stays "—". Archive values and
  older or unknown-year values are coloured as comparable only when their scale
  is explicitly 200. Source notes go to the footnotes too (a note prefixed
  `min:`/`median:`/`max:` marks only that row). Footnotes also list the threshold
  kind per column and the missing-threshold notice with the issue #121 link; a
  visible legend explains the colours, so nothing depends on hover. Colours
  (`scoreStyle`): black text below 100 points;
  from 100 to 200 a soft background with dark text, green (100) - yellow (150) -
  red (200), clamped above 200 on the 200-point scale; values above 200 without
  a known 200-point scale (`points_scale: null`, e.g. extra tests) keep their raw
  numbers and note but stay uncoloured. It warns
  when the thresholds are of different kinds or years and when data is
  unverified. The comparison lists one language per line and marks the leading
  language in a bilingual class without repeating it in a second row.
  "Eksportuj do Excela (.xlsx)" downloads the current comparison, notes and
  warnings, plus a separate sheet with source URLs; it is generated in the
  browser and sends no project data to a service.
  "Pokaż na mapie i policz dojazd" estimates transit and cycling separately
  from point A for each distinct compared school, using up to ten concurrent
  requests to the existing local routing service. It retains geometry
  for both modes and draws both in the tray colours;
  solid lines show transit and dashed lines show bicycle routes.
  Estimates use compact times with optional details, including a walking-only
  fallback and approximate school locations, without exposing routing engine
  jargon. The status line under the map stays one short sentence (schools
  computed, failed routes, schools without a location); the times themselves
  appear only in the comparison table rows (issue #164).
- Map: a catalog layer of the filtered schools with coordinates, using a cap,
  gear or hammer for school type and a question mark for unknown type, numbered
  markers of compared schools and the compared routes. Compact-map popups show
  school names and a "Pokaż klasy" action; expanded-map popups also show school
  details and use "Pokaż w tabeli". Either action opens and scrolls to that
  school's row. An open catalog popup closes if filters remove any of its
  schools. Its bounds fit point A and
  either the filtered school list or the compared schools, according to the
  active middle tab. Bounds are updated when those points change, not on
  unrelated rerenders.
  Schools with the same complete city, street and number share one marker,
  split by the visible school types. Expanded-map popups list each school and
  say that the shared address does not establish formal complex membership;
  compact-map popups show only the names and class-list actions. A school with
  no coordinates may appear at another school's location only
  when its complete address matches. Incomplete addresses are not grouped.
  Tray entries and numbered markers follow the selected school sort order;
  multiple classes from the same school keep selection order there. Comparison
  table columns follow the same order, except that the threshold sorts order
  the classes themselves by their own threshold range (highest max first, or
  lowest min first; unknown last). Sort options carry direction arrows.
- Travel time (issue #39): Once point A is set, the frontend automatically
  sends separate transit and bicycle `planConnection` requests (`route.ts`,
  latest arrival) from point A to every catalog school with coordinates, up to
  ten at a time, with a progress bar. Nginx queues bursts at 10 requests/s per
  client and returns 429 when the queue is full; the browser retries 429
  responses with a bounded backoff. A small unprivileged process in the frontend
  image queues routing requests from all clients and allows at most ten to
  reach OTP simultaneously; up to 256 additional requests wait, with 429 for
  overflow. Disconnected clients release their queue slots. This limit is per
  frontend container, so multiple replicas would need a shared queue. The client
  address is Nginx's direct peer: a future reverse proxy must explicitly trust
  only its own forwarding headers. The school list displays both
  estimates independently. OTP leg durations (seconds) give transfers, walking and waiting
  (`itineraryStats`); the burden reads "łatwy" (no transfer, at most 12 min
  walking, 45 min total),
  "średni" (at most 1 transfer, 18 min walking, 60 min) or "uciążliwy". The
  maximum-time filter and travel sort use public transport. Changing point A or
  arrival time clears and recomputes the displayed estimates. The date is the oldest Tuesday within WTP's
  service range; it is never substituted from another feed. Without a valid WTP
  range, the frontend points to a local configuration containing WTP (for
  example, `docker-compose.wtp.yml`) and does not issue routing requests.
- Origin and route persistence: the selected point A (including its search
  label, when present) stays in browser localStorage. Successful route times,
  statistics and geometry are stored in browser IndexedDB by school ID, mode,
  origin and destination coordinates, arrival timestamp, cache schema and
  active graph checksum. Failures are retried, not cached. Before reuse, the
  client fetches the active graph manifest and verifies its transport snapshot
  matches the current transport manifest; if it cannot verify that version,
  it reports the problem and calculates without persistent route reuse. The
  image's root startup helper copies only the graph manifest from the
  root-owned active graph into container-local `/var/run` once per second;
  nginx workers can read that copy without changing the shared data volume.
  The copy is removed if the active manifest cannot be read. During an active
  graph update the copy may lag by up to one second; refresh the page after
  an update finishes.
  localStorage and IndexedDB data remain private to that browser origin;
  storage errors are visible. Clearing the origin removes the selected point,
  not cached route history.
## Versioned image and rollout

Compose names the frontend image
`${COMPOSE_PROJECT_NAME}-frontend:${FRONTEND_VERSION:-latest}` (by default
`mazowian-highschool-local-frontend:latest`, as before) and passes
`FRONTEND_REVISION` (default `unknown`) as the build argument `REVISION`, which
the final nginx stage stores as the `org.opencontainers.image.revision` label.
The demo stack is unchanged. For a versioned local rollout, run the frontend
tests, then tag the exact commit in Git and build the image with the same tag
from a clean committed tree, without moving or overwriting an existing tag:

```sh
set -eu
test -z "$(git status --porcelain)"
export FRONTEND_REVISION="$(git rev-parse HEAD)"
export FRONTEND_VERSION="frontend-$FRONTEND_REVISION"
image="mazowian-highschool-local-frontend:$FRONTEND_VERSION"
if git rev-parse -q --verify "refs/tags/$FRONTEND_VERSION" >/dev/null; then echo "Git tag already exists: $FRONTEND_VERSION" >&2; exit 1; fi
if docker image inspect "$image" >/dev/null 2>&1; then echo "Image already exists: $image" >&2; exit 1; fi
git tag "$FRONTEND_VERSION" "$FRONTEND_REVISION"
test "$(git rev-parse "$FRONTEND_VERSION^{commit}")" = "$FRONTEND_REVISION"
docker compose build frontend
test "$(docker image inspect -f '{{ index .Config.Labels "org.opencontainers.image.revision" }}' "$image")" = "$FRONTEND_REVISION"
docker compose up -d --no-build --no-deps frontend
test "$(docker inspect -f '{{.Config.Image}}' "$(docker compose ps -q frontend)")" = "$image"
```

Keep both variables exported for later restarts; without them Compose uses
`:latest` and revision `unknown` (development). The Git tag names the exact
deployed commit; publishing it requires authorization and existing tags are
never moved. Roll back by exporting the
previous `FRONTEND_VERSION` and running the same `up -d --no-build --no-deps
frontend`. Volumes, binds and OTP are untouched.

## Coverage outlines (issue #180)

The map draws two thin lines, both optional. When data is missing or malformed
(`src/coverage.ts` validates it) there is no line and the legend entry says the
outline is unavailable:

- dashed violet: the `coverage_hull` of the `warsaw` source from
  `/sources/manifest.json` (transport-data brief);
- solid teal: the outline of powiaty with downloaded school data, fetched from
  `/boundaries/coverage.geojson` (`administrative-boundaries` brief). Its
  attribution and retrieval time are shown as the legend entry's tooltip.

nginx aliases `/boundaries/coverage.geojson` to
`/data/boundaries/current/coverage.geojson` from the read-only `transport-data`
volume. Only the plain (non-TLS) config serves it.

## Implementation round

1. The TypeScript client renders locally generated tiles, lets the user choose
   an origin by map or search, and requests school routes through the local proxy.
   Source attribution and coordinate disclosure are displayed.
2. Later, add create/edit/delete projects, school selection/comparison, browser
   persistence, and validated import/export. Imported files are data, not code.
3. School routes show transit and bicycle geometry and durations.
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

Test selected-comparison reload persistence, removal and clearing, invalid
storage data, and visible storage failures. Test that the XLSX workbook opens
and contains the comparison, notes, warnings and source URLs. For future
project JSON import/export, test round trips, invalid/oversized JSON,
unsupported schema versions, removed school IDs and explicit deletion.
Validate coordinates and never render imported raw HTML.
Use synthetic report-like fixtures for multiple profiles at one school,
private reviewer notes, partial addresses, unknown/approximate ranking and fee
values, open days without a year, and `HH:MM`/`HH:MM:SS` duration estimates.
Cover upcoming/past deadlines, profile-specific dates, changed/cancelled events,
and uncertain dates without presenting them as confirmed current deadlines.
Spreadsheet/TSV ingestion is an open owner decision, not an implemented import.
Test rapid repeated clicks, stale responses, routing outages, missing rankings,
and keyboard-accessible comparison. No network request may upload a project;
do not claim offline operation merely because storage is local.
