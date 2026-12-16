# Mazovian high school search

Live demo: [srednia-szansa.edu.pl](https://srednia-szansa.edu.pl/)

A local tool for choosing a secondary school in Warsaw and powiat
piaseczyński: filter classes by direction, class type and admission points,
compare any number of classes side by side and estimate the public-transport
commute from point A. Everything runs on your machine. See [architecture and
owner decisions](ARCHITECTURE.md).

☕ [Postaw mi kawę i wesprzyj rozwój projektu](https://buycoffee.to/okulewicz) |
[Buy me a coffee and support the project](https://buycoffee.to/okulewicz)

The repository contains code, not school data. Each operator builds the school
data locally from official sources whose reuse terms are not confirmed. They
are never committed or publicly redistributed without verifying those terms.

## Status

Implemented: the frontend (map, point-to-point routing, school chooser and
comparison tray), local IndexedDB persistence of selected classes, and `.xlsx`
export of the current comparison; tile generator, transport refresh, OTP graph
pipeline, self-hosted Photon geocoder, and source parsers and local publisher
for Warsaw (admission plan, minimum points) and powiat piaseczyński (Omikron
offer). Saving named comparison projects and JSON import/export are not
implemented; adapters for other powiaty exist but publish no data. Connectivity
from another LAN device has not been verified. This is not a production-ready
release.

## Getting started

Both paths start from a clean checkout and need only Git and Docker (Docker
Desktop or Docker Engine with Compose v2); no local Python or Node.js. Run the
commands from the repository root. They are written for PowerShell; the
`docker` lines also work in a POSIX shell, and the comments give the POSIX form
of the other lines.

### Release images with HTTPS

The release Compose file uses private GHCR frontend and indexed geocoder images
and the pinned upstream OTP image. Authenticate Docker to GHCR with an account
allowed to read the packages. The certificate chain and private key are
separate files mounted as runtime secrets; do not put them in the repository or
an image.

The external Docker volume must already contain the OTP graph, transport
manifest and map tiles at the paths used by the local deployment. This release
Compose configuration masks any local school catalog, so the frontend shows
missing school data. Use the OSM snapshot recorded by the geocoder image for
matching map tiles.
Release publication belongs to the separate private release repository. New
GHCR packages must remain private and must not inherit access from the public
application repository.

An experimental, synthetic-tested
[data bundle interface](components/transport-data/ARCHITECTURE.md#release-bundle-prototype)
is available for a future initializer. It is not integrated into this Compose
file, does not publish images, and rejects the current unconfirmed catalog.

```powershell
$env:RELEASE_VERSION = "1.0.0"
$env:TLS_CERT_FILE = "C:\path\to\certificate-chain.pem"
$env:TLS_KEY_FILE = "C:\path\to\private-key.pem"
$env:DATA_VOLUME = "mazowian-highschool-data"
docker compose -f docker-compose.release.yml pull
docker compose -f docker-compose.release.yml up -d
```

HTTPS is bound to `127.0.0.1:8443` by default. Change
`FRONTEND_BIND_ADDRESS` and `FRONTEND_TLS_PORT` deliberately when access from
another host is required. The unencrypted frontend port is not published by
this configuration. The release project is separate from the local build
project; it reads the existing data volume without changing it.
GHCR tags can move: for a reproducible deployment, set `FRONTEND_IMAGE` and
`GEOCODER_IMAGE` to the verified `@sha256:...` references from the release
record instead of relying on the version tags alone.

```sh
git clone https://github.com/okulewicz/mazowian-highschool-search.git
cd mazowian-highschool-search
```

### A. Quick UI demo (synthetic data)

The school chooser with synthetic schools at <http://127.0.0.1:8090>, without
OTP, tiles or Photon. It is a separate compose project (`mazowian-demo`) with
its own volume and does not touch the full stack. Routing answers 503 and the
page labels the data as synthetic.

```powershell
docker compose -f docker-compose.demo.yml up -d --build frontend
docker compose -f docker-compose.demo.yml --profile jobs run --rm --build school-data-demo
```

Stop with `docker compose -f docker-compose.demo.yml down` (the volume stays).

### B. Full local build with real school data

The map, transit routing, address search and the Warsaw and powiat
piaseczyński school data at <http://127.0.0.1:8088>. The first run downloads
the Geofabrik Mazowieckie extract and GTFS feeds and takes a long time. Plan
for roughly 20 GB of free disk space and about 12 GB of memory for Docker (OTP
is limited to 8 GB; the Photon index build peaks at about 6 GB).

1. **Choose transport feeds.** Select the compose files once per shell; the
   following steps use plain `docker compose`:

   ```powershell
   $env:COMPOSE_FILE = "docker-compose.yml;docker-compose.wtp.yml"   # POSIX: export COMPOSE_FILE=docker-compose.yml:docker-compose.wtp.yml
   ```

   | Compose files | GTFS feeds (with Mazowieckie OSM) |
   | --- | --- |
   | `docker-compose.yml` (default) | WKD, Radom, Siedlce, Grodzisk Maz. |
   | `docker-compose.yml` + `docker-compose.wkd.yml` | WKD only |
   | `docker-compose.yml` + `docker-compose.wtp.yml` | WKD and WTP Warsaw |
   | `docker-compose.yml` + `docker-compose.trains.yml` | the default feeds, WTP Warsaw and Polish Trains |

   The route date is derived from WTP, so all route calculations (including
   cycling) require a configuration containing that feed, such as the WTP or
   Polish Trains overlay. Without WTP, the frontend reports that no date is
   available and sends no routing requests. WTP and Polish Trains have
   separate source terms; WTP permits public results subject to conditions,
   which this prototype has not fully demonstrated. Read
   [Local Docker deployment](#local-docker-deployment) before using them.

2. **Transport data, tiles and OTP graph.** The update job downloads into the
   `mazowian-highschool-data` volume and builds PMTiles and the graph; a failed
   refresh keeps the previous usable artifacts.

   ```sh
   docker compose --profile jobs build update frontend
   docker compose --profile jobs run --rm update
   ```

3. **Photon address index** from the snapshot of step 2. Step 5 uses it to
   geocode Warsaw schools; without it they have no coordinates or commutes.
   This uses the development `:local` tag; for a versioned deployment use the
   [geocoder commands](components/geocoder/ARCHITECTURE.md) instead.

   ```sh
   docker compose --profile jobs build geocoder geocoder-index
   docker compose --profile jobs run --rm geocoder-index
   docker compose up -d --wait geocoder
   ```

4. **Fetch and parse the school sources.** The fetchers download nothing
   without `--terms-confirmed`; pass it only after accepting the sources' terms
   for your own local use.
   Each runs once in an ordinary Chromium: the Warsaw admission plan page and
   minimum-points article, and one Omikron session that opens each school with
   pauses. A 403, CAPTCHA or changed layout stops the run and is never worked
   around; do not retry in a loop. Keep the files outside the repository and
   never commit them:

   ```powershell
   $d = "$env:TEMP\school-sources"; New-Item -ItemType Directory -Force "$d\raw", "$d\input\offers" | Out-Null   # POSIX: d=/tmp/school-sources; mkdir -p "$d/raw" "$d/input/offers"
   docker run --rm -v "${PWD}:/r:ro" -v "${d}:/out" -w /r mcr.microsoft.com/playwright/python:v1.49.0-noble bash -c "pip install -q -r components/school-details/requirements-fetch.txt && python components/school-details/fetch_warsaw_files.py --terms-confirmed /out/raw/plan.xlsx && python components/school-details/fetch_warsaw_files.py --terms-confirmed --points /out/raw/points.pdf && python components/school-details/fetch_omikron_files.py --terms-confirmed --offer-api powiat-piaseczynski /out/raw/piaseczno"
   docker run --rm -v "${PWD}:/r:ro" -v "${d}:/out" -w /r python:3.12-slim bash -c "pip install -q -r components/school-details/requirements.txt && python components/school-details/warsaw_plan.py /out/raw/plan.xlsx /out/input/plan.json && python components/school-details/warsaw_thresholds.py /out/raw/points.pdf /out/input/points.json && python components/school-details/omikron_offer.py api powiat-piaseczynski /out/raw/piaseczno 2026/2027 /out/input/offers/omikron-powiat-piaseczynski.json"
   ```

   The Warsaw files each get a `.meta.json` sidecar and the Omikron directory
   one `offer.meta.json` (for `search.json` and all `school-<id>.json`); they
   record the source URL (the exact downloaded file for Warsaw; the offer
   page for Omikron) and retrieval time, which the parsers carry into the data,
   so keep them with the files. Each parser prints
   its row count and the number of `unparsed` rows; review any unparsed rows
   before publishing. The Omikron data do not state the admission cycle, so
   `2026/2027` is your choice and is recorded in the output. Details:
   [school-details brief](components/school-details/ARCHITECTURE.md).

   **Optional: official Piaseczno thresholds (reuse terms unconfirmed).** Save the
   [county XLS](https://piaseczno.pl/wp-content/uploads/2025/02/Punkty-zakwalifikowanych-rekrutacja-zasadnicza-2024-4.xls)
   and [Technikum Nr 1 HTML](https://t1piaseczno.edupage.org/a/zasady-rekrutacji?eqa=dGV4dD10ZXh0L3RleHQxNCZzdWJwYWdlPTEmc2tnZHllYXI9MjAyNg%3D%3D)
   under `$d\raw` as `piaseczno.xls` and `piaseczno.html`, respectively. Keep the
   original public URLs and use the actual UTC retrieval times for each file.
   The job merges the outputs into the offer in step 5, or into the currently
   published real catalog if `thresholds` is the only input directory.

   ```powershell
   $xlsRetrieved = (Get-Item "$d\raw\piaseczno.xls").LastWriteTimeUtc.ToString("yyyy-MM-ddTHH:mm:ssZ")
   $htmlRetrieved = (Get-Item "$d\raw\piaseczno.html").LastWriteTimeUtc.ToString("yyyy-MM-ddTHH:mm:ssZ")
   New-Item -ItemType Directory -Force "$d\input\thresholds" | Out-Null
   docker run --rm -v "${PWD}:/r:ro" -v "${d}:/out" -w /r python:3.12-slim sh -ec "pip install -q -r components/school-details/requirements.txt; python components/school-details/piaseczno_thresholds.py county /out/raw/piaseczno.xls /out/input/thresholds/piaseczno-county.json --retrieved-at $xlsRetrieved; python components/school-details/piaseczno_thresholds.py school /out/raw/piaseczno.html /out/input/thresholds/piaseczno-school.json --retrieved-at $htmlRetrieved"
   ```

   Use the timestamps above for freshly saved downloads; for copied files use
   the original retrieval times instead. Do not retry a blocked source.

5. **Publish the school data locally.**

   ```powershell
   $env:SCHOOL_DATA_INPUT_DIR = "$d\input"   # POSIX: export SCHOOL_DATA_INPUT_DIR="$d/input"
   docker compose --profile jobs build school-data
   docker compose --profile jobs run --rm --no-deps school-data
   ```

   The job builds `schools.json` and `classes.json`, adds coordinates from the
   running Photon (powiat piaseczyński schools have coordinates from the
   source), validates them against the schemas and switches
   `school-data/current` atomically, keeping the previous version. The manifest
   records unknown distribution as `null`; this is not permission for public
   use. `--no-deps` leaves the running
   geocoder unchanged. A re-run keeps school IDs and coordinates of the current
   version.

6. **Start the application and open it.**

   ```sh
   docker compose up -d otp frontend
   ```

   Open <http://127.0.0.1:8088>. OTP needs a short while to load the graph.
   Set point A on the map or by address, filter the classes, add profiles to
   the tray and choose "Pokaż na mapie i policz dojazd". "Źródła danych" lists
   each source with its retrieval date.

   The current Polish Trains graph must not be deployed publicly: PKP PLK's
   processing notification has not been sent ([issue #30](https://github.com/okulewicz/mazowian-highschool-search/issues/30)).
   Sending it requires the owner's separate authorization.

The commands are reproducible, but the data are only as current as the source
files: the city and powiat pages change during the admission cycle, so a later
fetch can give different classes or points. Next steps, each documented below:
[graph health and schedule validity](#local-docker-deployment), LAN access via
`FRONTEND_BIND_ADDRESS`, the optional weekly refresh (then rebuild the Photon
index, see [geocoder](#self-hosted-address-search-geocoder)), and
[synthetic tests](#tests-and-cached-snapshots) that need no regional data.
`docker compose down` stops the stack; data stay in the volume.

## Local Docker deployment

Docker Desktop / Docker Compose v2 are required. The update job downloads
Geofabrik Mazowieckie and the configured static GTFS feeds, generates tiles
and builds a graph. It needs substantial disk space and memory.

The default configuration (`sources.json`) uses Mazowieckie OSM, CC0 WKD
schedules and the official regional feeds of Radom (MZDiK), Siedlce (MPK) and
Grodzisk Maz. (GPA); the owner approved them on 14 Dec 2026 with attribution
shown in the app. Radom's regulamin requires disclosing the source, the last
update and the processing of the data; Siedlce and GPA publish no terms, and
their notices say so. The unofficial Żyrardów feed is not used. See the
[transport-data brief](components/transport-data/ARCHITECTURE.md). The
`docker-compose.wkd.yml` overlay keeps WKD only.
Optional local configurations add WTP Warsaw and Polish Trains. The ZTM terms
page was manually reviewed on 15 Dec 2026: §6 permits publishing processed
results in external applications subject to §5's currentness and responsibility
conditions. The ZTM BIP also requires disclosing the source, information
creation and acquisition times, and processing. The
[source index](https://mkuran.pl/gtfs/) requires displaying every Warsaw
`attributions.txt` entry and identifies ODbL for bus shapes.

The active Warsaw snapshot was retrieved on 13 Dec 2026, has feed version
`2026-12-13 00:15:24`, and covers service through 12 Jan 2027. Its complete
`attributions.txt` is preserved in the manifest and displayed by the
interface. However, the manifest and interface do not expose that feed version
as an information-creation time or explicitly describe processing; no
source-modification time was recorded. The upstream index says listed feeds
should be current but provides them as-is without warranty. WKD's cached
calendar ended on 12 Dec 2026. A separate local graph was built from the
existing snapshot with only Polish Trains removed, retaining WKD, WTP/Warsaw,
and OSM; it is isolated and is not served by the frontend. The active graph
still contains Polish Trains. Neither graph is ready for public deployment:
WTP's conditions are not all established, and regional GTFS and school-source
terms remain separate open questions. The WTP source configurations now add
the ZTM terms URL and a processing/results statement for the next explicit
refresh; neither the active snapshot nor the candidate snapshot was refreshed
or modified.

The [Getting started](#b-full-local-build-with-real-school-data) steps select
these configurations with `COMPOSE_FILE`. With it set, check the active graph
(`ok`, `missing`, `stale` or `invalid`; the staleness limit is an open owner
decision, so pass it explicitly):

```sh
docker compose --profile jobs run --rm --entrypoint python update -m routing.health --max-age-days 7
```

The interface shows each source's validity dates and warns when the selected
date is outside them. The WKD calendar ended on 12 Dec 2026 (status check in
the [transport-data brief](components/transport-data/ARCHITECTURE.md)), so a
search dated after that finds no WKD trips until a newer feed is published.

With the WTP overlay (`docker-compose.wtp.yml`, WKD and WTP),
the WTP feed's complete `attributions.txt` is required and displayed;
an invalid or missing attribution fails the refresh.
`docker-compose.trains.yml` additionally includes Polish Trains, including
Koleje Mazowieckie, and requires that feed's complete attribution. It is
nationwide and overlaps with some WTP services. The upstream PKP PLK and
Koleje Mazowieckie terms contain further conditions, including notification
of processing; local attribution alone does not establish compliance.

By default the frontend binds `127.0.0.1:8088`. To make it available on a
trusted LAN, set `FRONTEND_BIND_ADDRESS` to the machine's private interface
address before starting Compose; host firewall rules may also need attention.
The interface is unauthenticated HTTP; use it only on a trusted network. OTP
itself is not published to the host. Coordinates are sent to the local OTP
service. The update and scheduler services have Docker socket access, which
grants powerful control over the host; run them only in a trusted environment.

For Hostido's HTTP PKI validation, the frontend serves only
`/.well-known/pki-validation/C6AD70B2815C674175A9DF2B604E7FA4.txt`. Put that
file directly in a host directory outside the repository and set
`PKI_VALIDATION_DIR` to its absolute path (default:
`/run/secrets/pki-validation`). Compose mounts the directory read-only; the
file is not copied into the image or Git. The public HTTP endpoint for
`srednia-szansa.edu.pl` must route this path to the frontend. For a local
smoke test, request
`http://127.0.0.1:8088/.well-known/pki-validation/C6AD70B2815C674175A9DF2B604E7FA4.txt`;
no public domain or DNS is needed.

Data are stored in the `mazowian-highschool-data` Docker volume, not in Git.
Snapshots retain source URLs, retrieval times and checksums. The optional
`scheduled` profile can run the weekly update, but is not enabled by default;
regional rollback still requires validation. The interface displays each
schedule's expiry date. The scheduler does not refresh early when a feed is
about to expire. The interface lists loaded schedule sources and warns when
the selected date is outside their validity. With WKD alone, WTP/ZTM bus,
tram and metro services cannot appear in routing results. Transit searches
prefer a transit itinerary when available and identify a walking-only fallback.
Transit requests add an OTP transfer cost of 120 generalized-cost seconds
and a five-minute transfer slack. This penalty is additional to OTP's default
600 cost for every ordinary boarding, including the first; another ordinary
boarding therefore adds 720 before walking and waiting, not just 120. OTP's
default walking reluctance is 2 and waiting reluctance is 1. Server
configuration, constrained transfers and other costs can change these numbers.
See the [OTP v2.10 request defaults](https://docs.opentripplanner.org/en/v2.10.0/RouteRequest/)
and its [boarding-cost calculation](https://github.com/opentripplanner/OpenTripPlanner/blob/v2.10.0/application/src/main/java/org/opentripplanner/routing/algorithm/raptoradapter/transit/cost/DefaultCostCalculator.java).
Cost is not a predicted delay. The slack is required in addition to transfer
walking and boarding/alighting slack; it is not a guarantee against disruption
and can exclude otherwise useful connections.

Among returned transit alternatives the frontend selects the lowest OTP
generalized cost plus the time between the requested departure and itinerary
start, at weight 1, preserving OTP's order on ties. OTP can shift the access
leg later and count the waiting *within* an itinerary already. Thus only time
before its start is added; adding the whole time until boarding would double
count. In a synthetic OTP graph the same rail trip returned the same shifted
start and cost for two earlier request times, but this does not establish
behavior for all access modes or constrained transfers. Only returned results
are ranked: OTP's search window, limits, Pareto criteria and itinerary filters
may exclude alternatives that this subsequent scoring would prefer. OTP uses
zero to indicate an uncomputed generalized cost; a transit result containing
one is rejected instead of treating it as a winning score.

The hand-authored choices in `components/frontend/tests/routing-cases.json`
exercise travel time, walking, initial and transfer waiting and feasible
five-minute buffers under a simplified ordinary-transfer model. Run `npm test`
in `components/frontend` to reproduce the comparison. The following candidate
additional transfer costs produce these disagreements with the nine manually
specified outcomes (one case merely checks stable ordering when conditions
are unknown):

| Cost | 0 | 60 | 120 | 180 | 300 | 600 | 900 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Disagreements | 1 | 1 | 0 | 0 | 0 | 1 | 2 |

We choose 120 as the *smallest tested* penalty with the fewest disagreements:
among the tied candidates it adds the least deterrence on top of the existing
boarding cost. This is a conservative policy choice, not a result uniquely
determined by the examples; untested values may also tie. The examples and
expected choices are hand-authored and serve as calibration illustrations and
regressions on the same set, not independent validation, sampled user
preferences, real reliability data, or evidence of real-world optimality.
Actual OTP searches can return different sets at different costs, unlike this
fixed-alternative model. A larger empirical study and additional OTP graph
scenarios would be needed for calibration; preferences vary.

The current data do not establish whether a vehicle at its first stop is
available for early boarding, heated, or sheltered from the weather. The
ranking therefore cannot yet credit waiting in a warm vehicle or shelter;
being the first stop alone is not proof of those conditions. The synthetic
tie case deliberately supplies no inferred warmth or early-boarding benefit.
If early heated boarding were actually available, real preferences could differ.

To diagnose missing services, compare the frontend's source list and schedule
validity with `/data/routing/active/graph-manifest.json` in the data volume
and check the selected departure time. The previously deployed graph contained
only WKD; the frontend also used to display the first OTP result even when a
later result contained transit. The synthetic regression covers separate rail
and city-bus feeds and a no-connection response.
Realtime feeds are not connected to OTP; an isolated candidate-feed importer
exists but is disabled and never runs from the scheduler.

The candidate importer keeps its own `candidate-feeds` snapshot namespace and
requires recorded approval and explicitly enabled sources. It does not publish
to the application's routing snapshot or update OTP. Review source-specific
terms before enabling it.

To opt into weekly updates, start the scheduler with the same `COMPOSE_FILE`
as the update job. It does not rebuild the Photon index or the school data.

```sh
docker compose --profile scheduled up -d --no-deps scheduler
```

## Self-hosted address search (geocoder)

The `geocoder` service (Photon 1.3.0) is reachable only on the compose network
(`geocoder:2322`, no published port) and logs no queries. It needs a Mazovia
index built from the snapshot already downloaded by the update job
(`transport/current` in the data volume); Nominatim runs only inside the
build job. Details and measured resource use:
[geocoder brief](components/geocoder/ARCHITECTURE.md).

Follow the [versioned deployment commands](components/geocoder/ARCHITECTURE.md)
to build commit-tagged images and start the job and service. The default
`:local` images are for development only. Refresh after each update job with
the same versioned index-job command, then `docker compose restart geocoder`.

## School data

The code (parsers, writer, schemas, publisher) is in this repository; the data
are not. `schools.json` and `classes.json` follow the
[data format brief](components/school-data-format/ARCHITECTURE.md); sources,
parsers and publication are described in the
[school-details brief](components/school-details/ARCHITECTURE.md) and school
IDs and geocoding in the
[school-discovery brief](components/school-discovery/ARCHITECTURE.md). The
source files' reuse terms are not confirmed: never commit, upload or deploy
downloaded files, parser output or the data volume publicly without checking
each source's terms. Build them locally with steps 4-5 of
[Getting started](#b-full-local-build-with-real-school-data).

The same parser output can also be loaded into the demo stack of path A: set
`SCHOOL_DATA_INPUT_DIR` as in step 5 and run `school-data-real` (no coordinates)
or `school-data-real-geocoded` (coordinates from the full stack's running
Photon, joined through the `mazowian-highschool-local` network) in place of
`school-data-demo`. The page labels synthetic data or unconfirmed terms, lists
sources in "Źródła danych" and shows the source and retrieval date per class.

## Tests and cached snapshots

Geocoder unit tests (synthetic fixtures, no regional data):
`python3 -m unittest discover -s components/geocoder -p 'test_*.py'`.

Build the test images with
`docker compose --profile jobs --profile tests build update frontend e2e`
(any `COMPOSE_FILE` from Getting started works). On Windows run
`.\tests\integration\run.ps1`; on Linux run `bash tests/integration/run.sh`.
These commands use isolated synthetic data and exercise Playwright, OTP and
tiles, and the OTP street-graph reuse experiment without downloading regional data. Unit tests are configured in
[CI](.github/workflows/ci.yml), which caches npm dependencies and also uses
the synthetic fixture. CI jobs skip draft PRs, run when a PR is marked ready
and on subsequent updates, and run on pushes to `master`; feature-branch
pushes without a ready PR are not checked automatically.

For isolated image tags, set `FRONTEND_IMAGE`, `E2E_IMAGE` and `UPDATE_IMAGE`
when invoking the Linux runner, or pass `-FrontendImage`, `-E2eImage` and
`-UpdateImage` to the Windows runner. The default tags are unchanged.

To test a specific already-downloaded local snapshot instead of `latest`, use
`.\tests\integration\run.ps1 -SnapshotId <snapshot-id>` on Windows or
`bash tests/integration/run.sh <snapshot-id>` on Linux. The snapshot is copied
read-only from the persistent local volume to a separate test volume; inputs
are checksum-verified before building a graph and tiles. This option does not
run the synthetic Playwright test or change the active deployment. Cached
snapshot selection has been exercised with a synthetic fixture; the regional
cache path has not been tested end to end. GitHub cache is disposable;
regional source data must not be uploaded there without checking
redistribution rights.
