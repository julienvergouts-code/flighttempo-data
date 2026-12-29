# FlightTempo — free global data source decisions

**Purpose:** build one worldwide FlightTempo reference and weather system using free sources, while keeping source provenance, licence conditions, coverage and confidence visible. This repository is not an approved operational navigation database.

## Hard boundaries

- No paid feeds or paid subscriptions in the default product.
- No unlicensed redistribution, reverse engineering or repackaging of proprietary simulator/vendor data.
- Keep the existing worldwide legacy X-Plane/FlightGear baseline for development and route-graph continuity. It is stale (legacy 2012.08 snapshot) and must never be labelled current AIRAC or operational.
- Keep published IFR procedures, legacy navigation records, VFR reference geometry, observed ADS-B tracks and generated route suggestions as distinct data classes.
- An observed route is not a published airway, SID, STAR or procedure. Do not derive or label procedure legs from traffic density.
- Do not fabricate missing fixes, procedure legs, weather hazards or source validity.

## Active Sky / HiFi

Active Sky is a **weather and simulation integration**, not a navigation database.

- Active Sky FS advertises a third-party API for weather lookup, effects, mode control and weather-condition control. The product page confirms API integration, but does not publish the actual endpoint/schema on the public page.
- Active Sky XP 12 documents an HTTP API; its API documentation is installed locally in the product's Program Files Documentation folder.
- The Active Sky FS / XP12 API must be treated as an optional **local user-owned simulator adapter**. It may read weather exposed by the user's running licensed installation for personal simulator use.
- Do not extract HiFi DataNet backend data, bypass its login, scrape private endpoints, proxy the feed as a FlightTempo public weather service, or commit Active Sky outputs to the public repository without explicit written permission from HiFi.
- Keep all Active Sky output tagged provider=HiFi Active Sky, scope=local_simulator, with simulator product/version, request time, weather mode (live/historical/custom), and validity timestamp where the API provides them.
- Never use simulator weather as operational weather or dispatch/flight-planning authority.

Official references:
- Active Sky FS: https://hifisimtech.com/asfs/
- Active Sky XP 12 API information: https://hifisimtech.com/asxp12/
- HiFi developer services / custom API integrations: https://hifisimtech.com/services/

## Free aviation weather sources to implement

### 1. DWD aviation turbulence (EDP) and icing (ADWICE)

The DWD aviation product catalogue (status 1 October 2025) lists both turbulence EDP and ADWICE polygon data as free of charge for aviation:

- EDP: GeoJSON vector polygons, EU and global coverage, three severity levels (moderate, severe, extreme), T+0 to T+36 in hourly steps, refreshed every 6 hours, 36 pressure levels from FL100 to FL450.
- ADWICE: GeoJSON vector polygons, EU and global coverage, severity levels, T+4 to T+36 in hourly steps, refreshed every 6 hours, 41 pressure levels.
- The catalogue says these products are accessed through configured DWD GeoServer WFS layers.
- DWD SWIM documentation lists candidate layer names including dwd:ICON_ADWICE_POLYGONE_GLOBAL, dwd:ICON_ADWICE_POLYGONE, dwd:ICON_EDPP_POLYGONS, dwd:ICON-Turbulenz-Polygone, and dwd:ICON-EU-Turbulence-Polygons.

**Important access gate:** the catalogue's "free for aviation" pricing is not by itself a public redistribution licence. The SWIM/MET-CEUS registry describes subscription and HTTP Basic authentication for its protected service. Before app-side direct access or public caching, test the exact WFS layer and obtain written confirmation of the allowed use, commercial-app display, caching and redistribution terms. Do not assume every listed layer is anonymous/public.

Sources:
- DWD aviation product catalogue: https://www.dwd.de/EN/specialusers/aviation/download/services/wafor/productlist_aviation_download.pdf
- DWD SWIM layer inventory: https://swimt.dwd.de/swim_docs/reference/service_transition.html
- DWD GeoServer: https://maps.dwd.de/geoserver/ows
- MET-CEUS service registry: https://eur-registry.swim.aero/service-description/met-ceus-en-route-hazardous-meteorological-polygon-service

