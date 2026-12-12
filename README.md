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

## Local Docker deployment

Docker Desktop / Docker Compose v2 are required. The update job downloads
Geofabrik Mazowieckie and the configured static GTFS feeds, generates tiles
and builds a graph. It needs substantial disk space and memory.

The default configuration uses Mazowieckie OSM and CC0 WKD schedules only.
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
To diagnose missing services, compare the frontend's source list and schedule
validity with `/data/routing/active/graph-manifest.json` in the data volume
and check the selected departure time. The previously deployed graph contained
only WKD; the frontend also used to display the first OTP result even when a
later result contained transit. The synthetic regression covers separate rail
and city-bus feeds and a no-connection response.
Map labels and school data are not implemented. Realtime feeds are not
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

## Tests and cached snapshots

Build the images as above. On Windows run
`.\tests\integration\run.ps1`; on Linux run `bash tests/integration/run.sh`.
These commands use isolated synthetic data and exercise Playwright, OTP and
tiles without downloading regional data. Unit tests are configured in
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
