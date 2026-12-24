# US airspace (FAA)

Source: the FAA 28-day NASR subscription (US government work, public domain, commercial use allowed). Written to
`airspace/faa/` in the same pack format as the French and German packs.

| Kept | As |
|---|---|
| Class B and C | `TMA` |
| Class D | `CTR` |
| Restricted (R), prohibited (P) | `R`, `P` |
| Warning areas (W) | `D` |
| Military operations areas (MOA) | `OTHER` |

Left out: class E, alert areas, national security areas. Boundaries are simplified to about 0.03 NM. Holes and subtracted parts
cannot be drawn: the area is shown whole and its name ends in "(exclusions not shown)". Areas whose shape or limits cannot be
read are left out and counted in `index.json` (`parseStats`). Times of use and NOTAM activation are not included.
Planning practice only, not for navigation.
