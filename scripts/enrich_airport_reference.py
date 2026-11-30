#!/usr/bin/env python3
"""Build FlightTempo's airport reference from verified sources only.

The first nine columns keep the layout the current Android parser reads
(iata, icao, timeZone, name, latitude, longitude, elevationFt, runwayPair, runwayHeadingDeg).
Since December 2026 every value comes from two sources cleared for commercial reuse:
  * OurAirports (Public Domain): airport list, names, positions, elevations, runways, metadata;
  * airportsdata (MIT): IANA time zones (navigation/airports/airport_timezones.csv).
The airport list is selected by a published rule (see SELECTION_RULE), not inherited from the old
reference file of unknown provenance. New metadata, runway-detail and timeZoneSource columns are
appended after the original nine. Without the time-zone table the script falls back to the old
behaviour and the manifest entry stays marked as mixed provenance (blocked by the rights gate).
"""
import csv
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "airports/airports.csv"
SOURCE_AIRPORTS = ROOT / "navigation/sources/airports.csv"
SOURCE_RUNWAYS = ROOT / "navigation/sources/runways.csv"
MANIFEST = ROOT / "navigation_manifest.json"
TIMEZONES = ROOT / "navigation/airports/airport_timezones.csv"

INCLUDED_TYPES = ("large_airport", "medium_airport", "small_airport")
TYPE_RANK = {"large_airport": 0, "medium_airport": 1, "small_airport": 2, "seaplane_base": 3}
SELECTION_RULE = ("OurAirports large and medium airports, small airports that have an ICAO, GPS or IATA code, "
                  "and seaplane bases with an IATA code; closed airports and heliports excluded")
ICAO_MATCH_MAX_KM = 50.0
IATA_MATCH_MAX_KM = 25.0
NEAREST_MAX_KM = 400.0
AIRPORTSDATA_ATTRIBUTION = ("Time zones: airportsdata, Copyright (c) 2020- Mike Borsetti; includes data from "
                            "mwgg/Airports, Copyright (c) 2014 mwgg. MIT License, notice in LICENSES/airportsdata-MIT.txt.")

AIRPORT_FIELDS = [
    ("ourairportsId", "id"),
    ("airportType", "type"),
    ("continent", "continent"),
    ("isoCountry", "iso_country"),
    ("isoRegion", "iso_region"),
    ("municipality", "municipality"),
    ("scheduledService", "scheduled_service"),
    ("gpsCode", "gps_code"),
    ("localCode", "local_code"),
    ("homeLink", "home_link"),
    ("wikipediaLink", "wikipedia_link"),
    ("keywords", "keywords"),
]

RUNWAY_FIELDS = [
    ("allRunwaySourceIds", "id"),
    ("allRunwayWidthsFt", "width_ft"),
    ("allRunwaySurfaces", "surface"),
    ("allRunwayLighted", "lighted"),
    ("allRunwayLELatitudes", "le_latitude_deg"),
    ("allRunwayLELongitudes", "le_longitude_deg"),
    ("allRunwayLEElevationsFt", "le_elevation_ft"),
    ("allRunwayLEDisplacedThresholdsFt", "le_displaced_threshold_ft"),
    ("allRunwayLEHeadingsDegT", "le_heading_degT"),
    ("allRunwayHELatitudes", "he_latitude_deg"),
    ("allRunwayHELongitudes", "he_longitude_deg"),
    ("allRunwayHEElevationsFt", "he_elevation_ft"),
    ("allRunwayHEDisplacedThresholdsFt", "he_displaced_threshold_ft"),
    ("allRunwayHEHeadingsDegT", "he_heading_degT"),
]

def clean(value):
    return (value or "").strip()

def number(value):
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (TypeError, ValueError):
        return None

def read_rows(path):
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))

def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()

def build_airport_lookups(airports):
    elevations = {}
    metadata = {}
    for row in airports:
        ident = clean(row.get("ident")).upper()
        icao = clean(row.get("icao_code")).upper()
        gps = clean(row.get("gps_code")).upper()
        elevation = number(row.get("elevation_ft"))
        if elevation is not None:
            if ident:
                elevations.setdefault(ident, int(round(elevation)))
            if icao:
                elevations[icao] = int(round(elevation))

        details = {
            output: clean(row.get(source))
            for output, source in AIRPORT_FIELDS
        }
        for key in (icao, ident, gps):
            if key:
                metadata.setdefault(key, details)
    return elevations, metadata

