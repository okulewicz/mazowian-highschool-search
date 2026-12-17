# Release images with HTTPS

Moved from the README. Back to [README](../README.md).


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
[data bundle interface](../components/transport-data/ARCHITECTURE.md#release-bundle-prototype)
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