### 2. NOAA Aviation Weather Center API

Suitable for current terminal weather and official aviation warnings:

- METAR: worldwide
- TAF: worldwide
- SIGMET: worldwide
- PIREP/AIREP: primarily US and North Atlantic
- G-AIRMET: contiguous US; AIRMET: Alaska

The official API recommends cache files for broad queries, limits requests to 100/minute and most endpoints to 400 results. Use a descriptive User-Agent and sensible refresh intervals. Do not describe the limited PIREP/AIRMET coverage as global.

Sources:
- API: https://aviationweather.gov/data/api/
- API use and restrictions: https://aviationweather.gov/data/api/

### 3. Open-Meteo global pressure-level winds and temperatures

A metadata-only probe succeeded at EBBR on 17 November 2026. The free API returned 24 hourly forecast points at 300, 250, 200 and 150 hPa for wind speed, wind direction, temperature and geopotential height.

- This fills the global multi-level wind/temperature profile gap and supports a forecast timeline.
- It is numerical weather prediction, not an aviation turbulence or icing product.
- A vertical wind-shear calculation may be displayed only as a clearly labelled model-derived, non-operational indicator, never as EDR/CAT.
- The hosted free API is non-commercial only and the data requires CC BY 4.0 attribution. Commercial use needs a separate licence or a different/self-hosted source arrangement.

Sources:
- API documentation: https://open-meteo.com/en/docs
- Terms: https://open-meteo.com/en/terms
- Data licence: https://open-meteo.com/en/license

### 3. WAFS turbulence / icing grids

The official WAFS products provide global gridded turbulence and icing forecasts. WIFS access requires registration and eligibility (international flight operations or support to them), and credentials/API access. This is not an anonymous, no-account public feed, so it is not part of the free-by-default pipeline unless the user independently qualifies and the access terms permit the intended app use.

Sources:
- WAFS SIGWX: https://aviationweather.gov/sigwx/help.html
- WIFS eligibility: https://connect.aviationweather.gov/wifs/

## Free navigation / traffic sources

### OpenFlightMaps (OFMA)

- OFMA's General Users' License explicitly allows commercial use and derivative databases, subject to its conditions.
- Attribution is required.
- Alterations to OFMA data used in a public derivative/collective database must be communicated or contributed within the stated licence period (15 days in the current licence text); the application must provide an end-user mechanism for error reports/corrections.
- OFMA explicitly says its data is not certified and must not be used as a primary navigation source.
- Its stated mission is VFR aeronautical mapping. Treat its routes as VFR reference geometry; do not turn them into IFR SIDs/STARs or airways.
- The current downloads index lists regions including Belgium (EB), Germany (ED), France (LF), Netherlands (EH), Denmark (EK), Italy (LI), Austria (LO), and others. Current region pages must be checked individually; a map preview is not proof that a machine-readable data export is available for that region.

Sources:
- Downloads/regions: https://openflightmaps.org/downloads/
- FAQ: https://openflightmaps.org/faq/
- GUL: https://www.openflightmaps.org/live/downloads/20150306-GUL.pdf

### ADS-B observed routes

- adsb.lol offers an API under ODbL 1.0. Anonymous access is rate-limited (500 requests/day per IP); free adhoc keys are available subject to the provider's request process and ODbL explanation.
- Use only for **observed traffic tracks/corridors** and keep timestamps, aircraft identifiers where lawful, source, and observation count.
- Do not call the output a published airway, SID, STAR, route clearance or procedure.
- ODbL obligations (attribution and share-alike for derivative databases/produced works) must be implemented before publishing an aggregated track database.
- OpenSky is not the default source because commercial-use permission was not established in the earlier review.

Sources:
- adsb.lol API / licence: https://www.adsb.lol/docs/open-data/api
- free key and ODbL conditions: https://www.adsb.lol/request

## Existing navigation data that remains in place

