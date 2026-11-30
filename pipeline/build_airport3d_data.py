"""Build the small JSON the 3D airport viewer reads (airspace volumes, runways, navaids, arrival track)."""
import csv, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ICAO = {"BRU": "EBBR"}


def inside_window(rings, lat, lon, half):
    return any(abs(p[0] - lat) <= half and abs(p[1] - lon) <= half for r in rings for p in r)


def build(code="BRU", half=0.5):
    d = json.load(open(ROOT / "viewer/viewer_data.json"))
    a = d["airports"][code]
    lat, lon = a["lat"], a["lon"]
    air = []
    for f in d["airspace"]:
        if f["lo"]["ref"] == "UNKNOWN" or f["hi"]["ref"] == "UNKNOWN":
            continue
        if inside_window(f["rings"], lat, lon, half):
            air.append({k: f[k] for k in ("src", "type", "name", "cls", "lo", "hi", "rings")})
    rwys = []
    with open(ROOT / "navigation/runways/runways_parsed.csv", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["airport_icao"] == ICAO[code] and r["source_le_latitude_deg"] and r["source_he_latitude_deg"]:
                rwys.append({"id": r["runway_pair"], "a": [float(r["source_le_latitude_deg"]), float(r["source_le_longitude_deg"])],
                             "b": [float(r["source_he_latitude_deg"]), float(r["source_he_longitude_deg"])], "w": float(r["width_ft"] or 150)})
    nav = []
    with open(ROOT / "navigation/navaids/navaids.csv", newline="") as fh:
        rd = csv.DictReader(fh)
        cols = rd.fieldnames
        la_c = next(c for c in cols if "lat" in c.lower()); lo_c = next(c for c in cols if "lon" in c.lower())
        id_c = next(c for c in cols if c.lower() in ("ident", "id", "identifier"))
        ty_c = next((c for c in cols if "type" in c.lower()), None)
        for r in rd:
            try:
                la, lo = float(r[la_c]), float(r[lo_c])
            except ValueError:
                continue
            if abs(la - lat) <= half and abs(lo - lon) <= half:
                nav.append({"id": r[id_c], "type": r[ty_c] if ty_c else "", "lat": la, "lon": lo})
    track = [p for l in d["legs"] if l["to"] == code for p in l["points"] if abs(p[0] - lat) <= half and abs(p[1] - lon) <= half]
    out = {"code": code, "icao": ICAO[code], "lat": lat, "lon": lon, "half": half, "tile": a["tile"],
           "airspace": air, "runways": rwys, "navaids": nav, "track": track, "notices": d["notices"]}
    (ROOT / f"viewer/airport3d_{code}.json").write_text(json.dumps(out, separators=(",", ":")))
    print(code, len(air), "airspace", len(rwys), "runways", len(nav), "navaids", len(track), "track pts")


if __name__ == "__main__":
    build(*(sys.argv[1:2] or ["BRU"]))
