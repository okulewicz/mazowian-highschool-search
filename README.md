# Mazovian high school search

The first milestone is a local map and point-to-point routing. School
discovery and comparison are not implemented. See [architecture and owner
decisions](ARCHITECTURE.md).

## Status

The frontend, local tile generator, transport refresh and OTP graph pipeline
are implemented. An isolated synthetic fixture and a local Mazowieckie/WKD
build have exercised graph building, walking and WKD routes, PMTiles and Playwright.
Connectivity from another LAN device has not been verified. This is not a
production-ready release.

## Getting started

Start the application from a clean checkout. The steps use the default
configuration (Mazowieckie OSM plus CC0 WKD schedules) and local-only data;
read the data-terms notes in the next section before adding other feeds or
exposing the service beyond your machine.

1. **Prerequisites.** Git, Docker Desktop or Docker Engine with Compose v2,
   roughly 20 GB of free disk space and several GB of memory for the first
   refresh. No local Python or Node.js is needed; everything runs in
   containers. On Windows use PowerShell; the commands below are the same.
2. **Clone.**

   ```sh
   git clone https://github.com/okulewicz/mazowian-highschool-search.git
   cd mazowian-highschool-search
   ```

3. **Build the images.**

   ```sh
   docker compose -f docker-compose.yml -f docker-compose.wkd.yml --profile jobs build update frontend
   ```

4. **Fetch data and build artifacts (first run takes a long time).** The
   update job downloads Geofabrik Mazowieckie and the WKD GTFS feed into the
   `mazowian-highschool-data` volume, then generates PMTiles and the OTP
   graph. A failed refresh keeps the previous usable artifacts.

   ```sh
   docker compose -f docker-compose.yml -f docker-compose.wkd.yml --profile jobs run --rm update
   ```

5. **Start the services and open the map.**

   ```sh
   docker compose -f docker-compose.yml -f docker-compose.wkd.yml up -d otp frontend
   ```

   Open <http://127.0.0.1:8088>. Pick points A and B on the map, or type an
   address or place name once the geocoder (step 7) is running, and choose a
   departure time. OTP needs a short while to load the graph after start.
   The WKD calendar ended on 12 Dec 2026 (status check in the
   [transport-data brief](components/transport-data/ARCHITECTURE.md)), so a
   search dated after that finds no WKD trips until a newer feed is published;
   the interface shows each source's validity dates and warns when the
   selected date is outside them.
6. **Check the graph** (`ok`, `missing`, `stale` or `invalid`):

   ```sh
   docker compose -f docker-compose.yml -f docker-compose.wkd.yml --profile jobs run --rm --entrypoint python update -m routing.health --max-age-days 7
   ```

