# Cloud cover, worldwide (ECMWF IFS open data)

Total, low, medium and high cloud cover on a 1-degree worldwide grid, for steps 0 to 48 h every 6 h, from the same
ECMWF IFS run as the winds (`docs/winds_aloft.md`).

- **Licence:** CC BY 4.0 (ECMWF open data, with the ECMWF Terms of Use). Commercial use is allowed.
  Show: "Contains modified ECMWF open data (IFS), licensed under CC BY 4.0".
- **Where:** release `cloud-cover-latest`, index `meta.json`, descriptor `weather/cloud_cover/cloud_cover_ecmwf.json`
  (manifest id `cloud_cover_ecmwf`, capability `cloudCoverEcmwf`, layer `cloud_cover`).
- **Schedule:** twice a day, at 08:45 and 20:45 UTC, after ECMWF publishes the 00z and 12z runs.

## What it is, and what it is not

Each value is the share of the sky covered by cloud at that point, in percent (0 to 100). It is not a set of cloud
layers with heights. Cloud tops and bases, and layers such as "FL100 to FL150", are not in this feed.

## File layout

- `cloud_fNNN.bin.gz`: one per step (`NNN` = 000, 006 … 048). gzip of a `uint8` array with shape
  `[type][lat][lon]`, row-major.
- Types: 0 total, 1 low, 2 medium, 3 high.
- Grid: 181 rows from +90 to -90 latitude, 360 columns from `grid.lon0` eastwards, 1 degree apart.
- `meta.json` gives the run time, the valid time of each step, file sizes and sha256 checksums.

## Reading it in the app

1. Download `meta.json`, then each file it lists. Accept a file only if its sha256 matches. Keep the last good set.
2. Value at a point: bilinear between the four surrounding grid points, wrapping longitude at 180.
3. Between steps: interpolate linearly in time.
4. Treat the set as stale when `generatedAtUtc` is more than 30 hours old, and never extrapolate past the last step.
5. Planning only. Not an approved meteorological source for flight operations.

## Build and checks

`pipeline/build_cloud_cover.py` reads only the four cloud fields from each GRIB file, using the byte ranges in the
ECMWF `.index` files, so a run downloads a few megabytes rather than the full forecast. The workflow
`update-cloud-cover.yml` checks the output before it publishes: each file matches its checksum, values are in
0 to 100, and the global mean total cover lies between 30 and 85 %.