- OurAirports airport/runway/navaid data: CC0/Public Domain as stated by provider; refresh through the existing pipeline.
- Legacy global X-Plane/FlightGear fixes, navaids, airway segments and corridor graph: retained as stale development baseline, clearly labelled and not operational.
- FAA CIFP: current US NAS procedure test/reference data only; not Europe or worldwide procedures.
- French SIA XML: open reference data, but do not assume it contains complete SID/STAR/approach legs.
- National AIP / EAD / simulator / Jeppesen data: do not redistribute without a verified licence covering the intended use.

## Implementation order

1. Pipeline reliability repair completed on 17 November 2026: queued workflows now check out the latest main branch instead of a stale triggering SHA; airline-only changes no longer trigger the navigation rebuild; the global airline directory is preserved by navigation manifest refreshes and covered by a regression test. The main navigation refresh and airline directory publication both passed after the fixes.
2. Probe the DWD WFS GetCapabilities endpoint, confirm the exact EDP and ADWICE layers, anonymous/authenticated access, schema, timestamps, forecast levels and pagination. Keep the first probe as a non-publishing test.
3. Confirm DWD's rights for use in a public FlightTempo app, caching and redistribution. If only licensed-user consumption is allowed, integrate as a user-provided/local provider rather than a shared public feed.
4. Add NOAA global METAR/TAF/SIGMET retrieval with bounded requests, caching and freshness timestamps.
5. Add OFMA VFR data only after confirming machine-readable downloads and implement attribution + user error reporting/change feedback.
6. Add adsb.lol observed-track collection only after implementing ODbL attribution/share-alike and retention controls.
7. Keep Active Sky as an optional local simulator adapter, separate from the shared weather backend.
8. Only enable app capabilities once source access, rights, coverage, freshness and validation all pass.

## Required data labels in the app

Every record should carry provider, dataset, source_url, retrieved_at_utc, valid_from_utc / valid_to_utc when supplied, forecast_reference_time_utc / forecast_lead_hours for forecasts, horizontal_coverage, vertical_level / flight_level when applicable, license_id, and data_class.

Recommended data_class values:
- published_ifr_procedure
- legacy_navigation_reference
- vfr_reference_geometry
- observed_adsb_track
- weather_observation
- weather_forecast
- weather_hazard_polygon
- simulator_local_weather

No weather or traffic layer should silently upgrade the status of a navigation dataset.

## Navdata source sweep, 2026-12-27

Timeboxed sweep. No data was imported and no published dataset changed.

**Four gates:** (1) machine-readable navdata, (2) explicit permission for commercial redistribution, (3) AIRAC or other stated update cadence, (4) official provenance.

**Verdicts:** `GO` passes all four. `GO*` passes with the stated caveat. `ASK` needs written confirmation. `NO` terms or content rule it out. `OPEN` not established.

**Evidence:** `R` official page or file read on this date. `E` official text seen only as a search excerpt. `H` recorded from a research handoff, not re-checked. "Not found" means a short search found nothing, not that nothing exists.

### Ready or nearly ready

