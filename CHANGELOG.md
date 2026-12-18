# Changelog

All notable changes to this project are documented here, following
[Keep a Changelog 1.0.0](https://keepachangelog.com/pl/1.0.0/).

## [Unreleased]

### Fixed

- Support banner: the desktop cue now shows once per tab session (not on every reload),
  waits for the tab to become visible, and keyboard focus reveals the mobile bar when
  it is scrolled away (#196).

## [1.4.1]

### Added

- Support banner: on mobile it stays pinned as a slim bar with only the button
  (hides while scrolling down); on desktop the button gets a single gentle
  highlight (glow, scale and a spiralling arrow) once after 100 s of use,
  skipped with reduced motion or once the link was clicked (remembered in the
  browser only) (#196).
### Fixed

- Local runner image build: bumped the pinned `curl` to `8.5.0-2ubuntu10.17`, as `10.16`
  is no longer in the Ubuntu archive.

## [1.4.0] - 2026-12-18

### Added

- Server-side raster tile renderer (tileserver-gl inside the frontend image) with a persistent nginx
  cache renders the basemap geometry; labels, stops and overlays stay vector in the browser (#194).
- Footer shows the app version from the git tag, with commits-after-tag count
  for local pre-releases (#194).

### Fixed

- Overlays (schools, WTP, counties) no longer disappear when the vector sources load slowly; stop dots are vector.
- Raster basemap tiles are 256 px and geometry-only; place, street (major from zoom 13, others from 15) and stop labels are drawn in the browser from PMTiles, so labels are never cut at tile edges. Districts appear from zoom 10, villages from 10 and hamlets from 12. HiDPI screens get 512 px (@2x) tiles for sharp roads (#194).

### Removed

- Client-side PMTiles geometry rendering; PMTiles is now used for labels only (#194).

## [1.3.4] - 2026-12-17

### Changed

- Faster map: tiles now end at zoom 14 (overzoomed by the frontend); buildings
  start at zoom 14 without outlines, landuse at zoom 10, local-road casings at
  zoom 14, footpaths are solid translucent lines, road names below zoom 14 show
  only major roads, and one-way arrows start at zoom 16 with wider spacing (#191).

## [1.3.3] - 2026-12-17

### Changed

- Slimmed the README to an overview and quick demo; moved deployment, licensing
  and routing-calibration detail to `docs/`, and turned `AGENTS.md` and
  `CLAUDE.md` into an on-demand reading map to reduce agent token use.

## [1.3.2] - 2026-12-17

### Fixed

- The WTP coverage outline is no longer reported as unavailable: `backfill_coverage.py` adds the
  missing `coverage_hull` to snapshots refreshed before it existed, without re-downloading or
  changing the snapshot ID (#187).

## [1.3.1] - 2026-12-17

### Fixed

- The public release bundle now includes the school-coverage outline
  (coverage.geojson, with PRG source, retrieval time and attribution), restored
  as boundaries/current. Release 1.3.0 omitted it, so the public site returned
  404 for the powiat outline. Run `docker compose run boundaries` before packing
  a release; pack now fails without a valid outline (#185).

## [1.3.0] - 2026-12-17

### Added

- The map draws two thin outlines: a dashed line around the area covered by WTP
  stops (convex hull recorded as `coverage_hull` in the transport manifest) and
  a solid line around the powiaty that already have downloaded school data. The
  latter comes from the new `administrative-boundaries` connector, which fetches
  PRG powiat boundaries (`A02_Granice_powiatow`) and republishes the outline
  whenever the set of covered powiaty changes (#180).

## [1.2.4] - 2026-12-17

### Fixed

- The comparison view now sorts compared classes by their own threshold range
  (highest or lowest threshold) instead of by their school's range, and the
  sort options show direction arrows: ↑ for name, lowest threshold and travel
  time (ascending) and ↓ for highest threshold (descending).

## [1.2.3] - 2026-12-17

### Fixed

- Desktop pages no longer show an extra outer page scrollbar next to the
  column panel scrollbars (#178).
- On phones the comparison table has a slimmer feature column, and travel
  cells show only the minutes (full description in the tooltip, overflow
  ellipsised); the XLSX export is unchanged (#178).

## [1.2.2] - 2026-12-16

### Fixed

- The comparison tray no longer has its own vertical scrollbar, and compact map
  popups show only school names and a class-list action while expanded-map
  popups retain their details; open popups close if filters remove a listed
  school (#175).
- The local runner installs its pinned Python 3.12.3 packages from the Ubuntu
  archive mirror, avoiding security-mirror 404s in CI.

## [1.2.1] - 2026-12-16

### Fixed

- The column collapse buttons sit in dedicated side rails instead of overlapping the
  results title, and collapsing the right column no longer widens the page or
  produces double scrollbars (#171).

## [1.2.0] - 2026-12-16

### Added

- Clicking a school name in the comparison header or in the tray zooms the map to
  that school and opens its popup, expanding the right column first when it is
  collapsed (#165).

## [1.1.0] - 2026-12-16

### Added

- The filters column and the map with the comparison tray can each be collapsed
  with an edge button to give the school list more room; the choice is
  remembered in this browser (#163).

## [1.0.2] - 2026-12-16

### Fixed

- Classes with only mathematics, or mathematics and physics, extended now also
  get the "matematyczny" direction; the class label keywords "artystyczn",
  "matex", "mundurow" and "sportow" add their directions (e.g. Plater
  "B1 - artystyczna" is no longer only "inny / ogólny") (#166).

## [1.0.1] - 2026-12-16

### Changed

- "Pokaż na mapie i policz dojazd" no longer prints every school's transit and
  bicycle times under the map; the status stays one short line and the times
  remain in the comparison table (#164).

## [1.0.0] - 2026-12-16

### Added

- Persistent local release-runner mode that reuses protected runner registration
  state across container restarts and requires no registration token after
  initial setup.
- A persistent-runner image contract label and fresh-volume write test for UID
  10001.
- An experimental, synthetic-tested release data bundle and fail-closed
  restore interface with checksums, source review and versioned data paths.
  It is not yet integrated with release Compose or image publishing.
- Verified repeat restores and an opt-in geocoder image manifest check for
  future digest-pinned release deployments.
- A Dockerized, ephemeral local release runner restricted to the private
  release repository, with a launcher that removes its temporary token copy.
- An optional frontend HTTPS configuration that reads the certificate chain
  and private key from runtime secrets rather than embedding them in the image.
- A release Compose configuration for private GHCR images, HTTPS secrets and
  an existing external data volume; OTP remains the separately supplied image.
- A local geocoder image packaging job that verifies the current Mazowieckie
  Photon index and ODbL provenance before bundling the index and manifest.
- A bilingual BuyCoffee support link in the README.
- A BuyCoffee funding link in the frontend footer and GitHub sponsorship configuration.
- A shared issue-driven development skill for Claude Code, Copilot and
  OpenCode, covering a `grill-with-docs` interview, draft PRs, CI, Lite review,
  merge, issue closure and local deployment with isolated UX/UI previews.
- Official historical thresholds for the Piaseczno county schools: the
  2024/25 main-round qualified candidates and the 2025/26 admitted minima from
  Technikum Nr 1. The local school catalog preserves the year, threshold kind
  and source, and the school view shows a separate selectable archive. When
  current offers have no numeric threshold, the newest archive can filter at
  school level with a known kind. Unknown scales are compared approximately
  without normalization, with a warning that schools may be wrongly excluded;
  no threshold is assigned to current classes. Historical
  comparisons show the full cycle and leave unknown-scale values uncoloured.
- Frontend Nginx serves the Hostido PKI validation path from a read-only
  host-directory mount (`PKI_VALIDATION_DIR`); the validation file stays
  outside the repository and container image.
- Frontend comparison: selected classes persist in browser IndexedDB across
  reloads and remain removable/clearable; selection has no fixed six-class cap,
  numbered colors no longer repeat after six entries, the tray scrolls
  vertically, the schools panel owns vertical scrolling, and the comparison
  table scrolls horizontally with explicit left/right controls. The current
  comparison exports to `.xlsx` with notes, warnings and source URLs.
- Versioned frontend image: Compose tags it
  `${COMPOSE_PROJECT_NAME}-frontend:${FRONTEND_VERSION:-latest}` and the image
  carries `org.opencontainers.image.revision` from `FRONTEND_REVISION` (default
  `unknown`); see the frontend brief for a clean build and rollout.
- Geocoding fallbacks (`school-discovery/geocode_schools.py`): Photon name variants
  (Arabic numbers, "nr N", without patron or "z Oddziałami ...", type + patron), POIs
  matched by type with number/patron, named school buildings, then labelled approximations
  `geocode_precision: poi_street` (another school or the complex on the stated street, or the
  complex named after the patron) and `street` (street centroid within 1000 m); empty
  `number`/`postcode` filled from OSM with `address_source: geocoder`; `--upgrade` retries
  approximate matches; source coordinates are never replaced. Schema lists the geocode fields.
  The Warsaw writer matches a points-table school to the single plan school with the same
  district and name without `ambiguous_key` (name fallback, issue #41), confirms its points
  class ids, and drops stale `ambiguous_key` flags on republication.
- Warsaw minimum points in the local data: `fetch_warsaw_files.py --points` fetches the
  "Minimalna liczba punktów" PDF from its article (one visit, one click, provenance
  sidecar read by `warsaw_thresholds.py`); the writer maps points-table school names
  with the school complex onto plan names and gives classes above 200 points no scale.
- Frontend desktop redesign for choosing a school (issues #38, #39, #45, #103):
  three columns (filters, school table, map with comparison tray); schools as
  table rows with direction chips, threshold range and bar, class count and
  commute; sorting by threshold or commute; a tray of up to 6 classes with
  "Porównaj obok siebie" and "Pokaż na mapie i policz dojazd" (routes from point
  A drawn in tray colours); commute burden (łatwy/średni/uciążliwy) from
  transfers and walking (OTP leg durations); a map layer of the filtered schools
  with "Pokaż w tabeli"; an expandable map; school profile from threshold
  differences ("Progi wyrównane", "Specjalność: ...", "Duży rozrzut") and a badge
  for classes clearly above the rest; per-class rows replace aggregate plan rows
  of the same year (plan summarised); approximate locations and OpenStreetMap
  house numbers are labelled.
- Classification v2 of profiles (issue #45, proposal awaiting the owner):
  directions from subject combinations, a subject dictionary that maps the
  Warsaw abbreviations and Omikron full names to the same codes, a profession ->
  direction map, readable subject and language names.
- Powiat piaseczynski (Omikron) next to Warsaw in the local demo: shared writer
  `school-details/source_artifacts.py` for sources outside Warsaw (`school_id`s from the
  common id function, `null` never 0, `unparsed` with a reason, per-record source and date,
  coordinates given by the source marked `geocode_precision: source`); `omikron_offer.py api`
  parses the offer API answers; `fetch_omikron_files.py --offer-api` collects them through the
  page like a person (no bypass); `publish_school_data.py --input` also merges
  `offers/*.json`; compose job `school-data-real-geocoded` uses the local Photon. The
  frontend lists the city in the district filter for schools outside Warsaw.

- Local UI demo: `docker-compose.demo.yml` (frontend + OTP stub, `http://127.0.0.1:8090`)
  with synthetic school data (`school-details/demo/`, `publish_school_data.py --artifacts
  DIR --demo`) or, for local use only, the Warsaw parser output. Frontend transparency:
  prototype banner, permanent synthetic/local-only data label, "Źródła danych" panel from
  `manifest.json` (`source_details`), per-class source and retrieval date. A missing
  threshold now reads "Oficjalnych progów nie ma - nie znaleziono źródła oficjalnych
  progów. Znasz je? Zgłoś w issue" with a link to issue #121 (class view, comparison,
  sources panel); `source` and `source_kind` added to the classes schema (optional).

- Mazovia admission sources survey (`components/school-discovery/MAZOVIA-SOURCES.md`): recruitment systems, schools, offers, thresholds and reuse terms per county and city with county rights.
- Frontend (issues #38, #45, #103): side-by-side comparison of up to 4 classes
  (thresholds labelled "zakwalifikowanych"/"przyjętych", missing = "brak danych",
  profile, languages, bilingual, seats, commute), "Ustaw jako punkt B" for schools
  with coordinates (reuses the route form), and profile filters: category tags and
  extended subjects (any/all), class type and technikum profession, with the
  mapping in `components/frontend/config/profile-tags.json`. Unknown values never
  exclude a class. No contract change; synthetic fixtures only.

- Warsaw data side of issue #103: `warsaw_artifacts.py` writes `schools.json` and
  `classes.json` from the plan and points-table parsers (contract envelope,
  `points_kind` `zakwalifikowani`, missing/zero thresholds are `null`, `Laureat` as a
  note, unreadable rows in `report.json`); the shared `school_id` function in
  `school-discovery` (frozen ids, aliases, `possible_rename`/`ambiguous_key`); school
  coordinates from the self-hosted Photon (`geocode_schools.py`, OSM/ODbL, only a
  single clear school match, never guessed); `publish_school_data.py` and compose
  service `school-data` publish atomically into `/data/school-data/current/` for local
  use only (`--local-use-only`, manifest `distribution: local-only`); producer-side
  schema check in CI. Synthetic tests only; no real data in the repository.
- Shared Asseco Omikron adapter (issue #50, `school-details`): offer-table parser
  and a manual Playwright connector (one visit, no 403 bypass, needs
  `--terms-confirmed`), one config entry per area; `powiat-piaseczynski` first.
  Only official public sources (`source_kind: official_public`). Synthetic tests only.
- Omikron area `powiat-legionowski` (issue #51): one config entry
  (`rekrutacje-powiatlegionowski.pzo.edu.pl`) and `test_omikron_legionowski.py`
  with a synthetic partial-offer fixture; missing seats stay `null`.
- Omikron area `powiat-pruszkowski` (issue #68): config entry plus the optional
  `free_seats` column (`wolne miejsca`; 0 is real, empty is `null`); synthetic tests only.
- Area `wolominski` (issue #89) in the shared VULCAN Nabor adapter: an "unresolved"
  config entry (no official source found yet, so no URL and no `source_kind`); it
  parses synthetic fixtures and the connector refuses to fetch it. Synthetic tests only.
- Regional GTFS feeds approved by the owner on 14 Dec 2026 (issues #104-#106,
  #108): Radom (MZDiK), Siedlce (MPK) and Grodzisk Maz. (GPA, via ODT) in the
  default `sources.json` and `sources-local-full.json`, with attribution,
  `terms_url` and an approval note shown in the app and recorded in the
  manifest, plus the server's `Last-Modified` as `source_last_modified`. The
  Radom regulamin (image-only PDF, read by OCR) requires disclosing source, last
  update and processing; Siedlce and GPA publish no terms. The unofficial
  Żyrardów feed (#107) is not added. Offline tests use synthetic data only.
- Data contract `components/school-data-format` (documentation only, issue #41):
  published school data as static JSON files (`schools.json`, `classes.json`, later
  `school_results.json`) with a shared envelope (`schema_version`, `records`),
  one class record per school year, and frozen `school_id` identifiers with
  aliases and address matching. Producers and the frontend implement it; no
  code yet.
- Shared adapter for VULCAN Nabor style offer pages (issue #85, `school-details`):
  an offline parser plus a manual single-page connector (disabled without
  `--terms-confirmed`, https and same host only, no 403 bypass, output outside the
  repository), configured per area; first entry powiat warszawski zachodni. Owner
  rule recorded: only official public sources (`source_kind`), no secondary or
  commercial ones. Synthetic offline tests only.
- Area powiat miński (issue #59): config entry `minski` for the shared VULCAN Nabor adapter (`official_public`, portal of the starostwo), synthetic partial-offer tests; connector still needs `--terms-confirmed`.
- Area powiat otwocki (issue #63): config entry `otwocki` on the shared VULCAN Nabor
  adapter (`otwock.edu.com.pl`, official public source assumed), synthetic fixture and tests;
  missing seats/subjects/thresholds are `null`, terms gate unchanged.
- Area powiat nowodworski (issue #60): config entry `nowodworski` for the shared
  VULCAN Nabor adapter (Mazowsze portal, `official_public`); synthetic offline tests
  only, no thresholds, layout and terms of reuse unverified.
- Area powiat grodziski (issue #52): config entry `grodziski` in the shared VULCAN
  adapter (`powiatgrodziski.edu.com.pl`, `official_public`); the 2026/27 plan is a scan,
  so a page without the offer table raises an error (OCR or manual entry needed).
  Thresholds unknown (`null`). Synthetic tests only.
- Parser for the Warsaw admission plan 2026/2027 XLSX (`school-details`): school
  type, street, class type, profession or bilingual language, number of classes
  and seats; unrecognised rows stay unparsed. Includes a manual Playwright
  download script (never run in CI). Offline tests on synthetic rows only; no
  downloaded data is committed.
- Parser for the Warsaw admission-points table (issue #34, `school-details`):
  class profiles (extended subjects, language track, class type) and last-round
  minimum, maximum and median points from the city's published PDF; unrecognised
  layouts stay unparsed. Offline tests only; no downloaded data is committed.
- Nabor PCSS adapter (issues #54, #55, `school-details`): one parser and one manual
  downloader for the powiat plonski and zyrardowski portals; only official public
  sources (`source_kind: official_public`, owner rule); unrecognised rows stay
  unparsed. Offline tests on synthetic HTML only; no downloaded data is committed.
- eNabor adapter (issue #57, `school-details`): parser and manual downloader for the
  powiat radomski (ziemski) portal; only official public sources
  (`source_kind: official_public`, owner rule); unknown values stay `null`,
  unrecognised rows stay unparsed. Offline tests on synthetic HTML only; no
  downloaded data is committed.
- Getting started chapter in the README: start the application from scratch.
- Frontend view of school classes for Warsaw (issue #38, first slice): classes
  with profile/profession, language, bilingual flag and seats; thresholds
  labelled as qualified or admitted, `null` shown as "brak danych - oficjalnych
  progów nie ma"; filters by school type, profile, language, bilingual classes,
  points and travel time (existing OTP routing). Data contract gained
  `points_kind` and JSON Schemas; tested on synthetic fixtures only, no data
  publisher yet.
- Routing API fixture checks (issue #6): the pinned OTP is exercised for
  bicycle routes, empty no-route results, and clear errors for unsupported modes
  and out-of-range coordinates; the health command has a missing-graph test; the
  candidate importer prints a warning (not a failure) for stale realtime feeds.
- Repeatable offline OTP 2.10 experiment (issue #4) showing reuse of
  `streetGraph.obj` for unchanged OSM, GTFS-only rebuilds, and invalidation
  after OSM or street-configuration changes, plus visibility-cache evidence;
  documented in the routing brief. The production build does not use it yet.
- Address and place (POI) search for both point A and point B in the frontend
  (issue #24): each has its own debounced query to the local geocoder
  through a log-free same-origin `/geocode/` proxy,
  with visible empty/error/unavailable states and a disclosure; manual
  coordinates still work.

- Documented the self-hosted Photon `geocoder` component (issue #24) as the
  seventh component, with a Mazovia-only index, following the owner's decision.
- Self-hosted Photon 1.3.0 `geocoder` service (compose network only, no query
  logging) and an index build job that imports the tiles' Geofabrik snapshot
  through a build-time Nominatim 5.3.3 into a versioned, checksummed,
  manifest-described index with atomic swap and last-known-good retention;
  offline unit tests (issue #24).
- Documented the 13 Dec 2026 provider feed status (expired WKD calendar, PKP PLK
  notification requirement).
- OSM school and stop markers (`poi` tile layer) with labels and a map legend;
  existing tile archives must be regenerated to show them.
- Initial architecture and implementation briefs for the six project
  components.
- Local transport refresh container for Kuran static GTFS feeds and Geofabrik
  Mazowieckie OSM, plus pinned OTP v2.10 graph building, smoke testing, and
  atomic activation.
- Offline transport and routing fixture tests and local Compose instructions.
- Local point-to-point map, PMTiles generation, Compose update job and
  Playwright fixture tests. Regional deployment is not yet verified.
- Isolated local test scripts with an option to select a cached snapshot.
- WKD-only local deployment configuration while the other feed terms are
  reviewed.
- Separate, disabled candidate registry/importer for static and realtime
  sources, their attribution and freshness metadata.
- A synthetic two-feed regression covering rail, city buses and frontend
  routing without downloading regional GTFS data.
- Optional local WKD+WTP configuration requiring the complete feed attribution.
- Optional Polish Trains configuration including Koleje Mazowieckie, requiring
  the feed's complete attribution.
- Graph health check (`routing.health`) distinguishing missing, stale and
  invalid active graphs, and synthetic OTP fixture checks for unsupported
  modes, no-route results, Europe/Warsaw time offsets, coordinate-free OTP logs
  and an unavailable graph.
- Agent skills for task triage, branch-per-concern, parallel subagents, and
  renewing GitHub access in Remote sessions.
- Skills for Copilot Lite review follow-up and matching Git/Docker release tags.

### Changed

- The private release runner remains online and automatically accepts an
  eligible manually dispatched workflow; it no longer waits for local queue
  inspection or a separate per-run approval. GitHub Free cannot enforce a
  separate environment reviewer gate, so repository and host access remain
  restricted to trusted people.
- Record that release locks require a pull request and manual merge in the
  private release repository.
- Record the decision to prepare an isolated transport candidate without Polish
  Trains, and document the verified WTP terms and the remaining freshness and
  processing-disclosure gaps; add the ZTM terms link and processing statement
  to WTP-enabled source configurations for a future refresh; keep the active
  graph unchanged.
- Repository release skills now follow SemVer, reserve `1.0.0` for the first
  stable release, and keep unreleased changes under Keep a Changelog categories.
- Show selected admission thresholds in yearless min/med/max comparison rows;
  mark older and unknown years with an explanatory asterisk while retaining
  their source values.
- Keep unknown school-source reuse terms out of the data banner while retaining
  detailed terms and source attribution in the sources panel.
- Record the owner's clarification on source labels and the outstanding PKP PLK
  processing notification in the architecture decisions and component briefs.
- Keep unconfirmed school-source distribution unknown instead of applying the
  superseded owner-only restriction; display source processing and preserve
  explicit restrictions. Public reuse remains subject to source verification.
- Prototype UI: combine the prototype and data notices, highlight community
  support above the header, and compact the filter column.
- Describe the support appeal as help for the author rather than the project.
- Fit the map to the active list or comparison and point A, distinguish school
  types on the map, and apply the selected school sort to comparison columns.
- Show schools sharing a complete address with a combined map symbol.
- Calculate up to ten school routes concurrently.
- Remove arbitrary point-to-point controls; show current schedule and privacy
  details in sources and retain transit and bicycle school routes locally
  alongside the selected origin.
- GitHub Actions skips draft PR jobs and runs checks when PRs become ready;
  push-triggered checks run on `master` rather than every feature branch.
- School commute estimates now display public transport and bicycle routes on
  separate lines, calculating both automatically for every located school with
  progress feedback. They use arrival time 07:50 on the oldest Tuesday in the
  current WTP service range; the date is shown beside the time and is no longer
  user-selected. When WTP is not loaded, the UI explains which local
  configuration is needed instead of guessing a date.
- Map place labels: cities and towns now use larger zoom-scaled text and get
  placement priority over village and smaller-settlement labels.
- Map roads: graded widths grow through zoom 19, footways and paths are shown
  as a thin dashed layer from zoom 15, bridges and tunnels keep ordinary
  road-class styling, one-way direction arrows use OSM tags, and transportation
  tiles reach zoom 16. OSM school markers and labels are omitted from the
  basemap and legend; catalog schools and OSM stops remain.
  Transportation features retain `oneway`, `bridge`, `tunnel`, `layer`,
  `lanes` and `service` where present; unstyled highway classes are omitted.

- Frontend comparison: one language per line with the leading bilingual
  language marked, and separate transit and cycling rows with short times and
  optional details. School and tray commute summaries no longer repeat the
  heading or name the routing engine.
- Frontend comparison: the "Próg" row is split into "Próg 2026 min", "Próg 2026
  med" and "Próg 2026 max" (year from the data; another or unknown year is never
  shown under it) with numbers only, "—" for a missing value and "*" pointing to
  footnotes below the table (source notes, other-year thresholds, threshold kind,
  missing-threshold notice). Values below 100 points are black, 100-200 points get
  a soft green - yellow - red background; values above 200 without a known
  200-point scale stay uncoloured.
- README: Getting started rewritten as two paths, a synthetic UI demo and a full
  local build (transport update, Photon index, fetching and parsing the Warsaw plan
  and minimum points and the powiat piaseczyński Omikron offer, local-only school
  data publication, frontend), with a feed table noting that WKD alone has no Warsaw
  bus, tram or metro. Removed the outdated claim that school discovery and comparison
  are not implemented; the README separates the code from the local-only school data.
- Recorded the owner's acceptance of ODbL share-alike for redistributing
  OSM-derived tiles and data.
- An expired GTFS feed no longer fails the data update: the latest available
  feed is kept with a warning and the UI shows its validity dates.
- Improve map contrast and locally rendered place and street labels; separate
  the style from tile generation and cache immutable versioned archives and
  content-hashed frontend assets without rebuilding existing PMTiles.
- Compress frontend text assets for compatible browsers.
- CI whitespace checks compare full pull-request and push event ranges.
- Transit searches prefer transit itineraries and disclose walking-only
  fallbacks; source coverage and schedule validity are shown in the UI.
- OTP no longer infers in-seat transfers from GTFS block IDs.
- Document delegated review follow-up and safe branch and issue cleanup.
- Transit selection uses a provisional transfer penalty and five-minute buffer,
  considering pre-departure waiting among the alternatives returned by OTP.

### Fixed

- Require reviewed source IDs on every released school and class record, plus
  source-specific license and attribution metadata.
- Reject release data with missing transport or geocoder provenance,
  licensing or attribution metadata.
- Keep private review records out of release bundles and retain only a
  restricted, expiry-bound publisher attestation.
- Prevent the release frontend from exposing an existing local school catalog
  through the shared data volume by default.
- Validate the resolved runner-token path and recheck the opened file before
  copying it.
- Reject carriage returns in registration tokens and require the complete
  persistent runner credential set before reusing a registration.
- Reject geocoder transport roots outside the data volume and build bundled
  images from the validated immutable local base image ID.
- Pin frontend and browser-test base images by digest for repeatable builds.
- Permit packaging an existing geocoder index after an identical OSM snapshot
  is retrieved again, and serialize competing packagers for the same image tag.
- Use the newest comparable historical minima for threshold sorting and show
  those exact values, their year, and unknown-scale uncertainty in the collapsed
  school row when the current offer has no numeric minimum.
- Keep the map popup's close control from covering school names.
- Queue routing bursts and retry rate-limited requests instead of treating
  normal parallel routing as a server error.
- Allow the routing queue to wait as long as Nginx for slow OTP responses.
- Limit concurrent OTP requests through an in-container queue shared by clients.
- Copilot Lite review workflow reuses existing reviews for the current PR head
  and avoids duplicate requests while a review is pending.
- Comparison map routes now retain transit and bicycle geometry, so changing the
  selected routing mode redraws the matching route.
- Link to the exact Warsaw PDF and XLSX in source attribution and make
  current and historical class sources clickable in the comparison.
- Warsaw writer: classes whose points-table label lists more than three subjects
  (a pool to choose from) broke the classes schema and stopped publication; they now
  get `extended_subjects: null` and `parse_status: partial`, with the list kept in the label.
- Warsaw points parser: rows of `Praga Południe`/`Praga Północ` written with a space
  were merged into the previous row (839 instead of 966 rows), multi-word class codes
  ended up in school names, line-end hyphens were kept, and professions of technikum
  labels landed in the languages.
- Desktop layout: the map no longer stretches to the height of the long school list
  (and loads tiles for a huge area); the panel scrolls beside a viewport-high map.
- Serialized geocoder index builds and made the serving work copy writable;
  added geocoder tests to CI and commit-versioned deployment image instructions.
- Linux integration runner now forwards custom fixture image names to the
  test container, matching the Windows runner.
- Synthetic graph builds use a CPU limit supported by GitHub-hosted CI runners.
- Uncomputed OTP transit costs no longer win itinerary ranking.
