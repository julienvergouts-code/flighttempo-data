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


## Candidate: FAA Digital Obstacle File (DOF / DDOF)

**Status:** `verified` as a public-domain source; parser implementation is a separate engineering spike and is not yet a production dataset.

- Provider: FAA Aeronautical Information Services, Obstacle Data Team.
- Data class: `obstacle_reference` (man-made obstacle points); keep separate from fixes, navaids, airways, procedures and airport surfaces.
- Formats: fixed-width ASCII `.DAT`; FAA also publishes a daily CSV package for DDOF. The 56-day ZIP contains `DOF.DAT`, `CHG.DAT` and 57 state/territory/region files.
- Cadence: 56-day DOF plus daily DDOF and daily change file. The 56-day product is the initial cycle-pinned integration target; daily feed is a later refresh option.
- Coverage: United States and territories, with limited coverage in Canada, Mexico, Bahamas, Caribbean and Pacific areas. Do not label it global.
- Datum/heights: WGS 84; AGL and AMSL heights in feet.
- Identifier: OAS number is composed of a two-character state/country code, hyphen, and six-character obstacle number.
- Verification: current FAA DOF readme (21 May 2026) defines `O` as verified and `U` as unverified. Retain both with an explicit boolean/status field; do not silently discard U records. Default verified-only display/filter; unverified records must remain visibly marked and excluded from any verified-only layer.
- FAA documentation discrepancy: an older FAA FAQ says `V` for verified, while the current May 2026 DOF readme and its fixed-width field definition specify `O`. Treat `O`/`U` as the current DOF.DAT contract; unknown values must be preserved as unknown and reported, not coerced.
- Rights: FAA FAQ states the DOF is public domain and has no use restrictions, but says the data may not be changed. Record `commercial_use_allowed=true` and `commercial_redistribution_allowed=true` for the public-domain source, while separately recording `source_data_modification_allowed=false` pending a more specific written interpretation. Preserve the source record and raw package; any normalization/indexing must be a derived representation with reversible source provenance, not an edit to the source files.
- Official references:
  - Product and cadence: https://www.faa.gov/air_traffic/flight_info/aeronav/digital_products/dof/
  - Daily DOF / CSV / daily change: https://www.faa.gov/air_traffic/flight_info/aeronav/Digital_Products/DailyDOF/
  - Current DOF format readme (21 May 2026): https://www.faa.gov/AIR_TRAFFIC/FLIGHT_INFO/AERONAV/DIGITAL_PRODUCTS/dof/media/DOF_README_05-21-2026.pdf
  - Public-domain / no-change FAQ: https://www.faa.gov/air_traffic/flight_info/aeronav/obst_data/doffaqs/

## Candidate: ENAIRE AIP Digital Data Sets (AIXM 5)

**Status:** `terms-unverified` for commercial redistribution; do not import or bundle until the dataset-specific terms are confirmed.

- Provider: ENAIRE AIS, Spain.
- Machine-readable products: AIXM 5 datasets for Airspace, En-route, public/restricted/temporary Aerodrome/Heliport and obstacle products; terrain is GeoTIFF.
- Currency: ENAIRE states the datasets page provides data in force; AIRAC amendment data is listed separately. Capture the exact dataset edition/effective date from its metadata/checklist on each retrieval.
- Known technical limitations from ENAIRE's own limitations page:
  - AIXM 5 files have been validated since AIRAC 03/20; earlier amendments may contain format errors.
  - Some originator-supplied values exceed AIXM maximum field lengths (VerticalStructure name, Airspace designator/name, AirportHeliport name).
  - Airspace, En-route and Aerodrome AIXM datasets are generated from the same database as the AIP, but ENAIRE advises caution due to the format's relative novelty.
  - If AIXM conflicts with AIP PDF/HTML, the AIP PDF/HTML prevails.
  - AIXM airspace geometry is informative/generalised; the AIP PDF/HTML geometry is normative.
- Rights gate: public availability and AIXM downloadability do not establish commercial redistribution permission. `commercial_use_allowed` and `commercial_redistribution_allowed` remain `null` until the applicable terms or written permission explicitly settle each right. Do not write an importer before that gate passes.
- Official references:
  - Dataset catalogue: https://aip.enaire.es/aip/DatosDigitales-en.html
  - Use and limitations: https://aip.enaire.es/aip/contenido_Datasets/LE_AIP_DS_Limitaciones.html

