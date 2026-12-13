# Self-hosted geocoder (Photon)

Status: backend implemented (issue #24, part 1): pinned Photon service,
index build job, manifest and tests. The nginx proxy route and the frontend
address search (part 2) are not implemented yet. The owner decided on
13 Dec 2026 that a self-hosted Photon geocoder is part of the plan.
Read [the main architecture](../../ARCHITECTURE.md) first.

## Responsibility and boundary

Turn a typed address or place name into coordinates (and the reverse, if the
frontend needs it) for the user's home location, without sending the text to a
third party. It serves the frontend only; it does not geocode school addresses
(that is `school-discovery`, which has its own approved geocoding
configuration) and holds no user data.

## Inputs and outputs

- Build input: a Photon search index limited to Mazovia, built by the owner's
  decision from the same Geofabrik OSM snapshot as the tiles (ODbL), via a
  Nominatim import and Photon's export/import. Record the snapshot identity in
  the manifest so tiles, graph and geocoder editions can be compared.
- Query input (from the frontend, through the proxy): a forward search with
  free text (`q`), a result limit and a language, optionally biased to the
  Mazovian area. Reverse geocoding (`lat`/`lon`) is optional and stays out of
  scope until the open point below is decided.
- Query output: Photon GeoJSON features (coordinates, name, address parts,
  OSM type/ID); the frontend must handle empty and ambiguous results. The
  API is reachable only on the compose network and through the frontend's
  same-origin proxy.
- The Photon release and the index format must be compatible. Pin the Photon
  version (latest release checked: 1.3.0), the Nominatim image and the source
  snapshot checksum. Record source, retrieval time, edition and ODbL
  attribution in a manifest.

## Rules

- Never log queries or results with user text or coordinates; disable Photon
  and proxy access logging for these paths. No telemetry.
- Not exposed beyond the frontend proxy; no external geocoder fallback.
- Index refresh is an explicit job like the other data updates: download to a
  new versioned directory, verify the checksum, swap atomically, keep the last
  known good index. A failed refresh must not leave an empty index.
- CI uses mocks or a tiny synthetic index; it must not download the regional
  dump. A real-index smoke check runs locally only.
- Resource needs (RAM, disk) and the Docker image choice are technical details
  to document here when implemented; no pretend service before then.

## Implementation (part 1: backend)

Pinned versions: Photon release 1.3.0 (`photon-1.3.0.jar`, SHA-256
`a89707c0…71a5`, taken from the GitHub release asset digest and enforced by
`ADD --checksum` in the Dockerfile), Eclipse Temurin 21 JRE by digest, and
`mediagis/nominatim:5.3.3` by digest (build time only). Photon 1.3.0
embeds OpenSearch 3.8.0 and reads Nominatim 5.x databases; compatibility of the
index format was verified by importing and serving it with the same jar. The
index stores `pl` and `en` names; the default language is `pl`.

Files: `Dockerfile` (targets `serve`, the default, and `index-job`),
`serve.sh`, `query.sh`, `build_index.py`, `test_build_index.py`.

- **Service**: compose service `geocoder` (`mazowian-highschool-geocoder:${GEOCODER_VERSION}`)
  with `expose: 2322` only (no published port), a healthcheck
  on Photon's `/status`, a 3 GB memory limit and `-Xmx2g`. Photon 1.3.0
  does not log request paths or query text at its default level (checked
  by querying a running instance and inspecting its logs); the log contains
  start-up messages only. Do not raise the log level or add an access log.
- **Query contract** (compose network, not yet proxied): `GET
  http://geocoder:2322/api?q=<text>&limit=<n>&lang=pl|en` returns a
  GeoJSON `FeatureCollection`. Reverse geocoding is out of scope.
- **Serving**: the published index is immutable. `serve.sh` refuses to start
  without a published index (no empty index is ever created), verifies the
  index checksum from the manifest, copies it to the writable `/work` volume
  (Photon's embedded OpenSearch writes to its data directory) and serves it.
  The container mounts the data volume read-only.
- **Build job** (`geocoder-index`, profile `jobs`): reads the verified OSM
  source from `transport/current` (or `--snapshot-dir`), re-checks its
  SHA-256 against the transport manifest, starts a throw-away Nominatim
  container on an internal (no internet) Docker network, exports with
  Photon `import` into a staging directory, rejects an empty index,
  serves the staged index exactly as in production and requires a hit for
  the smoke query (`Warszawa`), then atomically renames it to
  `geocoder/versions/<id>` and swaps the `current` symlink. The previous version stays
  as `previous` (last known good); older versions are deleted. Any failure
  prints an error, exits non-zero, removes the containers, network and staging
  directory and leaves `current` untouched. A version id is a hash of the
  snapshot checksum, pinned images and import settings, so rebuilding the same
  inputs only re-verifies and re-publishes the existing index. Builds serialize
  on a lock in the shared geocoder volume through verification and pruning.
- **Manifest** (`geocoder/versions/<id>/manifest.json`): snapshot ID,
  source URL, final URL, retrieval time, SHA-256, size, Geofabrik edition
  (`261211`, from the file name, `unknown` if absent), coverage, licence
  `ODbL-1.0`, attribution, Photon and Nominatim pins, languages, index SHA-256
  (a digest over sorted per-file digests), file count, size and the smoke result.
  Attribution must stay visible wherever results are shown.
- **Refresh**: run the job again after each transport update, then restart
  `geocoder` to serve the new `current`. It is not yet wired into
  `update.py` or the scheduler.

For a versioned local deployment, first run the tests below and ensure the
working tree is clean. The following creates a new Git tag and builds both
images from that commit with the same tag and OCI revision label. Do not
recreate an existing tag or overwrite existing images; use them without
rebuilding for subsequent refreshes. Publishing the Git tag requires authorization.

```sh
set -eu
test -z "$(git status --porcelain)"
export GEOCODER_REVISION="$(git rev-parse HEAD)"
export GEOCODER_VERSION="geocoder-$GEOCODER_REVISION"
for image in mazowian-highschool-geocoder mazowian-highschool-geocoder-index; do
  if docker image inspect "$image:$GEOCODER_VERSION" >/dev/null 2>&1; then
    echo "Image already exists: $image:$GEOCODER_VERSION" >&2; exit 1
  fi
done
git tag "$GEOCODER_VERSION" "$GEOCODER_REVISION"
docker compose --profile jobs build geocoder geocoder-index
for image in mazowian-highschool-geocoder mazowian-highschool-geocoder-index; do
  test "$(docker image inspect -f '{{ index .Config.Labels "org.opencontainers.image.revision" }}' "$image:$GEOCODER_VERSION")" = "$GEOCODER_REVISION"
done
test "$(git rev-parse "$GEOCODER_VERSION^{commit}")" = "$GEOCODER_REVISION"
docker compose --profile jobs run --rm --no-build geocoder-index
docker compose up -d --no-build --wait geocoder
test "$(docker inspect -f '{{.Config.Image}}' "$(docker compose ps -q geocoder)")" = "mazowian-highschool-geocoder:$GEOCODER_VERSION"
docker compose exec geocoder /opt/photon/query.sh /status | grep ' 200 '
```

Keep the two exported variables when refreshing or restarting this deployment.
Without them Compose uses `:local` and revision `unknown` for development only.
For a refresh, run the same `run --rm --no-build geocoder-index` command, then
restart the service. Git and image tags identify the code, not the data volume.

Offline tests:

```sh
python3 -m unittest discover -s components/geocoder -p 'test_*.py'
```

The unit tests use a fake `docker` CLI and a synthetic snapshot and index
(no regional data, no containers). The real import is a local-only check.

### Measured locally (13 Dec 2026)

Real Mazowieckie snapshot `mazowieckie-261211` (304 MB PBF) on Docker Desktop
(WSL2, 20 CPUs, 23 GB RAM available to Docker, ext4 volume): the whole job
took about 9 minutes (Nominatim import about 7-8 minutes at `THREADS=4`,
Photon export about 45 seconds for 1.54 million documents, smoke check about
1 minute). Nominatim peaked at about 6.2 GiB RSS (limit 12 GiB); the Photon
export ran with `-Xmx4g`. The published index is 463 MB in 173 files. The
service used about 0.4 GiB after start-up and answered `Marszałkowska
Warszawa` (street, `00-510`) and `Radom` correctly. Not measured: sustained query load
and behaviour under the 3 GB limit with parallel queries. The build network
is internal; the import needed no internet access. The Nominatim database is
discarded with its container, so a rebuild repeats the import.

## Implementation round

1. Done: pin Photon and the index, compose service, refresh job with
   manifest, health check and attribution.
2. Open: nginx proxy route with logging disabled, then frontend address
   search (see the frontend brief).
3. Done for part 1: local run, refresh and resource use are documented above.

## Open points

- Country dump versus a smaller regional index: answered 13 Dec 2026, the
  owner chose a Mazovia-only index built from the Geofabrik snapshot used for
  the tiles (Nominatim import, then Photon export). The GraphHopper country
  dump is not used. Nominatim is a build-time tool only and is not run in
  production; document its resource needs and import time when implemented.
- Whether reverse geocoding is needed for map clicks.
