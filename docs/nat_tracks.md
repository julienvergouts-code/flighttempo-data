# North Atlantic tracks (reference layer)

`pipeline/import_nat_tracks.py` reads the FAA NMS public NAT feed every three hours and writes
`navigation/nat_tracks/tracks.json` (dataset `nat_tracks` in `navigation_manifest.json`).

- Personal use only, `commercialUseAllowed: false`: no licence allowing commercial redistribution has been found.
- A reader must hide a track outside `validFrom`..`validTo`.
- Eastern entry points that no current official source lists come from the 2012 set (`unverified_2012_fix`).
- Pacific tracks (PACOTS) are not imported.
