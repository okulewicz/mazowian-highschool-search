# Mazovian high school search

Live demo: [srednia-szansa.edu.pl](https://srednia-szansa.edu.pl/)

A local tool for choosing a secondary school in Warsaw and powiat
piaseczyński: filter classes by direction, class type and admission points,
compare any number of classes side by side and estimate the public-transport
commute from point A. Everything runs on your machine. See [architecture and
owner decisions](ARCHITECTURE.md).

☕ [Postaw mi kawę i wesprzyj rozwój projektu](https://buycoffee.to/okulewicz) |
[Buy me a coffee and support the project](https://buycoffee.to/okulewicz)

The repository contains code, not school data. Each operator builds the school
data locally from official sources whose reuse terms are not confirmed. They
are never committed or publicly redistributed without verifying those terms.

## Status

Implemented: the frontend (map, point-to-point routing, school chooser and
comparison tray), local IndexedDB persistence of selected classes, and `.xlsx`
export of the current comparison; tile generator, transport refresh, OTP graph
pipeline, self-hosted Photon geocoder, and source parsers and local publisher
for Warsaw (admission plan, minimum points) and powiat piaseczyński (Omikron
offer). Saving named comparison projects and JSON import/export are not
implemented; adapters for other powiaty exist but publish no data. Connectivity
from another LAN device has not been verified. This is not a production-ready
release.

## Getting started

Both paths start from a clean checkout and need only Git and Docker (Docker
Desktop or Docker Engine with Compose v2); no local Python or Node.js. Run the
commands from the repository root. They are written for PowerShell; the
`docker` lines also work in a POSIX shell, and the comments give the POSIX form
of the other lines.

```sh
git clone https://github.com/okulewicz/mazowian-highschool-search.git
cd mazowian-highschool-search
```

### A. Quick UI demo (synthetic data)

The school chooser with synthetic schools at <http://127.0.0.1:8090>, without
OTP, tiles or Photon. It is a separate compose project (`mazowian-demo`) with
its own volume and does not touch the full stack. Routing answers 503 and the
page labels the data as synthetic.

```powershell
docker compose -f docker-compose.demo.yml up -d --build frontend
docker compose -f docker-compose.demo.yml --profile jobs run --rm --build school-data-demo
```

Stop with `docker compose -f docker-compose.demo.yml down` (the volume stays).

### B. Full local build with real school data

The map, transit routing, address search and school data at
<http://127.0.0.1:8088>. Plan for about 20 GB of disk and 12 GB of memory for
Docker. Steps, in order (full commands in
[docs/full-local-build.md](docs/full-local-build.md)):

1. Choose transport feeds with `COMPOSE_FILE`.
2. `docker compose --profile jobs run --rm update` (transport data, tiles, OTP graph).
3. Build the Photon address index (`geocoder-index`).
4. Fetch and parse school sources (only with `--terms-confirmed`).
5. Publish school data locally (`school-data` job).
6. `docker compose up -d otp frontend`.

## Documentation

Details live in `docs/` and the architecture briefs; read them on demand.

| Topic | Document |
| --- | --- |
| Architecture, owner decisions | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Full local build steps | [docs/full-local-build.md](docs/full-local-build.md) |
| Release images with HTTPS | [docs/release-deployment.md](docs/release-deployment.md) |
| Deployment, geocoder, school data, tests | [docs/local-deployment.md](docs/local-deployment.md) |
| Source terms, attribution, snapshot status | [docs/data-licensing.md](docs/data-licensing.md) |
| OTP transfer costs and ranking | [docs/routing-calibration.md](docs/routing-calibration.md) |
| Components | `components/<name>/ARCHITECTURE.md` |
| Changes | [CHANGELOG.md](CHANGELOG.md) |
