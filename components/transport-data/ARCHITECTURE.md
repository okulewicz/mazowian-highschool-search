# Transport data refresh process

Status: local refresh, tile generation and scheduling implemented; regional
operation and rollback remain unverified. OSM-derived tiles and data may be
redistributed with ODbL attribution and share-alike. WTP's public-results
permission and conditions were reviewed on 15 Dec 2026; compliance by this
prototype remains unverified (issue #29). Polish Trains has separate
conditions and its PLK processing notification remains unsent (issue #30).
Read [the main architecture](../../ARCHITECTURE.md) first.

The owner approved local use of WTP Warsaw, WKD, and Polish Trains GTFS from
mkuran.pl, requested weekly map-data updates, and chose to exclude Polish
Trains from a separate public-use candidate. This does not establish
redistribution permission for other feeds or impose a `local-only` label on
them. Self-hosted map tiles are generated from the Geofabrik snapshot for the
frontend. The `docker-compose.wkd.yml` configuration uses only OSM and CC0
WKD data; the default configuration also includes the regional feeds below.
The separate `docker-compose.wtp.yml` adds WTP; `docker-compose.trains.yml`
adds Polish Trains. The existing active graph and shared data volume are not
replaced when preparing a no-Polish-Trains candidate.

The local candidate was built from the existing transport snapshot with only
`polish-trains` excluded, retaining `geofabrik-mazowieckie`, `wkd`, and
`warsaw`. Its graph manifest matches those source IDs and checksums; OTP 2.10
loaded it successfully and the graph health check verified its graph checksum.
The candidate is in an isolated Docker volume and is not served by a frontend
or scheduler. The cached WKD feed is expired, so retaining it does not provide
current WKD service.

## Responsibility and boundary

Maintain fresh GTFS bus/other public-transport schedules and OSM street data for
the agreed Mazovian coverage. This is a containerized batch process, not the
routing engine. It does not scrape school websites or build the OTP graph.

## Inputs and outputs

- Inputs: static GTFS URLs in `sources.json` from the Kuran index and the
  Geofabrik Mazowieckie OSM PBF URL. Refresh is an explicit Docker Compose job.
- Outputs: immutable snapshot directories containing GTFS ZIPs, OSM PBF data,
  and a versioned manifest consumed by `routing`.
- Manifest: source and final URLs, retrieval timestamps, checksums, file sizes,
  GTFS service-date bounds, license, attribution, and validation status. The
  manifest schema does not yet include Geofabrik's upstream data timestamp.
  The normal input list covers static
  schedules only; realtime endpoints are not downloaded.
- The process checks HTTPS redirect hosts, applies timeouts and limited retry,
  bounds download and archive expansion sizes, validates ZIP contents and the
  PBF header, and publishes a `current` symlink only after all sources validate.
  A failed or partial refresh retains the previous snapshot.

The intended local update command is:

```sh
docker compose -f docker-compose.yml -f docker-compose.wkd.yml --profile jobs build update
docker compose -f docker-compose.yml -f docker-compose.wkd.yml --profile jobs run --rm update
```

## Release bundle prototype

`release_bundle.py` provides a filesystem-only packaging and restore interface;
it has been exercised only with synthetic fixtures and is not connected to
release Compose or the private workflow. It never publishes an image.

```
python components/transport-data/release_bundle.py pack --data-root /data --policy /review/review.json --output /out/bundle.tar
python components/transport-data/release_bundle.py restore --bundle /bundle/bundle.tar --data-root /volume/releases/VERSION --expected-sha256 EXTERNAL_SHA256
```

`pack` prints the SHA-256 of the completed tar. `/data` must contain the
versioned current pointers for routing, transport, tiles, school-data and
geocoder, plus `boundaries/current` (administrative-boundaries). The tar contains the graph, build configurations and manifest,
transport manifest, tiles and manifest, school files and manifest, geocoder
manifest, the school-coverage outline `coverage.geojson` (restored as
`boundaries/versions/<id>` with a `boundaries/current` pointer; its source URL,
retrieval time and attribution are required), and a minimal generated attestation. It does not include the private
review, raw PBF, GTFS or Photon index. Tar entry ownership and timestamps are
normalized. The reviewer must ensure that the data and their metadata contain
no private projects or secrets; the packer cannot generally detect secrets in
arbitrary input files. It checks input files against transport checksums, graph
and tile checksums, source identity, the school schemas and references, and
the OSM checksum shared by graph, tiles and geocoder. It rejects Polish Trains.
Transport sources require known, nonblank license and attribution. The
geocoder manifest must retain its source URL and retrieval time, ODbL license
and attribution; matching the OSM checksum alone is insufficient.
Every school source must have a confirmed nonempty `license` and `attribution`
in its manifest details, and every school or class record must name a reviewed
source also declared by that document. Missing or unknown values fail closed;
the local publisher does not yet produce these approved release manifests.
The eventual frontend must display any attribution required by those sources;
the current school-source view does not yet display these fields.

The JSON review is a **human attestation, not automatic legal verification**.
Its `schema_version` is 1; `transport_manifest_sha256` and
`school_manifest_sha256` bind it to the exact manifest bytes; `graph_sha256`
and `graph_smoke_verified: true` attest the exact graph's smoke test, and
`catalog_excludes_private_data: true` attests that the catalog contains no
private project data. `sources` has exactly one object for each transport and
school source: `domain` (`transport` or `school`), `id`,
`redistribution: "confirmed"`, `conditions_met: true`, `reviewer`, HTTPS
`evidence_url`, timezone-aware `reviewed_at` and `expires_at`. The reviewer
must independently establish the permissions and satisfy every condition for
the intended release. An expired GTFS calendar additionally requires
`expired_service_accepted: true` for that source. For `warsaw`, the review
also requires `currentness_verified: true`, `processing_disclosed: true`, and
timezone-aware `information_created_at`, plus a nonempty `processing_notice`;
the time and notice must occur in the transport source's visible `attribution`.
An expired Warsaw feed is refused even if expiration was accepted. These are
attestations, not a check against the provider. A source's explicit unconfirmed
terms or `local-only` restriction cannot be overridden by the review. Keep
the full review private and do not put credentials in it.

After checking the complete private review, `pack` generates
`attestation.json` with exactly these fields: `schema_version` (integer 1),
`transport_manifest_sha256`, `school_manifest_sha256`, and `graph_sha256`
(lowercase SHA-256 strings), `validated_at` and `expires_at` (UTC ISO 8601
timestamps), and `expired_gtfs_accepted` (unique approved non-Warsaw GTFS source
IDs). The expiry is the earliest of all source-review expiries. No reviewer,
evidence URL, free-text notice or unrecognized review field is copied.
The attestation is the trusted packer's assertion that it verified the private
review, not a signature, evidence of reviewer identity, or independent proof
of rights. Release metadata must authenticate the archive digest separately.

`restore` requires the tar checksum from a separately verified release record,
not from inside the tar. It copies and checks the archive before reading it,
rejects unexpected, duplicate or non-regular entries, and revalidates the files,
attestation, dates and feed expiry on every invocation. It cannot independently
inspect the private review. It creates a missing parent directory and
atomically publishes a previously nonexistent path as a symlink to a staged
sibling directory. If that path already exists, it succeeds only when its
entire directory tree and symlinks match the freshly validated bundle. It
never replaces existing data. Concurrent initializers can publish only one
tree; a loser verifies the winner. An abrupt interruption can leave an
unpublished `.restore-*` directory; do not remove it until confirming no
initializer is using it. Retain the published directory and symlink together.
The volume needs room for the archive copy and extracted files on each run.
The initializer must be the only writer to this trusted volume while verifying;
consumers should mount it read-only. Expired reviews prevent restoration.

The planned initializer image is private and digest-pinned, with entrypoint
`["python3","/app/components/transport-data/release_bundle.py"]`, bundle
`/bundle/bundle.tar`, Python 3.12 and the existing
`/app/components/school-details/schema_check.py` and
`/app/components/school-data-format/schemas` files. Its command is
`restore --bundle /bundle/bundle.tar --data-root /volume/releases/VERSION --expected-sha256 EXTERNAL_SHA256`.
The separately verified release record supplies the image digest and external
tar digest; validate `VERSION` as one safe path component. The owner decided
that the release lock is submitted to the private release repository through a
workflow-created pull request and merged manually, never automatically
approved, merged, or written to master. The repository enables the Actions
create/approve PR setting, but default workflow permissions remain read-only.
The intended remote deployment is then only `docker compose up -d`. This image and
its Compose integration have not been built or published. Mounting the
versioned symlink and its sibling correctly is an integration requirement.

The separately pinned geocoder image must support `GEOCODER_EXPECTED_MANIFEST`
and read the restored `release-metadata/geocoder-manifest.json`; it then
compares that file with its own manifest before verifying its index. Existing
geocoder images without that option do not provide this release check.

Current school manifests have unconfirmed terms, so they cannot pass this
gate. The existing publisher does not yet produce approved school manifests.
Neither warning about expired WKD nor a review of a different source proves
WTP is current. No real dataset has been packed by this prototype.

Run the offline synthetic tests from the repository root:

```
docker run --rm --network none -v "${PWD}:/repo:ro" -w /repo/components/transport-data python:3.12-slim python -m unittest -v test_release_bundle
```

Snapshots are written to the `mazowian-highschool-data` Docker volume. The
update command also generates tiles and builds and activates a graph. Source
terms and attribution are recorded in the selected configuration; review the upstream
terms before use or redistribution. Feed service-date bounds are recorded;
the scheduler attempts weekly updates. A specific cached snapshot can be
selected for isolated local tests as described in the README.

The candidate registry retains separate static and realtime feeds, licenses,
source links and attribution requirements. WTP requires displaying all
entries in its `attributions.txt`; `refresh.py` can validate configured
required credits and preserves the complete file in the manifest. Polish
Trains identifies PKP PLK and Koleje Mazowieckie as separate rights sources;
the original index and GTFS compilation credit Mikołaj Kuranowski. Their
terms include further requirements beyond listing attribution and must be
reviewed before use or redistribution.

WTP reuse conditions (reviewed 15 Dec 2026): the user manually reviewed the
ZTM data-download terms page, whose §6 permits processing and public results
in external applications subject to the conditions in §5; §5 assigns
responsibility for processed information and requires current data. The ZTM
BIP additionally requires the source, information creation and acquisition
times, and processing to be disclosed. The mkuran.pl index requires exposing
every entry in `attributions.txt` and identifies ODbL for bus shapes. Its
current disclaimer says listed feeds should be current but are provided as-is
without warranty.

The active Warsaw snapshot was retrieved 13 Dec 2026, has `feed_version`
`2026-12-13 00:15:24`, and its service calendar ends 12 Jan 2027. The full
`attributions.txt` is preserved in the snapshot manifest's `feed_attributions`
and rendered by the frontend; the checked entries name ZTM, Mikołaj
Kuranowski, and OpenStreetMap contributors, including ODbL for bus shapes.
However, `feed_version` is not copied into the manifest or shown as a creation
time, no source modification time was recorded, and the WTP attribution does
not explicitly describe this application's processing. The feed appears
recent, but currentness is not established by its service dates alone. The
cached WKD feed's service calendar ended 12 Dec 2026 and is expired. Do not
claim that the public-use conditions are met; issue #29 remains open.
The WTP-enabled source configurations now include the ZTM terms URL and an
explicit processing/results statement in their attribution for a future
refresh. The existing shared snapshot was not refreshed or modified, so its
manifest and the isolated candidate still have the earlier metadata.

Feed status (checked 13 Dec 2026): `mkuran.pl/gtfs/wkd.zip` was last modified
12 Dec 2026 and its calendar ends on 12 Dec 2026, so WKD trips cannot be
routed after that date. WKD announced a timetable for 1 Jan–27 Jun 2027 on
11 Dec 2026, but the semi-manually prepared mkuran feed does not yet include
it; do not generate a replacement feed from the PDF schedules. The weekly
update picks up a newer approved feed when published. WTP and Polish Trains
were valid until 11 Jan 2027.

PKP PLK's reuse terms (<https://bip.plk-sa.pl/ponowne-wykorzystywanie>), where
no separate terms apply, require citing the exact source, creation time and
acquisition time, and informing PKP PLK about the processing. No notification
has been sent; sending it is an owner decision (see the open-questions table).
The owner's clarification of 15 Dec 2026 distinguishes this unmet condition
from an outright prohibition. Do not publicly deploy the current graph,
which contains Polish Trains, before the applicable conditions are met (#30).
Other sources' unverified terms remain unconfirmed.

`candidate_refresh.py` is an isolated optional importer: it requires explicit
registry approval, writes under `candidate-feeds`, and is not invoked by the
normal update or scheduler. It records realtime freshness and attribution but
does not feed OTP or the frontend. Its freshness label is evaluated at
retrieval; any later consumer must recompute freshness from the timestamp and
threshold. The command prints a warning to stderr for stale or unknown-freshness
feeds; it still publishes the snapshot and exits 0.

## Regional feeds (owner decision, 14 Dec 2026)

The owner approved using these official static feeds as they are, with honest
attribution shown in the app (issues #104-#106, #108). They are registered in
`sources.json` (default and weekly update) and `sources-local-full.json`; each
entry carries `license`, `attribution`, `terms_url` and an `approval_note`
citing the decision. Radom sets `require_last_modified`: refresh fails rather than publish without the server's `Last-Modified` header, since its regulamin requires disclosing the last update. The manifest copies them, plus the server's
`Last-Modified` header as `source_last_modified`, and the frontend lists them
under the schedule sources. Realtime endpoints exist but nothing consumes them,
so they are not registered. The regional entries are `optional`: if one fails to download or validate (or Radom lacks `Last-Modified`), refresh logs a warning and publishes the snapshot without it, so WKD/WTP/PKP updates continue; the other entries stay required and a failure keeps the previous snapshot.

| Feed | URL | Terms found | Calendar (14 Dec 2026) |
|---|---|---|---|
| `radom-mzdik` | `https://mzdik.pl/GTFS/GTFS.zip` (redirects to `www.mzdik.pl`; stable URL named in the regulamin) | Regulamin (annex 1 to order no. 9//DP/2026 of 23 Jul 2026), an image-only PDF read with OCR (tesseract `pol`): reuse for own or external services and apps is open; conditions: inform about the **source**, the **last update** and the **processing** of the data (§4.2); keep presented data current (§4.4); responsibility for processing errors lies with the re-user (§4.6); MZDiK may block access or withdraw the data (§5.5-5.6). No attribution wording, redistribution ban or fee. | 2026-11-27 … 2026-12-31 |
| `siedlce-mpk` | `https://ftp.mpk.siedlce.pl/GTFS-ST/GTFS.zip` | None published (ODT licence "-"; nothing on mpk.siedlce.pl). Used on the owner's decision; the notice says so. | 2026-12-07 … 2026-12-31 |
| `grodzisk-gpa` | `https://api.odt.org.pl/feed/55/google_transit.zip` (ODT copy) | None published (ODT licence "-"); `feed_info` publisher is kiedyPrzyjedzie.pl, not the operator. Used on the owner's decision; the notice names GPA, ODT and the publisher. | 2026-12-13 … 2027-12-31 |

The Radom and Siedlce calendars end on 31 Dec 2026; an expired feed is kept
with a warning and the UI shows `service_valid_to`. Siedlce relies mainly on
`calendar_dates.txt`, which `refresh.py` already reads for validity.

Not added: the unofficial Żyrardów feed (#107). It is maintained by a private
person, its CC0 licence was granted by the repackager rather than the operator,
no operator terms exist, and there is no official feed; the owner conditioned
it on acceptability and it is low priority, so it is skipped.

## Map-tile generation

The tile schema (layers `place`, `transportation`, `waterway`, `water`,
`landuse`, `building` and `poi`) is defined in `tiles/process.lua` and
`tiles/config.json`; the frontend brief documents how `poi` is consumed.
`transportation.class` is limited to the road/path classes used by the
frontend. It carries optional `name`, `service`, `oneway`, `bridge`, `tunnel`,
`layer` and `lanes` attributes; per-class minimum zooms keep smaller roads and
paths out of small-scale tiles. The frontend styles bridges and tunnels by
their ordinary road class, without feature-specific casing or dashes; it uses
one-way arrows when the source attribute is present. Bridge and tunnel
attributes remain available to other consumers.

The tile generator uses a checksum-verified local OSM snapshot and a pinned
Tilemaker image without network access. It produces PMTiles v3 with Mapbox
Vector Tiles for zooms 5–14, which the frontend overzooms beyond zoom 14;
Tilemaker's `settings.basezoom` must be at least
`settings.maxzoom`. Generating zoom 15–16 tiles directly increases build time,
memory use, archive size and client decoding cost compared with overzooming zoom-14 tiles. The
versioned manifest records source and input checksums, renderer and
configuration identity, attribution and output checksum. A matching existing
version is checked before reuse; generation failure leaves the previous
current pointer intact.

## Approved OSM source

Use the official Geofabrik [Mazowieckie extract page](https://download.geofabrik.de/europe/poland/mazowieckie.html)
and its [latest PBF](https://download.geofabrik.de/europe/poland/mazowieckie-latest.osm.pbf).
Coverage is Geofabrik's Mazowieckie regional extract; do not imply that it
includes neighboring regions or all cross-border travel.

Record the page URL and the direct PBF URL in each OSM manifest entry, along
with retrieval time (UTC), upstream data timestamp reported by Geofabrik (when
available), SHA-256, downloaded byte size, coverage, and schema version. The
upstream timestamp and size change over time and must be captured on refresh,
not checked in as fixed values. Treat the extract as OpenStreetMap data under
[ODbL 1.0](https://www.openstreetmap.org/copyright). Preserve credit to
OpenStreetMap contributors and Geofabrik's processing attribution (the
Geofabrik download server identifies data as processed by Geofabrik GmbH and
created by OpenStreetMap contributors). The owner accepted ODbL share-alike
(13 Dec 2026), so OSM-derived tiles and data may be redistributed externally,
provided ODbL attribution/notice stay visible and Geofabrik's applicable
attribution terms are satisfied. This does not cover GTFS provider terms.

Stream downloads to a size-limited temporary file with bounded timeouts and
retries. Validate the response, PBF readability, and checksum before placing
it in a new immutable snapshot. Publish by atomic rename/pointer update only
after every required input validates; on any failure, remove staging data and
leave the current snapshot unchanged. Keep PBFs and snapshot/build artifacts
out of version control.

## Coverage hull (issue #180)

For every GTFS source the manifest also records `coverage_hull`: the closed
convex-hull ring (`[lon, lat]`, 5 decimals) of the valid `stops.txt` points, or
`null` for fewer than three non-collinear stops. The frontend draws the
`warsaw` (WTP) source's hull as a thin dashed line; it is an approximation of
the served area, not an official boundary.

A snapshot refreshed before this field existed is completed in place with
`python backfill_coverage.py` (`SNAPSHOT_ROOT` defaults to `/data/transport`). It verifies each
GTFS archive against the manifest SHA-256, adds only the missing `coverage_hull` and keeps the
snapshot ID, so graphs and geocoder indexes stay valid. Only `manifest.json` changes, so a release
review or attestation binding its SHA-256 must be renewed before packing.

## Implementation round

1. Confirm coverage, permitted use/redistribution, and refresh cadence with owner.
2. Extend manifest/source validation to record Geofabrik's upstream timestamp
   and declared coverage, and add fixture checks for redirects, corrupt or
   oversized archives, invalid service dates, and partial refreshes.
3. Add source-specific freshness reporting and retention policy after owner
   decisions.

## Acceptance checks

Use tiny synthetic/local fixtures for successful refresh, unchanged sources,
timeouts, corrupt archives, unsafe paths/URLs, expired feeds (kept with a
warning; the UI warns from `service_valid_to`), and partial
failure. Verify atomic publication and last-known-good retention. The
orchestrator must build and smoke-test the new graph before restarting OTP.