7. **Optional: address and place search.** Build the Photon index from the
   downloaded snapshot and start the `geocoder` service as described in
   [Self-hosted address search](#self-hosted-address-search-geocoder). Without
   it the map and routing work, and the search boxes report that search is
   unavailable.
8. **Optional: weekly refresh, LAN access, extra feeds.** See the sections
   below: the `scheduled` profile, `FRONTEND_BIND_ADDRESS`, and
   `docker-compose.wtp.yml` / `docker-compose.trains.yml`.

To stop everything, run `docker compose -f docker-compose.yml -f docker-compose.wkd.yml down`
(data stay in the volume). To verify a checkout without downloading regional
data, run the synthetic integration tests described in
[Tests and cached snapshots](#tests-and-cached-snapshots).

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
Optional local configurations add WTP Warsaw and Polish Trains. The owner
approved local use, not redistribution. Warsaw's
detailed terms could not be retrieved (HTTP 403); PKP PLK and Koleje
Mazowieckie have separate conditions. Do not publish these data or assume
legal compliance from the local prototype.
The [source index](https://mkuran.pl/gtfs/) credits Mikołaj Kuranowski and
requires displaying all Warsaw `attributions.txt` entries, including ZTM
Warszawa and OpenStreetMap contributors. Polish Trains identifies PKP PLK
and Koleje Mazowieckie terms separately. The application preserves feed
attributions and retrieval timestamps; these alone do not establish compliance
with all provider terms.

The local WKD configuration can be run with:

```sh
docker compose -f docker-compose.yml -f docker-compose.wkd.yml --profile jobs --profile tests build update frontend e2e
docker compose -f docker-compose.yml -f docker-compose.wkd.yml --profile jobs run --rm update
docker compose -f docker-compose.yml -f docker-compose.wkd.yml up -d otp frontend
```

Check the active graph (`ok`, `missing`, `stale` or `invalid`; the staleness
limit is an open owner decision, so pass it explicitly):

```sh
docker compose -f docker-compose.yml -f docker-compose.wkd.yml --profile jobs run --rm --entrypoint python update -m routing.health --max-age-days 7
```

For the owner's local WKD+WTP configuration, use `docker-compose.wtp.yml` in
place of `docker-compose.wkd.yml` in the update and scheduler commands.
The WTP feed's complete `attributions.txt` is required and displayed;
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
School discovery and comparison are not implemented (OSM school markers are shown on the map). Realtime feeds are not
connected to OTP; an isolated candidate-feed importer exists but is disabled
and never runs from the scheduler.

The candidate importer keeps its own `candidate-feeds` snapshot namespace and
requires recorded approval and explicitly enabled sources. It does not publish
to the application's routing snapshot or update OTP. Review source-specific
terms before enabling it.

To opt into weekly updates with the WKD configuration:

```sh
docker compose -f docker-compose.yml -f docker-compose.wkd.yml --profile scheduled up -d --no-deps scheduler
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

## School data (work in progress)

School and class data is planned as static JSON (`schools.json`,
`classes.json`). The contract is in the
[data format brief](components/school-data-format/ARCHITECTURE.md); the
Warsaw admission-points parser and run recipe are in the
[school-details brief](components/school-details/ARCHITECTURE.md), and school
identity rules are in the
[school-discovery brief](components/school-discovery/ARCHITECTURE.md). Source
files are not redistributed until their terms are confirmed. For local use,
`docker compose --profile jobs run --rm school-data` builds the Warsaw files from
parser output and publishes them to the data volume (local only; see the
school-details brief).

### Local UI demo (no OTP, tiles or geocoder)

Shows the new UI with school data at <http://127.0.0.1:8090> (separate compose
project `mazowian-demo`, its own data volume; it does not touch the main stack).
Routing answers 503 there and the UI says so.

```powershell
docker compose -f docker-compose.demo.yml up -d --build frontend
docker compose -f docker-compose.demo.yml --profile jobs run --rm --build school-data-demo   # synthetic data
docker compose -f docker-compose.demo.yml down                                               # stop (data volume stays)
```

For real Warsaw data (local use only, never committed; the terms of reuse are not
confirmed), put the parser output (`plan.json`, `points.json`, and `offers/*.json` of
other sources such as Omikron powiat piaseczynski) in a directory and run
`SCHOOL_DATA_INPUT_DIR=<dir>` with `school-data-real` in place of `school-data-demo`.
`school-data-real-geocoded` additionally adds coordinates from the main stack's local
Photon (it must be running; the job joins its network `mazowian-highschool-local`).
The page labels the data as synthetic or local-only, lists sources in "Źródła danych"
and shows the source and retrieval date per class.

## Tests and cached snapshots

Geocoder unit tests (synthetic fixtures, no regional data):
`python3 -m unittest discover -s components/geocoder -p 'test_*.py'`.

Build the images as above. On Windows run
`.\tests\integration\run.ps1`; on Linux run `bash tests/integration/run.sh`.
These commands use isolated synthetic data and exercise Playwright, OTP and
tiles, and the OTP street-graph reuse experiment without downloading regional data. Unit tests are configured in
[CI](.github/workflows/ci.yml), which caches npm dependencies and also uses
the synthetic fixture.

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
