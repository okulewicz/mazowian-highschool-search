# Local Docker deployment details

Moved from the README. Licensing: [data-licensing.md](data-licensing.md); routing: [routing-calibration.md](routing-calibration.md).

Docker Desktop / Docker Compose v2 are required. The update job downloads
Geofabrik Mazowieckie and the configured static GTFS feeds, generates tiles
and builds a graph. It needs substantial disk space and memory.

The [Getting started](full-local-build.md) steps select
these configurations with `COMPOSE_FILE`. With it set, check the active graph
(`ok`, `missing`, `stale` or `invalid`; the staleness limit is an open owner
decision, so pass it explicitly):

```sh
docker compose --profile jobs run --rm --entrypoint python update -m routing.health --max-age-days 7
```

The interface shows each source's validity dates and warns when the selected
date is outside them. The WKD calendar ended on 12 Dec 2026 (status check in
the [transport-data brief](../components/transport-data/ARCHITECTURE.md)), so a
search dated after that finds no WKD trips until a newer feed is published.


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
[geocoder brief](../components/geocoder/ARCHITECTURE.md).

Follow the [versioned deployment commands](../components/geocoder/ARCHITECTURE.md)
to build commit-tagged images and start the job and service. The default
`:local` images are for development only. Refresh after each update job with
the same versioned index-job command, then `docker compose restart geocoder`.

## School data

The code (parsers, writer, schemas, publisher) is in this repository; the data
are not. `schools.json` and `classes.json` follow the
[data format brief](../components/school-data-format/ARCHITECTURE.md); sources,
parsers and publication are described in the
[school-details brief](../components/school-details/ARCHITECTURE.md) and school
IDs and geocoding in the
[school-discovery brief](../components/school-discovery/ARCHITECTURE.md). The
source files' reuse terms are not confirmed: never commit, upload or deploy
downloaded files, parser output or the data volume publicly without checking
each source's terms. Build them locally with steps 4-5 of
[Getting started](full-local-build.md).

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
[CI](../.github/workflows/ci.yml), which caches npm dependencies and also uses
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
