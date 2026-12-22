# Winds and temperatures aloft (ECMWF open data)

Worldwide winds and temperatures aloft for route planning, from ECMWF IFS open data (CC BY 4.0, ECMWF Terms of Use).
Workflow `update-winds-aloft.yml`, twice a day (08:40 and 20:40 UTC, after the 00z/12z runs are out); files on the
rolling release `winds-aloft-latest`, no git history growth. Manifest dataset `winds_aloft_ecmwf` (descriptor
`weather/winds_aloft/winds_aloft_ecmwf.json`), capability `windsAloftEcmwf`, layer `winds_aloft`.

## Files
- `meta.json`: run time, valid time and sha256 of every step file, levels, grid, encoding, attribution.
- `winds_f000.bin.gz` ... `winds_f048.bin.gz` (every 6 h): int8 `[level][u, v, t][lat][lon]`, row-major,
  181 rows (+90 to -90) x 360 columns (from `grid.lon0`, 1 degree). u, v in units of 2 kt (wind TO east / north),
  t in degC. About 0.5 MB each.

| hPa | 850 | 700 | 600 | 500 | 400 | 300 | 250 | 200 | 150 |
|---|---|---|---|---|---|---|---|---|---|
| ISA pressure altitude | 4,779 ft | 9,877 ft | 13,793 ft | 18,279 ft | 23,562 ft | 30,050 ft | 33,981 ft | 38,662 ft | 44,647 ft |

## Reading it in the app
Take the number and order of levels from `meta.levels` (lowest altitude first), never hard-coded. FL140 (600 hPa) was added on
2026-12-22, so files went from 8 to 9 levels. Bilinear between grid points (wrap longitude), linear in pressure altitude between levels and in time between
steps. Speed = 2*hypot(u, v) kt; direction FROM = (270 - atan2(v, u) in degrees) mod 360. Stale after
`maxAgeMinutes` (30 h); never extrapolate past the last step.

## Licence
CC BY 4.0: show "Contains modified ECMWF open data (IFS), licensed under CC BY 4.0" wherever the winds are used;
do not imply ECMWF endorsement. Commercial use allowed. Planning only, not an approved met source.
