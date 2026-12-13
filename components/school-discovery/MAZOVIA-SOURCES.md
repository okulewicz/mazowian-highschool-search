# Mazovia admission sources survey (round 6)

Read-only desk research from 13.12.2026, one agent per county plus the cities
with county rights. Pages were read normally; 403/406/CAPTCHA were not
bypassed. Nothing was sent to any institution and nothing was ingested.
Reuse terms are **unconfirmed** everywhere unless stated, so no regional data
may be published (see the publication gate in
[school-data-format](../school-data-format/ARCHITECTURE.md)).

Legend: school counts are what the survey found, not a confirmed complete
list. "Thresholds" are historical minimum/maximum class thresholds; `unknown`
means no official public source was found. Secondary services (dostanesie.pl,
axsliceum.pl, waszaedukacja.pl, rankingedukacji.pl) either reserve rights or
forbid automated download, so they are leads, not ingest sources.

## Recruitment systems (what an adapter would have to cover)

| System | Counties / cities |
|---|---|
| VULCAN Nabór (`*.edu.com.pl`) | grodziski, garwoliński, miński, nowodworski, sochaczewski, ostrowski, otwocki, wyszkowski, kozienicki, lipski, węgrowski, ciechanowski, Ostrołęka, Radom (separate Vulcan app) |
| Asseco Omikron (`*.e-omikron.pl`, `*.pzo.edu.pl`) | legionowski, mławski, pruszkowski, piaseczyński, Siedlce, Warsaw |
| Nabór PCSS (`nabor.pcss.pl/<city>`) | płoński, żyrardowski |
| eNabór / ZETO | radomski |
| `nabory.pl` (vendor unknown) | Płock |
| School-run, no shared system | białobrzeski, ostrołęcki, makowski, łosicki, przysuski, szydłowiecki, płocki, grójecki, sierpecki, sokołowski, zwoleński, żuromiński, warszawski zachodni, wołomiński, siedlecki, gostyniński, przasnyski, pułtuski |

One adapter per system would cover several counties, but each needs
confirmed terms first and several portals need JavaScript rendering.

## Per county

