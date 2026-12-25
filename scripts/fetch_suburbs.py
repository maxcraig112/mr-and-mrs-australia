"""Fetch Greater Melbourne suburb boundaries (OSM admin_level=10), write site/data/suburbs.geojson,
and tag every store in site/data/stores.json with its suburb.

Usage:
    python scripts/fetch_suburbs.py                       # query Overpass
    python scripts/fetch_suburbs.py --input data/raw/suburbs_overpass.json
    python scripts/fetch_suburbs.py --geojson data/raw/suburbs_vic/suburb-10-vic.geojson
        (Vicmap/PSMA locality polygons, e.g. github.com/anthwri/GeoJson-Data suburb-10-vic.geojson)
"""
import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from fetch_stores import BBOX, OUT as STORES, SUBURBS, fetch  # noqa: E402
from suburbs import assign_suburbs, build_suburbs, from_geojson  # noqa: E402
from fetch_google import STATE  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "suburbs_overpass.json"
QUERY = (
    "[out:json][timeout:300];"
    'rel["boundary"="administrative"]["admin_level"="10"]'
    f"({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]});"
    "out geom;"
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", type=pathlib.Path, help="saved Overpass response")
    ap.add_argument("--geojson", type=pathlib.Path, help="Vicmap/PSMA locality GeoJSON")
    args = ap.parse_args()
    if args.geojson:
        gj = json.loads(args.geojson.read_text(encoding="utf-8"))
        west_south_east_north = (STATE[1], STATE[0], STATE[3], STATE[2])   # all of Victoria
        feats = from_geojson(gj["features"], west_south_east_north)
    elif args.input:
        data = json.loads(args.input.read_text(encoding="utf-8"))
    else:
        data = fetch(QUERY)
        RAW.parent.mkdir(parents=True, exist_ok=True)
        RAW.write_text(json.dumps(data), encoding="utf-8")
    if not args.geojson:
        feats = build_suburbs(data["elements"])
    SUBURBS.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, separators=(",", ":")), encoding="utf-8")
    stores = json.loads(STORES.read_text(encoding="utf-8"))
    assign_suburbs(stores, feats)
    STORES.write_text(json.dumps(stores, ensure_ascii=False, indent=1), encoding="utf-8")
    tagged = sum(1 for s in stores if s["suburb"])
    print(f"wrote {len(feats)} suburbs ({SUBURBS.stat().st_size // 1024} KB); {tagged}/{len(stores)} stores tagged")


if __name__ == "__main__":
    main()