| Source | Content | Gate 2 wording | Cadence | Verdict | Evidence |
|---|---|---|---|---|---|
| US FAA CIFP outside area code `USA` | SID, STAR, approaches for Alaska, Hawaii, Guam and Northern Marianas, other US Pacific, Puerto Rico, American Samoa | US government public domain | AIRAC | `GO`, parser change needed (below) | R |
| Sweden, LFV Digital AIM WFS (`daim.lfv.se/geoserver/wfs`) | Waypoints, designated points, VOR, DME, NDB, RNAV routes, CTR, TMA, restricted and danger areas, VFR holdings, CTR entry/exit points. No SID or STAR layer seen | Service metadata: all services CC BY 4.0 | Not stated in the official text read; third parties report every AIRAC | `GO*` | R (licence, layers), E (cadence) |
| Spain, ENAIRE AIP data sets (AIXM 5) | En-route, airspace, aerodromes, obstacles. No procedure data set listed | Legal notice authorises access, use, reuse and redistribution of AIS data with no prior permission; refers to third-party products built on it. The word "commercial" is not used. Attribution, AIRAC cycle and a "modified" notice required; must not be presented as official | AIRAC | `GO*` | R (terms, index). Data files not opened: the site answered 403 to a scripted download |
| Netherlands, LVNL | Per handoff | CC BY 4.0 | Not recorded | `GO` | H |
| Luxembourg, ANA | Per handoff | CC0 | Not recorded | `GO` | H |
| France overseas, SIA | Already imported (`navigation/sia_overseas`): fixes, navaids, airway segments, airspace for Antilles, Guiana, Saint-Pierre-et-Miquelon, Réunion, New Caledonia and Pacific, French Polynesia. No overseas SID or STAR imported | Licence Ouverte, commercial reuse with attribution | AIRAC, cycle of 2026-12-24 in the repository | `GO` | R (repository metadata) |
| South Korea, data.go.kr (MOLIT Air Traffic Center) | CSV/API: fixes (734 rows), navaids (80), airway segments (298), airspace (453). No SID or STAR data set found | Data set pages: free, "no restriction on scope of use". The Korean AIP separately requires permission for profit use, so this covers only these data sets, never the AIP | Yearly; last dated 2025-08, next due 2026-08 passed | `GO*`, stale: never label current AIRAC | R (fix set: E) |

The Korean aeronautical map WMS/WFS on the same portal is non-commercial, no derivatives (`NO`, E).

### US Pacific and Alaska: filtered out by our own parser

`pipeline/publish_faa_cifp_procedures.py` keeps only `line[1:4] == "USA"`. The FAA file of 2026-12-24 also holds (distinct airport and procedure pairs, primary records):

| Area code | SID | STAR | Approach | Airports seen |
|---|---|---|---|---|
| CAN (mostly Alaska) | 68 | 19 | 395 | 151, including PANC; also 2 `CY` and 1 `CZ` Canadian airports |
| PAC | 29 | 17 | 98 | 22, including PHNL, PHOG, PGUM, PGSN, PTRO |
| LAM | 12 | 5 | 20 | 8, including TJSJ |
| SPA | 0 | 0 | 5 | NSTU |

`PAC` also has 1 `PM` airport. A fix should filter on the airport, not only the area code, and decide on the Canadian airports.

### Ask before using

| Source | Why it is not cleared | Evidence |
|---|---|---|
| Kazakhstan, Kazaeronavigatsia | AIP data set and instrument procedure data sets in AIXM 5.1, free, by email request to `aip@ans.kz`. Marked "intended for aeronautical purposes"; no commercial redistribution grant | R |
| Taiwan | ANWS website data is under the Open Government Data License (commercial allowed). The eAIP is on the CAA site, and no statement that the licence covers it was found | R, E |
| Brazil, DECEA AISWEB and GeoAISWEB | Current API terms: non-exclusive, revocable licence to access, consult and use; attribution required; silent on commercial redistribution. An older policy charged for commercial API use. No licence seen for the WFS layers | R, E |
| Finland, Fintraffic ANS | Data free for refining; resale of AIS products "as such" needs an agreement. The INSPIRE air traffic network set is CC BY 4.0 but barred from flight planning | E |
| Austria, Austro Control | eAIP and spatial data portal: commercial use needs written consent. GEN 3.2 puts AIP charts under CC BY 4.0. A third-party project says AIP content is CC BY 4.0 by Austro Control's confirmation; not verified | R, E |
| Indonesia, AirNav | New e-AIP with an AIP data set (December 2026); terms not read | E |

### No usable source