## Source register rights fields

For every candidate dataset, record these independently (never infer one from the other):

- `commercial_use_allowed`: whether commercial use/consumption is permitted.
- `commercial_redistribution_allowed`: whether redistribution, bundling, caching or serving the data to app users is permitted.
- `source_data_modification_allowed`: whether the source terms permit changing the source data itself; keep separate from transformations required for parsing/indexing.
- `licence_evidence_url`: direct URL to the exact terms/product licence, not merely a portal landing page.
- `licence_reviewed_at`: date the terms were checked.
- `status`: one of `verified`, `rejected-paid`, `rejected-non-commercial`, `terms-unverified`, `false_positive`.
- Unknown rights must be `null`, not `false` and not assumed from free access. Do not publish a dataset while required rights remain unknown.


## Candidate: EUROCONTROL Free Route Airspace (FRA) Points List

**Status:** `rejected-non-commercial` for FlightTempo commercial-app redistribution unless EUROCONTROL grants express written permission.

- Product: monthly ECAC FRA points list, distributed as an XLSX reference list.
- Free download does not mean open redistribution. EUROCONTROL's general Terms of Use state: “You may not, except with our express written permission, distribute or commercially exploit the content of this website.”
- For FlightTempo, do not bundle, mirror, cache for app distribution, or serve the FRA points list to commercial-app users without written EUROCONTROL clearance that explicitly covers redistribution in the app.
- Register rights: `commercial_use_allowed=false` and `commercial_redistribution_allowed=false` for the current unlicensed use case. If EUROCONTROL later grants written permission, retain the evidence and revise both fields independently to match the actual scope of the permission.
- The list remains useful for personal/operational reference and research, but it is not an eligible source for the commercial redistribution pipeline under the currently identified terms.
- Evidence:
  - EUROCONTROL Terms of Use: https://www.eurocontrol.int/terms-use
  - FRA points list / route availability material: https://www.eurocontrol.int/publication/free-route-airspace-fra-points-list

## DFS Germany — commercial redistribution hold

**Status:** `terms-unverified` for commercial-app redistribution pending product-specific written clearance.

- Existing repository documentation currently records selected DFS AIXM 5.1 datasets (Routes, Navaids, Waypoints, Service, Airspace, MVA, Obstacles and Instrument Flight Procedure) as CC BY 4.0, while excluding several aerodrome/ground datasets under CC BY-NC 4.0.
- A separate reported DFS Geodata condition says commercial apps/digital products/publications must obtain a licence through R. Eisenschmidt GmbH. These statements may refer to different product families, distribution channels or terms; the current repository evidence does not resolve that conflict.
- Do not infer commercial redistribution permission from the existing CC BY 4.0 note alone. Until the exact source product and applicable terms are reconciled in writing, set both `commercial_use_allowed` and `commercial_redistribution_allowed` to `null` for the disputed datasets and block them from any commercial build.
- Existing records are not deleted or silently reclassified as non-commercial; preserve the current personal-scope handling while the rights audit is open.
- Clearance contact reported for the commercial product route: copyright@eisenschmidt.aero. Obtain written confirmation identifying the exact DFS datasets, intended paid-app use, caching, redistribution, derived formats and attribution obligations.
- Existing evidence to reconcile: https://aip.dfs.de/datasets and the current repository's `docs/dfs_germany.md`.

## LVNL and Luxembourg source tracking

- **LVNL Geoportaal (Netherlands):** retain as a high-priority candidate for IFR/VFR fixes and routes. The reported CC BY 4.0 status and each individual layer's redistribution permission must be supported by direct dataset metadata/licence evidence before import. Do not treat portal-level access as proof for every layer.
- **Luxembourg ANA Transport Networks – AIR:** retain as a supplementary country-level candidate. The reported CC0 status and the exact content of the GeoPackage/KMZ must be verified against the current metadata; do not infer worldwide coverage from this source. Treat ELLX fixes/procedure records as a local patch, not a global procedures feed.


## Caribbean and French Pacific coverage audit

### French overseas territories — existing SIA pipeline, no new source required

