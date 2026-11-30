"""Slim data file for the 3D globe viewer: airports, legs and airspace volumes near the airports."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TYPES = {"CTR": "ctr", "ATZ": "ctr", "TMA": "tma", "CTA": "tma", "R": "res", "D": "res", "P": "res", "TSA": "res", "TRA": "res"}


def thin(ring, max_pts=120):
    step = max(1, len(ring) // max_pts)
    r = ring[::step]
    if r[-1] != ring[-1]:
        r.append(ring[-1])
    return [[round(p[0], 3), round(p[1], 3)] for p in r]


def build():
    d = json.load(open(ROOT / "viewer/viewer_data.json"))
    air = []
    for f in d["airspace"]:
        g = TYPES.get(f["type"])
        if not g or "UNKNOWN" in (f["lo"]["ref"], f["hi"]["ref"]):
            continue
        air.append({"g": g, "t": f["type"], "n": f["name"], "s": f["src"], "lo": [f["lo"]["ft"], f["lo"]["ref"]],
                    "hi": [f["hi"]["ft"], f["hi"]["ref"]], "r": [thin(r) for r in f["rings"]]})
    out = {
        "airports": [{"c": k, "n": v["name"], "lat": v["lat"], "lon": v["lon"]} for k, v in d["airports"].items()],
        "legs": [{"from": l["from"], "to": l["to"], "nm": l["nm"], "p": [[round(a, 3), round(b, 3)] for a, b in l["points"]]} for l in d["legs"]],
        "airspace": air,
        "terrain": d["terrain"],
        "notices": d["notices"],
    }
    p = ROOT / "viewer/globe/globe_data.json"
    p.write_text(json.dumps(out, separators=(",", ":")))
    print(len(out["legs"]), "legs", len(air), "airspace", p.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    build()