This is a reconnaissance survey, not a source registry: the figures use different units and years per row, and concrete source URLs, owners, formats, granularity, update dates and technikum coverage are tracked in the per-area issues (#50-#90) and recorded in the school-data-format source table when an adapter is added.

| Area | System / URL | Schools found (unit varies, stated per cell) | Offer (year as stated per cell; unstated = unknown) | Thresholds | Reuse terms |
|---|---|---|---|---|---|
| Warsaw | Asseco Omikron; plan naboru XLSX | 325 plan rows | plan only, no extended subjects | official PDF (parsed locally) | unconfirmed |
| Piaseczno | Omikron `powiatpiaseczynski.e-omikron.pl` | county offer HTML 42 classes / 1037 seats (2025/26) | plan naboru PDF/XLS | 2024/25 XLS returned 403; Technikum 1 publishes minima of admitted | BIP page missing |
| legionowski | Omikron | 7 | partial | only secondary sites | unconfirmed |
| grodziski | VULCAN | 5 | scanned plan | unknown | unconfirmed |
| garwoliński | VULCAN | 8 | flipbook | unknown | unconfirmed |
| płoński | PCSS | 6 | profiles in PCSS | unknown | rights reserved |
| żyrardowski | PCSS | 7 | partial | unknown | unconfirmed |
| kozienicki | VULCAN-like | 2 (incomplete) | partial | I LO requires 90 pts (criterion, not threshold) | unconfirmed |
| radomski | eNabór | 6 | partly public | unknown | unconfirmed |
| Radom (city) | Vulcan, 19 BIP entries | 11 LO + 8 school complexes | 1598 LO / 1550 technikum seats total | secondary archive only | BIP: unconditional with legal limits |
| miński | VULCAN | 8 | partial | unknown | BIP: source and time required |
| nowodworski | VULCAN `mazowsze.edu.com.pl` | n/a | 192 LO / 176 tech. / 120 trade seats | LO Nowy Dwór 2025/26 93.30-132.15 | unconfirmed |
| sochaczewski | VULCAN | 5 | partial | AXS secondary; AXS forbids automated download | unconfirmed |
| ostrowski | VULCAN | 4 | partial | unknown | BIP: source required |
| otwocki | VULCAN | 6 | partial | unknown | unconfirmed |
| wyszkowski | VULCAN | n/a | partial | stat module `wyszkow-stat.edu.com.pl` unverified | unconfirmed |
| lipski | VULCAN portal | n/a | PDFs unread | unknown | unconfirmed |
| węgrowski | VULCAN `powiatwegrowski.edu.com.pl` | 6 | I LO four classes, no seats | unknown | rights reserved |
| ciechanowski | VULCAN `ciechanow.edu.com.pl` | 6 | county PDF 2026/27 | stat module `ciechanow-stat.edu.com.pl` is JS-only | unconfirmed |
| pruszkowski | Omikron | 7 | partial | unknown | unconfirmed |
| mławski | Omikron | 7 | partial | unknown | BIP: source, time, processing |
| Siedlce (city) | Omikron `rekrutacje-siedlce.pzo.edu.pl` | 9 LO + 6 tech. | I LO partial | Technikum 2 minima 35.2-109.1 (snippet) | BIP: source, time, processing |
| Płock (city) | `ponadpodstawowe-plock.nabory.pl` | 13 LO + 10 tech. (catalog 2024/25) | partial | 2025/26 secondary archive | BIP: without conditions unless stated |
| Ostrołęka (city) | VULCAN | 7 LO + 4 tech. | city PDF unread | secondary, unreliable | unconfirmed |
| płocki (rural) | school-run | 2+ | partial | unknown | BIP: source and dates |
| ostrołęcki (rural) | school-run | 7 ZSP + OOW | partial | unknown | unconfirmed |
| gostyniński | unknown | 3 | PDF unread | unknown | unconfirmed |
| grójecki | unknown | own schools | partial | 403 on secondary | unconfirmed |
| białobrzeski | paper | 3 | 3 LO classes | unknown | unconfirmed |
| makowski | school-run | 6 | partial | unknown | unconfirmed |
| łosicki | ZS 3 Edupage | 1+ | technikum 30 seats each | unknown | unconfirmed |
| przasnyski | unknown | n/a | ZSP Przasnysz LO 30 seats each | unknown | unconfirmed |
| pułtuski | unknown | 3 (incomplete) | PDF unread | unknown | unconfirmed |
| przysuski | school-run | 3 | DOC | unknown | unconfirmed |
| szydłowiecki | school-run | 2 | partial | unknown | unconfirmed |
| zwoleński | LO unknown; ZSR-T no e-recruitment | 2 | LO four classes, no seats | unknown | secondary terms forbid bots |
| warszawski zachodni | school-run | 4 | Błonie I LO three classes | unknown | BIP: 2012 order, content unknown |
| siedlecki (rural) | unknown | 3 (special) | unknown | unknown | BIP: privacy limits |
| sierpecki | school-run | 5 | LO Sucharskiego five profiles as images | unknown | © school |
| sokołowski | school-run | 5 | I LO four profiles | unknown | rights reserved |
| wołomiński | unknown | 5 (incomplete, Wikipedia) | unknown | unknown | unknown |
| żuromiński | school-run | 4 | ZST-Z trades | unknown | unknown |

## Conclusions

- Official, machine-readable historical thresholds are essentially absent
  outside Warsaw; plan for `null` thresholds and thin history.
- Seats and extended subjects live in per-school pages, PDFs and flipbooks.
  Coverage will be partial and manual for most counties.
- Priority for adapters after terms are confirmed: VULCAN (largest group),
  then Omikron (Warsaw, Siedlce, Piaseczno, Legionowo, Pruszków, Mława).
- Several BIP pages require stating source and retrieval time and noting
  processing; the data format already carries `source_url` and `retrieved_at`.
- Open owner-level items: whether to contact counties for terms (nothing is
  sent without the owner) and whether to prioritise the VULCAN adapter.
