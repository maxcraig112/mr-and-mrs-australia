"""Write site/data/victoria.geojson: Victoria's outline (state borders + coast + islands),
built from the Vicmap/PSMA locality polygons.

Usage: python scripts/build_outline.py [path/to/suburb-10-vic.geojson]
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from outline import chain_edges, outer_edges  # noqa: E402
from suburbs import simplify  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "raw" / "suburbs_vic" / "suburb-10-vic.geojson"
OUT = ROOT / "site" / "data" / "victoria.geojson"
MIN_SPAN_DEG = 0.05      # drop slivers smaller than ~5 km
TOLERANCE_DEG = 0.0008   # ~80 m


def main():
    src = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else SRC
    rings = []
    for f in json.loads(src.read_text(encoding="utf-8"))["features"]:
        g = f["geometry"]
        for poly in ([g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]):
            rings += [[tuple(pt) for pt in r] for r in poly]
    lines = []
    for line in chain_edges(outer_edges(rings)):
        xs, ys = [p[0] for p in line], [p[1] for p in line]
        if max(max(xs) - min(xs), max(ys) - min(ys)) < MIN_SPAN_DEG:
            continue
        lines.append([[round(x, 4), round(y, 4)] for x, y in simplify(line, TOLERANCE_DEG)])
    OUT.write_text(json.dumps({"type": "Feature", "properties": {"name": "Victoria"},
                               "geometry": {"type": "MultiLineString", "coordinates": lines}},
                              separators=(",", ":")), encoding="utf-8")
    print(f"wrote {len(lines)} outline parts ({sum(map(len, lines))} points, {OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
