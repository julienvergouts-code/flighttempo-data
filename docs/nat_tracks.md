# North Atlantic tracks (reference layer)

`pipeline/import_nat_tracks.py` reads the FAA NMS public NAT feed every three hours and writes
`navigation/nat_tracks/tracks.json` (dataset `nat_tracks` in `navigation_manifest.json`).

- Personal use only, `commercialUseAllowed: false`: no licence allowing commercial redistribution has been found.
- A reader must hide a track outside `validFrom`..`validTo`.
- Eastern entry points that no current official source lists come from the 2012 set. Those compared with the Irish
  AIP ENR 4.4 (edition valid from 26 November 2026, checked 29 December 2026) are labelled
  `2012_fix_checked_irish_aip_2026`; the rest stay `unverified_2012_fix`. `TAMEL` is left unplaced: the 2012 position
  is wrong.
- Pacific tracks (PACOTS) are not imported.
