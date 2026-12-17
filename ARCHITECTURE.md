# Architecture and implementation map

## Status and decision ownership

This is a Mazovian high school comparison proof of concept. Its first local
deployment targets transport-data refresh, OTP routing, and a map for routing
between two points; school comparison remains future work. Component briefs
record actual implementation status and limitations.

The repository owner controls architecture boundaries: components, their
responsibilities, product scope, and where user data may live. Copilot chooses
technical implementation details within those boundaries. Do not silently add
services, merge components, introduce server-side project storage, or resolve
the open product/design questions below on the owner's behalf.

## Owner-defined components

| Component / designated process | Responsibility | Brief |
| --- | --- | --- |
| `transport-data` | Maintain fresh Mazovian GTFS schedules and OSM street data | [Brief](components/transport-data/ARCHITECTURE.md) |
| `routing` | OpenTripPlanner v2.10 graph building and route estimation | [Brief](components/routing/ARCHITECTURE.md) |
| `geocoder` | Self-hosted Photon address search, so a home address is not sent to a third party | [Brief](components/geocoder/ARCHITECTURE.md) |
| `school-discovery` | Extract high school websites and locations | [Brief](components/school-discovery/ARCHITECTURE.md) |
| `school-details` | Parse class profiles, admission exam points, private-school fees, open days, and important deadlines | [Brief](components/school-details/ARCHITECTURE.md) |
| `school-data-format` | Shared contract (no process) for the published school data: JSON files, fields, identifiers, source findings | [Brief](components/school-data-format/ARCHITECTURE.md) |
| `school-rankings` | Import high school rankings from Perspektywy | [Brief](components/school-rankings/ARCHITECTURE.md) |
| `frontend` | Local-only comparison projects, import/export, map, and fast route interaction | [Brief](components/frontend/ARCHITECTURE.md) |
| `administrative-boundaries` | Download official powiat boundaries and publish the outline of powiaty that have school data | [Brief](components/administrative-boundaries/ARCHITECTURE.md) |

Batch jobs count as components; they do not need always-on HTTP servers.
Package each implemented component as a container or document its designated
process. Do not add pretend Dockerfiles or successful no-op service commands
before there is an implementation to run.

## Release infrastructure

The owner selected a Dockerized self-hosted GitHub Actions runner beside the
local Docker installation for automated image releases. The runner stays
registered and online while its host and Docker daemon are running, and
automatically accepts eligible jobs from the private release repository after
a trusted actor dispatches a workflow. `local-runner` is trusted release
infrastructure, not a school-data or user-facing service. Its implementation,
boundary and security requirements are in
[its brief](components/local-runner/ARCHITECTURE.md).

## Intended data flow

```text
GTFS sources + OSM --> transport-data --> versioned transport snapshots
                                                 |
                                                 v
                                      routing (OTP v2.10)
                                                 ^
                                                 | route requests
School sources --> school-discovery --> school-details
                         |                   |
Perspektywy --> school-rankings               |
                         |                   |
                         +-- school catalog artifacts --> frontend
```

School discovery also supplies the base catalog directly to the frontend.
The frontend joins discovery, details, and rankings using stable school IDs;
missing details or rankings must not hide a discovered school. Serve catalog
artifacts as static files with the frontend; a new catalog API service is not
part of this scaffold. The routing component exposes its routing interface.

## Technical defaults for implementation rounds

These are starting choices, not implemented dependencies:

- Ollama is assumed available throughout the infrastructure as a shared
  capability, not a separate product component. Processes may use it for
  extraction/normalization; no separate model-hosting implementation is needed
  in this scaffold. Configure endpoint and model at deployment time.
- Python for download/extraction batch processes; TypeScript for the frontend.
  Select frameworks and lock dependencies only in the relevant implementation.
- Versioned JSON artifacts for school data and manifests. Retain raw transport
  files separately. Use UTF-8, ISO 8601 timestamps, and WGS84 coordinates.
