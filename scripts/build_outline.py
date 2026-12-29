"""Write site/data/states.geojson: each state's outline (state borders + coast + islands), built from
the PSMA locality polygons, one feature per state with its code, name and a bbox to zoom to.

Usage: python scripts/build_outline.py [locality.geojson ...]
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from outline import chain_edges, outer_edges  # noqa: E402
from suburbs import locality_key, simplify  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCES = [ROOT / "data" / "raw" / "suburbs_vic" / "suburb-10-vic.geojson",
           ROOT / "data" / "raw" / "suburbs_nsw" / "suburb-10-nsw.geojson"]
OUT = ROOT / "site" / "data" / "states.geojson"
NAMES = {"VIC": "Victoria", "NSW": "New South Wales"}
MIN_SPAN_DEG = 0.05      # drop slivers smaller than ~5 km
TOLERANCE_DEG = 0.0008   # ~80 m


def state_outline(features):
    rings = []
    for f in features:
        g = f["geometry"]
        for poly in ([g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]):
            rings += [[tuple(pt) for pt in r] for r in poly]
    lines = []
    for line in chain_edges(outer_edges(rings)):
        xs, ys = [p[0] for p in line], [p[1] for p in line]
        if max(max(xs) - min(xs), max(ys) - min(ys)) < MIN_SPAN_DEG:
            continue
        lines.append([[round(x, 4), round(y, 4)] for x, y in simplify(line, TOLERANCE_DEG)])
    return lines


def fit_bbox(lines):
    """Bbox of the longest line (the mainland), so far-off islands like Lord Howe don't zoom the map out."""
    main = max(lines, key=len)
    xs, ys = [p[0] for p in main], [p[1] for p in main]
    return [min(xs), min(ys), max(xs), max(ys)]


def main():
    sources = [pathlib.Path(a) for a in sys.argv[1:]] or SOURCES
    feats = []
    for src in sources:
        features = json.loads(src.read_text(encoding="utf-8"))["features"]
        code = locality_key(features)[1]
        lines = state_outline(features)
        feats.append({"type": "Feature",
                      "properties": {"code": code, "name": NAMES.get(code, code), "bbox": fit_bbox(lines)},
                      "geometry": {"type": "MultiLineString", "coordinates": lines}})
        print(f"{code}: {len(lines)} outline parts ({sum(map(len, lines))} points)")
    OUT.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, separators=(",", ":")),
                   encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
