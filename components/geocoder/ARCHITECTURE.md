# Self-hosted geocoder (Photon)

Status: planned (issue #24); not implemented. The owner decided on
13 Dec 2026 that a self-hosted Photon geocoder is part of the plan.
Read [the main architecture](../../ARCHITECTURE.md) first.

## Responsibility and boundary

Turn a typed address or place name into coordinates (and the reverse, if the
frontend needs it) for the user's home location, without sending the text to a
third party. It serves the frontend only; it does not geocode school addresses
(that is `school-discovery`, which has its own approved geocoding
configuration) and holds no user data.

## Inputs and outputs

- Input: a Photon search index limited to the supported region, built from
  OSM-derived (ODbL) data. Candidate source: the country extracts published by
  GraphHopper (`photon-db-pl-latest.tar.bz2`, about 3 GB, July 2025 at the time
  of writing). It is a country dump, so it is larger than the Mazovian tiles;
  confirm the licence notice shipped with the dump and whether a smaller
  regional index can be built from the Geofabrik snapshot at implementation.
- Output: the Photon HTTP search API (GeoJSON), reachable only on the compose
  network and through the frontend's same-origin proxy.
- The Photon release and the dump must be version-compatible. Pin the Photon
  version (latest release checked: 1.3.0), the dump file and its checksum.
  Record source, retrieval time, edition and ODbL attribution in a manifest.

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

## Implementation round

1. Pin Photon and the index, add a compose service and a refresh job with the
   manifest, health check and attribution.
2. Add the nginx proxy route with logging disabled, then frontend address
   search (see the frontend brief).
3. Document a local run, the refresh, and verified resource use.

## Open points

- Country dump versus a smaller regional index: asked in the open-questions
  table (recommendation: the ready Poland dump first); do not start the
  index work until the owner answers.
- Whether reverse geocoding is needed for map clicks.