def build_runway_lookup(runways):
    by_airport = {}
    for row in runways:
        if clean(row.get("closed")) == "1":
            continue

        airport = clean(row.get("airport_ident")).upper()
        low = clean(row.get("le_ident")).upper()
        high = clean(row.get("he_ident")).upper()
        length = number(row.get("length_ft"))

        # Keep any open runway with a usable length and at least one identified
        # end. Unpaired source records remain available in the full runway CSV.
        if not airport or not low or length is None or length <= 0:
            continue

        pair = f"{low}/{high}" if high else low
        item = {
            "pair": pair,
            "heading": number(row.get("le_heading_degT")),
            "length": int(round(length)),
        }
        for output, source in RUNWAY_FIELDS:
            item[output] = clean(row.get(source))
        by_airport.setdefault(airport, []).append(item)

    for airport, items in by_airport.items():
        deduped = {}
        for item in items:
            old = deduped.get(item["pair"])
            if old is None or item["length"] > old["length"]:
                deduped[item["pair"]] = item
        by_airport[airport] = sorted(
            deduped.values(),
            key=lambda x: (-x["length"], x["pair"])
        )
    return by_airport

def pipe_values(items, key):
    # Keep positional alignment between runway fields. Empty values are
    # intentionally retained as empty tokens between pipe separators.
    return "|".join(item.get(key, "") for item in items)


def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(h)))


class ZoneFinder:
    """IANA zone for an airport from the airportsdata table (MIT).

    Order: same ICAO code within 50 km; same IATA code within 25 km; nearest airport with a matched
    zone in the same state/region (OurAirports iso_region) within 400 km; nearest listed airport in
    the same country within 400 km; the country's only zone. Each answer carries its source tag.
    """

    def __init__(self, rows):
        self.by_icao, self.by_iata, self.grid, self.zones, self.region_grid = {}, {}, {}, {}, {}
        for r in rows:
            lat, lon = number(r.get("latitude")), number(r.get("longitude"))
            tz, country = clean(r.get("timeZone")), clean(r.get("country")).upper()
            if lat is None or lon is None or not tz:
                continue
            item = (lat, lon, tz, clean(r.get("iata")).upper())
            self.by_icao.setdefault(clean(r.get("icao")).upper(), item)
            if clean(r.get("iata")):
                self.by_iata.setdefault(clean(r.get("iata")).upper(), []).append(item)
            if country:
                self.grid.setdefault((country, math.floor(lat), math.floor(lon)), []).append(item)
                self.zones.setdefault(country, set()).add(tz)

    def add_region_anchor(self, region, lat, lon, tz):
        """An airport whose zone came from an exact code match, indexed by its state/region."""
        if region:
            self.region_grid.setdefault((region, math.floor(lat), math.floor(lon)), []).append((lat, lon, tz, ""))

    def exact(self, keys, iata, lat, lon):
        for key in keys:
            hit = self.by_icao.get(key)
            if hit and haversine_km(lat, lon, hit[0], hit[1]) <= ICAO_MATCH_MAX_KM:
                return hit[2], "airportsdata"
        for hit in self.by_iata.get(iata, []) if iata else []:
            if haversine_km(lat, lon, hit[0], hit[1]) <= IATA_MATCH_MAX_KM:
                return hit[2], "airportsdata_iata"
        return None, None

    @staticmethod
    def nearest(grid, group, lat, lon):
        best, best_km = None, NEAREST_MAX_KM
        dlat = int(math.ceil(NEAREST_MAX_KM / 111.0))
        dlon = min(60, int(math.ceil(dlat / max(0.05, math.cos(math.radians(lat))))))
        for i in range(math.floor(lat) - dlat, math.floor(lat) + dlat + 1):
            for j in range(math.floor(lon) - dlon, math.floor(lon) + dlon + 1):
                jj = (j + 180) % 360 - 180
                for item in grid.get((group, i, jj), ()):
                    km = haversine_km(lat, lon, item[0], item[1])
                    if km <= best_km:
                        best, best_km = item, km
        return best

    def fallback(self, region, country, lat, lon):
        hit = self.nearest(self.region_grid, region, lat, lon) if region else None
        if hit:
            return hit[2], "nearest_airport_same_region"
        hit = self.nearest(self.grid, country, lat, lon)
        if hit:
            return hit[2], "nearest_airport_same_country"
        zones = self.zones.get(country, set())
        if len(zones) == 1:
            return next(iter(zones)), "country_single_zone"
        return None, None

    def iata_for(self, keys, lat, lon):
        for key in keys:
            hit = self.by_icao.get(key)
            if hit and hit[3] and haversine_km(lat, lon, hit[0], hit[1]) <= ICAO_MATCH_MAX_KM:
                return hit[3]
        return ""