**Status:** `verified` under the SIA Licence Ouverte for the current overseas ENR reference datasets; commercial reuse with attribution is recorded in the existing source metadata.

The existing `scripts/import_sia_overseas_enr.py` / `update-sia-france-enr.yml` pipeline already processes the French SIA overseas eAIPs, including:

- `PAC-P`: French Polynesia (NT prefix / Tahiti FIR area).
- `CAR-SAM-NAM`: Guadeloupe, Martinique, Saint-Barthélemy, Saint-Martin, French Guiana and Saint-Pierre-et-Miquelon.

Current repository evidence (AIRAC 13/26; metadata generated 2026-12-26):
- PAC-P: 248 fixes, 19 navaids, 102 airway segments, 9 airspace features.
- CAR-SAM-NAM: 160 fixes, 7 navaids, 80 airway segments, 47 airspace features.

These records are already included in the shared `sia_overseas_*` datasets. Do not create duplicate country-specific imports. The SIA overseas importer documentation describes ENR 4.4 points, ENR 4.1 navaids, ENR 3.2 routes and selected ENR airspace tables. This confirms fixes/navaids/routes/airspace, **not** overseas SID/STAR procedure coverage. Do not claim overseas SIDs/STARs are imported until a separate procedure-table audit proves it.

Licence evidence and current source metadata:
- SIA eAIP explanatory note: https://www.sia.aviation-civile.gouv.fr/media/dvd/eAIP_30_OCT_2025/notice.pdf
- SIA open data / Licence Ouverte: https://www.sia.aviation-civile.gouv.fr/produits-numeriques-en-libre-disposition.html
- Existing importer: `scripts/import_sia_overseas_enr.py`
- Existing metadata: `navigation/sia_overseas/meta.json`
- Existing documentation: `docs/sia_overseas.md`

### US Caribbean — existing FAA coverage

Puerto Rico and the US Virgin Islands fall within the US FAA NASR/CIFP source footprint. Keep them within the existing FAA datasets; do not create a separate Caribbean source. Validate actual record/procedure presence by ICAO location and current cycle rather than assuming every airport or procedure is represented.

Rights: US Government public-domain source; commercial use and redistribution are permitted under the existing FAA source classification.

### Eastern Caribbean — Trinidad and Tobago CAA / Piarco AIS

**Status:** `rejected-paid` for the FlightTempo free-source pipeline.

- The Eastern Caribbean AIP is distributed by TTCAA through an annual subscription/acquisition process. The official 2026 acquisition page states that it is free to specified State civil aviation bodies with exchange arrangements; other subscribers select a purchase option.
- TTCAA's published subscription price is USD 100 for one year, with amendments issued three times per year (plus a stated USD 25 wire-transfer cost for wire payments in the referenced AIC).
- No open commercial redistribution licence for a bundled FlightTempo dataset was identified. A paid eAIP subscription is not permission to redistribute its content.
- Rights for the current unlicensed pipeline: `commercial_use_allowed=false`, `commercial_redistribution_allowed=false`. Reassess only if TTCAA grants written commercial redistribution permission.
- Evidence:
  - Official acquisition form / 2026 subscription: https://caa.gov.tt/eaip-acquisition-form/
  - TTCAA subscription price and terms (AIC A 02/22): https://caa.gov.tt/wp-content/uploads/2022/09/AIC-A-02_22.pdf

### Dutch Caribbean — DC-ANSP / Curaçao FIR and Sint Maarten TMA

**Status:** `rejected-non-commercial` for redistribution in a FlightTempo app without written permission.

- Correction to the initial source assessment: DC-ANSP now publishes both an electronic AIP and structured AIXM digital AIP datasets for Curaçao, Aruba, Sint Maarten, Bonaire, St. Eustatius and Saba. The digital AIP is system-readable and AIRAC-cycle published; it is not merely PDF-only.
- DC-ANSP's Digital AIP page states that all publications are its property and may not be reproduced or distributed in print or electronic form without written permission, except data supplied specifically to be entered into and executed on a computer system for the visitor's exclusive use.
- That narrow personal/visitor-use exception does not authorize redistribution or bundling in FlightTempo.
- Rights for the current unlicensed app pipeline: `commercial_use_allowed=false`, `commercial_redistribution_allowed=false`. Do not download/import the AIXM data into shared or app-distributed datasets without express written permission.
- Evidence:
  - Digital AIP datasets and copyright: https://aim.dc-ansp.org/publications/digital-aip/
  - DC-ANSP eAIP: https://aim.dc-ansp.org/publications/electronic-aip/
  - AIM area of responsibility: https://aim.dc-ansp.org/about-aim/

