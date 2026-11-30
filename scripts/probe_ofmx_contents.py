#!/usr/bin/env python3
"""Developer probe: what the OFMA OFMX packages contain besides VFR points (publishes nothing).

For a few regions: counts every XML element type, Dpn codeType values, navaid types (Vor/Ndb/Dme/Tcn/Mkr),
and route/segment elements (Rte/Rsg), with a few samples of IFR-looking designated points.
"""
from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import import_ofma_ofmx_vfr_points as ofmx  # noqa: E402
import xml.etree.ElementTree as ET  # noqa: E402

REGIONS = sys.argv[1:] or ["EB", "LF", "ED", "LS"]


def main() -> int:
    cfg = json.loads((ROOT / "data/ofma_ofmx_sources.json").read_text(encoding="utf-8"))
    airac = ofmx.current_airac()
    for source in cfg["regions"]:
        if source["region"] not in REGIONS:
            continue
        try:
            url, *_ = ofmx.resolve_ofmx_source(source, airac)
            raw, _ = ofmx.fetch(url)
            xml = ofmx.xml_from_zip(raw, source)
            root = ET.fromstring(xml)
        except Exception as e:  # noqa: BLE001
            print(f"== {source['region']}: FAILED {e!r}")
            continue
        names = collections.Counter(ofmx.local_name(n) for n in root.iter())
        dpn_types = collections.Counter()
        samples = collections.defaultdict(list)
        for n in root.iter():
            ln = ofmx.local_name(n)
            if ln == "dpn":
                t = ofmx.text(n, "codeType").upper()
                dpn_types[t] += 1
                if t not in ofmx.VFR_TYPES and len(samples[t]) < 4:
                    uid = next((c for c in n if ofmx.local_name(c) == "dpnuid"), None)
                    samples[t].append((ofmx.text(uid, "codeId") if uid is not None else "", ofmx.text(n, "txtName")))
            elif ln in ("vor", "ndb", "dme", "tcn", "mkr") and len(samples[ln]) < 3:
                uid = next((c for c in n if ofmx.local_name(c).endswith("uid")), None)
                samples[ln].append((ofmx.text(uid, "codeId") if uid is not None else "", ofmx.text(n, "txtName")))
        top = {k: v for k, v in names.most_common() if k in (
            "ase", "abd", "dpn", "vor", "ndb", "dme", "tcn", "mkr", "rte", "rsg", "ahp", "rwy", "obs", "ogr", "gbr",
            "sid", "sia", "iap", "plp", "fqy", "ser", "uni", "tsa", "ins")}
        print(f"== {source['region']} ({source['regionName']}), AIRAC {airac}, {len(xml) // 1024} KB")
        print("   elements:", top)
        print("   Dpn codeType:", dict(dpn_types))
        for k, v in samples.items():
            print(f"   sample {k}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