def load_timezones(path):
    return read_rows(path)


def clean_base_rows(source_airports, finder):
    """Airport list and first nine columns from OurAirports (Public Domain) + airportsdata time zones."""
    chosen = {}
    for r in source_airports:
        kind = clean(r.get("type"))
        icao, gps, iata, ident = (clean(r.get(k)).upper() for k in ("icao_code", "gps_code", "iata_code", "ident"))
        if not (kind in ("large_airport", "medium_airport")
                or (kind == "small_airport" and (icao or gps or iata))
                or (kind == "seaplane_base" and iata)):
            continue
        lat, lon = number(r.get("latitude_deg")), number(r.get("longitude_deg"))
        if lat is None or lon is None:
            continue
        code = icao or gps or ident
        old = chosen.get(code)
        if old is None or TYPE_RANK.get(kind, 9) < TYPE_RANK.get(clean(old.get("type")), 9):
            chosen[code] = r
    resolved = {}
    for code in sorted(chosen):   # pass 1: exact code matches, which also anchor their state/region
        r = chosen[code]
        lat, lon = number(r.get("latitude_deg")), number(r.get("longitude_deg"))
        keys = [k for k in (clean(r.get("icao_code")).upper(), clean(r.get("gps_code")).upper(),
                            clean(r.get("ident")).upper()) if k]
        tz, source = finder.exact(keys, clean(r.get("iata_code")).upper(), lat, lon)
        if tz:
            resolved[code] = (tz, source)
            finder.add_region_anchor(clean(r.get("iso_region")).upper(), lat, lon, tz)
    records, idents, tz_sources, counts, dropped = [], [], [], {}, 0
    for code in sorted(chosen):   # pass 2: everything else from the nearest anchored airport
        r = chosen[code]
        lat, lon = number(r.get("latitude_deg")), number(r.get("longitude_deg"))
        iata = clean(r.get("iata_code")).upper()
        keys = [k for k in (clean(r.get("icao_code")).upper(), clean(r.get("gps_code")).upper(),
                            clean(r.get("ident")).upper()) if k]
        tz, source = resolved.get(code) or finder.fallback(
            clean(r.get("iso_region")).upper(), clean(r.get("iso_country")).upper(), lat, lon)
        if not tz:
            dropped += 1
            continue
        if not iata:
            iata = finder.iata_for(keys, lat, lon)
        elev = number(r.get("elevation_ft"))
        records.append([iata, code, tz, clean(r.get("name")), f"{lat:.4f}", f"{lon:.4f}",
                        "" if elev is None else str(int(round(elev))), "", "-1"])
        idents.append(clean(r.get("ident")).upper())
        tz_sources.append(source)
        counts[source] = counts.get(source, 0) + 1
    return records, idents, tz_sources, counts, dropped

def legacy_base_rows():
    """Old behaviour: keep the first nine columns of the existing reference (mixed provenance)."""
    with REFERENCE.open("r", encoding="utf-8-sig", newline="") as handle:
        existing_rows = list(csv.reader(handle))

    records = []
    for row in existing_rows:
        if not row:
            continue
        if row[0].strip().lower().startswith(("#version", "#columns", "#source")):
            continue
        if row[0].strip().lower().startswith("sep="):
            continue
        if len(row) < 6:
            continue
        row = list(row) + [""] * max(0, 9 - len(row))
        records.append(row[:9])

    return records