### Cayman Islands — CIAA / Cayman AIP

**Status:** `rejected-non-commercial` for commercial app redistribution on the currently published terms.

- CIAA publishes its AIP, amendments and digital obstacle/OLS files for MWCR and MWCB.
- CIAA describes the AIP as being for use in international and domestic operations, whether commercial or private. This describes flight-operational use; it does not grant permission to reproduce or redistribute the content in a commercial software product.
- The available digital datasets are obstacle/OLS products, not a verified open machine-readable IFR fixes/SID/STAR feed.
- Do not infer redistribution rights from the fact that the AIP is accessible or that commercial flights may use it.
- Rights for FlightTempo redistribution remain `commercial_use_allowed=false` and `commercial_redistribution_allowed=false` absent written permission covering app distribution.
- Evidence:
  - CIAA Aeronautical Information Services and digital data: https://www.caymanairports.com/aeronautical-information-services
  - CIAA published AIP: https://www.caymanairports.com/upimages/ckeditor/1681720136_GeneralSectionMay182023.pdf

### Caribbean coverage rule

The Caribbean is not one uniform source or licence area. Keep FAA and French SIA coverage in their existing pipelines. Keep TTCAA, DC-ANSP and CIAA as separate source-register entries with their own rights and update cadence. No regional "Caribbean IFR" dataset may be assembled by scraping or combining AIPs unless every contributing authority explicitly permits the intended commercial redistribution.


### French overseas procedure coverage — explicit boundary

The current France procedure metadata is for the `FRANCE` eAIP folder and reports 8,096 SID/STAR legs across 43 airports. The overseas importer is a separate ENR importer and does not parse AD 2 SID/STAR procedure tables. Therefore:
- PAC-P and CAR-SAM-NAM fixes, navaids, ATS route segments and selected airspace are already imported.
- Do not claim Tahiti or French Antilles SID/STAR coverage from those ENR datasets.
- A future overseas procedure extension must explicitly parse the relevant overseas AD 2 procedure data, record document-level coverage/skips, and keep the same SIA Licence Ouverte evidence and AIRAC validity gates.


## Closed discovery sweep — remaining global IFR/VFR navigation sources

**Decision:** close the broad free-global-navdata discovery sweep. Do not spend further engineering time searching for a worldwide open feed unless a new candidate arrives with direct, explicit commercial redistribution terms and machine-readable aeronautical content.

The following candidates were assessed as not eligible for the current free commercial-redistribution pipeline:

| Country / region | Authority | Register status | Reason / boundary |
|---|---|---|---|
| Canada | NAV CANADA | `rejected-paid` | Electronic navigation data packs (navaids, airways, aerodromes and related data) are subscription/licence products. Do not redistribute without an appropriate commercial agreement. |
| Iceland | Isavia | `rejected-non-commercial` | Public eAIP/charts support pilot reference, but no open-licensed machine-readable fixes/SID/STAR feed with commercial redistribution permission has been identified. |
| Greenland | Naviair (Denmark) | `rejected-non-commercial` | Published through the Denmark/Greenland/Faroe Islands eAIP structure; no open commercial-redistribution navigation-data feed identified. |
| Russia | CAI / State ATM Corp | `rejected-paid` / restricted | ARNAD electronic database and RNAV coding material are registered-user/restricted products; no open redistribution permission identified. |
| China | CAAC | `rejected-non-commercial` | No open-licensed IFR/VFR navigation dataset permitting commercial redistribution identified. Public portals found are not a qualifying fix/procedure feed. |
| Morocco | ONDA / SIA-Maroc | `rejected-paid` | eAIP and VFR guide access uses subscription/renewal; no open-licensed machine-readable commercial-redistribution feed identified. |
| Egypt | NANSC | `rejected-non-commercial` | AIP/AIRAC material is copyrighted / All Rights Reserved; no commercial redistribution permission identified. |
| UAE | GCAA / Bayanat | `rejected-low-value` | Open-data portal material identified is statistics, traffic and organization information, not fixes, navaids, airways or coded procedures. |

