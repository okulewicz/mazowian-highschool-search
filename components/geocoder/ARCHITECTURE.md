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

- Input: a Photon search index limited to Mazovia, built by the owner's
  decision from the same Geofabrik OSM snapshot as the tiles (ODbL), via a
  Nominatim import and Photon's export/import. Record the snapshot identity in
  the manifest so tiles, graph and geocoder editions can be compared.
- Output: the Photon HTTP search API (GeoJSON), reachable only on the compose
  network and through the frontend's same-origin proxy.
- The Photon release and the index format must be compatible. Pin the Photon
  version (latest release checked: 1.3.0), the Nominatim image and the source
  snapshot checksum.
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

- Country dump versus a smaller regional index: answered 13 Dec 2026, the
  owner chose a Mazovia-only index built from the Geofabrik snapshot used for
  the tiles (Nominatim import, then Photon export). The GraphHopper country
  dump is not used. Nominatim is a build-time tool only and is not run in
  production; document its resource needs and import time when implemented.
- Whether reverse geocoding is needed for map clicks.
