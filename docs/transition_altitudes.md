# Transition altitudes (planning table)

`data/transition_altitudes.json` (rows under `records`) lists the transition altitude (TA) by state or territory,
with per-aerodrome exceptions where it varies. **Planning information only.** The app must
show every value with "verify on chart"; the approach or terminal chart is the authority.

There is no free, reusable worldwide TA database. This table was compiled by hand from state
AIPs (ENR 1.7, AD 2) and, where no AIP page could be read, from secondary references. Nothing
is copied from proprietary chart or navigation databases: two countries (Kosovo, Ukraine)
whose only figure came from such a product are left as `see_chart`.

## How good is each row

Every row and every exception has a `status`:

| Status | Meaning | App display |
| --- | --- | --- |
| `confirmed_aip` | The value was read on an official AIP, eAIP or regulatory page | Show the value |
| `listed_aip` | Credited to an official AIP in the compiled list; the page was not read | Show, marked "unverified" |
| `reference` | Secondary, community or chart reference | Show as a hint only |
| `see_chart` | No reliable figure | Show nothing; say "see chart" |

Rows with `recheck: true` come from an older edition: check them against the current AIP.

## Fields

- `taKind`: `fixed` (one value), `default` (value plus exceptions), `typical` (the real TA
  varies by TMA or aerodrome; `taFt` is a reference value) or `none`.
- `scope`: `uniform_fir`, `default_with_exceptions`, `per_tma_or_ad`, `elevation_formula`, `pending`.
- `elevation_formula` rows (Somalia, Guinea, Malawi, Sierra Leone, Uganda outside Entebbe) give
  `formula.offsetFt` (3,000 ft above the aerodrome elevation) and `formula.appliesTo`. Apply it
  only to the aerodromes named there. `roundUpToFt` is set only where the AIP states the rounding.
- `minTaFt`: a floor where the AIP gives only a minimum (India, Myanmar, Cabo Verde, Ethiopia).
- `tlFl`: a fixed transition level where the AIP gives one.
- `exceptions[]`: per-aerodrome or per-area values, matched by `icao` first.

## Lookup

1. Match the aerodrome ICAO code against `exceptions[].icao`.
2. Otherwise take the row whose `icaoPrefixes` entry is the longest match for the code.
3. If `taKind` is `typical` or `none`, show "varies, see chart" and use `taFt` only as a hint.

The prefixes are a best-effort hint, not an authority.

## Known disputes (kept visible, not hidden)

- **Spain, Granada-Jaen (LEGR):** ENR 1.7 AMDT 2026/403 reads 7,000 ft; a later amendment is credited with 13,000 ft. Stored as 13,000 `listed_aip` with the note.
- **Israel:** only a virtual-ATC wiki was found (18,000 ft over the sea, 35,000 ft over land). Stored as `reference`.
- **Nepal:** the 13,500 ft in the list matches a TMA ceiling, not a TA. Left as `see_chart`.
- **Montenegro, Qatar, French Polynesia and others:** listed with a source page that was not read. `listed_aip`.

## Rights

The values are facts taken from state AIPs and secondary references. Commercial reuse of the
compiled table has not been reviewed, so the dataset is `personalUseOnly` with
`commercialUseAllowed: false` and its layer (`transition_altitudes`) must be switched off in a
paid or public release, like the other personal-use layers.

## Updating

Edit the table in `scripts/build_transition_altitudes.py` (the source of truth), run it, then
`scripts/register_transition_altitudes_manifest.py`. Promote a row to `confirmed_aip` only after
reading its page, and record the page URL and edition.