def main():
    for required in (SOURCE_AIRPORTS, SOURCE_RUNWAYS, MANIFEST):
        if not required.is_file():
            raise RuntimeError(f"Required input is missing: {required}")

    source_airports = read_rows(SOURCE_AIRPORTS)
    source_runways = read_rows(SOURCE_RUNWAYS)
    elevations, airport_metadata = build_airport_lookups(source_airports)
    runways = build_runway_lookup(source_runways)

    verified = TIMEZONES.is_file()
    tz_counts, tz_dropped = {}, 0
    if verified:
        finder = ZoneFinder(load_timezones(TIMEZONES))
        records, idents, tz_sources, tz_counts, tz_dropped = clean_base_rows(source_airports, finder)
    else:
        if not REFERENCE.is_file():
            raise RuntimeError(f"Required input is missing: {REFERENCE}")
        records = legacy_base_rows()
        idents = [clean(r[1]).upper() for r in records]
        tz_sources = ["legacy_reference"] * len(records)

    if len(records) < 1000:
        raise RuntimeError(f"Airport reference has too few records: {len(records)}")

    updated = []
    elevation_matches = 0
    runway_matches = 0
    multiple_runway_matches = 0
    airport_metadata_matches = 0

    for row, ident, tz_source in zip(records, idents, tz_sources):
        iata, icao, timezone_id, name, lat, lon, old_elev, old_pair, old_heading = row
        code = ident or clean(icao).upper()

        elevation = elevations.get(code)
        runway_items = runways.get(code, [])
        airport_details = airport_metadata.get(code, {})

        if elevation is not None:
            old_elev = str(elevation)
            elevation_matches += 1

        if airport_details:
            airport_metadata_matches += 1

        if runway_items:
            runway_matches += 1
            if len(runway_items) > 1:
                multiple_runway_matches += 1

            primary = next((r for r in runway_items if r["heading"] is not None), runway_items[0])
            old_pair = primary["pair"]
            old_heading = str(int(round(primary["heading"]))) if primary["heading"] is not None and 0 <= primary["heading"] <= 360 else "-1"
            all_pairs = "|".join(r["pair"] for r in runway_items)
            all_headings = "|".join(
                "" if r["heading"] is None or not 0 <= r["heading"] <= 360 else str(int(round(r["heading"])))
                for r in runway_items
            )
            all_lengths = "|".join(str(r["length"]) for r in runway_items)
        else:
            all_pairs = old_pair
            all_headings = old_heading
            all_lengths = ""

        airport_values = [airport_details.get(output, "") for output, _ in AIRPORT_FIELDS]
        runway_values = [pipe_values(runway_items, output) for output, _ in RUNWAY_FIELDS]

        updated.append([
            iata, icao, timezone_id, name, lat, lon, old_elev,
            old_pair, old_heading, all_pairs, all_headings,
            all_lengths, str(len(runway_items))
        ] + airport_values + runway_values + [tz_source])

    timestamp = datetime.now(timezone.utc).isoformat()
    version = datetime.now(timezone.utc).strftime("%Y%m%d")
    temp = REFERENCE.with_suffix(".csv.tmp")

    header = [
        "#columns", "iata", "icao", "timeZone", "name", "latitude",
        "longitude", "elevationFt", "runwayPair", "runwayHeadingDeg",
        "allRunwayPairs", "allRunwayHeadingsDeg", "allRunwayLengthsFt",
        "runwayCount"
    ] + [output for output, _ in AIRPORT_FIELDS] + [output for output, _ in RUNWAY_FIELDS] + ["timeZoneSource"]

    with temp.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["#version", version])
        writer.writerow(header)
        writer.writerows(updated)

    temp.replace(REFERENCE)

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    datasets = manifest.setdefault("datasets", [])
    dataset = next((d for d in datasets if d.get("id") == "airport_reference"), None)
    if dataset is None:
        dataset = {
            "id": "airport_reference",
            "path": "airports/airports.csv",
            "downloadUrl": "https://raw.githubusercontent.com/julienvergouts-code/flighttempo-data/main/airports/airports.csv",
            "available": True
        }
        datasets.append(dataset)

    dataset.update({
        "path": "airports/airports.csv",
        "downloadUrl": "https://raw.githubusercontent.com/julienvergouts-code/flighttempo-data/main/airports/airports.csv",
        "available": True,
        "recordCount": len(updated),
        "sizeBytes": REFERENCE.stat().st_size,
        "sha256": sha256_file(REFERENCE),
        "sourceProvider": "FlightTempo airport reference with OurAirports enrichment",
        "sourceUrl": "https://ourairports.com/data/",
        "coverage": "Global airport reference; airport metadata, elevation and runway details enriched where source identifiers match",
        "license": "OurAirports enrichment is Public Domain/CC0; original IATA/time-zone reference provenance remains under review",
        "licenseStatus": "mixed_source_review_required",
        "dataCycle": "daily_source_snapshot",
        "effectiveDate": "",
        "expiryDate": "",
        "provenanceVerification": "partial"
    })
    for key in ("commercialUseAllowed", "attribution", "licenseNoticePath", "selectionRule", "timeZoneSources",
                "timeZoneSourceNote"):
        dataset.pop(key, None)
    if verified:
        dataset.pop("status", None)
        dataset.pop("downloadBlockReason", None)
        dataset.update({
            "sourceProvider": "OurAirports (airports, runways) with airportsdata time zones",
            "coverage": "Airports worldwide selected by a published rule; names, positions, elevations and runways from OurAirports, IANA time zones from airportsdata",
            "license": "OurAirports data: Public Domain; airportsdata time zones: MIT",
            "licenseStatus": "verified_open_license_commercial_reuse",
            "commercialUseAllowed": True,
            "attribution": "Airport data: OurAirports (Public Domain). " + AIRPORTSDATA_ATTRIBUTION,
            "licenseNoticePath": "LICENSES/airportsdata-MIT.txt",
            "provenanceVerification": "rebuilt_from_verified_sources",
            "selectionRule": SELECTION_RULE,
            "timeZoneSources": dict(sorted(tz_counts.items())),
            "timeZoneSourceNote": ("Column timeZoneSource: airportsdata = same ICAO code; airportsdata_iata = same IATA code "
                                   "within 25 km; nearest_airport_same_region = zone of the nearest code-matched airport in the same "
                                   "state/region within 400 km; nearest_airport_same_country = zone of the nearest listed airport "
                                   "in the same country within 400 km; country_single_zone = the country has one zone. Airports with no "
                                   f"zone found are left out ({tz_dropped} this run)."),
        })

    manifest.setdefault("statistics", {}).update({
        "airportReferenceRecords": len(updated),
        "airportReferenceOurAirportsElevationMatches": elevation_matches,
        "airportReferenceRunwayMatches": runway_matches,
        "airportReferenceMultipleRunwayAirports": multiple_runway_matches,
        "airportReferenceOurAirportsMetadataMatches": airport_metadata_matches
    })
    manifest["airportReferenceEnrichment"] = {
        "provider": "OurAirports",
        "airportSource": "https://davidmegginson.github.io/ourairports-data/airports.csv",
        "runwaySource": "https://davidmegginson.github.io/ourairports-data/runways.csv",
        "license": "Public Domain / CC0 as stated by OurAirports",
        "downloadedAtUtc": timestamp,
        "matchedElevationRecords": elevation_matches,
        "matchedAirportMetadataRecords": airport_metadata_matches,
        "matchedAirportsWithRunways": runway_matches,
        "matchedAirportsWithMultipleRunways": multiple_runway_matches,
        "airportMetadataFields": [output for output, _ in AIRPORT_FIELDS],
        "runwayDetailFields": [output for output, _ in RUNWAY_FIELDS],
        "runwaySelection": "All matched open runway ends with a usable length are retained in aligned pipe-delimited airport reference columns; complete individual runway records are retained in navigation/runways/runways_parsed.csv.",
        "limitations": "Community-maintained source data; no guarantee of accuracy or operational fitness. Full source snapshots and normalized records are retained separately."
    }

    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "airportRecords": len(updated),
        "elevationMatches": elevation_matches,
        "airportMetadataMatches": airport_metadata_matches,
        "airportsWithRunways": runway_matches,
        "airportsWithMultipleRunways": multiple_runway_matches,
        "airportFileBytes": REFERENCE.stat().st_size,
        "airportFileSha256": sha256_file(REFERENCE)
    }, indent=2))

if __name__ == "__main__":
    main()