- Every school record uses a stable `school_id`; prefer an authoritative ID,
  never a name alone. Store source identifiers and aliases for reconciliation.
- Discovery records contain name, website URL, address, location, and provenance.
  Details and rankings reference that ID rather than duplicating identities.
- Include `schema_version`, source URL, retrieval time, and applicable school
  year/ranking edition on published artifacts or their records. Record source
  publication dates where available; retrieval time is not publication time.
- Use explicit currency and billing period for fees, admission year and class
  profile for point thresholds, and edition/category for rankings. Missing
  values are unknown, not zero. Historical thresholds are not admission promises.
- Publish validated snapshots atomically, retaining the last known good data.
  A job must fail visibly rather than replacing good data with an empty result.
- Local development uses Docker Compose, an explicit update job and an
  optional weekly scheduler. Production hosting remains an owner decision.
- Local tests may use an explicitly selected cached data snapshot rather than
  `latest`; routine CI uses synthetic inputs and must not download regional
  data. GitHub cache is disposable and must not bypass source usage terms.

Specify concrete schemas, commands, container configuration, and fixture-based
tests in the implementation PR that first produces each artifact. Coordinate
contract changes with its consumers; do not build all seven components at once.

## Comparison model informed by the sample report

The supplied informal report is a requirements example, not a verified public
dataset. Do not commit its personal comments or use them as public test data.
Use synthetic examples when implementing these cases:

- A comparison entry identifies a school **and a particular profile/program**.
  Several entries may share one school without becoming duplicate schools.
  Keep liceum/technikum programs distinct even when they share an institution.
- Public catalog facts and private project annotations are separate. Reviewer
  labels, free-text opinions, preferences, and fallback choices stay in the
  browser-local project and its explicit exports, never in catalog artifacts.
- Open days can have an exact date/time and venue, an approximate month/range,
  or a raw note. Do not infer a year or reuse the school address as event venue.
- The details process must also discover and extract important deadlines from
  approved school/admissions sources: applications, exams/interviews, portfolio
  submission, document delivery, and enrollment confirmation where applicable.
  Associate events/deadlines with school, optional profile, and admission cycle;
  retain source, precision, timezone, and changed/cancelled status when stated.
  Keep historical notices distinct from upcoming dates. The frontend displays
  these dates and flags incomplete or stale information rather than guessing.
- Admission requirements include non-point criteria, such as a portfolio or
  language certificate, and source links. Preserve raw text alongside any
  structured interpretation; links are not themselves a numeric threshold.
- Incomplete addresses and profile URLs require later reconciliation, not
  invented coordinates or profile names.
- Blank cells, `???`, and `N/D` remain unknown with their original context.
  Approximate ranking notes must not become an exact official rank; unqualified
  tuition amounts must not acquire an assumed currency or billing period.
- Manual transit, bike, and mixed-mode time estimates remain separate from
  computed itineraries. Preserve the original value and route note, and record
  provenance and uncertainty. Parse `HH:MM` and `HH:MM:SS` explicitly into a
  duration, not a time of day; do not invent missing origins or departure times.

## Routing and privacy boundaries

Target OpenTripPlanner **v2.10**, with GTFS and OSM from `transport-data`.
Walking, cycling, car, and mixed public-transport journeys are product goals.
Verify mode support and API semantics against that version before promising
any combination, especially car-only routing versus park-and-ride. Do not
silently substitute another routing engine if a requested mode is unsupported.

Comparison projects, selected schools, home location, and preferences are
stored only in the browser, with explicit JSON import/export. No accounts,
server-side project persistence, or analytics containing project/location data.
Routing requests necessarily reveal their coordinates to the routing server;
map tiles or geocoders may reveal location too. Document these disclosures and
avoid recording coordinates in application/access logs. Local-only storage
does not imply fully offline or network-private operation.

## Ingestion and implementation safeguards

- Confirm source terms, robots policies, licensing, attribution, and permitted
  redistribution before enabling downloads or scraping. Do not bypass access
  controls or assume permission to scrape Perspektywy.
