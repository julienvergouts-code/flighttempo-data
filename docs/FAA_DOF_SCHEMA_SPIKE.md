# FAA DOF / DDOF — schema and filter spike

**Status:** specification captured; no importer, source download, record count, or production dataset has been created by this spike.

## Source contract verified against FAA documentation

Primary format reference: [FAA OAS DOF Readme, 21 May 2026](https://www.faa.gov/AIR_TRAFFIC/FLIGHT_INFO/AERONAV/DIGITAL_PRODUCTS/dof/media/DOF_README_05-21-2026.pdf).

- DOF and DDOF are ASCII fixed-width text products.
- The 56-day ZIP contains `DOF.DAT`, `CHG.DAT`, and 57 regional/state files.
- DOF is refreshed every 56 days; DDOF and its change file are daily products.
- WGS 84 horizontal datum.
- AGL and AMSL heights are in feet.
- OAS identifier: two-character state/country code, hyphen, six-character obstacle number.
- FAA coverage is US-focused with limited Canada, Mexico, Bahamas, Caribbean and Pacific coverage. It is not a worldwide obstacle database.
- FAA also publishes a DDOF CSV ZIP, including decimal-degree latitude/longitude. Use it as a cross-check/test oracle, not as a substitute for validating the fixed-width parser.

## DOF.DAT record layout

The current readme specifies a four-line header:
1. Currency date in columns 3–26.
2. First column-header line.
3. Second column-header line.
4. 127 hyphens.

Obstacle detail records use 1-based inclusive column positions below. Parser code must convert these to zero-based Python slices and assert the expected line width before extracting fields.

| Columns | Field | Proposed stored value |
|---|---|---|
| 1–2 | OAS code | `oas_region_code` |
| 3 | underscore | format validation |
| 4–9 | obstacle number | `obstacle_number` |
| 11 | Verification Status | `verification_status` |
| 13–14 | Country identifier | `country_code` |
| 16–17 | State identifier | `state_code` |
| 19–34 | City | `city_name` |
| 36–37, 39–40, 42–46, 47 | Latitude D/M/S/hemisphere | raw DMS + decimal `latitude_deg` |
| 49–51, 53–54, 56–60, 61 | Longitude D/M/S/hemisphere | raw DMS + decimal `longitude_deg` |
| 63–80 | Obstacle type | `obstacle_type` |
| 82 | Quantity | `quantity` |
| 84–88 | AGL height, ft | `height_agl_ft` |
| 90–94 | AMSL height, ft | `height_amsl_ft` |
| 96 | Lighting | `lighting_code` |
| 98 | Horizontal accuracy | `horizontal_accuracy_code` |
| 100 | Vertical accuracy | `vertical_accuracy_code` |
| 102 | Mark indicator | `marking_code` |
| 104–117 | FAA study number | `faa_study_number` |
| 119 | Action (A/C in DOF) | `action_code` |
| 121–127 | Julian date | raw `action_julian_date` + parsed date |

The current readme's field definitions are authoritative for the parser. Keep raw source strings for identifiers, codes, heights and dates alongside parsed values so that parsing is auditable and lossless.

## CHG.DAT layout

The change file has a three-line column header and a 130-hyphen fourth line. Detail rows are 136 columns:

- 1–9 action text (DISMANTLE, OLD, NEW, ADD, REMOVE)
- 11–12 OAS code; 14–19 obstacle number
- 21 verification status; 23–24 country; 26–27 state; 29–44 city
- 46–47 latitude degrees; 49–50 minutes; 52–56 seconds; 57 hemisphere
- 59–61 longitude degrees; 63–64 minutes; 66–70 seconds; 71 hemisphere
- 73–90 obstacle type; 92 quantity; 94–98 AGL ft; 100–104 AMSL ft
- 106 lighting; 108 horizontal accuracy; 110 vertical accuracy; 112 marking
- 114–127 FAA study number; 129 action code (A/C/D/R); 130–136 Julian date

Do not apply CHG.DAT as an incremental update until action semantics, idempotency, and reconciliation against a full DDOF snapshot have dedicated tests. In particular, dismantled records are retained historically by FAA; removed records are treated differently.

## Proposed normalized record

Keep the source record immutable and add parsed/indexed fields separately:

```json
{
  "source": "FAA",
  "dataset": "FAA_DO F",
  "data_class": "obstacle_reference",
  "oas_number": "raw source identifier",
  "latitude_deg": 0.0,
  "longitude_deg": 0.0,
  "height_agl_ft": 0,
  "height_amsl_ft": 0,
  "verification_status": "O | U | UNKNOWN",
  "is_verified": true,
  "is_unverified": false,
  "action_code": "A | C | UNKNOWN",
  "action_julian_date": "raw source value",
  "source_cycle_or_date": "currency date",
  "source_url": "exact download URL",
  "retrieved_at_utc": "ISO-8601",
  "source_record_raw": "exact original line"
}
```

Replace the example values with parsed data; `is_verified` is true only for `O`, false for `U`, and null for unknown codes. The example `dataset` label is illustrative; final naming must follow repository conventions.

## Verification filter decision

**Retain U records; do not drop them at ingestion.**

- `O`: verified according to the current FAA readme.
- `U`: unverified; FAA explicitly cautions that position and height have not been verified by ODT.
- Unknown or blank: preserve raw value, set normalized status to `UNKNOWN`, flag for QA.

Default product filter should show verified (`O`) records. Unverified (`U`) records may be exposed only in a clearly separated optional layer with prominent unverified styling and metadata. Never merge them invisibly into a verified-only obstacle layer. This preserves completeness and auditability without presenting U as reliable.

**Documentation discrepancy:** the current 21 May 2026 DOF readme defines `O`/`U`; an older FAA FAQ uses `V`/`U`. The current fixed-width DOF specification wins for this file version. If a future source file contains `V`, keep it as an unknown/unexpected code and report it until FAA confirms the change.

## Parser validation gates

1. Confirm ZIP member names, encoding (ASCII-compatible), line endings, header date, header layout and detail row lengths.
2. Assert DOF detail rows are 127 columns; reject or quarantine malformed rows rather than shifting fields.
3. Assert CHG detail rows are 136 columns; keep CHG parsing separate from DOF parsing.
4. Validate OAS number construction and uniqueness within the applicable source snapshot; report duplicates without silently discarding them.
5. Parse DMS coordinates with hemisphere; validate latitude/longitude bounds and compare against FAA DDOF CSV decimal coordinates for the same identifiers.
6. Parse AGL/AMSL as feet, preserving blanks/unknowns; do not substitute one height for the other.
7. Validate verification/action/lighting/accuracy/marking codes against documented values; preserve unexpected codes and emit QA counts.
8. Test state/regional files as subsets against DOF.DAT; ensure they do not get double-counted in national totals.
9. Reconcile a parsed full snapshot with FAA CSV record count and unique identifiers; publish record counts only after this comparison.
10. Keep source records unchanged. FAA's public-domain FAQ says there are no use restrictions but also says the data may not be changed. Preserve the raw package and raw record lines; obtain clarification before any transformation that could be interpreted as changing the source data.

## Rights fields for the register

- `commercial_use_allowed=true`
- `commercial_redistribution_allowed=true`
- `source_data_modification_allowed=false` (FAA FAQ says data may not be changed)
- `status=verified` for public-domain status, with the no-modification condition explicitly retained.

This is a source-rights classification, not a declaration that FlightTempo may alter or republish a modified FAA record. Keep the parsed/indexed representation traceable to the original record and review the modification restriction before publishing derived files.

## Official FAA references

- [DOF product and 56-day release](https://www.faa.gov/air_traffic/flight_info/aeronav/digital_products/dof/)
- [Daily DOF, CSV ZIP and daily change file](https://www.faa.gov/air_traffic/flight_info/aeronav/Digital_Products/DailyDOF/)
- [Current DOF Readme, 21 May 2026](https://www.faa.gov/AIR_TRAFFIC/FLIGHT_INFO/AERONAV/DIGITAL_PRODUCTS/dof/media/DOF_README_05-21-2026.pdf)
- [FAA DOF public-domain FAQ](https://www.faa.gov/air_traffic/flight_info/aeronav/obst_data/doffaqs/)
- [FAA obstacle data overview](https://www.faa.gov/air_traffic/flight_info/aeronav/obst_data/)
