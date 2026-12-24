# ADS-B observed routes

Learned airport-to-airport flight paths, built only from ADSB.lol ADS-B traces. They are evidence of what aircraft flew, not
filed routes, clearances or proof that an airway was used.

## Method (simple, no navigation graph)

`pipeline/adsb_observed_routes.py`, daily workflow `update-adsb-observed-routes.yml` (up to 20,000 flights from one archive day per run, 80-minute budget, read in 8 slices spread over the traces; the archive has 256 folders by the last two digits of the aircraft address, in no fixed order).

1. Read airline-style traces (callsign of three letters plus a digit) from one ADSB.lol archive day, through HTTP range
   reads of the daily release (`pipeline/adsb_archive.py`). Nothing is stored except the result.
2. Cut each trace into complete flights: airborne between two ground samples, ground seen at both ends.
3. Name origin and destination from OurAirports airports within 8 NM of the ground samples.
4. Keep a flight if the leg is at least 150 NM, reached 20,000 ft and its path is at most 1.6 times the direct distance.
5. Resample to a point every 20 NM. Paths of one airport pair whose mean separation is within 12 NM form one route; the
   first path seen is kept and flights are counted. At most six routes per pair.
6. Confidence: LOW 1-2 flights, MEDIUM 3-4, HIGH 5 or more.

Output: `routes/observed/index.json` (in git) and the data files, which live on the rolling release `adsb-observed-routes-latest` (not in git: they added about 21 MB of history per day). Each archive day is counted once
(`processedDates`). Every day is a sample, not the whole archive: `dayCoverage` says per day why each slice stopped, and
`status: partial` means time ran out (or a slice was unreadable) before the target. Partial days are not read again,
because that would count their flights twice. Days before 2026-12-20 have no such record. No aircraft id, registration, callsign or per-point timestamp is stored.

Nothing from the 2012 FlightGear/X-Plane set (fixes, airways, the FTWG graph) is read, so this layer is separable from it.
`tests/test_adsb_observed_routes.py` fails if the code starts mentioning those sources.

## Priority city pairs

`data/adsb_priority_pairs.json` lists pairs to look for before the general sample, in both directions, until a direction has
5 complete flights. The archive also holds position snapshots of every aircraft, so one pass (about 70 seconds) shows which
aircraft were low near A and later near B; only their traces are opened (`pipeline/adsb_priority.py`). Named pairs may be as
short as 80 NM with a cruise from 10,000 ft. Results: `routes/observed/priority_report.json`, with
`searchedWithoutCompleteTrack` and, per day, how many aircraft were seen at each end and why a track was incomplete. A gap is
never filled in. Aircraft addresses are used in memory only.

## Regional packs (what the app downloads)

`observed_routes.json.gz` (release asset) is the full working state (with internal `stats`). The app downloads only
`region_<REGION>.json.gz` release assets (manifest `regionPacks[].downloadUrl`), listed in `index.json` → `regions` with size and SHA-256. A route sits in
the pack of its origin airport's region, by the first letter of the origin's ICAO code:
EUR (E, L, B), NAM (K, C, P), CAR (M, T), SAM (S), AFR (D, F, G, H), MEA (O), SAS (V), EAS (R, Z), SEA_OC (W, Y, N, A),
CIS (U). Regional packs carry the same fields without `stats`/`centreN`. Each run also logs `peakMemoryMb`, and
`peakMemoryByStageMb` (highest so far when the state was loaded, after the priority search, and at the end).
A failed import commits and publishes nothing. Measured on 2026-12-23: loading the saved state takes about 540 MB
and grows with it; the priority search adds about 185 MB. The runner has 16 GB.

## Corridors (schema 2)

Every flight that joins a route also updates the route's corridor:

