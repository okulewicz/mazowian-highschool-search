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
- The experimental [release bundle](../transport-data/ARCHITECTURE.md#release-bundle-prototype)
  checks this manifest's OSM checksum against the graph and tiles but does not
  include the index. A release must pin a compatible geocoder image by digest
  and set `GEOCODER_EXPECTED_MANIFEST` to the restored manifest; images built
  before this option was added do not enforce the check. The bundle requires
  the geocoder source URL, retrieval time, ODbL license and attribution.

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

Files: `Dockerfile` (targets `serve`, `index-job` and `package-job`),
`Dockerfile.indexed`, `serve.sh`, `query.sh`, `build_index.py`,
`package_index.py`, `test_build_index.py`, and `test_package_index.py`.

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
  When `GEOCODER_EXPECTED_MANIFEST` is set, startup fails unless its contents
  exactly match the image manifest, and refreshes the writable copy even if
  its version marker matches. The release volume must not be modified during
  verification. Unset, the existing local deployment behavior is unchanged.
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

### Bundled image preparation

`package_index.py` creates a local runtime image containing the already-built
Photon index. It does not rebuild or download OSM data. The package job mounts
`transport-data` read-only and the Docker socket; it checks that the current
transport PBF matches the approved index source by checksum and size, verifies the complete
index tree against `manifest.json`, and refuses unexpected files, symlinks,
unknown licenses, mismatched runtime revisions, or an existing output tag.
An index reused for identical PBF bytes keeps its original snapshot ID and
retrieval time even when the current transport snapshot has newer metadata.
Only `photon_data`, its manifest, and an ODbL attribution notice enter the
image build context; the source PBF and unrelated transport files are excluded.
The image points Photon at `/opt/photon/index`, so the existing read-only
`/data` mount cannot hide the bundled index. `serve.sh` still verifies the
manifest checksum and copies the immutable index to the writable `/work`
volume before starting Photon.

The package job pins its Python and Docker CLI base images by digest. It resolves
the runtime tag to an immutable local image ID before validating its configuration
and uses that ID for the build. The build uses Docker's legacy builder because
BuildKit does not resolve a local image ID in `FROM`; it passes `--pull=false`
and `--network=none`. The legacy builder is deprecated; if it is unavailable,
packaging fails instead of falling back to an unverified mutable tag. The job
smoke-tests the resulting image
in an isolated container on Docker's `none` network before
assigning the requested local image tag. It never pushes an image or creates
a Git tag or release. The image contains the OSM-derived search database under
ODbL-1.0; its notice carries OSM attribution and the license URL, and its
manifest retains the Geofabrik source URL, retrieval time, edition and source
checksum.

Release images record the public code repository in the
`org.mazowian.source_repository` label and the exact code commit in
`org.opencontainers.image.revision`. They deliberately omit
`org.opencontainers.image.source`: setting it to the public repository can
make new GHCR packages inherit that repository's access permissions. The
private release workflow must verify package visibility and access separately.

To serialize competing packagers using the same Docker daemon and output tag,
the job atomically creates a stopped container named
`geocoder-package-lock-<sha256-of-output-tag>` before checking the tag, building
and validating the image, and checking and assigning the tag again. A collision
fails visibly rather than waiting or deleting another job's lock. Only the
successfully created container ID is removed. If a
packager is interrupted, inspect that exact lock and confirm its owner has
stopped before manually removing it; the job never removes an unknown lock.
Other tools that write image tags without this protocol are not serialized.

PowerShell commands for preparing a local image from a clean, committed
revision (no service restart and no publication):

```powershell
$revision = (git rev-parse HEAD).Trim()
if ((git status --porcelain).Length -ne 0) { throw "Commit or stash changes first" }
$base = "mazowian-highschool-geocoder:runtime-$revision"
$bundle = "mazowian-highschool-geocoder:mazovia-$revision"
docker image inspect $base *> $null
if ($LASTEXITCODE -eq 0) { throw "Refusing to overwrite existing base image $base" }
docker build --file components\geocoder\Dockerfile --target serve `
  --build-arg "REVISION=$revision" --tag $base .
if ($LASTEXITCODE -ne 0) { throw "Runtime image build failed" }
$env:GEOCODER_REVISION = $revision
$env:GEOCODER_BASE_IMAGE = $base
$env:GEOCODER_BUNDLED_IMAGE = $bundle
docker compose --profile jobs build geocoder-package
if ($LASTEXITCODE -ne 0) { throw "Package job build failed" }
docker compose --profile jobs run --rm --no-deps geocoder-package
if ($LASTEXITCODE -ne 0) { throw "Index image packaging failed" }
Remove-Item Env:GEOCODER_REVISION, Env:GEOCODER_BASE_IMAGE, Env:GEOCODER_BUNDLED_IMAGE
```

The package job's only data mount is `transport-data:/data:ro`; it does not
start, stop, or reconfigure the running `geocoder` service. Keep the local
bundled image and its manifest together for later release coordination. Do not
run the versioned deployment/publishing procedure until the release owner
coordinates it.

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

### Bundled image verified locally (15 Dec 2026)

The read-only `mazowian-highschool-data` volume contained matching transport
and geocoder manifests for snapshot `8b31aa272d81457ab6582607942ef3aa`,
edition `261211`. The source PBF checksum was
`2d446c69d25af55e770c4d80ed83db162e0373bb94944c443bcba8bf23db991a`; the
173-file Photon index was 484,584,720 bytes with checksum
`564ebf51eebe33d8bd65cec61362beea78ed69eb30bfd28694eb4cd46d0cf450`.
A local-only bundled image passed the `/status` and `Warszawa` smoke checks.
No release or registry publication was performed.

## Implementation round

1. Done: pin Photon and the index, compose service, refresh job with
   manifest, health check and attribution.
2. Open: nginx proxy route with logging disabled, then frontend address
   search (see the frontend brief).
3. Done for part 1: local run, refresh and resource use are documented above.
4. Done: package a verified current index into a local image without writing
   to the transport volume; registry publication remains release-coordinated.

## Open points

- Country dump versus a smaller regional index: answered 13 Dec 2026, the
  owner chose a Mazovia-only index built from the Geofabrik snapshot used for
  the tiles (Nominatim import, then Photon export). The GraphHopper country
  dump is not used. Nominatim is a build-time tool only and is not run in
  production; document its resource needs and import time when implemented.
- Whether reverse geocoding is needed for map clicks.
