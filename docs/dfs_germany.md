# German waypoints, navaids and airways (DFS)

Source: DFS digital data sets, `aip.dfs.de/datasets`, AIXM 5.1, through the REST interface DFS documents for automatic retrieval.

**Licence, read on the DFS site on 2026-12-23:** data originated by DFS is CC BY 4.0, commercial purposes included, with DFS credited as
rights holder. The terms list Routes, Navaids, Waypoints, Service, Airspace, MVA, Obstacles and Instrument Flight Procedure as CC BY 4.0.
AirportHeliport, Runway, TouchDownLiftOff, ground services, ApronTaxiway, GroundLightSystem and Aerodrome Mapping are CC BY-NC 4.0 and
must not be imported here.

The app must show: "© DFS Deutsche Flugsicherung GmbH, licensed under CC BY 4.0", with a link to the licence and a note that the data was
converted (`attribution`, `licenseUrl` and `alterations` in the manifest).

| File | Content |
|---|---|
| `navigation/dfs_germany/fixes.csv` | Waypoints. Same columns as the FAA and SIA files |
| `navigation/dfs_germany/navaids.csv` | VOR, DME, NDB, TACAN; no ILS |
| `navigation/dfs_germany/airway_segments.csv` | Airway segments in order. `min_enroute_alt_ft` is the published lower limit |
| `navigation/dfs_germany/airway_usage.csv` | Which way a segment may be flown, at which levels and when |

**Use `airway_usage.csv` when building a route.** A row means the segment is usable from `from_ident` to `to_ident`. No row in that
direction means it is not published for that direction. `CDR1` is a conditional route that can normally be planned; `COND` has a condition.

`meta.json` counts rejected segments. Border points of neighbouring states are
not in the German waypoint file; their name and position come from the airway record, where DFS prints both (empty `state_code`).
Also available under CC BY 4.0 and not imported yet: instrument procedures (DFS warns some are incomplete) and airspace.