| Country | Result | Evidence |
|---|---|---|
| United Kingdom | NATS AIXM data sets: "Commercial restrictions: Not for resale" | E |
| Poland | AIXM data set for subscribers; no redistribution or commercial use without written permission | E |
| Portugal | No reproduction without written permission | E |
| Ireland, AirNav (eAIP on `airnav.ie`) | Read 29 December 2026 (edition 26 November 2026): public HTML with ENR 4.4 points, ENR 3 routes and more, no login seen. GEN 3.1 digital data sets are obstacles only. No reuse licence found in GEN 3.1 or the site disclaimer; the IAA VFR chart (AIC 015/2026) forbids commercial reuse. Used only to check 2012 point positions; nothing copied | `ASK`, not for import without written permission | R (ENR 4.4, GEN 3.1, disclaimer), E (chart) |
| Norway | Written permission from Avinor needed (checked 2026-12-23); drone-zone data under NLOD is not navdata. AIXM download only planned or on request | E |
| Switzerland | FOCA open data found covers charts, obstacles and drone zones; skyguide gives AIXM on request. No open fixes or procedures found | E |
| Belgium | No open data set found | E |
| Italy | No open data set found | E |
| Czechia | GEN 3.1.6 lists obstacle and terrain sets only; obstacles on request | E |
| Mexico, Chile | No open machine-readable navdata found | E |
| Colombia | AIP data set page offers obstacles and sunrise tables as XLSX; licence not read | E |
| Argentina | Spreadsheets on the ANAC data catalogue page not opened; AIP is PDF | E |
| Japan | AIS Japan terms not read | E |
| India | AAI copyright, prior approval needed (see `procedures/asia/README.md`) | E |
| Malaysia | Digital data sets may not go to third parties without consent | E |

### Middle East, Asia and Pacific: extra pass (VFR, IFR, navaids, STAR)

| Country | Result | Evidence |
|---|---|---|
| Qatar, Jordan, Sri Lanka, Mongolia | All rights reserved or no redistribution without written permission: `NO` | E |
| Israel | No redistribution or publication without consent: `NO` | E |
| Hong Kong, Thailand | No redistribution without written authorisation: `NO` | E |
| Nepal | Copyright applied to AIS products: `NO` | E |
| Saudi Arabia, Oman | Open data licences allow reuse (Oman: CC BY 4.0 on the national portal), but only traffic statistics were found, no navdata | E |
| Bahrain | Free AIP with VFR reporting point chart; copyright, no open licence found | E |
| Kuwait, Türkiye, Iran, Iraq, Lebanon, Vietnam, Pakistan, Bangladesh, Macau, Papua New Guinea | `OPEN`: terms not read or source not found | E |

**VFR outside Europe:** no official, commercially reusable VFR data set was found for the Middle East or Asia. The OpenFlightMaps regions seen are mostly European (plus South Africa). OpenAIP covers these areas but is non-commercial.

### Closed, not re-investigated (all `H`)

- **Paid or commercially restricted:** EUROCONTROL FRA, DFS Germany WFS, Airservices Australia GA data, NAV CANADA, Eastern Caribbean (T&TCAA), Morocco (ONDA), Russia (CAI), PreFlight NZ free tier, flight-simulator, Navigraph, VATSIM and OpenAIP free-tier sources.
- **No open commercial navdata:** New Zealand, Fiji, Philippines, Iceland, Greenland, China, Egypt, United Arab Emirates, Dutch Caribbean, Cayman Islands.
- **Not navdata:** Singapore SLA cadastral airspace, Geoscience Australia aviation facilities.

Two points where the repository differs from this list:

- OpenAIP layers and EUROCONTROL FRA points are still published in the app manifest, marked personal use only. They must be removed before any commercial release.
- The imported German data is the DFS AIXM download from `aip.dfs.de` (CC BY 4.0, see `docs/dfs_germany.md`), not the rejected DFS WFS. It stays.

### Order of work suggested

1. FAA Pacific, Alaska and Caribbean procedures (parser filter).
2. Sweden LFV import.
3. Spain ENAIRE import, after opening the data files.
4. Netherlands and Luxembourg, after recording the licence pages and formats.
5. South Korea, only with a visible "yearly snapshot" label.

### Second pass, same day

