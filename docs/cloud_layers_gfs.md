# Cloud bases, tops and vertical profile, worldwide (NOAA GFS)

For the VSD: model cloud bases and tops between airports, and a vertical cloud slice along the route.

- **Source:** NOAA NCEP GFS 0.25 degree, through NOAA Open Data Dissemination on AWS (`noaa-gfs-bdp-pds`).
- **Licence:** CC0 1.0. Commercial use allowed. Do not imply NOAA endorsement, and do not present the data as
  unaltered NOAA data (they are thinned and re-encoded). Shown as: "Contains modified NOAA NCEP GFS data (CC0).
  Not endorsed by NOAA."
- **Where:** release `cloud-layers-gfs-latest`, index `meta.json`, descriptor
  `weather/cloud_layers/cloud_layers_gfs.json` (manifest id `cloud_layers_gfs`, capability `cloudLayersGfs`,
  layer `cloud_layers`).
- **Schedule:** four times a day, at 04:35, 10:35, 16:35 and 22:35 UTC, after each GFS run is complete.

## Files

Grid for both: 181 rows from +90 to -90, 360 columns from longitude 0 eastwards, 1 degree apart.

### `layers_fNNN.bin.gz` (steps 6 to 48 h)

gzip of a `uint16` array `[field][lat][lon]`. `65535` means no cloud (or no value) at that point.

| index | field | unit |
|---|---|---|
| 0, 1 | low cloud base, top | hundreds of ft, ISA pressure altitude (flight level) |
| 2, 3 | middle cloud base, top | same |
| 4, 5 | high cloud base, top | same |
| 6, 7 | convective cloud base, top | same |
| 8 | cloud ceiling | hundreds of ft above mean sea level (model height) |
| 9, 10, 11 | low, middle, high cloud cover | percent |

Layer bases, tops and cover are GFS averages over the 6 hours before the valid time. Convective cloud and ceiling
are instantaneous. GFS has no layer averages at the analysis time, so these files start at 6 h.

### `profile_fNNN.bin.gz` (steps 0 to 48 h)

gzip of a `uint8` array `[level][lat][lon]`: cloud cover in percent on 21 pressure levels, 1000 to 100 hPa.
`meta.profileLevels` gives each level's hPa and flight level.

## Drawing it on the VSD

1. Along the route, sample the profile at each point (bilinear between grid points) and at each level. Shade a
   level as cloud where cover is 50 % or more, and lighter where it is 20 to 50 %. This gives several layers and the
   gaps between them.
2. Overlay the low, middle and high bases and tops and the convective tops from the nearest grid point. Use them
   for labels such as "BKN FL045–FL090 (GFS)".
3. Keep METAR bases separate and labelled as observed. Label everything from this feed as a model estimate.
4. Treat the set as stale after 30 hours. Never extrapolate past the last step.

## Limits

- A model estimate on a 1-degree grid. Low bases near the ground, fog and small showers are approximate or missing.
- Flight levels are ISA pressure altitudes, like the winds. The ceiling is a height above mean sea level.
- Planning only. Not an approved meteorological source for flight operations.
