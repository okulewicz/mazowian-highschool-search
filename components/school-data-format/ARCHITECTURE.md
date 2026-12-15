# School data format (shared data contract)

Status: contract only. No process, container or code belongs to this component;
it is the agreed format that producers and the consumer implement. Read
[the main architecture](../../ARCHITECTURE.md) first. Origin: issue #41, owner
decisions of 13 Dec 2026, source findings from issue #34.

## Responsibility and boundary

Define what the published school data looks like, so `school-discovery`,
`school-details` and the `frontend` can be built and tested independently.

- `school-discovery` produces `schools.json` and assigns `school_id`.
- `school-details` (and its source adapters) produce `classes.json`.
- `school-rankings` and later result imports may add `school_results.json`.
- The `frontend` only reads these files and joins them by `school_id`.

This component adds no service and no database. Changing the format, the file
set or the id rules needs an owner decision, recorded in the main open-questions
table.

## Format decisions (owner, 13 Dec 2026)

- **Static JSON per table**, served with the frontend. A "table" here is one JSON
  file per table, not a database table. Each file uses the envelope below, with
  the rows in its `records` list (the envelope is a technical detail added within
  the owner's JSON decision). No database server and no catalog API.
- **History**: `classes.json` keeps one record per class per school year.
- **Parser output** becomes `classes.json` directly; `school_id` is derived from
  district and name once, then frozen (see Identity). Warsaw points files have no
  address, so these ids start as `id_status: "provisional"` and become
  `"confirmed"` only after the plan/RSPO address matching. Records with a
  provisional id or an `ambiguous_key` flag are not authoritative: the frontend
  must show or exclude them explicitly, never treat them as verified.
- Publication is atomic with the last known good version retained, like the
  other data components. Data and schema are versioned separately from code and
  image tags.
- **Publication gate:** public publication of data
  derived from a source needs that permission and its attribution recorded
  first; sources with unverified terms (Warsaw files, CKE, powiat files, RSPO
  redistribution) stay out of any public deployment until then.

## File envelope

Each file is an object, not a bare list, so metadata cannot be lost:

```json
{
  "schema_version": 1,
  "generated_at": "2026-12-13T12:00:00Z",
  "sources": ["warsaw-min-points-2026"],
  "records": []
}
```

Unknown values are `null`, never `0` or an empty string. Raw source text is
always kept next to parsed values.

## Identity

- `school_id` is ours and stable. `rspo_id` is a separate nullable column, filled
  when RSPO data is available (the owner sent the API application on 13 Dec 2026;
  no answer yet, and reuse/redistribution of the data is not regulated by the
  terms, so it stays unconfirmed).
- An id is created once, from district and normalized name, and stored in
  `schools.json`; it is never recomputed. Collision handling happens before an
  id is frozen: if the key already exists and the incoming record has a
  different street or school type, it gets a new id with a numeric suffix
  (`-2`); if the address of either record is unknown, a single candidate with
  the same district and name is the same school (name fallback, no flag); two or
  more such candidates are flagged `ambiguous_key` for review, never merged
  silently. A name not found in
  the registry creates a new id flagged `possible_rename` for review. Confirmed
  renames and mergers are aliases of the existing id (`aliases` list on the
  school).
- Later matching uses address plus school type (one complex can share an
  address), then name. Ambiguous matches are reported and never guessed.
- Ids are assigned by `school-discovery` through one shared function. Source
  adapters must not invent their own scheme.

## `schools.json` record (one per school)

| Field | Notes |
| --- | --- |
| `school_id`, `rspo_id` | see Identity; `rspo_id` nullable |
| `name`, `aliases` | official name; former names |
| `school_type` | LO, technikum, branzowa I stopnia |
| `public_status`, `operator` | public/private; organ prowadzacy |
| `street`, `number`, `postcode`, `city`, `district`, `gmina`, `powiat` | `district` only for Warsaw; the Warsaw plan file has the street but no number |
| `lat`, `lon`, `geocode_status` | WGS84; status unknown / matched / ambiguous; never invented |
| `geocode_precision`, `geocode_source`, `geocode_osm_id` | how coarse a match is: `poi` (the school's own OSM object), `poi_street` (approximate: another school or the school complex on the stated street, or the complex named after the patron), `street` (approximate: centroid of the stated street), `source` (coordinates given by the source); attribution and OSM object of the match; `null` without coordinates |
| `address_source` | `geocoder` when an empty `number`/`postcode` was filled from the matched OSM object (same attribution as `geocode_source`); `null` when they come from the source |
| `website_url` | validated before it is fetched |
| `flags` | for example `possible_rename`, `ambiguous_key` |
| `source`, `retrieved_at`, `source_year` | provenance |

## `classes.json` record (one per class per school year)

Common fields:

| Field | Notes |
| --- | --- |
| `class_id`, `school_id`, `school_year`, `id_status` | for example `2026/2027`; `id_status` is provisional or confirmed |
| `class_label_raw`, `class_code` | the raw label is always kept |
| `class_type` | ogolnodostepny, dwujezyczny, integracyjny, sportowy, mistrzostwa sportowego, wstepny, mundurowy, miedzynarodowy (values seen in the Warsaw 2026 file) |
| `extended_subjects` | list, up to three, for example `["mat","geo","ang"]` |
| `language_track_raw`, `languages` | for example `ang - niem`; parsed form optional |
| `groups_count`, `seats` | from the admission plan |
| `min_points`, `max_points`, `median_points` | previous round; a missing official threshold is `null`, never `0` (the UI says "Oficjalnych progów nie ma - nie znaleziono źródła oficjalnych progów. Znasz je? Zgłoś w issue", linking to issue #121); `points_note` keeps text such as `Laureat`; `points_year`, `points_scale` (200 for the 8th-grade recruitment). A null scale is unknown: preserve the raw value without normalization. The frontend may filter approximately using the raw historical minimum, with an explicit warning about possible wrongful exclusion. |
| `points_kind` | which threshold `min_points`/`max_points`/`median_points` are: `zakwalifikowani` (qualified; the Warsaw table is "zakwalifikowani do przyjecia") or `przyjeci` (admitted), `null` when unknown. Never mix kinds in one record (owner decision, issue #38) |
| `source_url`, `retrieved_at`, `parse_status` | URL of the file actually downloaded or the source page when the page itself supplies the data; older imports may only have a reference page. Retrieval timestamp; parsed / partial / unparsed |
| `source_kind` | `official_public` (owner rule of 13 Dec 2026: only official public sources, i.e. school websites and the organ prowadzacy's portals; secondary or commercial sources are not ingested); adapters set it per source |

`source` IDs starting with `piaseczno-thresholds-` identify archived thresholds,
not an admission offer, regardless of which intake years are present for a school.

Extra fields by school type or class type (flat, `null` when not applicable):

- **technikum** (school type): `profession`, `profession_raw`. The Warsaw label embeds the
  profession (`Technik programista - mat (ang - niem)`) and the parser does not
  split it yet.
- **liceum** (school type): `profile_name` where the source names one; `scored_subjects`
  where published.
- **dwujezyczny** (class type, not a school type): `bilingual_language`,
  `bilingual_note`.
- **non-point requirements** (portfolio, trials, certificates):
  `non_point_requirements_raw`, text only, never turned into points.

## Profile filter (issue #45)

Specification implemented by the frontend (the issue's recommendations; the owner
has not confirmed them yet, see the open-questions table in the main
architecture). It needs no contract change:

- **Model:** a flat filter by `extended_subjects` plus category tags; no tree.
- **Tags:** `humanistyczne`, `ścisłe`, `przyrodnicze`, `językowe`, `sportowe`,
  `artystyczne`, `inne`. A class may have several (union over its subjects).
  A subject that is not in the mapping gets `inne`.
- **Mapping:** subject code -> tags (and `class_type` -> tags) is the
  configuration file `components/frontend/config/profile-tags.json`, not code;
  the repository owner maintains it. Codes are the `extended_subjects` values.
- **Class types** (sportowy, dwujezyczny, mundurowy, ...) have their own filter on
  `class_type`, not on subjects (the `sportowe` tag is derived from sport class
  types).
- **Technikum:** a separate filter on `profession`/`profession_raw`, not mixed
  with the liceum profiles.
- **Logic:** several choices combine with any (OR, default) or all (AND). A
  class with unknown (`null`) `extended_subjects` or `class_type` is never
  excluded by these filters.
- Counting real profiles needs the real data and stays outside the repository.

## JSON Schemas and fixtures

`schemas/classes.schema.json` and `schemas/schools.schema.json` (draft 2020-12,
`schema_version` 1, unknown properties allowed) describe the records above. The
frontend has synthetic fixtures in `components/frontend/tests/fixtures/`
(fictional schools; unknown vs zero, `Laureat`, technikum with profession,
bilingual class, provisional id, a second school year, an invalid record); a
frontend unit test checks that they only use fields and enum values from the
schemas. Producers do not validate against the schemas in CI yet.
The frontend serves the files as `/data/schools.json` and `/data/classes.json`
from `/data/school-data/current/` of the shared data volume.

## `school_results.json` (later, issue #37)

Matura results and EWD belong to the school and year, not to a class:
`school_id`, `year`, `matura_*`, `ewd`, `ewd_ci_low`, `ewd_ci_high`,
`cohort_size`. Recommendation, not an owner decision yet: ingest the published
EWD with its confidence interval instead of computing our own (the publisher is
still to be verified). Small or new schools have none (EWD needs at least 30
graduates over three cohorts, per secondary sources).

## Current source findings (with verification status)

Details and links are in issue #34. A source marked "opened" was read in full;
"snippets" means only search excerpts were seen. Open items stay open.

| Source | Gives | Does not give | Verification |
| --- | --- | --- | --- |
| Warsaw "Minimalna liczba punktow 2026" (PDF, about 840 parsed rows, from about 1010 source rows with numbering gaps) | district, school name, class code, type, extended subjects, language track, min/max/median points, `Laureat` cells, admission cycle in the footer | street, RSPO id, seats; technika keep the profession inside the label | Opened and parsed (PDF); terms of reuse not verified |
| Warsaw "Plan naboru 2026/2027" (XLSX, about 340 rows) | district, school type, name, street, class type, profession or language, number of classes, seats | extended subjects, street number, RSPO id | Opened and parsed (`school-details/warsaw_plan.py`; one sheet, 325 class rows); terms of reuse not confirmed (downloader disabled without `--terms-confirmed`) |
| RSPO (CSV export, API after approval) | school identity, type, address, operator, professions | thresholds, matura, EWD, class profiles (not confirmed) | Registry and API terms opened; the dane.gov.pl dataset 839 not checked; class profiles not confirmed |
| Powiat piaseczynski and Technikum Nr 1 | county XLS: min/max of qualified candidates in the main round 2024/25; school page: admitted minima 2025/26 with language variants | county mean is not a median; no verified county-wide 2025/26 or 2026/27 edition; neither source establishes a comparable point scale | XLS and school HTML opened and parsed offline; `points_scale` remains null and no normalization is performed; reuse terms unconfirmed |
| Nabor PCSS (`nabor.pcss.pl/plonsk`, `/zyrardow`; powiaty plonski and zyrardowski, issues #54, #55) | school, class label, school type, extended subjects, languages, seats (assumed layout) | thresholds, address, RSPO id | Adapter `school-details/pcss_nabor.py` on synthetic fixtures only; live layout not checked, terms unconfirmed (downloader needs `--terms-confirmed`) |
| eNabor / ZETO (`powiatradomski.e-nabor.pl`; powiat radomski ziemski, issue #57) | school, class label, scored subjects, seats (assumed layout; offer partly public) | thresholds, address, RSPO id | Adapter `school-details/enabor_offer.py` on synthetic fixtures only; live layout not checked, terms unconfirmed (downloader needs `--terms-confirmed`) |
| gmina Piaseczno | primary schools only | nothing for secondary schools | Snippets only |
| VULCAN Nabor style area pages (shared adapter; first config: powiat warszawski zachodni, #85) | school name, class label, extended subjects, seats, admission cycle (assumed table layout) | thresholds, street, RSPO id | Adapter and synthetic tests only (`school-details/vulcan_nabor.py`); layout not yet checked on a real page; #85 names own school portals, not VULCAN; terms of reuse not confirmed (connector disabled without `--terms-confirmed`) |
| VULCAN Nabor, powiat miński (#59, config `minski`, minskmazowiecki.edu.com.pl, `official_public`) | as the shared adapter row; offer 2026/27 reported as partial, so seats and subjects may be `null` | thresholds (unknown; 'zakwalifikowani' and 'przyjeci' stay separate) | Config and synthetic tests only; layout and terms not verified (BIP requires source and time attribution); connector disabled without `--terms-confirmed` |
| Powiat wolominski (#89; config `wolominski` of the same adapter) | nothing yet: the organ running the schools and the admission system are unknown, so the entry has no URL or `source_kind` | everything | Entry is `unresolved`: parses synthetic fixtures only, the connector refuses it; needs the operator to find an official source and confirm terms |
| VULCAN Nabor, powiat otwocki (#63, config `otwocki`, otwock.edu.com.pl, `official_public` assumed) | as the shared adapter row; offer 2026/27 reported as partial, so seats and subjects may be `null` | thresholds (unknown; none produced) | Config and synthetic tests only; terms and portal ownership unverified |
| VULCAN Nabor Mazowsze (powiat nowodworski, #60; shared adapter config `nowodworski`) | school name, class label, extended subjects, seats, admission cycle (assumed table layout) | thresholds (LO 2025/26 range not parsed), street, RSPO id | Config and synthetic tests only; layout of mazowsze.edu.com.pl not checked; terms of reuse not confirmed (connector disabled without `--terms-confirmed`) |
| Powiat grodziski (#52, config `grodziski` of the shared VULCAN adapter) | 5 schools; offer layout as assumed by the adapter | 2026/27 plan only as a scan (OCR or manual entry); thresholds unknown (`null`) | Config and synthetic tests only; `powiatgrodziski.edu.com.pl` not read; terms of reuse not confirmed |
| CKE (matura, EWD) | per-school EWD (publisher to be verified), result reports as PDF/HTML | per-school machine-readable format not confirmed | Snippets only; publisher, format and terms not verified |
| Asseco Omikron areas (powiat piaseczynski first, issue #50) | school name, class (recruitment group) label and code, type, languages, extended subjects, number of classes, official school coordinates | seats, thresholds (no usable values in Omikron; county and school archives are separate sources), school year (operator's choice), RSPO id | Adapter `school-details/omikron_offer.py` (`api` mode for the offer API the page itself calls, parsed from the page's own answers; HTML tables on synthetic fixtures only for other areas) and the shared writer `source_artifacts.py`; `source_kind` `official_public`; terms unconfirmed |
| Asseco Omikron area: powiat legionowski (issue #51; 7 schools, offer 2026/27 partial; same adapter, config `powiat-legionowski`) | school name, class label, profession or profile, seats (empty = `null`) | thresholds (only secondary sources exist, not used), street, RSPO id | Synthetic fixture only (`test_omikron_legionowski.py`); real layout and reuse terms not verified; `source_kind` `official_public` |
| Powiat pruszkowski (Asseco Omikron, issue #68; 7 schools; offer partial, free seats of the 2026 supplementary round) | as the Omikron row, plus `free_seats` (optional column `wolne miejsca`; 0 = none left, empty = `null`) | thresholds (history unknown), RSPO id | Same adapter, one `AREAS` entry `powiat-pruszkowski` with `extra_columns`; synthetic fixtures only; real layout and reuse terms not verified |

Rule (owner, 13 Dec 2026): only official public sources (school and
school-operator sites) are published. Secondary or commercial sources are
skipped. Adapters record this as `source_kind: "official_public"` in the parser
metadata (an equivalent per-record provenance field in the `source` of the
published files).

### Current source terms review (15 Dec 2026, issue #147)

- Warsaw's [plan](https://edukacja.um.warszawa.pl/plan-naboru) and
  [points](https://edukacja.um.warszawa.pl/-/minimalna-liczba-punktow-1)
  pages identify the files, but do not establish reuse conditions. The city's
  [spatial-data conditions](https://architektura.um.warszawa.pl/warunki-ponownego-wykorzystania)
  mention source, dates, modification and notification; their applicability
  to these school files has not been established. Do not claim confirmation.
- The [county XLS](https://piaseczno.pl/wp-content/uploads/2025/02/Punkty-zakwalifikowanych-rekrutacja-zasadnicza-2024-4.xls)
  is on the county's site; the county BIP's
  [reuse link](https://bip.piaseczno.pl/artykul/ponowne-wykorzystanie)
  returned an error. The municipality's separate terms cannot be substituted.
- The [school threshold page](https://t1piaseczno.edupage.org/a/zasady-rekrutacji)
  and [Omikron portal](https://powiatpiaseczynski.e-omikron.pl) do not
  establish reuse conditions in the pages checked. The portal redirects to
  login; access restrictions must not be bypassed.

These observations do not establish either a prohibition or permission.
Each publisher's conditions and any third-party rights still need verification;
retain source links, dates and disclosure of processing. No notice was sent.

Consequences for the contract:

- The owner decided on 15 Dec 2026 not to automatically label non-PLK sources
  `local-only` based solely on the earlier owner decision; this does not
  establish their reuse conditions. Manifest `distribution: null` means
  unknown, not permission or prohibition;
  source details retain unconfirmed terms, source URLs, retrieval time and
  processing disclosure. The frontend recognizes the exact historical
  owner-decision notice and five known source IDs in the current manifest
  without rewriting catalog data;
  other explicit `local-only` restrictions remain visible.
- **Official sources only (owner, 13 Dec 2026):** published data comes only from
  official public sources, namely school websites and websites of the organs
  running the schools (and their admission portals). Secondary or commercial
  sources are not ingested. Adapters record this as `source_kind: "official_public"`
  on the record and in metadata.
- Outside Warsaw every source needs its own adapter, except systems shared by
  several areas (VULCAN Nabor style pages), which use one adapter configured per area. All adapters fill the same
  fields and mark what they could not fill as `null` with `parse_status`.
- The Warsaw files do not share a key with RSPO, so the first join is name and
  district, with address from the plan file once that file is parsed.
- Reuse terms of the Warsaw files, CKE data and the powiat files are not
  verified. Fetching them stays manual or Playwright, never part of CI.

## Validation and tests

- Provide a JSON Schema per file and validate producers' output against it in CI
  with synthetic fixtures only; no real regional data in the repository.
- Fixtures cover: unknown vs zero, `Laureat`, a technikum with a profession, a
  bilingual class, a renamed school (alias), two schools at one address, and a
  school year added without touching earlier years.
- The frontend loads files by `schema_version` and ignores unknown fields.

## Status of the implementation

Done: the JSON Schemas for `schemas/*.json`, the first consumer (frontend classes view), and for Warsaw (issue #103) the shared id function (`school-discovery/school_id.py`), the `schools.json`/`classes.json` writer (`school-details/warsaw_artifacts.py`), producer-side schema checks in CI (`schema_check.py`, synthetic data), coordinates through the self-hosted Photon, and local-only publication into `school-data/current` (`publish_school_data.py`, compose service `school-data`). Not done: RSPO ids and address confirmation, writers for the other non-Warsaw adapters (a shared writer, `source_artifacts.py`, exists and is used for Omikron powiat piaseczynski; the other adapters still need their offer documents), public publication (gated on the terms), and a `PW` class type in the enum (written as `class_type: null` with `class_type_code` for now).
