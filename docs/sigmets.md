# Live SIGMETs

Source: NOAA/NWS Aviation Weather Center data API (`/api/data/airsigmet` and `/api/data/isigmet`).
Workflow `update-sigmets.yml` refreshes every 10 minutes while a run is alive (5.5 h per run, the next one queues behind it) and replaces three assets on the rolling release
`weather-hazards-latest`: `sigmets_us.geojson`, `sigmets_international.geojson`, `sigmets_meta.json`.
Nothing is committed to git; the manifest points at the descriptors in `weather/sigmets/`.

| Dataset | Who issued it | Terms | Tier |
|---|---|---|---|
| `sigmets_us` | US watch offices (KKCI, PHFO, PAWU ...), incl. US-run oceanic FIRs | NWS information, public domain ([weather.gov/disclaimer](https://www.weather.gov/disclaimer)) | commercial OK |
| `sigmets_international` | other states' watch offices, relayed by AWC | issuing states do not state reuse terms | personal-use only |

Conditions for the US set: do not imply NOAA/NWS endorsement, do not present modified SIGMETs as official,
show validity times. The international set switches off automatically when `data/usage_scope.json`
leaves `personal`.

App rules (also in each descriptor): download `liveUrl` when online and keep the last good copy; hide
features whose `validTo` has passed; treat a file older than 90 minutes (`generatedAtUtc`) as stale;
a feature with `geometry: null` covers the whole FIR in `firId`; `lonUnwrapped: true` means longitudes
run past ±180 at the date line.
