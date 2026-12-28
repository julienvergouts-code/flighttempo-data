#!/usr/bin/env python3
"""Swedish airspace from LFV's Digital AIM WFS (CC BY 4.0) -> airspace/lfv_sweden/, the same pack format as the others.

Kept: CTR, TMA sectors, restricted, prohibited and danger areas, TIZ/TIA (radio mandatory), ATZ and temporary reserved
areas. The TMAW layer (whole-TMA outlines without limits) repeats the sectors and is left out.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "scripts"))
import import_faa_airspace as pack  # noqa: E402
import import_lfv_sweden as lfv  # noqa: E402

OUT = ROOT / "airspace" / "lfv_sweden"
LAYERS = {"CTR": "CTR", "TMAS": "TMA", "RSTA": "R", "DNGA": "D", "TIZ": "TIZ", "TIA": "RMZ", "ATZ": "ATZ", "TRA": "TRA"}
MINIMUM = 300


def limit(value: str | None) -> dict:
    text = (value or "").strip().upper()
    if text == "GND":
        return {"ft": 0, "ref": "GND"}
    if text == "UNL":
        return {"ft": 99999, "ref": "UNL"}
    flight_level = re.fullmatch(r"FL\s*(\d+)", text)
    if flight_level:
        return {"ft": int(flight_level[1]) * 100, "ref": "FL"}
    if text.isdigit():
        return {"ft": int(text), "ref": "MSL"}
    return {"ft": None, "ref": "UNKNOWN"}


def build(getter) -> tuple[list[dict], int]:
    features, rejected = [], 0
    for layer_name, kind in LAYERS.items():
        for item in lfv.layer(layer_name, getter):
            p, geometry = item["properties"], item["geometry"]
            name = (p.get("LOCATION") or p.get("NAMEOFAREA") or "").strip()
            area_kind = "P" if kind == "R" and re.match(r"ES P\d", name) else kind
            cls = (p.get("COMMENT_1") or "").strip() if kind in ("CTR", "TMA", "TIZ", "ATZ") else ""
            rings = [geometry["coordinates"][0]] if geometry["type"] == "Polygon" else []
            if geometry["type"] == "Polygon" and len(geometry["coordinates"]) > 1:
                name += " (exclusions not shown)"
            try:
                features.append(pack.feature(
                    f"lfv-{layer_name}-{p['MSID']}", area_kind, name, cls if re.fullmatch("[A-G]", cls) else "",
                    limit(p.get("LOWER")), limit(p.get("UPPER")), [(lat, lon) for lon, lat, *_ in rings[0]]))
            except (IndexError, pack.Unreadable):
                rejected += 1
    return features, rejected


def run(out: Path = OUT, getter=lfv.get, today: date | None = None) -> None:
    today = today or datetime.now(timezone.utc).date()
    capabilities = getter(f"{lfv.WFS}GetCapabilities").decode("utf-8", "replace")
    if lfv.LICENCE_MARKER not in capabilities:
        raise ValueError("LFV service no longer states CC BY 4.0; nothing published")
    features, rejected = build(getter)
    if len(features) < MINIMUM or rejected > len(features) * 0.03:
        raise ValueError(f"unexpected airspace count: {len(features)} kept, {rejected} rejected")
    effective = lfv.ANCHOR + timedelta(days=28 * ((today - lfv.ANCHOR).days // 28))
    licence = {"license": "CC BY 4.0", "licenseUrl": "https://creativecommons.org/licenses/by/4.0/",
               "attribution": lfv.ATTRIBUTION}
    packed = gzip.compress(json.dumps({"schema": 1, "region": "SE", "source": "LFV Digital AIM", **licence,
                                       "features": sorted(features, key=lambda f: f["id"])},
                                      ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9, mtime=0)
    index = {"schema": 1, **licence, "alterations": "Converted from WFS; boundaries simplified; holes not drawn.",
             "effectiveDate": effective.isoformat(), "expiryDate": (effective + timedelta(days=27)).isoformat(),
             "format": "FlightTempo LFV Sweden airspace packs", "provider": "LFV (Luftfartsverket)",
             "sourceUrl": "https://daim.lfv.se/geoserver/wfs", "commercialUseAllowed": True, "operationalUse": False,
             "rejectedAreas": rejected,
             "regions": [{"region": "SE", "file": "SE.json.gz", "featureCount": len(features),
                          "sizeBytes": len(packed), "sha256": hashlib.sha256(packed).hexdigest()}]}
    out.mkdir(parents=True, exist_ok=True)
    (out / "SE.json.gz").write_bytes(packed)
    (out / "index.json").write_text(json.dumps(index, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"LFV airspace: {len(features)} areas, {rejected} rejected")


if __name__ == "__main__":
    run()
