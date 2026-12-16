# OpenTripPlanner routing process

Status: local OTP 2.10 graph build, smoke-test, activation, and serving process
implemented. Walking and a WKD trip have been exercised on a local
Mazowieckie/WKD graph; other regional modes remain unverified.
Read [the main architecture](../../ARCHITECTURE.md) first.

The existing local deployment supports the frontend's point-to-point map with
the Warsaw, WKD, and Polish Trains schedules. A separate candidate was built
from the existing snapshot by excluding only `polish-trains`, retaining OSM,
WKD, and Warsaw/WTP. Its input IDs and graph checksum were verified, and OTP
2.10 passed its GraphQL readiness check. Keep that graph and its data in
isolated resources; do not replace the active local graph or attach the
candidate to the frontend, scheduler, or public network. WTP's public-results
permission is conditional, and the current data do not establish that its
freshness and disclosure requirements are met (issue #29).

Expose OTP only to the frontend within Docker; the frontend is the LAN entry
point. School destinations are a later milestone.

The current active graph still contains Polish Trains; PKP PLK's required
processing notification has not been sent. Do not deploy that graph publicly
before the applicable conditions are met (issue #30); no notification may be
sent without the owner's explicit authorization. Excluding Polish Trains from
a separate graph does not itself establish permission for the remaining feeds.

## Responsibility and boundary

Run OpenTripPlanner **v2.10** using the downloader's GTFS and OSM snapshots.
For Kuranowski feeds, graph builds disable `gtfsDefaults.blockBasedInterlining`:
these feeds' block IDs must not be used to infer stay-seated transfers.
Graph construction and serving are separate invocations of this component.
The frontend uses this component for travel estimates; it does not store user
projects. Do not introduce a second engine without owner approval.

The frontend requests five minutes of transfer slack and 120 additional
generalized-cost seconds per ordinary transfer. With OTP defaults the
separate walking board cost is 600 per boarding; configured or constrained
transfer behavior may differ. For school estimates, the frontend requests an
arrival deadline and reranks returned transit itineraries by adding any time
between itinerary end and the requested arrival to generalized cost.
See the README for synthetic-model and early-boarding limitations.

## Inputs and outputs

- Build inputs: a transport snapshot in the named Docker volume with a valid
  manifest and checksummed GTFS/OSM files. The updater runs the build inside
  the pinned OTP container. The synthetic integration fixture limits graph
  building to two CPUs; the regional update keeps its six-CPU default.
- Build output: a versioned graph associated with the exact input checksums,
  OTP image digest, and recorded invocation/configuration checksum. The graph
  is smoke-tested against the v2.10 GTFS GraphQL endpoint before atomically
  updating the volume's `routing/active` pointer. The frontend exposes the
  active `graph-manifest.json` read-only and uses its graph checksum and matching
  transport snapshot to invalidate browser-local school route estimates.
  The experimental [release bundle](../transport-data/ARCHITECTURE.md#release-bundle-prototype)
  restores only the graph, build configurations and manifest; its review must
  attest a smoke test of that exact graph. It does not publish or start OTP.
- Retained OTP build caches are performance aids, not graph artifacts. Keep them
  separate from published graphs and associate them with the exact OTP version,
  build-configuration checksum, and input checksums from the manifest. The
  current build command does not use them; `tests/integration/otp_reuse.py`
  verifies the reuse mechanics (see below).
- Query inputs: origin/destination coordinates, departure or arrival time,
  timezone, and supported mode/accessibility preferences.
- Query outputs: duration, legs/modes, transfers, geometry, and clear no-route
  or unavailable-data states. Document the concrete v2.10 API for the frontend.

## Implementation round

1. Verify [versioned OTP documentation](https://docs.opentripplanner.org/en/v2.10.0/)
   and pin an available v2.10 release/image and digest; do not use `latest`.
2. Prove walking, bike, transit, and mixed-mode support with a small graph.
   Explicitly verify car-only versus car/transit support. Escalate unsupported
   product requirements to the owner rather than treating them as implemented.
3. The Compose update job verifies source checksums, builds in a temporary
   directory, smoke-tests, and activates only on success. OTP serves the
   active graph on the internal Docker network.
4. The GTFS GraphQL endpoint is `/otp/gtfs/v1`. The build smoke query only
   proves endpoint readiness; a separate fixture exercises a walking route.

The pinned image is
`opentripplanner/opentripplanner:2.10.0@sha256:8d54e5c589186707ee365417f2202dc878c451fa3001b8edff07019531100933`.
The smoke check is not a claim that car-only, park-and-ride, or other mixed
modes are verified. The frontend proxies routing and disables Nginx access
logs; do not enable request-body/debug logging or expose the OTP endpoint
publicly. The frontend image's routing queue forwards at most ten simultaneous
requests to OTP per frontend container, with up to 256 waiting; its per-client
proxy limit is 10 requests/s. Server-side query bounds beyond the proxy's 16 KB
body limit are not implemented. This does not yet replace the exposed GraphQL
proxy with a restricted route-specific API.

## Health check

`python -m routing.health --max-age-days N` (in the update image, from `/app`;
`--routing-root` defaults to `/data/routing`) inspects the active graph without
changing it and exits with a distinct code and JSON status:

| Status | Exit | Meaning |
| --- | --- | --- |
| `ok` | 0 | Manifest complete and `graph.obj` matches `graph_sha256`; graph is younger than the limit. |
| `missing` | 2 | No `routing/active` pointer has been published. |
| `stale` | 3 | The graph is valid but older than the limit (measured from `built_at`). |
| `invalid` | 4 | Dangling pointer, unreadable/incomplete manifest, naive timestamp or checksum mismatch. |

The command prints one JSON object, so a missing graph is a clear status rather
than a stack trace. The maximum acceptable staleness is an open owner question, so the limit is a
required argument without a default. The check covers the routing graph only,
not the transport snapshot, tiles or a running OTP process.

## Verified behavior and frontend query contract

The frontend sends GraphQL `planConnection` queries to `/otp/gtfs/v1` through
its Nginx proxy (POST only; the query is built in `components/frontend/src/route.ts`):
`origin`/`destination` WGS84 coordinates, `dateTime.latestArrival` as an
RFC 3339 timestamp with `Z` or an offset, `modes.direct` of `WALK` or
`BICYCLE` (`directOnly` for those modes; transit searches use `[WALK]` access),
and a transfer cost of 120 with `PT5M` slack. Results use
`edges[].node.{start,end,generalizedCost,legs}`; `start`/`end` are returned in
the service-day offset. Car modes are not used or verified.

`tests/integration/run.py` verifies against the pinned OTP and the synthetic
two-feed graph (offline):

- a request with an unknown mode (`HOVERCRAFT`) is rejected with a GraphQL
  validation error naming the mode and no `data`; coordinates outside the valid
  range (latitude 95) yield an error naming the latitude, not a route;
- a destination outside the graph yields `edges: []` without errors (the
  frontend shows no route);
- walking, bicycle (`direct: [BICYCLE]`), rail and bus itineraries are returned
  for the fixture; car-only routing exists in OTP but is not used or claimed;
- a daily 08:00 Europe/Warsaw trip is returned at `+01:00` in winter and
  `+02:00` in summer for UTC and offset inputs;
- OTP's log contains no request coordinates (only a startup line naming the
  graph centre);
- the graph health check reports `ok` for a fresh graph and `stale` for an
  old one;
- with OTP stopped, the proxy answers 502/504, and the Playwright suite checks
  that the frontend reports an unavailable routing service.

Realtime is not consumed: OTP is built without realtime updaters, and the
optional candidate importer (see transport-data) is separate from OTP, so stale
or unmatched realtime data cannot invalidate the static schedule. The importer
records freshness and prints a warning (not an error) for stale or unknown
feeds; this is covered by its offline tests. Behavior of a realtime-enabled OTP
is therefore not verified.

## OTP v2.10 graph-build reuse

The [OTP v2.10 build documentation](https://docs.opentripplanner.org/en/v2.10.0/BuildConfiguration/)
documents two opt-in caches for expensive tasks: elevation profiles and
visibility graphs. They skip matching sub-computations on later builds, but do
not cache the OSM import or resulting street graph. They are disabled by default.

OTP also supports coarse whole-street-graph reuse: `--buildStreet` builds and
writes `streetGraph.obj` from OSM/DEM, and `--loadStreet` loads that artifact
while building transit data on top. This avoids repeating OSM/DEM street
construction for a GTFS-only rebuild, but is not partitioned or automatically
invalidated by OTP. It is the supported reuse strategy for an unchanged
street-network input; it is not incremental OSM graph building.

Keep `streetGraph.obj` and cache files separate from the published graph, and
associate each with a sidecar recording the exact OTP version, street-build
configuration checksum, OSM checksum, and DEM checksum (where used). Before
`--loadStreet`, require all those fingerprints to match; OTP does not enforce
them. Rebuild the street graph if OSM, DEM, relevant configuration, or OTP
version changes. A GTFS-only change can load the matching street graph, but
still requires building and validating a new complete graph. Bind each
published graph to the exact checksums of all its inputs.

For the task caches, use only the controls documented for the pinned OTP v2.10
release and retain cache metadata with OTP version, build-configuration
checksum, and exact inputs used. OTP's versioned cache format handles internal
serialization changes. Elevation entries are keyed by edge geometry and
visibility entries by OSM entity IDs and polygon coordinates, so changed
features miss while compatible unchanged entries may be reused. A replacement
DEM requires invalidating the elevation cache because its sampled values are
not represented by edge geometry. OTP prunes removed entries and does not
require manual invalidation of the visibility cache.

The current build command does not use a retained street graph or task caches.

### Reuse experiment (issue #4)

`tests/integration/otp_reuse.py` is repeatable and offline: it uses the pinned
image, `--network none`, and a tiny synthetic OSM (street plus one pedestrian
area) and GTFS fixture. It runs in the synthetic integration run
(`bash tests/integration/run.sh` or `.\tests\integration\run.ps1`, which
execute it after `run.py`). With Docker and the pinned image, it also runs
directly: `python3 tests/integration/otp_reuse.py`. It implements the
fingerprint sidecar above (OTP image, street-relevant build config, OSM
checksum; `gtfsDefaults` and `transitFeeds` are treated as transit-only) and
asserts, from OTP's own log and the artifacts:

| Change | Result |
| --- | --- |
| First build | `--buildStreet` parses OSM and writes `streetGraph.obj`; `--loadStreet` then adds transit without any OSM parsing, and the graph passes the GraphQL smoke test. |
| Identical inputs | Sidecar matches, `--buildStreet` is skipped, `streetGraph.obj` is byte-identical. |
| GTFS-only or `gtfsDefaults` change | Street graph reused; the full graph differs. |
| OSM change or street-relevant config change | Fingerprint mismatch forces `--buildStreet`; the street graph differs. |
| Stale street graph with changed OSM | OTP's `--loadStreet` succeeds silently with the old street graph, so the sidecar check is necessary. |
| Visibility cache (`areaVisibility: true`, `cache.tasks: ["visibility"]`) | The cache file is written on a cold build; a rebuild with identical OSM logs `Loading VISIBILITY cache` and leaves the file byte-identical; a changed area replaces its content. |

Findings and limits:

- A separate OSM street-graph artifact is supported, but only as the coarse
  `streetGraph.obj` reuse; there is no incremental OSM import and OTP does not
  validate the artifact against its inputs.
- The visibility cache has an effect only when `areaVisibility` is enabled; OTP
  2.10 skips visibility-graph construction otherwise. OTP logs whether the cache
  file was loaded, not per-entry hits, so per-area hits were not observed.
- Fixture timings (about 0.8-1.0 s for `--buildStreet`, about 1 s for
  `--loadStreet`, mostly JVM start-up) are too small to measure speed-ups; the
  evidence is the skipped step and the log. Regional savings are unmeasured.
- Elevation caching is not exercised (no DEM fixture), and the production build
  does not yet use any of this. Wiring reuse into `build_graph.py` is a
  separate task.

## Acceptance checks

Test a small permitted fixture graph, unsupported modes, no-route results,
invalid coordinates, service-date/timezone boundaries, unavailable graphs, and
failed rebuilds. Measure click-to-route latency against the owner's agreed
budget. The synthetic experiment above confirms street-graph reuse and
invalidation in OTP 2.10; the production build does not use them yet.
Real regional graph builds belong outside routine pull-request CI.