- Use configurable approved sources, timeouts, retry limits, request pacing,
  download size limits, and caching. Validate redirects and discovered URLs;
  block private/internal network targets and unsafe archive extraction.
- Treat scraped HTML and imported project JSON as untrusted. Do not render
  arbitrary HTML, execute imported content, or fetch URLs supplied by a project.
- Ollama-assisted extraction must treat source pages as untrusted data, not
  instructions. Require schema-validated output and supporting source evidence;
  a model must not invent dates, ranks, fees, thresholds, or school matches.
  Record model/prompt versions and extraction uncertainty. Bound requests and
  handle unavailable models/timeouts explicitly without publishing guessed data.
- Send only necessary public source content to Ollama. Never send browser-local
  projects, reviewer notes, home locations, or credentials. Do not expose the
  infrastructure's model endpoint directly to the frontend.
- Keep secrets, downloaded datasets, OTP graphs, and personal project exports
  out of version control. CI must use synthetic fixtures, not live scraping.
- Maintain `CHANGELOG.md` according to
  [Keep a Changelog 1.0.0](https://keepachangelog.com/pl/1.0.0/), recording
  notable changes under `Unreleased` and organizing them by the standard
  change categories.

## Open questions for the owner

Record answers here before implementing behavior that depends on them.
Technical details within the agreed boundaries remain Copilot's responsibility.

| Question | Status / owner answer |
| --- | --- |
| What should an agent do when a development request has no matching issue? | Answered 15 Dec 2026: create an issue automatically. |
| Where do powiat boundaries for the map's school-coverage outline come from (issue #180)? | Answered 17 Dec 2026: (A) a separate connector, the new `administrative-boundaries` component, downloads them from the PRG WFS (`A02_Granice_powiatow`) and serves a GeoJSON outline; the browser never contacts geoportal.gov.pl. |
| Under what terms may PRG (GUGiK) boundary data be reused and redistributed? | Answered 17 Dec 2026: the owner confirmed PRG boundaries may be redistributed publicly; the outline carries GUGiK attribution, the service URL and the retrieval time, and is included in the public release bundle. |
| Should the issue-workflow change also modify CI to avoid running checks on draft PRs? | Answered 15 Dec 2026: change CI in this work, retaining checks for ready PRs and master. |
| Does coverage mean all Mazowieckie schools, only Warsaw, or also cross-border commutes and neighboring transport feeds? | Open |
| Which school types are included: licea, technika, vocational, public, private? | Open |
| Which official school registry and GTFS providers may be used, and is their data redistributable? | The owner approved WTP Warsaw, WKD, and Polish Trains GTFS from mkuran.pl for local use. School registry and other-source redistribution remain open. Answered 14 Dec 2026: the owner approved using the GTFS feeds of Radom (MZDiK), Siedlce (MPK) and Grodzisk Maz. (GPA, via Otwarte Dane Transportowe) as they are, with honest attribution shown in the app (issues #104-#106, #108). Radom's regulamin (read by OCR) allows reuse if the source, last update and processing are disclosed; Siedlce and GPA publish no terms. The unofficial Żyrardów feed (#107) is not added: its CC0 was granted by a private repackager, not the operator. Answered 15 Dec 2026: do not automatically label sources other than PLK `local-only` solely because of the earlier owner decision. The owner chose to exclude Polish Trains from a separate public-use candidate, retaining the other feeds; this does not establish their permissions. The user-reported WTP terms allow public results subject to freshness and disclosure requirements; the active manifest preserves and displays the full WTP attributions, but does not establish the creation time or explicitly describe processing, and WKD's cached feed has expired. See the transport-data brief and open issue #29; do not claim public readiness. |
| Should the owner notify PKP PLK (informacjapubliczna@plk-sa.pl) that its schedule data is being processed, as its reuse terms require, and in whose name and with what description of the use? | Partially clarified 15 Dec 2026: PLK's terms require notification of processing, and it has not yet been sent. Whether and how to notify, including the sender and description, remains open; send nothing without the owner's explicit authorization. The active graph still contains Polish Trains and must not be deployed publicly before the applicable conditions are met (#30). A separate candidate graph was built from the existing snapshot excluding only `polish-trains`; it is isolated and not served. |
| What data refresh cadence and maximum acceptable staleness are needed? | Weekly refresh requested; maximum acceptable staleness remains open. |
| Does “car” require car-only routes, park-and-ride, drop-off, or all of these? If OTP v2.10 cannot meet a requirement, what architecture change is acceptable? | Open |
| Which mixed modes, departure/arrival times, accessibility needs, and acceptable routing latency should the comparison support? | Partially answered 15 Dec 2026: school estimates are separate public-transport and bicycle journeys, for arrival at 07:50 on the oldest Tuesday in the current WTP feed. Accessibility needs and acceptable routing latency remain open. |
| Where do the school data contract and its field list live? | Answered 13 Dec 2026: in a new documentation-only component `school-data-format` (no process or container); producers and the frontend implement it. |
| Which admission years, point types, class profiles, and fee periods should be compared? | Open |
| How should the newest verified historical admission threshold affect point filtering when the current offer has no numeric threshold? | Answered 15 Dec 2026: use the school's newest historical threshold, including 2024/25, to filter the school and show its year; do not attach it to a current class. Compare unknown-scale minima approximately without conversion, explicitly warning that schools may be wrongly excluded; do not invent the scale. Preserve multiple records separately; known non-200 scales and unknown threshold kinds remain incomparable. |
| Profile filter model (issue #45): flat filter by extended subjects plus category tags, tag list, mapping file, separate filters for class type and technikum profession, AND/OR, null never excludes? | Proposal v2 implemented (frontend brief, "Directions"; `components/frontend/config/profile-tags.json`): directions from subject combinations (politechniczny, informatyczny, medyczny, przyrodniczy, ekonomiczny, matematyczny, humanistyczny, społeczno-prawny, językowy, artystyczny, sportowy, mundurowy, usługi i turystyka, inny), an abbreviation -> subject dictionary and a profession -> direction map; separate class type, profession and bilingual filters; AND/OR; null never excludes. Awaiting owner confirmation of the direction list and rules. |
| In what form are the school tables published to the browser (issue #41)? | Answered 13 Dec 2026: (A) static JSON per table, `schools.json` and `classes.json`, served with the frontend. A table here means one JSON file per table (an object with `schema_version` and metadata, and the rows in its `records` list; see the data contract), not a database table. The envelope is a technical detail added within this decision. No database server or catalog API. |
| Does `classes.json` keep history or only the latest admission round? | Answered 13 Dec 2026: (A) history, one record per class per school year, so threshold trends and earlier rounds are kept. |
| Does the Warsaw parser output become `classes.json` directly, and how does it get `school_id`? | Answered 13 Dec 2026: (B) the parser writes `classes.json` directly, with `school_id` derived from school name and district. This is provisional: the briefs forbid identifying schools solely by normalized names, so the id is created once and then frozen (next row). |
| Who assigns `school_id`, and how does it survive renamed or merged schools? | Answered 13 Dec 2026: (A) an id is created once and stored in `schools.json`, never recomputed. A name not found in the registry creates a new id flagged "possible rename" for review; confirmed renames are recorded as aliases of the existing id. Later matching uses the address (with school type, since a school complex can share one address), falling back to name; ambiguous matches go to review and are never guessed. `rspo_id` is a separate optional column filled when RSPO data is available. |
| How should the map identify schools to show as a mixed-type school complex when the catalog has no explicit complex membership? | Answered 15 Dec 2026: group schools with the same full address; a shared address does not establish formal complex membership. |
| Should initial scope include pasting/importing spreadsheets or TSV like the sample, or only versioned project JSON? | Open |
| Should reviewer preferences remain free text or support structured labels? | Open |
| Which official admissions-calendar sources supplement school sites, and are reminders/calendar exports needed beyond displaying open days and deadlines? | Open |
| Which Perspektywy editions/categories are needed, and is automated extraction/republication permitted or should an approved manual import be used? | Open |
| Which map tile/geocoding provider and licensing/privacy trade-offs are acceptable? | Self-host tiles generated from the Geofabrik OSM snapshot. Geocoding is the separate self-hosted Photon `geocoder` component (issue #24), outside the first point-to-point milestone; answered 13 Dec 2026: the owner confirmed Photon is self-hosted, so address queries stay on the local server. Answered 13 Dec 2026: the owner accepts ODbL share-alike for OSM-derived tiles and data, so they may be redistributed with visible "© OpenStreetMap contributors" attribution and the ODbL notice. This does not cover GTFS provider terms (PKP PLK, ZTM/WTP). |
| Which Photon index scope should the `geocoder` start with: (A) the ready GraphHopper Poland dump (~3 GB, simplest, may be older than the tiles), (B) a Mazovia-only index built from the Geofabrik snapshot with Nominatim (consistent, much more work), or (C) A first, B later if needed? | Answered 13 Dec 2026: (B) the owner chose a Mazovia-only index built from the same Geofabrik snapshot as the tiles, so the data edition matches. |
| Is a home point allowed to be sent to a hosted routing service, and should it be included in exported projects by default? | Open |
| Where should the interface disclose that address searches and route coordinates are sent to the application's services? | Answered 15 Dec 2026: keep this disclosure in the expandable sources section, rather than adding it beside the origin field. |
| Is browser-local storage sufficient, or must the app also work offline? What project-size limits are expected? | Partly answered: the owner requires the selected comparison, point A and successful school routes to survive reload in browser-local storage. Offline operation and size limits for future full projects remain open. |
| Where will public catalogs, routing, refresh jobs, and graph builds be hosted, and with what resource budget? | First deploy locally using Docker Compose, with the frontend reachable from the local subnet. Future cloud hosting, public catalogs, and resource budget remain open. |
| What access should the GHCR release images have? | Answered 15 Dec 2026: private images; include school data only when each source's redistribution rights have been verified and retain attribution. Secrets remain outside images. |
| How should GHCR releases access the local Docker data? | Answered 15 Dec 2026: use a self-hosted GitHub Actions runner beside the local Docker installation and document its architecture. |
| How should the Dockerized release runner be isolated from untrusted workflows in this public repository? | Answered 15 Dec 2026: register it only with a separate private release repository restricted to trusted people; the runner uses the existing local Docker installation. |
| How should private release jobs be approved when GitHub Free cannot enforce required environment reviewers for the private repository? | Clarified 15 Dec 2026: a trusted operator manually dispatches each release workflow; the always-online runner accepts the eligible job automatically. There is no local queue inspection or separate per-run approval. GitHub Free cannot enforce a separate environment reviewer approval, so only trusted people may access or change the private release repository and host. This supersedes the earlier requirement to inspect the queue before every start. |
| Must the Windows runner be available before interactive user logon, or is Docker Desktop starting at sign-in sufficient? | Open; actual Docker and runner availability without interactive logon has not been verified, and no host auto-start has been installed. Do not promise pre-login availability. |
| How is release configuration approved and deployed to the remote server? | Answered 16 Dec 2026: the workflow creates a pull request for the release lock in the private release repository, and the owner merges it manually; there is no automatic write to master, approval, or merge. The repository-wide Actions create/approve PR setting is enabled, while default workflow permissions remain read-only. The remote deployment should then require only `docker compose up -d`. |

## Suggested implementation order

1. Confirm coverage, sources, licensing, and the routing-mode requirements.
2. Implement discovery and transport refresh independently with fixture tests.
3. Implement details and ranking imports against the discovery ID contract.
4. Build and validate an OTP v2.10 graph from a small permitted dataset.
5. Implement the frontend against catalog and routing fixtures, then integrate.

Each round updates its component brief, introduces actual lint/build/test
commands in CI, and documents remaining limitations without claiming completion
of components that still contain only a brief.
