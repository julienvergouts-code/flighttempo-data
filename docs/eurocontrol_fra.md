# EUROCONTROL Free Route Airspace points (personal tier, source-hosted)

Sources: the EUROCONTROL "Free Route Airspace (FRA) points list" publications for the ECAC area and for
Maastricht UAC (one Excel workbook per AIRAC; the next cycle's workbook usually appears a few weeks ahead).

EUROCONTROL publishes no reuse licence for these workbooks and this repository is public, so **nothing from
them is copied here**. `scripts/build_eurocontrol_fra_descriptor.py` (workflow
`update-eurocontrol-fra-descriptor.yml`, daily) writes only a descriptor,
`navigation/eurocontrol/fra_points_source.json`, with for each area:
- `current` and `next`: workbook URL, effective and expiry dates, AIRAC (computed from the effective date;
  file names sometimes carry the wrong cycle number), SHA-256, size;
- the sheet name, header row, 0-based column positions, row and point counts, and `hasCoordinates`
  (ECAC has the coordinates; MUAC adds relevance for its own area).

Manifest dataset `eurocontrol_fra_points` (`descriptorOnly: true`, `personalUseOnly: true`,
`commercialUseAllowed: false`), capability `eurocontrolFraPoints`, layer `fra_points_eurocontrol`.
The rights gate makes it available only while `data/usage_scope.json` is `personal`; in a commercial
scope it is switched off with the other personal-use layers.

App rules (also listed in the descriptor):
1. Show the layer only on the personal-use tier.
2. Download `current.url` from eurocontrol.int when online (`next.url` once its effective date is reached);
   keep the last good copy on the device.
3. Accept a workbook only if its SHA-256 equals the descriptor's; otherwise keep the previous copy.
4. Read the sheet `sheet` from `firstDataRow` using `columns`; coordinates are hemisphere + DDMMSS /
   DDDMMSS (e.g. `N523000 E0041500`).
5. Planning reference only; check the AIP and NOTAMs.