| Source | Finding | Verdict | Evidence |
|---|---|---|---|
| Netherlands, LVNL | GEN 3.1 of eAIP AIRAC AMDT 10-2026: "No electronic data sets are available." This replaces the handoff `GO` above | `OPEN` | R |
| Luxembourg, data.public.lu | INSPIRE CC0, updated 2026-12-10: 77 designated points (57 not already held), 6 navaids without frequencies, SID/STAR as unlinked two-point lines with no fix sequence or terminator. No update cycle stated. Not imported | `GO*`, fails cadence | R (files) |
| South Africa, ATNS "RSA DATA" KMZ | File dated 2026-12-23: 400 waypoints, 101 navaids (VOR 50, ILS 49, NDB 2), 219 route entries, 348 airspaces. No SID or STAR. Page: "may be freely copied, manipulated, adapted or combined"; neither commercial use nor redistribution is named; site terms read cover charges only. Not imported | `ASK` | R (page, file, terms) |
| Latvia, LGS | AIXM 5.1 AIP data set (routes, waypoints, navaids, airspace), AIRAC; registered users on request; no reuse grant read | `ASK` | R |
| Slovakia, Hungary, Lithuania | Only obstacle and terrain data sets seen | no navdata | E |


## Navdata source sweep, 2026-12-28 (regions not covered before)

Same four gates and evidence letters as above. Nothing was imported. "Not found" means a short search found nothing.

| Source | Finding | Verdict | Evidence |
|---|---|---|---|
| Georgia, Sakaeronavigatsia (`ais.airnav.ge`) | Free AIXM AIP data set, AIRAC (24 DEC 2026): 83 designated points, 2 VOR, 12 DME, 3 NDB, 43 route segments, 110 airspaces. File metadata: "For aviation use only", "subject of copyright (ref ICAO Annex 15, 2.4)", classification "restricted". Terms page grants no reuse | `ASK`, not usable without written permission | R (file, pages) |
| Dominican Republic, IDAC | AIS copyright policy forbids reproduction or commercial use without written permission | `NO` | R |
| Argentina, ANAC data catalogue | The spreadsheets are data-field definitions (catalogue template), not route or point data | no navdata | R |
| Bolivia DGAC, Colombia Aerocivil catalogue pages | Same kind of catalogue spreadsheets listed; files not opened | no navdata | E |
| Albania, Albcontrol | eAIP free to read; only obstacle data sets offered | no navdata | E |
| Croatia | AIM portal for registered subscribers; data sets "under way" | `OPEN` | E |
| Greece | GEN 3.1.6 reported as NIL | no navdata | E |
| Bulgaria, Romania, Slovenia | Third-party report of request-only or restricted reuse | `OPEN` | E |
| Central America (COCESNA), Panama, Cuba | AIP free to read; no data set or reuse grant found | `OPEN` | E |
| Kenya, Uganda | AIP sold by subscription or on a portal; no open data found | `OPEN` | E |
| Tanzania, Zimbabwe, Namibia, Ecuador, Peru, Uruguay, Paraguay, North Macedonia, Bosnia and Herzegovina, Armenia, Azerbaijan, Uzbekistan, Kyrgyzstan, Serbia, Moldova, Cyprus, Malta, Estonia, Denmark | No openly licensed navdata found; several have a free eAIP | `OPEN` | E |

### Rest of Asia, same day

| Source | Finding | Verdict | Evidence |
|---|---|---|---|
| Indonesia, AirNav (`pia.airnavindonesia.co.id`) | e-AIP and AIP data set launched 14 December 2026. Public pages (home, about, services, registration) state no reuse terms, only a footer copyright; access needs a registered account (the form asks for licence number and company). No account was created; data set not opened | `ASK`, terms unseen | R (pages), E (launch) |
| Japan, AIS Japan | Site footer shows ministry copyright; policy page not read | `OPEN` | R (footer) |
| Vietnam, VNAIC | Home page shows news and a login; no data set or terms seen | `OPEN` | R |
| Pakistan | Page tried returned an error | `OPEN` | R |
| Cambodia, Laos, Myanmar, Brunei, Maldives, Bhutan, Tajikistan, Turkmenistan, Bangladesh | No open data set or terms found | `OPEN` | E |
| Afghanistan, North Korea, Timor-Leste | Not searched | `OPEN` | - |
