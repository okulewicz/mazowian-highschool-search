# Full local build with real school data

Moved from the README. Back to [README](../README.md).

The map, transit routing, address search and the Warsaw and powiat
piaseczyński school data at <http://127.0.0.1:8088>. The first run downloads
the Geofabrik Mazowieckie extract and GTFS feeds and takes a long time. Plan
for roughly 20 GB of free disk space and about 12 GB of memory for Docker (OTP
is limited to 8 GB; the Photon index build peaks at about 6 GB).

1. **Choose transport feeds.** Select the compose files once per shell; the
   following steps use plain `docker compose`:

   ```powershell
   $env:COMPOSE_FILE = "docker-compose.yml;docker-compose.wtp.yml"   # POSIX: export COMPOSE_FILE=docker-compose.yml:docker-compose.wtp.yml
   ```

   | Compose files | GTFS feeds (with Mazowieckie OSM) |
   | --- | --- |
   | `docker-compose.yml` (default) | WKD, Radom, Siedlce, Grodzisk Maz. |
   | `docker-compose.yml` + `docker-compose.wkd.yml` | WKD only |
   | `docker-compose.yml` + `docker-compose.wtp.yml` | WKD and WTP Warsaw |
   | `docker-compose.yml` + `docker-compose.trains.yml` | the default feeds, WTP Warsaw and Polish Trains |

   The route date is derived from WTP, so all route calculations (including
   cycling) require a configuration containing that feed, such as the WTP or
   Polish Trains overlay. Without WTP, the frontend reports that no date is
   available and sends no routing requests. WTP and Polish Trains have
   separate source terms; WTP permits public results subject to conditions,
   which this prototype has not fully demonstrated. Read
   [Local Docker deployment](local-deployment.md) before using them.

2. **Transport data, tiles and OTP graph.** The update job downloads into the
   `mazowian-highschool-data` volume and builds PMTiles and the graph; a failed
   refresh keeps the previous usable artifacts.

   ```sh
   APP_VERSION=$(git describe --tags --long --dirty) docker compose --profile jobs build update frontend
   docker compose --profile jobs run --rm update
   ```

3. **Photon address index** from the snapshot of step 2. Step 5 uses it to
   geocode Warsaw schools; without it they have no coordinates or commutes.
   This uses the development `:local` tag; for a versioned deployment use the
   [geocoder commands](../components/geocoder/ARCHITECTURE.md) instead.

   ```sh
   docker compose --profile jobs build geocoder geocoder-index
   docker compose --profile jobs run --rm geocoder-index
   docker compose up -d --wait geocoder
   ```

