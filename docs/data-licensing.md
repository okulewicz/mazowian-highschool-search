# Data licensing, attribution and snapshot status

Read before touching transport sources, scrapers, attribution or publishing data. Moved from the README.

Docker Desktop / Docker Compose v2 are required. The update job downloads
Geofabrik Mazowieckie and the configured static GTFS feeds, generates tiles
and builds a graph. It needs substantial disk space and memory.

The default configuration (`sources.json`) uses Mazowieckie OSM, CC0 WKD
schedules and the official regional feeds of Radom (MZDiK), Siedlce (MPK) and
Grodzisk Maz. (GPA); the owner approved them on 14 Dec 2026 with attribution
shown in the app. Radom's regulamin requires disclosing the source, the last
update and the processing of the data; Siedlce and GPA publish no terms, and
their notices say so. The unofficial Żyrardów feed is not used. See the
[transport-data brief](../components/transport-data/ARCHITECTURE.md). The
`docker-compose.wkd.yml` overlay keeps WKD only.
Optional local configurations add WTP Warsaw and Polish Trains. The ZTM terms
page was manually reviewed on 15 Dec 2026: §6 permits publishing processed
results in external applications subject to §5's currentness and responsibility
conditions. The ZTM BIP also requires disclosing the source, information
creation and acquisition times, and processing. The
[source index](https://mkuran.pl/gtfs/) requires displaying every Warsaw
`attributions.txt` entry and identifies ODbL for bus shapes.

The active Warsaw snapshot was retrieved on 13 Dec 2026, has feed version
`2026-12-13 00:15:24`, and covers service through 12 Jan 2027. Its complete
`attributions.txt` is preserved in the manifest and displayed by the
interface. However, the manifest and interface do not expose that feed version
as an information-creation time or explicitly describe processing; no
source-modification time was recorded. The upstream index says listed feeds
should be current but provides them as-is without warranty. WKD's cached
calendar ended on 12 Dec 2026. A separate local graph was built from the
existing snapshot with only Polish Trains removed, retaining WKD, WTP/Warsaw,
and OSM; it is isolated and is not served by the frontend. The active graph
still contains Polish Trains. Neither graph is ready for public deployment:
WTP's conditions are not all established, and regional GTFS and school-source
terms remain separate open questions. The WTP source configurations now add
the ZTM terms URL and a processing/results statement for the next explicit
refresh; neither the active snapshot nor the candidate snapshot was refreshed
or modified.


With the WTP overlay (`docker-compose.wtp.yml`, WKD and WTP),
the WTP feed's complete `attributions.txt` is required and displayed;
an invalid or missing attribution fails the refresh.
`docker-compose.trains.yml` additionally includes Polish Trains, including
Koleje Mazowieckie, and requires that feed's complete attribution. It is
nationwide and overlaps with some WTP services. The upstream PKP PLK and
Koleje Mazowieckie terms contain further conditions, including notification
of processing; local attribution alone does not establish compliance.

