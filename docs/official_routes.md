# Official city-pair routes

Routes published by the authorities themselves, in `navigation/official_routes/`, one column layout for all files.
Workflow `update-official-routes.yml` checks daily and changes the files when a new 28-day cycle starts.

| File | Source | Rights |
|---|---|---|
| `faa_preferred_routes.csv` | FAA NASR group PFR | US public domain |
| `faa_coded_departure_routes.csv` | FAA NASR group CDR. Alternatives ATC may assign: never offer one as the default. Optional download, 14 MB (`optionalDownload` in the manifest) | US public domain |
| `aip_routes.csv` | State AIPs, read by hand (`data/official_routes_aip.json`) | Personal use only, reuse not reviewed |
| `aip_route_points.csv` | Every point of those routes in order, with official coordinates, source and date | Personal use only |

## Columns
- `from`, `to`: ICAO codes. Empty when the published id could not be matched to one airport; `from_id`, `to_id` keep that id.
- `route`: as published, without the airports. May begin with a SID name and end with a STAR name.
- `min_fl`, `max_fl`: only when published as clear limits; anything else is in `conditions`.
- `coverage`: `full`, or `partial` when the source covers only part of the flight. Gaps are never filled.
- `unknown_elements`: fixes, airways or procedures in none of our datasets. `legacy_only_elements`: found only in the 2012
  FlightGear set, by name only, so position and airway may differ from today's. Do not draw a route through either without a warning.
- `effective_date`: the date the source states; FAA preferred-route rows can state an older date than the package.

## Drawing an AIP route
Join `aip_route_points.csv` on `from`, `to`, `route_no` and draw the points by `seq`. `airway_from_previous` names the airway that
leads to the point. Positions come from the AIP page named in the row. Each printed leg length is checked against the coordinates;
the build stops when they differ by more than 0.3 NM, unless the source file
explains why (one case: ENVAR-DADON, where the AIP prints 33.3 NM and its own coordinates give 32.8). A point or airway listed there is not flagged as unknown or legacy.
For a `partial` route draw only the listed points: nothing joins the last one to the destination.

## Choosing a route in the app
1. `aip_routes.csv`, or `faa_preferred_routes.csv` matching the level, aircraft type and hours in `conditions`.
2. Otherwise an observed route (ADS-B), labelled as observed.
3. Show the source and date, and "verify before use". An official route is not the filed plan of the day.

## Missing waypoints

A waypoint our open sources lack may be added to `data/aip_waypoints.json`, with the coordinates exactly as the AIP prints them,
the page and its date. Never estimate a position, average ADS-B tracks, or copy from a chart product or simulator. Only the points
a stored route needs. They also go into the navigation database in personal mode.

## World sources, checked 2026-12-22

This repository is public, so storing a table here is republishing it. "Personal use only" does not allow that.

| Country | What is published | Bulk import here |
|---|---|---|
| United States | Preferred routes, coded departure routes | Yes, public domain. Done |
| Brazil | Route playbook, `dasa.decea.mil.br/playbook-publico`. Read 2026-12-22: no route in force for SBRJ-SBSP or SBGL-SBGR, either way, so none stored | Likely: the API page names a Creative Commons licence. Key needed, exact variant and fees unread |
| France incl. overseas | Fixes, navaids, airways (already imported) | Yes, Licence Ouverte. No city-pair table read |
| Thailand | Large city-pair table, ENR 1.10 | No: terms forbid extraction and republishing without permission |
| Malaysia | Flight planning requirements list, ENR 1.8.6 | No: same kind of terms |
| Singapore | Departure routes by airway, AD 2 WSSS | No: one personal copy only |
| Australia | Flight plan requirements, ERSA GEN-FPR | No: view on screen only; paid licence exists |
| Hong Kong | Routes by connecting airway, ENR 1.10 | Not established. Only single facts, by hand, with source |
| Taiwan | Entry point routes, ENR 1.8 and 1.10 | Terms not read. Only single facts, by hand, with source |
| UK and Ireland | Standard Route Document | No: the terms bar redistributing AIS products as published |
| Canada | Preferred IFR routes in the Flight Supplement | No: paid, all rights reserved |
| India, South Korea | No city-pair list found | No: prior approval needed |
| Philippines | No official page found for the Manila side of VHHH-RPLL; only the Hong Kong part is stored | Terms not read |
| Japan, New Zealand | No usable list found | Terms not read |

## Commercial resale, checked 2026-12-23

Rule: free, and reuse in a paid product allowed.

| Source | Result |
|---|---|
| FAA (routes, airways, fixes), SIA France and overseas (airways, fixes) | Allowed. Already in the repository |
| DFS Germany data sets (airways, waypoints, procedures) | Allowed: CC BY 4.0, read on the DFS site. Imported, see `docs/dfs_germany.md`. Aerodrome data is CC BY-NC and excluded |
| ADSB.lol flown routes | ODbL 1.0: commercial use allowed with attribution, but a published derived database must be offered under ODbL. Owner decision 2026-12-23: this database stays public and open |
| EUROCONTROL RAD | Not usable: the framework document it belongs to allows non-commercial use only |
| Brazil, AISWEB | Not usable yet: "Creative Commons", variant not named. An older DECEA notice was non-commercial, no derivatives |
| Norway | Not usable: written permission from Avinor needed |
| Taiwan | The CAA website is under an open licence that allows commercial use. Whether that covers the eAIP is not confirmed |
| FlightGear airways and the world corridor graph | GPL-3.0: kept for personal use only |
