# OFMA navaids (VOR, DME, NDB, TACAN)

Source: the same official OFMX packages the OFMA VFR import downloads each AIRAC (21 OFMA regions: much
of Europe, plus South Africa and Namibia). `pipeline/import_ofma_ofmx_navaids.py` runs right after the VFR
import in `import-ofma-ofmx-vfr-points.yml` and reuses the packages it recorded (same SHA-256 and cycle),
downloading again only what is missing.

Output: `navigation/ofma/navaids.csv` (shared navaid schema, as `navigation/sia_france/navaids.csv`)
and `navigation/ofma/meta.json`. Manifest dataset `ofma_navaids`, capability `ofmaNavaids`, layer
`navaids_current`.

What the import does to the data:
- co-located VOR + DME become one `VOR-DME` row, VOR + TACAN a `VORTAC`, NDB + DME an `NDB-DME`
  (same ident within 1 km); frequencies are joined (`113.50 MHz Ch 82X`);
- a navaid published in several regional packages is kept once; test VORs (VOT) are dropped;
- elevations in feet, coordinates in decimal degrees; the country comes from the feature's ICAO region.

Validity: from the AIRAC start to its end plus 7 days of grace, then the dataset switches off (fail closed).
Guards: at least 300 navaids, and no drop of more than 25 % against the last published file.

## Licence: OFMA General Users License (GUL), commercial tier

The GUL (2015-03-06, <https://www.openflightmaps.org/live/downloads/20150306-GUL.pdf>) section 3.1
grants a worldwide, royalty-free licence to extract, re-use, make derivative databases and distribute,
and says these rights "explicitly include commercial use". OFMA's FAQ confirms apps may use and sell
products built on the data under the GUL. So this layer is on the commercial tier.

Conditions FlightTempo has to keep:
1. Attribution (4.2): "Contains information from the open flightmaps database, see www.openflightmaps.org".
2. Alterations (4.3): changes made to OFMA data must be communicated to OFMA within 15 days. The
   transformations above are listed in `meta.json` (`transformations`) for that purpose.
3. If app users can alter OFMA data, give them a direct way to contribute it to OFMA (4.4).
4. Pass the data on under the same licence; no sub-licensing, no added restrictions (4.5).
5. Not a primary navigation source (OFMA FAQ): reference and planning only.