| Field | Meaning |
|---|---|
| `centreline` | running mean of every flight in the route, 32 points at equal fractions of the path (unit-vector mean, safe across the antimeridian) |
| `halfWidthNm` | 90th percentile of the flights' offsets from the centreline, from the 3rd flight on (minimum 2 NM); `null` before |
| `profile` | median `cruiseFt`, `tocNm` (distance flown from the origin to top of climb) and `todNm` (from top of descent to the destination) |
| `stepClimbs` | typical step climbs, present only when at least 3 flights climbed to the same level at a similar place (within 10 % of the route): `fraction` of the route flown, `flightLevel`, `flights`; `stepClimbsFrom` is how many recent flights were checked. Otherwise use `profile.cruiseFt`. Counted from flights learnt after 2026-12-22 |
| `operators` | flights per 3-letter ICAO airline code (no flight number, no aircraft) |
| `stats` | the last 60 per-flight values behind those medians (internal) |

Routes of a pair are sorted by flights, so the first route of `ORIG-DEST` is the one airlines fly most. Pairs are
directional (A-B and B-A are learnt separately). Routes learnt before schema 2 start their corridor from their first path.

Airport matching: an airline airport (large/medium or with scheduled service) wins over a closer small field; a single
ground sample is accepted at an airline airport, and a flight whose ground samples are missing is anchored by its lowest
airborne sample under 3,000 ft.

## Taxi times (test phase)

`pipeline/adsb_taxi.py`, collected from the general sample of the same daily run. Taxi-out is first movement after parking to
lift-off; taxi-in is touchdown to the last movement before parking. An event counts only if both ends were seen with no silence
over 3 minutes; a turnaround needs a 15 minute standstill to separate arrival from departure. Stored per airport and **local**
hour as minute counts, with no aircraft, flight or date per event. The counts live in the working state on the release;
`taxi_times.json` there gives count, median and 75th percentile where there are at least 5 events. Not in the manifest, so the
app does not see it. Only days read after this was added are included. Figures can read short where ground reception is poor;
check them against an independent source before use. Same ODbL terms as the routes.

## Licence check (ADSB.lol)

What was read on 2026-11-24:

- adsb.lol "Historical data" page: the data is under "ODbL 1.0 ... use it freely, just keep it open", "open, ODbL, since the
  beginning". It links to a "Privacy and License" page.
- Repository `adsblol/globe_history_2024` README: "This database is made available under the Open Database License:
  http://opendatacommons.org/licenses/odbl/1.0/". The repository metadata lists ODbL-1.0 and CC0-1.0.
- `github.com/adsblol` organisation page: "openly licensed, publicly available, unfiltered flight tracking"; the
  `globe_history_2026` repository is tagged ODbL-1.0.

Not confirmed: the content of the linked "Privacy and License" page (not reachable from this session), any separate terms of
use, and the 2026 repository README itself (the fetch was refused; the 2024 README and the organisation page were read).

Reading: ODbL 1.0 permits commercial use with attribution, and requires a published derived database to be offered under
ODbL (share-alike). Whether this layer counts as a derived database that must be shared, and how to handle that in the
app, has not been reviewed. Tier in the manifest: `odbl_1_0_share_alike_obligations_unreviewed_personal_use_only`,
`personalUseOnly: true`, `commercialUseAllowed: false`. It passes the rights gate only while `data/usage_scope.json` says
personal. Required attribution: "Contains information from ADSB.lol, made available under the Open Database License
(ODbL) 1.0."

## What happened to the earlier ADS-B work

The earlier ChatGPT/Gemini work lives on branches `feature/adsb-route-learning` (PR #26, open) and
`feature/adsb-observed-corridor-pipeline`. They have no common history with `main` (521 commits, no merge base), so they
cannot be merged. That code is a benchmark: it streams the archive, picks up to 50 European aircraft, matches their
positions to the 2012 fix list, compares them with an A* route over the 2012 FTWG graph and writes counts only (candidate
links with promotion disabled). It does not produce route geometry for the app. The archive range reader was the useful part;
it is carried over in `pipeline/adsb_archive.py`. The benchmark itself ran successfully (for example run 45176769217).
The two workflows that came with it on `main` pointed at files that exist only on that branch, which is why the
`unit-tests` check failed on unrelated pull requests.
