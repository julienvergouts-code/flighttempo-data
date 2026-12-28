# navigation.db for the FlightTempo app

One SQLite file (schema 1) that the app installs as a whole. Layout, value conventions and install checks come
from the app's built-in database (AIRAC 2611, built 2026-11-17) and its reader (NavigationDatabaseManager.kt,
AviationDataSyncManager.kt); `scripts/build_navigation_db.py` reproduces them and runs the same checks.

## How the app finds it
`navigation_manifest.json` → top-level `sqliteDatabase` (written by `scripts/register_navigation_db_manifest.py`
from `navigation/navigation_db.json`):
`schemaVersion`, `version` (build date YYYYMMDD), `airacCycle`, `builtAtUtc`, `rtreeEnabled`, `file`,
`compressedFile` (full https URL of the release asset), `sha256` (uncompressed .db), `sizeBytes`,
`compressedSha256`, `compressedSizeBytes`; extra fields (`licenseMode`, validity, `procedureCycles`, row counts,
sources) are ignored by the app. The app offers an update when `version` is higher than the installed
`metadata.db_version`, or `airacCycle` differs.

The .gz is an asset of the `navdb` release with a versioned name (`navigation-YYYYMMDD-<mode>.db.gz`), the current
and previous ones kept, so the repository does not grow ~23 MB per build. If the app's downloader ever refuses
GitHub's release redirect, publish the .gz as a git file instead and set `compressedFile` to its path.

## When a new version is offered
Built daily by `build-navigation-db.yml`; offered when nothing is published yet, the AIRAC cycle changed, or the
inputs changed and the published build is 7+ days old (so the app does not download 23 MB for trivial changes).

## Contents (build of 12 Dec 2026, AIRAC 2612)
| Table | Rows | Built-in (2611) | Sources |
|---|---|---|---|
| airports | 33,750 | 29,747 | airports/airports.csv (OurAirports, runways, airportsdata time zones) |
| runways | 48,631 | 47,124 | OurAirports runways |
| waypoints | 143,494 | 114,984 | FAA NASR 69,408 · SIA France 1,841 · SIA overseas 508 (verified) + FlightGear 2012 71,737 (unverified, personal build only, dropped where a verified fix of the same name is within 20 km) |
| navaids | 11,451 | 11,008 | OurAirports worldwide 8,920, replaced or completed by FAA NASR 1,515 · OFMA 877 · SIA France 93 · overseas 46 (same ident within 5 km = same station; usage type and airport kept from OurAirports) |
| airways | 18,667 | 15,716 | FAA NASR 17,178 · SIA France 1,258 · overseas 231 |
| procedures | 192,512 | 192,512 | FAA CIFP SIDs and STARs (2612) and approaches (2611, see below) |

`airways.min_alt_ft/max_alt_ft`: MEA where published; otherwise 18,000 ft for J/Q/U* airways and 1,200 ft (US) or
2,000 ft elsewhere; max 60,000 ft, or 17,999 ft for US low airways.

Approaches: the FAA CIFP approach decoder is not trusted yet (its record count differs from the packaged file), so
the approach legs are the last packaged cycle, marked `source = FAA_CIFP_2611` and in `metadata.procedure_cycles`.
They are what the built-in database already holds.

## Extra layers
French (SIA) and German (DFS) SID/STARs are rows of `procedures`, told apart by `source`. An altitude window keeps
its floor, because the table holds one altitude. The reader of the current app therefore sees them without a change.

New tables, which an app build must learn to read: `airspace` (rings as zlib-compressed JSON `[[[lat, lon], ...]]`,
bounding box, limits), `vfr_points`, and `layers` (provider, licence, attribution and row count per layer; show the
attribution in the app). openAIP (non-commercial) is left out.

## Yearly snapshots
South Korea (`KR_MOLIT_2025-08-25`, `scripts/import_korea_molit.py`) is an official data.go.kr snapshot, not current
AIRAC data: its waypoints carry `is_verified_airac = 0`. Refreshed by hand. No SID/STAR is published there.

Luxembourg (`LU_ANA_*`, `scripts/import_luxembourg_inspire.py`, CC0) is handled the same way.

## Licence modes
The app does not filter by licence. `data/usage_scope.json` decides the build: `personal` includes FlightGear 2012
fixes; `commercial` leaves them out. A personal build is never registered while the scope is not personal.
Not an approved operational navigation database: planning reference only.
