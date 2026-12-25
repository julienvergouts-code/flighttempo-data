# FlightTempo World Builder

This is the worldwide country-by-country discovery and evidence register for the aeronautical data needed to support **both VFR and IFR flight planning and situational awareness**.

It is a data acquisition and coverage project—not an operationally approved navigation database. Every dataset remains subject to source, currency, accuracy and licence checks.

## Scope: what a worldwide VFR + IFR database needs

Coverage is tracked independently by jurisdiction and dataset. Some datasets are global/regional rather than national; the register must record their actual geographic coverage and controlling authority.

### 1. Aerodromes and landing sites
- Airports, aerodromes, heliports, seaplane bases, glider sites and other published landing sites.
- Runway/landing-area dimensions, surface, direction, declared distances where available, elevation, lighting, operational status and restrictions.
- Aerodrome operating hours, services, fuel, customs/immigration, handling and relevant remarks.
- Frequencies: ATIS, tower, ground, approach, departure, information, AFIS, UNICOM/CTAF and emergency.
- Aerodrome reference points, thresholds and other published coordinates.
- Visual and instrument approach charts/procedures, airport diagrams and aerodrome obstacle information where reuse is permitted.

OurAirports remains the existing global airport/runway foundation. It is not assumed to be complete, authoritative or sufficient for operational use. Its data is public domain according to the provider.

### 2. IFR en-route navigation
- ATS routes/airways: route designators, segments, waypoint sequence, direction, altitude limits, restrictions and RNAV requirements.
- En-route fixes/waypoints: coordinates, identifiers, region, usage and validity.
- Radio navigation aids: VOR, VOR/DME, DME, NDB, TACAN and other published aids, including frequency/channel, coordinates, ident, elevation and service status.
- RNAV/RNP navigation infrastructure and relevant navigation specifications.
- Holding patterns and published en-route holding procedures.
- FIR/UIR boundaries, ATS sectors and route-related restrictions.

### 3. IFR terminal procedures
- SIDs and STARs, including complete coded legs, transitions, runway association, constraints and effective dates.
- Instrument approaches: ILS, LOC, VOR, NDB, RNAV (GNSS), RNP AR where lawfully available, and missed-approach segments.
- Approach minima, runway/approach lighting references, missed-approach holding and transition information where published.
- Transition altitude/level, altimeter setting regions and other national/regional flight-level conventions.
- Published departures, arrivals and approach restrictions.

### 4. VFR navigation
- Visual reporting points, VFR routes, corridors, recommended routes and local procedures.
- VFR aerodrome circuit patterns, noise-abatement routes and published local restrictions.
- VFR navigation landmarks and visual reference data where an authoritative source exists.
- VFR-specific frequencies, air-ground communication requirements and mandatory reporting points.
- VFR chart data and controlled-airspace crossing requirements.

### 5. Airspace and operational constraints
- FIR/UIR, CTA, TMA, CTR, ATZ, RMZ, TMZ and other controlled or special-use airspace.
- Restricted, prohibited, danger, temporary reserved and segregated areas.
- Military training areas, danger areas, glider/parachute zones and other activity areas.
- Vertical limits, lateral geometry, activation times, controlling authority, frequencies and contact details.
- AIP supplements, AICs and NOTAM-derived temporary changes tracked separately from static baseline data.

### 6. Terrain, obstacles and geography
- Terrain elevation and terrain models with resolution, vertical datum and provenance.
- Obstacles: towers, masts, buildings, wind turbines, power lines and other published obstacles, including elevation/height and lighting.
- Aerodrome obstacle limitation surfaces and relevant obstacle datasets.
- Coastlines, borders, hydrography and geographic context used for map presentation—not as substitutes for aeronautical source data.

### 7. Supporting flight-planning information
- Units, datums, coordinate reference systems, magnetic variation and relevant reference dates.
- Effective dates, AIRAC cycle, publication/amendment number and source revision.
- AIP GEN/ENR/AD information, national differences, operating restrictions and published contact information.
- Searchable source links, chart/document references and change history.

Weather, NOTAMs, traffic observations and dynamic operational feeds are related FlightTempo domains but must remain separate, timestamped data classes. They must not be mixed into the static navigation baseline.

## Files

- `jurisdictions.json`: initial country/territory seed based on the OurAirports country table. It is not an authoritative ICAO State list and does not imply an AIS jurisdiction boundary.
- `source-register.json`: evidence records for source portals, downloads, formats and rights.
- `coverage.json`: per-jurisdiction coverage state for each target dataset.
- `schema.json`: dataset taxonomy, status and licence values.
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
- dataset content, geographic coverage and format are inspected;
- update cycle / AIRAC / effective dates are recorded;
- licence and commercial redistribution rights are verified;
- attribution, share-alike, correction or other obligations are implemented;
- importer validation, coverage checks and regression tests pass.

Keep published IFR procedures, VFR reference geometry, legacy navigation records, observed ADS-B tracks, generated route suggestions, terrain and obstacles as distinct data classes. Never infer a published airway or procedure from observed traffic or VFR geometry.

## Discovery starting points

- EUROCONTROL @IS Online directory: https://www.eurocontrol.int/articles/ais-online (global AIS/AIM provider directory; EUROCONTROL warns entries may be incomplete or inaccurate).
- OurAirports data: https://ourairports.com/data/ (airports, runways, frequencies, navaids, countries; public domain according to provider).
- ICAO Aeronautical Geospatial Data Services: https://www.icao.int/aeronautical-geospatial-data-services (global airway/waypoint/navaid datasets exist, but are commercial products—not a free redistribution source).
- OpenFlightMaps: https://openflightmaps.org/downloads/ (VFR reference data; check regional availability and comply with its General Users' License).

This is a research inventory, not an operational navigation database.
