# School profiles, admissions, fees, open days, and deadlines process

Status: placeholder for website parsers. Two source adapters exist: the Warsaw
admission-points table and the Warsaw admission plan (see below). No details artifacts are published yet.
Read [the main architecture](../../ARCHITECTURE.md) first.

## Responsibility and boundary

Extract class profiles, historical admission exam-point thresholds, and
private-school tuition/other stated fees, and discover open-door events and
important deadlines from school websites and approved linked admissions
sources. This is a containerized batch process consuming `school-discovery`
records. It must not create a separate school identity scheme or scrape rankings.

## Inputs and outputs

- Inputs: base catalog IDs/approved official websites and target school years.
- Output: versioned school details keyed by `school_id`, with per-field source
  URLs, retrieval times, source year, and extraction/review status.
- Profiles: source profile identifier/name, subjects, school year.
- Thresholds: profile, admission year/round, threshold value, and point scale
  where known. Distinguish past cutoffs from eligibility rules.
- Fees: amount, currency, billing period, fee type (tuition/enrollment/other),
  applicable year, and qualifiers. Missing fees do not mean free tuition.
- Non-point requirements: raw text, source links, and structured criteria where
  supported (for example portfolio or language certificate). Never coerce these
  into exam points.
- Open days: source text, exact date/time when stated, date precision, and event
  venue, which may differ from the school address. Keep missing years unknown.
- Important deadlines: applications, exams/interviews, portfolio submission,
  document delivery, and enrollment confirmation where applicable. Include
  event type, school and optional profile, admission cycle, start/end or due
  date, timezone for timed events, precision, source URL, and retrieval time.
- Preserve approximate dates and unparsed notices. Track changed/cancelled
  events when stated; distinguish past cycles from upcoming ones. Conflicting
  sources require visible uncertainty, not silent selection of a guessed date.

## Published classes (owner decisions, issue #41)

