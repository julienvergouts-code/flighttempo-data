# SIA overseas eAIPs (fixes, navaids, airways, airspace)

The free SIA product ("ZIP eAIP complet", 0 EUR, Licence Ouverte) contains, next to metropolitan France,
the AIPs of the French overseas territories. `scripts/import_sia_overseas_enr.py` runs daily in
`update-sia-france-enr.yml`, after the metropolitan import, with the same live licence check and the same
page parsers.

| Region | Territories | ICAO prefix |
|---|---|---|
| CAR-SAM-NAM | Guadeloupe, Martinique, Saint-Barthelemy, Saint-Martin, Guyane, Saint-Pierre-et-Miquelon | TF, SO, LF |
| PAC-N | Nouvelle-Caledonie, Wallis-et-Futuna | NW, NL |
| PAC-P | Polynesie francaise | NT |
| RUN | Reunion, Mayotte, Iles Eparses | FM |

Each region's current folder is read from `<issue>/<REGION>/home.html`
(`init('<STATE>','YYYY','MM','DD','<amendment>')`); pages are ENR 4.4 (points), ENR 4.1 (navaids),
ENR 3.2 (routes), ENR 2.1/2.2/5.1 (airspace).

Outputs: `navigation/sia_overseas/{fixes,navaids,airway_segments}.csv` + `meta.json`, and
`airspace/sia_overseas/<REGION>.json.gz` + `index.json` (same pack format as `airspace/sia`, feature ids
prefixed with the region). Manifest datasets `sia_overseas_fixes`, `sia_overseas_navaids`,
`sia_overseas_airway_segments`, `sia_overseas_airspace`; they join the `fixes_current`,
`navaids_current`, `airways_current` and `airspace_verified` layers.

Specific to the overseas data:
- `state_code`/`country_code` carry the territory's ISO code (PF, NC, WF, GP, MQ, BL, MF, GF, PM, RE, YT),
  as in the airport files; `airway_location` is the region;
- oceanic route points published only as a symbol get their ICAO coordinate name (e.g. `1500S14831W`)
  and `from_kind`/`to_kind = coordinate`;
- the overseas AIPs change only when amended, but each 28-day SIA issue republishes them; the datasets
  carry the current issue's window, so they switch off if this import stops running.

Licence: SIA Licence Ouverte, commercial reuse with attribution, verified live on every run. Attribution
and the list of alterations are in `meta.json` and in each airspace pack. If this import fails, the job
reports it after the metropolitan data has been published, and the previous overseas files stay in
service until their window ends.