4. **Fetch and parse the school sources.** The fetchers download nothing
   without `--terms-confirmed`; pass it only after accepting the sources' terms
   for your own local use.
   Each runs once in an ordinary Chromium: the Warsaw admission plan page and
   minimum-points article, and one Omikron session that opens each school with
   pauses. A 403, CAPTCHA or changed layout stops the run and is never worked
   around; do not retry in a loop. Keep the files outside the repository and
   never commit them:

   ```powershell
   $d = "$env:TEMP\school-sources"; New-Item -ItemType Directory -Force "$d\raw", "$d\input\offers" | Out-Null   # POSIX: d=/tmp/school-sources; mkdir -p "$d/raw" "$d/input/offers"
   docker run --rm -v "${PWD}:/r:ro" -v "${d}:/out" -w /r mcr.microsoft.com/playwright/python:v1.49.0-noble bash -c "pip install -q -r components/school-details/requirements-fetch.txt && python components/school-details/fetch_warsaw_files.py --terms-confirmed /out/raw/plan.xlsx && python components/school-details/fetch_warsaw_files.py --terms-confirmed --points /out/raw/points.pdf && python components/school-details/fetch_omikron_files.py --terms-confirmed --offer-api powiat-piaseczynski /out/raw/piaseczno"
   docker run --rm -v "${PWD}:/r:ro" -v "${d}:/out" -w /r python:3.12-slim bash -c "pip install -q -r components/school-details/requirements.txt && python components/school-details/warsaw_plan.py /out/raw/plan.xlsx /out/input/plan.json && python components/school-details/warsaw_thresholds.py /out/raw/points.pdf /out/input/points.json && python components/school-details/omikron_offer.py api powiat-piaseczynski /out/raw/piaseczno 2026/2027 /out/input/offers/omikron-powiat-piaseczynski.json"
   ```

   The Warsaw files each get a `.meta.json` sidecar and the Omikron directory
   one `offer.meta.json` (for `search.json` and all `school-<id>.json`); they
   record the source URL (the exact downloaded file for Warsaw; the offer
   page for Omikron) and retrieval time, which the parsers carry into the data,
   so keep them with the files. Each parser prints
   its row count and the number of `unparsed` rows; review any unparsed rows
   before publishing. The Omikron data do not state the admission cycle, so
   `2026/2027` is your choice and is recorded in the output. Details:
   [school-details brief](../components/school-details/ARCHITECTURE.md).

   **Optional: official Piaseczno thresholds (reuse terms unconfirmed).** Save the
   [county XLS](https://piaseczno.pl/wp-content/uploads/2025/02/Punkty-zakwalifikowanych-rekrutacja-zasadnicza-2024-4.xls)
   and [Technikum Nr 1 HTML](https://t1piaseczno.edupage.org/a/zasady-rekrutacji?eqa=dGV4dD10ZXh0L3RleHQxNCZzdWJwYWdlPTEmc2tnZHllYXI9MjAyNg%3D%3D)
   under `$d\raw` as `piaseczno.xls` and `piaseczno.html`, respectively. Keep the
   original public URLs and use the actual UTC retrieval times for each file.
   The job merges the outputs into the offer in step 5, or into the currently
   published real catalog if `thresholds` is the only input directory.

   ```powershell
   $xlsRetrieved = (Get-Item "$d\raw\piaseczno.xls").LastWriteTimeUtc.ToString("yyyy-MM-ddTHH:mm:ssZ")
   $htmlRetrieved = (Get-Item "$d\raw\piaseczno.html").LastWriteTimeUtc.ToString("yyyy-MM-ddTHH:mm:ssZ")
   New-Item -ItemType Directory -Force "$d\input\thresholds" | Out-Null
   docker run --rm -v "${PWD}:/r:ro" -v "${d}:/out" -w /r python:3.12-slim sh -ec "pip install -q -r components/school-details/requirements.txt; python components/school-details/piaseczno_thresholds.py county /out/raw/piaseczno.xls /out/input/thresholds/piaseczno-county.json --retrieved-at $xlsRetrieved; python components/school-details/piaseczno_thresholds.py school /out/raw/piaseczno.html /out/input/thresholds/piaseczno-school.json --retrieved-at $htmlRetrieved"
   ```

   Use the timestamps above for freshly saved downloads; for copied files use
   the original retrieval times instead. Do not retry a blocked source.

5. **Publish the school data locally.**

   ```powershell
   $env:SCHOOL_DATA_INPUT_DIR = "$d\input"   # POSIX: export SCHOOL_DATA_INPUT_DIR="$d/input"
   docker compose --profile jobs build school-data
   docker compose --profile jobs run --rm --no-deps school-data
   ```

   The job builds `schools.json` and `classes.json`, adds coordinates from the
   running Photon (powiat piaseczyński schools have coordinates from the
   source), validates them against the schemas and switches
   `school-data/current` atomically, keeping the previous version. The manifest
   records unknown distribution as `null`; this is not permission for public
   use. `--no-deps` leaves the running
   geocoder unchanged. A re-run keeps school IDs and coordinates of the current
   version.

6. **Start the application and open it.**

   ```sh
   docker compose up -d otp frontend
   ```

   Open <http://127.0.0.1:8088>. OTP needs a short while to load the graph.
   Set point A on the map or by address, filter the classes, add profiles to
   the tray and choose "Pokaż na mapie i policz dojazd". "Źródła danych" lists
   each source with its retrieval date.

   The current Polish Trains graph must not be deployed publicly: PKP PLK's
   processing notification has not been sent ([issue #30](https://github.com/okulewicz/mazowian-highschool-search/issues/30)).
   Sending it requires the owner's separate authorization.

The commands are reproducible, but the data are only as current as the source
files: the city and powiat pages change during the admission cycle, so a later
fetch can give different classes or points. Next steps, each documented below:
[graph health and schedule validity](local-deployment.md), LAN access via
`FRONTEND_BIND_ADDRESS`, the optional weekly refresh (then rebuild the Photon
index, see [geocoder](local-deployment.md#self-hosted-address-search-geocoder)), and
[synthetic tests](local-deployment.md#tests-and-cached-snapshots) that need no regional data.
`docker compose down` stops the stack; data stay in the volume.
