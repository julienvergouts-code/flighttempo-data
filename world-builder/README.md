# FlightTempo World Builder

This folder is the country-by-country discovery and evidence register for worldwide IFR navigation data.

## Scope

Priority datasets, tracked independently for every jurisdiction/AIS authority:

1. Published ATS routes / airways (including route segments and direction/level restrictions where available).
2. En-route fixes / waypoints.
3. Radio navigation aids (VOR, DME, NDB, TACAN, etc.).
4. Published SIDs.
5. Published STARs.
6. Instrument approaches (tracked separately so they are not silently conflated with SIDs/STARs).

Airports and runways remain sourced by the existing OurAirports pipeline. OurAirports also publishes a global navaid file, but that is a reference baseline, not proof of complete/current country coverage. Its data is public domain according to the provider. It does not provide a global airway/fix/SID/STAR database.

## Files

- `jurisdictions.json`: initial country/territory seed based on the OurAirports country table. It is not an authoritative ICAO State list and does not imply an AIS jurisdiction boundary.
- `source-register.json`: evidence records for source portals, downloads, formats and rights.
- `coverage.json`: per-jurisdiction coverage state for each target dataset.
- `schema.json`: contract and allowed values.
- `AUDIT_LOG.md`: dated research notes and decisions.

## Status rules

- `not_investigated`: no research has yet been completed.
- `source_found_unverified`: a candidate source was found, but access, content or rights are not yet established.
- `verified_available`: dataset content and currentness were checked.
- `restricted`: source exists but terms/access prevent intended reuse.
- `not_published`: authority/source explicitly confirms the dataset is not published.
- `unknown`: evidence is insufficient.

A source portal existing is not evidence that machine-readable data exists. A downloadable AIP PDF is not automatically permission to extract, store, or redistribute it.

## Publication gate

Nothing discovered here is automatically imported into the production navigation package. A dataset can progress only after:
- source authenticity and jurisdiction are established;
- dataset content and format are inspected;
- update cycle / AIRAC / effective dates are recorded;
- licence and commercial redistribution rights are verified;
- attribution, share-alike, correction or other obligations are implemented;
- importer validation and regression tests pass.

Legacy navigation data, observed traffic, VFR geometry and published IFR data remain separate classes.

## Discovery starting points

- EUROCONTROL @IS Online directory: https://www.eurocontrol.int/articles/ais-online (global AIS/AIM provider directory; EUROCONTROL warns entries may be incomplete or inaccurate).
- OurAirports data: https://ourairports.com/data/ (airports, runways, frequencies, navaids, countries; public domain according to provider).
- ICAO Aeronautical Geospatial Data Services: https://www.icao.int/aeronautical-geospatial-data-services (global airway/waypoint/navaid datasets exist, but are commercial products—not a free redistribution source).

This is a research inventory, not an operational navigation database.