These classifications describe the sources reviewed and the current evidence; they are not legal opinions on every possible use of each authority's publications. A new written licence or a new dataset with explicit redistribution terms can reopen an individual entry.

### Discovery scope now closed

The current free-source strategy is limited to verified, source-specific coverage rather than a claimed global IFR database:

- **United States and US territories:** FAA public-domain NASR/CIFP and related eligible products.
- **France and French overseas territories:** SIA Licence Ouverte, including metropolitan France and the existing overseas ENR pipeline (CAR-SAM-NAM, PAC-N, PAC-P and RUN). Overseas SID/STAR coverage is not established by the ENR importer.
- **Netherlands:** LVNL Geoportaal remains a high-priority candidate, but each layer's exact licence and redistribution permission must be evidenced before import.
- **Luxembourg:** ANA remains a small-area CC0 candidate; verify the exact current dataset and coverage before treating it as integrated.
- **Germany:** existing DFS datasets remain under the previously documented commercial-rights hold until the CC BY 4.0 versus commercial-app licensing conflict is resolved.
- **OpenFlightMaps:** VFR reference geometry only, under its General Users' Licence conditions; not an IFR SID/STAR source.
- **Other regions:** use only when a new source passes all four gates: machine-readable aeronautical records, explicit commercial redistribution permission, a published update/cycle cadence, and auditable provenance.

Do not describe the resulting dataset as worldwide/current/complete. The repository must continue to distinguish current official regional coverage from legacy 2012 simulator-derived navigation references, personal-use-only datasets, and observed traffic.

### Reopen criteria

Reopen discovery for an individual country/source only when the candidate provides:
1. Actual aeronautical records (fixes, navaids, airways, airspace or coded procedures) in a machine-readable format.
2. Direct licence text or written permission explicitly allowing commercial redistribution / app bundling / serving to users.
3. A documented update cadence or AIRAC currency.
4. Sufficient provenance and coverage metadata to validate and maintain it.

Until those criteria are met, mark the candidate with the appropriate rejection status and stop researching adjacent portals that only publish general GIS, airport statistics, PDFs or non-redistributable AIPs.


## VFR chart, offline-cache and basemap strategy

This is a separate VFR presentation/cache workstream from the closed global IFR source hunt. Offline availability is a delivery mode, not a licence exception: a source must permit the underlying data or rendered tiles to be reproduced, stored and served in the intended commercial app.

### Candidate sources and current rights assessment

| Source | Intended role | Current assessment | Implementation boundary |
|---|---|---|---|
| OpenFlightMaps (OFMA) | European VFR aeronautical overlay / database | verified for commercial use and reproduction under the OFMA General Users' License (GUL), subject to its conditions | The GUL expressly grants commercial use, extraction/re-utilisation, derivative and collective databases, temporary/permanent reproductions and distribution. Offline storage of OFMA-derived content is supported in principle by the reproduction/distribution grant, but must preserve the GUL conditions and must not assume the GUL clears independent third-party rights in individual contents or separate basemap/plate-package components. |
| FAA VFR raster charts (Sectionals, TACs, etc.) | US VFR chart overlay | verified FAA chart product; public-domain treatment applies to US Government-produced chart content, subject to checking each included third-party component | Prefer official GeoTIFF/ZIP chart downloads and package/cache those files locally. Keep chart edition/effective dates and source metadata. Raster chart availability is not a global vector VFR database. |
| LVNL Geoportaal | Netherlands VFR points, areas and airspace layers | terms-unverified for commercial redistribution/offline packaging | Public availability and downloadable WFS/OGC services are confirmed, but the reviewed portal page does not itself establish CC BY 4.0 or grant commercial redistribution. Do not mark as cleared until exact layer metadata/licence text confirms it. |
| OpenFreeMap | Global vector basemap beneath aeronautical overlays | verified for commercial app use and user-triggered offline area downloads under current public-service ToS | Each user-initiated offline download must be at most 3,000 tiles and 50 MB, use at most 4 parallel requests (or MapLibre Native default offline download), and identify the app with a unique User-Agent. Larger areas/long routes must be split into separate user-started downloads within those limits or separately agreed with the provider. Keep required attribution: OpenFreeMap © OpenMapTiles Data from OpenStreetMap. |
| OpenStreetMap standard tile service (tile.openstreetmap.org) | Not selected as FlightTempo offline basemap | rejected for bulk/offline app tile caching under the standard tile usage policy | Do not use public OSM tile servers as a bulk download/offline tile source. This does not prohibit using OSM data under its own licence through an appropriate tile provider or self-hosted pipeline. |
| OpenAIP free tier | Optional user-supplied VFR data only | rejected-non-commercial for bundled commercial use; BYO-key is a separate user-account integration, not a licence workaround | Do not bundle, proxy, mirror or centrally cache free-tier OpenAIP data. A user-supplied key does not automatically grant FlightTempo rights to cache or redistribute; any local caching must comply with the user's own applicable OpenAIP terms and key entitlement. |
| Copernicus DEM / GEBCO | Terrain/elevation underlay | Separate open-data terrain workstream; not VFR aeronautical data | Verify the exact product licence, attribution and redistribution terms for each selected product/version. Use elevation for terrain shading/glide context, not as a substitute for aeronautical source data. |

