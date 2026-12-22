# Official city-pair routes

Routes published by the authorities themselves, in `navigation/official_routes/`, one column layout for all files.
Workflow `update-official-routes.yml` checks daily and changes the files when a new 28-day cycle starts.

| File | Source | Rights |
|---|---|---|
| `faa_preferred_routes.csv` | FAA NASR group PFR | US public domain |
| `faa_coded_departure_routes.csv` | FAA NASR group CDR. Alternatives ATC may assign: never offer one as the default | US public domain |
| `aip_routes.csv` | State AIPs, read by hand (`data/official_routes_aip.json`) | Personal use only, reuse not reviewed |

## Columns
- `from`, `to`: ICAO codes. Empty when the published id could not be matched to one airport; `from_id`, `to_id` keep that id.
- `route`: as published, without the airports. May begin with a SID name and end with a STAR name.
- `min_fl`, `max_fl`: only when published as clear limits; anything else is in `conditions`.
- `coverage`: `full`, or `partial` when the source covers only part of the flight. Gaps are never filled.
- `unknown_elements`: fixes, airways or procedures in none of our datasets. `legacy_only_elements`: found only in the 2012
  FlightGear set, by name only, so position and airway may differ from today's. Do not draw a route through either without a warning.
- `effective_date`: the date the source states; FAA preferred-route rows can state an older date than the package.

## Choosing a route in the app
1. `aip_routes.csv`, or `faa_preferred_routes.csv` matching the level, aircraft type and hours in `conditions`.
2. Otherwise an observed route (ADS-B), labelled as observed.
3. Show the source and date, and "verify before use". An official route is not the filed plan of the day.

## Sources checked on 2026-12-22 and not imported
- **UK and Ireland Standard Route Document:** the NATS terms forbid selling, sublicensing or redistributing any AIS product in its
  original published form, and nothing grants reuse in another form. Not stored; needs written permission (flight planning contact on
  the NATS Digital Datasets page).
- **Canada:** preferred IFR routes are in the Canada Flight Supplement, a paid product marked all rights reserved.
- **Australia (ERSA GEN-FPR), Hong Kong (ENR 1.10):** published route tables exist, by direction or connecting airway rather than by city pair.
- **Brazil:** preferred routes were in AIP ENR 1.15 in 2018; the current page was not read.