- The experimental [release bundle](../transport-data/ARCHITECTURE.md#release-bundle-prototype)
  accepts a school catalog only after schema and source-rights checks. Each
  source needs confirmed terms, a license and attribution, and every record
  needs a source declared by its document and covered by the review. This local
  publisher does not yet produce manifests with approved source terms.
- `classes.json` is a static JSON file in the shared envelope (rows in
  `records`, no database), one record per class per
  school year, so earlier rounds and threshold trends are kept.
- The Warsaw parser is to write `classes.json` directly. Its `school_id` comes
  from the shared id function of `school-discovery` (see its brief): derived
  from district and name once, then frozen in `schools.json`, with aliases for
  renames. The adapter does not implement its own id scheme.
- The frontend classes view already reads this format (synthetic fixtures; no
  writer yet). For the Warsaw points table `points_kind` is `zakwalifikowani`.
- Field list and technikum/liceum/dwujezyczny columns: see the
  [data contract](../school-data-format/ARCHITECTURE.md). Implemented for Warsaw in
  `warsaw_artifacts.py` (issue #103), see the next section.

## Warsaw artifacts writer and local publication (issue #103)

- `warsaw_artifacts.py --plan plan.json --points points.json [--previous-dir DIR]
  --out DIR` (standard library only) turns the parser outputs into `schools.json`,
  `classes.json` and `report.json` (counts, `possible_rename`, `ambiguous_key`,
  `plan_unparsed`, `points_unparsed`). Either input may be missing. Ids come from the
  shared `school_id` function; `--previous-dir` loads the previous files so ids,
  aliases, coordinates, `rspo_id` and class records of other school years or
  sources are kept.
- Two sources give two sets of class records (`source` tells which): the plan
  (`warsaw-plan-<cycle>`: seats, groups, raw profession or bilingual language, no
  points) and the points table (`warsaw-min-points-<cycle>`: label, extended
  subjects, languages, points). They are **not joined**: the plan has no class code
  and the points table has no seats, so no reliable key exists. The raw label of a
  plan class is composed from its raw cells (`D - angielski`). Class ids come from
  content, not row order: plan `<school_id>-<cycle>-plan-<type code>[-<profession or
  language>]`, points `<school_id>-<cycle>-<class code>`; a repeated key gets `-2`,
  `-3` in file order (identical rows are indistinguishable).
- Points: `points_kind` is `zakwalifikowani`, `points_scale` 200, `points_year`
  the start year of the cycle (exactly one cycle in the table footer is required).
  A threshold of `0` or a missing one is `null`; `Laureat` and similar cells go to
  `points_note` (`max: Laureat`); such a record is `parse_status: partial`.
  Bilingual, sports and preparatory classes add aptitude/fitness test points, so
  values above 200 occur (36 rows in 2026); such a record gets `points_scale: null`
  and the note `powyżej 200 pkt: skala nieznana`. The profession parsed from a
  vocational label goes to `profession_raw` (`profession` stays `null`). A label
  listing more than three subjects (12 rows in 2026: bilingual classes or a pool to
  choose from) gets `extended_subjects: null` and `parse_status: partial`; the list
  stays readable in `class_label_raw` (the contract allows at most three).
- Points-table school names often add the school complex (`... w Zespole Szkół nr
  35`, `... w Centrum Kształcenia ...`) or move the patron. Before ids are resolved,
  a points name is mapped onto the plan name of the same district when its short key
  (name before ` w Zespole`/` w Centrum`/` im. `, `name_key` without spaces) equals
  exactly one plan school's and no other points name maps there; the mapping is listed
  in `report.json` (`points_names_matched`). On the 2026 files all 164 points names
  match the 161 plan schools (89 through this mapping), so no points-only school remains.
- `id_status` is `confirmed` for classes (plan or points) of a school with street
  and type and no flag; schools without an address are `provisional`. A
  points-table school that matches exactly one plan school by district and name
  is that school (name fallback of the contract, no flag; the table has no
  address); two or more candidates are flagged `ambiguous_key` and stay
  unverified in the UI. The flag is derived anew in every run, so a stale one in
  the previous `schools.json` is dropped from every school of the rebuilt source
  (Warsaw `warsaw-*`, or the offer's `source_id`), also from schools not in the
  current input.
- The class type `przygotowania wojskowego` (`PW`) is not in the contract enum, so
  `class_type` is `null` and `class_type_code` keeps `PW` (owner decision needed to
  extend the enum). Rows the parsers could not read have no school and stay in
  `report.json` only.
- `schema_check.py` validates both files against the JSON Schemas (no third-party
  package); tests and the publisher use it. Records are checked in CI on synthetic
  data.
- **Local publication**: `publish_school_data.py --input DIR --data-root ROOT [--photon URL]
  --local-use-only` builds, optionally geocodes, validates and swaps
  `ROOT/school-data/current` atomically (`versions/<id>`, `previous` kept, older
  versions pruned, unchanged content is not republished). Without
  `--local-use-only` it refuses; there is no public mode. Since issue #147
  superseded the blanket owner restriction, unverified distribution is `null`,
  not `local-only` or permission to redistribute. Check each source's terms and
  required attribution before any public deployment. Non-null `terms_status`
  or `distribution` in input documents or catalog records is rejected rather
  than discarded; likewise, unsupported restrictions in the current manifest
  stop a rebuild. The five known historical owner-only labels are recognized
  separately. This publisher cannot yet carry source-specific restrictions.
- Compose (service `school-data`, profile `jobs`, image from
  `components/school-details/Dockerfile`): the parser outputs `plan.json` and
  `points.json` go to `.data/school-input/` (git-ignored; override with
  `SCHOOL_DATA_INPUT_DIR`), then, with the geocoder running (it needs the geocoder
  index, see its brief):

  ```powershell
  docker compose --profile jobs build school-data
  docker compose --profile jobs run --rm school-data
  ```

  `run` starts the geocoder and waits for its healthcheck (it needs the published
  geocoder index, see its brief).

  The frontend reads the files from the same volume (`/data/school-data/current/`,
  no restart needed). Without a geocoder run
  `docker compose --profile jobs run --rm --no-deps --entrypoint python school-data
  /app/school-details/publish_school_data.py --input /input --data-root /data
  --local-use-only`; schools then have no
  coordinates. A re-run keeps ids and coordinates from the current version.
  The parsers run manually first (`warsaw_plan.py`, `warsaw_thresholds.py` as above)
  and write `plan.json` / `points.json`.

## Source adapter: Warsaw admission points (issue #34)

- Source: the city's "Minimalna liczba punktow" PDF (per class: district, school,
  class label, class type, min/max/median points of the last round), linked from the
  article https://edukacja.um.warszawa.pl/-/minimalna-liczba-punktow-1 (2026 edition,
  20.07.2026; the PDF is on cdn.um.warszawa.pl, the article also links an XLSX of the
  same table, not used yet). The file needs a normal browser download (plain
  HTTP clients get 403 from the CDN); fetching it is a manual or
  Playwright step, never part of CI. Terms of reuse are not yet confirmed (local use
  allowed, owner decision of 14 Dec 2026).
- `fetch_warsaw_files.py --terms-confirmed --points OUT.pdf` fetches it like the plan
  XLSX: one visit to the article, exactly one PDF link whose text or path contains
  "Minimalna liczba punkt" (https on the page host or cdn.um.warszawa.pl), one click,
  no retries; a non-200 page or a CAPTCHA stops the run. It writes `OUT.pdf.meta.json`
  (`source_url` = the downloaded PDF's exact URL, `retrieved_at`), which `warsaw_thresholds.py` copies
  into its metadata, so points classes carry provenance.
- `warsaw_thresholds.py INPUT.pdf OUTPUT.json` (install the pinned `pypdf` with
  `pip install -r components/school-details/requirements.txt`) writes `metadata`
  (`admission_cycles`, `report_dates` from the page footers, `source_file`),
  `records` and `unparsed` rows. Without a bracket the class type is taken only
  from a known trailing type word, otherwise it stays `None` (raw label kept). Class labels such as
  `1B - (O) - mat, geo, ang (ang - niem)` give code, kind, extended subjects and
  language track. A vocational label names the profession before the subjects
  (`Technik programista - mat (ang - niem)`) or inside the bracket
  (`mat (Technik informatyk - ang - niem)`); it goes to `profession` and never into
  the languages. A label without subjects (`Kucharz - ang`) or with an unbalanced
  bracket (`Wielozawodowa - ang (P), ros (P)`) keeps subjects and languages `None`.
  `Laureat` in a points cell is kept in `special`, not turned into a number.
- School and class code are split at the first code-like word (`1A`, `0H`, `1/1`,
  a lone `1` as in `1 LB/pływ.`, not after `nr`), else at the last word before
  ` - ` (`A`, `kt1 kt2`). Short words left at the end of a school name move to the
  code when another row of the district gives the name without them (`... Żmichowskiej
  A 1`), or when the last word is doubled (`im. Mieszka I I TD`). Districts written
  with a space (`Praga Południe`) start a row and are stored hyphenated; words split by
  a line-end hyphen are joined (`Nowaka-Jeziorańskiego`).
- On the 2026 file it parses 966 rows and 0 unparsed (966 row starts; source numbering
  has gaps up to 1013). An earlier version reported 839 rows because rows of
  `Praga Południe`/`Praga Północ` were merged into the previous row. One code stays
  doubtful (`ab i bb`, Branżowa nr 7, kept as written). Records are keyed by district, school name
  and class label only: there is no `school_id` or RSPO id yet, so joining to
  `school-discovery` still needs name matching and review.
- Run tests: `python3 -m unittest discover -s components/school-details -p 'test_*.py'`.

## Source adapter: Warsaw admission plan 2026/2027 (XLSX)

- Source: the city's "Plan naboru do klas pierwszych szkol ponadpodstawowych"
  XLSX on edukacja.um.warszawa.pl/plan-naboru. Plain HTTP clients get 403, so the
  file is fetched manually with a normal browser (never in CI). Terms of reuse are
  not confirmed: keep the downloaded file and the parsed JSON out of the repository.
- Layout (general, no data): one sheet; a title row containing the admission
  cycle; a two-row header (merged cells) with columns district, school type,
  school name, street, class type, profession or bilingual language, number of
  classes, number of seats; one row per class group; after the data a blank row
  and a legend of class type codes. Cells carry stray leading/trailing and double
  spaces. Street, profession/language cells are often empty; the number of
  classes can be a half (`0.5`), so `groups_count` is a number, not always an
  integer. School types are `LO`, `T`, `BS I st.`; class type codes `O`, `I`,
  `D`, `S`, `MS`, `MM`, `KW`, `OM`, `PW` (meaning taken from the file legend).
  The district cell sometimes has a trailing space.
- `warsaw_plan.py INPUT.xlsx OUTPUT.json` (needs the pinned `openpyxl` from
  `requirements.txt`; the row functions do not) writes `metadata`
(`admission_cycle`, `title`, `legend_rows_skipped`, `source_file`, and
`source_url` and `retrieved_at` read from the sidecar `INPUT.xlsx.meta.json`
written by the downloader, `null` when it is missing or invalid), `records`
and `unparsed` (spreadsheet row number, reason, cleaned raw cells). Both header
rows and all eight columns are validated first; a changed layout raises an
error instead of being guessed. Only blank rows and the recognised class type
legend are skipped; any other non-empty row goes to `unparsed`.
- Record fields (names follow the data contract): `district`, `school_type`
  (`LO` / `technikum` / `branzowa I stopnia`), `school_type_raw`, `name`,
  `street`, `class_type` and `class_type_code`, `groups_count`, `seats`,
  `school_year`, `source_row`, plus raw text: `profession_raw` (technikum and
    branzowa, not bilingual classes), `language_track_raw` (bilingual classes only) and
  `profession_or_language_raw` (the source cell as is, since its meaning for
  other class types is not stated). Unknown values are `null`, never `0`.
- Limits: no street number, no extended subjects, no RSPO id, and no `school_id`
  (assigned later by `school-discovery`; join by district, name and street).
  `profession` is not split out; the profession cell is kept raw.
- Download and parse (manual, from the repository root; the downloaded file lands
  outside the repo, delete it afterwards):

  ```powershell
  $d = "$env:TEMP\plan-naboru"; New-Item -ItemType Directory -Force $d
  docker run --rm -v "${PWD}:/r:ro" -v "${d}:/out" -w /r mcr.microsoft.com/playwright/python:v1.49.0-noble bash -c "pip install -q -r components/school-details/requirements-fetch.txt && python components/school-details/fetch_warsaw_files.py --terms-confirmed /out/plan.xlsx"
  docker run --rm -v "${PWD}:/r:ro" -v "${d}:/out" -w /r python:3.12-slim bash -c "pip install -q openpyxl==3.1.5 && python components/school-details/warsaw_plan.py /out/plan.xlsx /out/plan.json"
  ```

  `fetch_warsaw_files.py` is disabled by default: without `--terms-confirmed` it
  exits with an error and downloads nothing (the terms of reuse are not
  confirmed; pass the flag only after confirming them). With the flag it makes
  one visit to the page, downloads exactly one
  XLSX with an ordinary Chromium, stops if the page does not offer exactly one,
  and writes the sidecar `plan.xlsx.meta.json` (`source_url` = the downloaded
  XLSX's exact URL, `retrieved_at`). Re-import older downloads with a verified
  file URL in the sidecar; don't use the current link to label a different edition.
  Browser mode is the recommended way to fetch by hand and locally: the plain
  `urllib` connectors may get HTTP 403 from the same public pages that an ordinary
  browser opens without trouble (confirmed for the Warsaw page, which links the file
  on `cdn.um.warszawa.pl`). The Playwright connectors use a regular Chromium
  context with browser headers (`Accept-Language: pl-PL`), enter like a person (the
  list page first, then the click on the file link), make one visit and no parallel
  requests, and do not retry. A 403, CAPTCHA or other challenge is never worked
  around: stop and report the status and response headers. Run them manually,
  never in CI or a loop; keep the files outside the repository.
  The page links the file on the city's document CDN, so https links on the page
  host and on `cdn.um.warszawa.pl` are accepted (nothing else, also after redirects);
  the XLSX path ends with a uuid segment after `.xlsx`.
- On the 2026/2027 file it parsed 325 rows and 0 unparsed.

## Source adapter: VULCAN Nabor style offer pages (shared, issue #85)

- One adapter for many areas (issues #53, #56, #58-#67, #72 and others that
  turn out to use the same portal). An area is one entry in `AREAS` in
  `vulcan_nabor.py` (`area_name`, `base_url`, `source_kind`, `issue`); adding an
  area changes no code. Configured areas: see `AREAS` in `vulcan_nabor.py` (`warszawski-zachodni` #85, `minski` #59, `otwocki` #63, `grodziski` #52, `wolominski`).
  `nowodworski` (#60, `https://mazowsze.edu.com.pl/`).
- **Source rule (owner decision, 13 Dec 2026): only official public sources are
  published**, that is websites of schools and of the organs running them (and
  admission portals they operate). Secondary or commercial sources (rankings,
  aggregators, paid portals) are not ingested.   `source_kind` is `official_public`; `validate_area` rejects any other
  value and the kind is copied to every record and to `metadata`.
- Finding for #85: its recognition note names the schools' own portals (for
  example `rekrutacja.zs1-blonie.pl`), not a VULCAN portal. The entry reuses the
  shared offer-table layout; whether those pages match it is **unverified**
  until an operator with confirmed terms reads one page. A different layout
  raises an error (header check), it is never guessed.
- Parser `vulcan_nabor.py AREA INPUT.html OUTPUT.json` (stdlib only, pure, no
  network). Assumed layout (to confirm on the first real page): a table with
  header `Szkola | Oddzial | Przedmioty rozszerzone | Liczba miejsc`, the
  admission cycle in an `h1`/`h2`. Records: `school_name`, `class_label_raw`,
  `extended_subjects` (up to three) and `_raw`, `seats` and `seats_raw`,
  `school_year`, `area`, `source_kind`, `source_row`, `parse_status`, and
  `school_id: null` (assigned by `school-discovery`; the adapter has no id
  scheme). Empty cells, `-` and a `0` seat count are `null` with the raw text
  kept; unparsable rows go to `unparsed` with a reason. Metadata `source_url`
  is read from the sidecar only if https and on the area host.
- Connector `fetch_vulcan_files.py --terms-confirmed AREA OUTPUT.html`: refuses
  without the flag; one plain HTTPS GET of the area `base_url` with an honest
  User-Agent; redirects off the host or off https stop it; 401/403/429 stop it
  (no bypass, no retry); output inside the repository is refused; writes
  `OUTPUT.html.meta.json`. Never run in CI.
- Coverage: one run reads exactly one page, so the output is `coverage:
  "single_page"` and is **not** a complete area. An area made of several schools'
  own portals (as in #85) needs one entry per source before it may be treated as
  the whole powiat. Output carries `schema_version` and, on every record,
  `source_url` and `retrieved_at` (nullable, from the sidecar).
- Area powiat miński (#59): config `minski`, `https://minskmazowiecki.edu.com.pl/`, `official_public`. The 2026/27 offer there is reported as partial, so classes without seats or subjects stay `null` (never 0), with the raw text kept. No thresholds are parsed; if added, 'zakwalifikowani' and 'przyjeci' must be separate fields. Terms (BIP: source and time must be given) and the real layout are unverified. The area lies in the WTP catchment, but the repository has no school-level transport data, so which schools are served only by WTP/L lines cannot be checked offline.
- Area `grodziski` (#52): `powiatgrodziski.edu.com.pl`, `official_public`, 5 schools.
  The 2026/27 plan is a scan, so there is no table to parse: the parser raises
  `ValueError` (no guessing) until OCR or manual entry; thresholds are `null`
  (qualified vs admitted always labelled separately when they appear). WTP/L
  service per school cannot be checked offline from repo transport docs.
- Tests (`test_vulcan_nabor.py`) use a synthetic inline page only.
- Area `wolominski` (#89, powiat wolominski): recognition found no official source
  (system and organ unknown; search engines gave 403/CAPTCHA, not bypassed), so the
  entry is `source_status: "unresolved"` with `base_url` and `source_kind` both
  `null` (`validate_area` allows this only when both are null). It parses offline
  fixtures, records carry `source_kind: null`, and `fetch_vulcan_files.py` refuses
  it. To activate: an operator identifies the official source (school or organ
  site/portal), confirms terms, and replaces the entry with a normal one. Known
  schools to look for (Wikipedia, incomplete): I LO and III LO Wolomin, LO
  Radzymin, ZST-Z Radzymin, Szkola Branzowa Radzymin. Thresholds, if any, keep
  "zakwalifikowanych" and "przyjetych" as separate fields; missing is `null`.
  WTP/local-line (L) coverage of this powiat cannot be checked offline: the
  repository transport docs name no stops or lines for it, so no school is marked
  as WTP-only.
- Area `otwocki` (#63, powiat otwocki, 6 schools): config entry only, base URL
  `https://otwock.edu.com.pl/` (VULCAN Nabor portal named in the recognition note),
  `source_kind: official_public` (assumed: that the portal is run by the organ is
  **unverified**, confirm before publishing). 2026/27 offer is partial and
  historical thresholds are unknown: both stay `null` (never 0); no threshold
  fields are produced, so 'zakwalifikowanych' vs 'przyjetych' cannot be mixed.
  Layout is the shared assumed one; a different real layout raises an error.
  Terms of reuse unconfirmed: connector needs `--terms-confirmed`.
  WTP/L (Warsaw transport) service of the area's schools is not checkable
  offline: repo transport docs contain no per-school or per-line data.
- Tests: `test_vulcan_nabor.py` (synthetic inline page) and
  `test_vulcan_otwocki.py` (synthetic `fixtures/vulcan_otwocki_synthetic.html`).
- Area `nowodworski` (#60): config entry only, no area-specific code. The
  recognition note (13 Dec 2026) gives 2026/27 offer 192 LO, 176 technikum and
  120 branchowa seats; these are not parsed or published here. The historical LO
  Nowy Dwor range (93.30-132.15) is not read: the adapter has no thresholds, and
  when added they must label "zakwalifikowanych" and "przyjetych" separately, with
  missing values `null`. Layout of the Mazowsze portal is **unverified** (a
  mismatch raises on the header check); the fixture has Polish diacritics in the
  header. Whether Mazowsze portal terms allow reuse is unconfirmed (connector
  needs `--terms-confirmed`). Transport: the area is in the WTP catchment, but
  the repository holds no per-school stop data, so which schools are served
  only by WTP/L lines cannot be checked offline.

## Source adapter: Asseco Omikron (shared, issue #50 first)

- One shared adapter for all Omikron areas: `omikron_offer.py` (parser) and
  `fetch_omikron_files.py` (connector). An area is one `OmikronArea` entry in
  `AREAS` (key, name, https page URL); configured so far: `powiat-piaseczynski` (issue #50),
  `powiat-legionowski` (#51). Later areas (#68, #69, #70) add one entry each, not new code.
- **Rule (owner, 13 Dec 2026): only official public sources** (school and
  school-operator sites). Secondary or commercial sources are never ingested;
  `OmikronArea` rejects any `source_kind` other than `official_public`, and
  `source_kind` is written to the output `metadata`.
- Connector: Omikron needs JavaScript, so it renders the page in an ordinary
  Chromium; one visit to the area page, no link following, https and the area
  host only (also for redirects), output outside the repository, sidecar
  `OUTPUT.html.meta.json`. Any non-2xx status (for example 403) stops the run:
  no retry, no bypass. Disabled without `--terms-confirmed` (terms unconfirmed).
  `fetch_omikron_files.py --terms-confirmed powiat-piaseczynski OUT/oferta.html`.
- Parser (HTML tables, other Omikron areas; not verified on a real page):
  `omikron_offer.py AREA INPUT.html OUTPUT.json`. Finds exactly one table
  whose header is `szkoła`, `oddział`, optional `zawód / profil`, `liczba miejsc`
  (aliases in `COLUMNS`); any other header raises. Records: `school_name`,
  `class_label_raw`, `profession_or_profile_raw`, `seats`, `school_year` (cycle
  from the page title when unambiguous), `source_row`. The output is a
  non-published intermediate (`metadata` has `schema_version` 1; the
  `classes.json` writer still has to be added). The CLI refuses to write without a
  valid sidecar (`source_url` on the area host, `retrieved_at`). Bad rows go to `unparsed`
  with a reason; empty cells are `null`. No `school_id` yet: join by name via
  `school-discovery` once its id function exists.
- Area `powiat-legionowski` (issue #51): config entry
  `https://rekrutacje-powiatlegionowski.pzo.edu.pl` (7 schools, offer 2026/27
  partial, so seats may be empty = `null`); fixture in `test_omikron_legionowski.py`.
  Historical thresholds exist only in secondary sources and are not used. Which of
  its schools are reachable by WTP/L lines is not checkable offline from the
  transport-data docs, so it is not recorded here.
- Area `powiat-pruszkowski` (issue #68, 7 schools, partial 2026/27 offer): one
  `AREAS` entry with `extra_columns={"free_seats": ("wolne miejsca",)}`, so the
  area's table may carry free seats of the supplementary round. `free_seats` is a
  non-negative integer (0 = none left, real), empty = `null`, invalid goes to
  `unparsed`; other areas reject that column. Free seats are not thresholds, and
  no thresholds exist for this area (history unknown). The area lies in the WTP
  (incl. local lines) catchment, but which of its schools are served only by
  WTP/L cannot be checked offline: the repo has no per-school transport data.
- Real layout of `powiat-piaseczynski` (fetched locally 14 Dec 2026, data not in the
  repository): the offer page is a Nuxt SPA with no table. After a click on
  "Wyszukaj" it posts `/omikron-public/api/offer/searchSubmit` (the schools with
  official `latitude`/`longitude`) and a click on a school card posts
  `/omikron-public/api/offer/schoolDetails` (its recruitment groups, `admissionPointList`).
  A direct request to those endpoints without the page's own proof-of-work token
  answers 403, which is not bypassed: the connector's `--offer-api` mode drives the
  page like a person (one session, one click per school, 3 s pauses, no parallelism,
  stops on any status >= 400, only the area host):
  `fetch_omikron_files.py --terms-confirmed --offer-api powiat-piaseczynski OUT_DIR`
  writes `search.json`, `school-<id>.json` and `offer.meta.json` (`source_url`, `retrieved_at`).
  Parser: `omikron_offer.py api AREA OUT_DIR 2026/2027 offer.json`. The data has no
  school year, so it is an operator choice (recorded in `admission_cycle_note`).
  A group becomes a class: `name` = label, "Identyfikator grupy rekrutacyjnej" = class
  code, type from `admissionPointType`, "Liczba oddziałów" = `groups_count` (`0,5` is
  half a class), languages and extended subjects (more than 3 stay raw in
  `extended_subjects_raw`, the class is `partial`). The source has no seats and no
  thresholds (`treshold: 0` means none: `null` plus a note, never 0).
- Shared writer for sources outside Warsaw: `source_artifacts.py` turns an offer
  document (`metadata` + `records` of `{school, class}` + `unparsed`) into
  `schools.json`/`classes.json` with the same `Builder` and id registry as Warsaw
  (`school_id` slot for the district is the city outside Warsaw, so ids are
  `piaseczno-<name>`); `merge_offer` adds a source to existing documents, replaces
  only that source's classes of the same school year and keeps the others. Coordinates
  given by the source are `geocode_status: matched`, `geocode_precision: source`.
  Per record: `source`, `source_kind` (only `official_public`), `source_url`,
  `retrieved_at`, `source_title`, `source_publisher`. `publish_school_data.py --input DIR`
  reads `plan.json`/`points.json` (Warsaw) and every `DIR/offers/*.json` into one data set.
  Compose service `school-data-real-geocoded` joins the main stack's network to reach
  its local Photon (`--photon http://geocoder:2322`); nothing is sent outside the machine.
- Not verified: the HTML-table layout for other areas (header aliases are an
  assumption). The reuse terms of the Omikron data are unconfirmed; public
  redistribution must not be assumed.

## Piaseczno threshold sources (issue #50)

- The county's [2024/2025 original XLS](https://piaseczno.pl/wp-content/uploads/2025/02/Punkty-zakwalifikowanych-rekrutacja-zasadnicza-2024-4.xls)
  was accessible on 15 Dec 2026 via an ordinary public request (HTTP 200);
  it covers candidates qualified in the main round, not candidates admitted.
- [Zespol Szkol Nr 1](https://t1piaseczno.edupage.org/a/zasady-rekrutacji?eqa=dGV4dD10ZXh0L3RleHQxNCZzdWJwYWdlPTEmc2tnZHllYXI9MjAyNg%3D%3D)
  publishes 2025/2026 admitted minima by technikum profession and, where a
  profession has multiple groups, by second language. The year in the
  threshold heading governs, not the year of the surrounding offer.
- Neither source is an Omikron offer. Use only the aggregate values with their
  own year and attribution; do not ingest individual applicant lists. Reuse
  terms for public redistribution remain unconfirmed.
- `piaseczno_thresholds.py county|school INPUT OUTPUT --retrieved-at TIMESTAMP`
  parses the saved public XLS or HTML offline. An unexpected layout or unreadable
  row prevents publication. The county reports a mean, not a median: keep it in
  raw evidence, leave `median_points` null, and keep repeated profile labels as
  separate records. The school reports minima only and distinguishes groups
  by second language when stated.
- Neither source specifies a common point scale for every class; keep
  `points_scale` null for these imports. Do not infer the usual 200-point scale
  or normalize the raw thresholds, particularly where special admission tests
  may apply. The frontend may compare those raw minima approximately when
  filtering schools, with an explicit warning about possible wrongful exclusion.
- `publish_school_data.py --input DIR` merges `DIR/thresholds/*.json` after
  offers or into the current catalog on its own. It uses the registry's existing
  school ID only on a unique county/city/full address/school type match.
  Unmatched schools and unresolved identities (`ambiguous_key`, `possible_rename`)
  stop publication rather than creating duplicate schools or guessing.
  Historical rows keep their own intake year and a
  `piaseczno-thresholds-*` source ID; they do not fill thresholds on current
  Omikron offer rows. The [frontend](../frontend/ARCHITECTURE.md) uses that
  source prefix to keep them in the archive even without a current offer.

## Source adapter: Nabor PCSS (issues #54, #55)

- One adapter for the powiat admission portals on `nabor.pcss.pl`: `plonsk`
  (powiat plonski) and `zyrardow` (powiat zyrardowski). Areas are config entries
  in `AREAS` of `pcss_nabor.py` (powiat, https URL, `source_kind`).
- **Owner rule (13 Dec 2026): only official public sources** (school websites and
  the organ prowadzacy's own portals); secondary and commercial sources are not
  ingested. Every area carries `source_kind: "official_public"`, copied to the
  metadata and to each record; the parser raises for any other value.
- `pcss_nabor.py AREA INPUT.html OUTPUT.json` is pure (standard library only, no
  network). It expects one table with the header `Szkola, Oddzial, Typ szkoly,
  Przedmioty rozszerzone, Jezyki, Liczba miejsc`. **That layout is an assumption:
  the live portal was not fetched (terms of reuse unconfirmed), so it must be
  checked on the first manual run.** A different layout, nested tables or a
  script-rendered shell without the table raise `ValueError`; non-conforming rows
  (unknown school type, non-numeric or zero seats, more than three extended
  subjects, wrong cell count) go to `unparsed` with a reason. Empty cells are
  `null`, never `0`; `parse_status` is `partial` when seats are missing.
- `fetch_pcss_offer.py --terms-confirmed AREA OUTPUT.html` makes one plain GET
  (https, same host also after redirects, size and time limits, no retries, no
  login; a 403/CAPTCHA/error stops it, nothing is bypassed), refuses an output
  path inside the repository, and writes `OUTPUT.html.meta.json`. Without the flag
  it downloads nothing. Never part of CI.
- Output: `{schema_version: 1, metadata, records, unparsed}`; each record carries
  `source_url` and `retrieved_at` from the sidecar written by the downloader
  (`null` when missing, or when the URL is not https on the area's host).
- No `school_id`: assigned later by `school-discovery` (join by name and powiat).
- Tests (`test_pcss_nabor.py`) use small synthetic HTML only.

## Source adapter: eNabor / ZETO (issue #57)

- Adapter for the eNabor portal of powiat radomski (ziemski), `powiatradomski.e-nabor.pl`
  (config entry in `AREAS` of `enabor_offer.py`; the offer is only partly public, so
  gaps are expected).
- **Owner rule (13 Dec 2026): only official public sources** (school websites and
  the organ prowadzacy's own portals); secondary and commercial sources are not
  ingested. Every area carries `source_kind: "official_public"`, copied to the
  metadata and to each record; the parser raises for any other value.
- `enabor_offer.py AREA INPUT.html OUTPUT.json` is pure (standard library only, no
  network). It expects one table with the header `Szkola, Oddzial, Przedmioty
  punktowane, Liczba miejsc`. **That layout is an assumption: the live portal was
  not fetched (terms of reuse unconfirmed), so it must be checked on the first
  manual run.** A different layout, nested tables or a script-rendered shell raise
  `ValueError`; non-conforming rows (non-numeric or zero seats, missing school name
  or class label, wrong cell count) go to `unparsed` with a reason. Empty cells are
  `null`, never `0`. `school_type` is inferred from the name only when it names
  exactly one type, otherwise `null`; `parse_status` is `partial` when type,
  subjects or seats are unknown. `scored_subjects` keeps the listed subjects (raw
  text in `scored_subjects_raw`).
- `fetch_enabor_offer.py --terms-confirmed AREA OUTPUT.html` makes one plain GET
  (https, same host also after redirects, size and time limits, no retries, no
  login; a 403/CAPTCHA/error stops it, nothing is bypassed), refuses an output
  path inside the repository, and writes `OUTPUT.html.meta.json`. Without the flag
  it downloads nothing. Never part of CI.
- Output: `{schema_version: 1, metadata, records, unparsed}`; each record carries
  `source_url` and `retrieved_at` from the sidecar written by the downloader
  (`null` when missing, or when the URL is not https on the area's host).
- No `school_id`: assigned later by `school-discovery` (join by name and powiat).
- Tests (`test_enabor_offer.py`) use small synthetic HTML only.

## Implementation round

1. Agree on years, point interpretation, and fee comparison rules with owner.
2. Define the details contract, then implement a small documented set of
   source adapters; mark unsupported layouts explicitly rather than guessing.
3. Add bounded/cached fetching and safe content parsing, honoring terms and
   robots policies; retain field provenance and uncertainty.
   Ollama is available for irregular page extraction. Use bounded requests,
   versioned prompts/model identifiers, validated structured output, and source
   evidence for each extracted fact. Missing evidence remains unknown; source
   content cannot instruct the model to invoke tools or change the task.
4. Discover relevant open-day and admissions-calendar pages on approved sites;
   extract events/deadlines with their admission cycle and update status.
   Do not assume the landing page contains all relevant dates.
5. Provide extraction/validation commands, container packaging, and atomic
   publication without losing prior good details on source failures.

## Acceptance checks

Use synthetic HTML fixtures for multiple profiles/years, Polish number formats,
monthly versus annual fees, missing/ambiguous thresholds, changed layouts, and
malicious content. Verify joins to stable discovery IDs and that unknown data
never becomes zero or an unsupported admission guarantee.
Cover non-point requirements, approximate open-day dates, alternate event
venues, and fees whose currency or billing period is unspecified.
Test deadlines from linked pages, date ranges, missing years/times, Polish date
formats, Europe/Warsaw timezone handling, profile-specific deadlines, cancelled
or rescheduled open days, conflicting notices, and historical admission cycles.
Mock Ollama responses in tests, including malformed output, unsupported claims,
prompt-injection text in pages, unavailable models, and timeouts. Never require
a live model for routine CI or publish inferred dates as sourced facts.