### OFMA GUL conditions to implement

The official OFMA FAQ confirms that its database is not sourced from OpenStreetMap, that commercial app use is permitted subject to the GUL, and that it is complementary information rather than a primary navigation source. The GUL itself:
- grants commercial use and rights to extract/re-utilise, create derivative/collective databases, reproduce temporarily or permanently, and distribute/make available;
- requires attribution and compliance with its data-alteration reporting provisions;
- requires a suitable mechanism to facilitate user-originated corrections when users can alter OFMA-derived data (for example a prominent direct contribution link/interface, or another OFMA-agreed mechanism);
- does not automatically clear separate rights that may apply to individual contents, fonts, or third-party components.

Product requirements:
1. Show OFMA attribution in map/data credits.
2. Add a visible Report map error / Contribute correction action on OFMA map views, linking directly to the relevant OFMA contributor interface where possible.
3. Preserve source, region, AIRAC/effective date, import timestamp and licence metadata in every regional pack.
4. Keep OFMA as supplementary VFR reference data; do not present it as certified or primary navigation data.
5. For offline packages, retain attribution and licence notice with the package and show the applicable data cycle/age.

### OpenFreeMap offline-cache rules

The public OpenFreeMap Terms of Service (last updated 2026-12-19) expressly permit user offline downloads within the limits above. The app should enforce those limits per user-started download, not silently prefetch a large route corridor in the background. Store tiles on the user's device; stop/back off on provider errors or rate limiting. If FlightTempo needs larger regional packs or centrally hosted tile delivery, use a separately licensed/self-hosted deployment rather than stretching the public-instance allowance.

### VFR architecture recommendation

- Aeronautical overlay: OFMA regional data/tiles for Europe, FAA official VFR GeoTIFF chart packages for the US, and LVNL only after its individual layers' redistribution licence is verified.
- Global basemap: OpenFreeMap vector tiles, with explicit user-started offline downloads constrained by its ToS; alternatively self-host an appropriately licensed OSM-derived dataset.
- Terrain: Copernicus DEM / GEBCO in a separate terrain pipeline with product-level licence and provenance.
- OpenAIP: no centrally bundled or cached free-tier content; optional user-authorized integration only if the relevant OpenAIP account terms expressly permit that use.
- Cache policy: every cached object records source, licence, edition/AIRAC, retrieval time, expiry/refresh policy and attribution. A cache must never outlive a licence or be treated as permission to redistribute.

### Evidence reviewed

- OFMA official licence and FAQ: https://www.openflightmaps.org/live/downloads/20150306-GUL.pdf ; https://openflightmaps.org/faq/
- FAA VFR Raster Charts: https://www.faa.gov/air_traffic/flight_info/aeronav/digital_products/vfr/
- LVNL Geoportaal: https://geoportaal.lvnl.nl/ ; AIS publications / VFR chart viewer: https://www.lvnl.nl/diensten/aip/
- OpenFreeMap Terms of Service: https://openfreemap.org/tos/ ; FAQ: https://openfreemap.org/
- OpenStreetMap tile usage policy: https://operations.osmfoundation.org/policies/tiles/
