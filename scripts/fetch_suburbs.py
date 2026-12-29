"""Write site/data/suburbs-<state>.geojson (suburb outlines, one file per state) and tag every store
in site/data/stores.json with its suburb and state.

Usage:
    python scripts/fetch_suburbs.py                       # query Overpass
    python scripts/fetch_suburbs.py --input data/raw/suburbs_overpass.json
    python scripts/fetch_suburbs.py --geojson data/raw/suburbs_*/suburb-10-*.geojson
        (PSMA locality polygons, e.g. github.com/anthwri/GeoJson-Data suburb-10-<state>.geojson;
         the state is read from the property names, vic_loca_2 / nsw_loca_2 ...)
"""
import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from fetch_stores import BBOX, OUT as STORES, SUBURBS, fetch  # noqa: E402
from suburbs import assign_suburbs, build_suburbs, from_geojson  # noqa: E402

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
    ap.add_argument("--geojson", type=pathlib.Path, nargs="+", help="PSMA locality GeoJSON, one file per state")
    args = ap.parse_args()
    if args.geojson:
        feats = []
        for path in args.geojson:
            feats += from_geojson(json.loads(path.read_text(encoding="utf-8"))["features"])
        feats.sort(key=lambda f: (f["properties"]["name"], f["properties"].get("state", "")))
    elif args.input:
        data = json.loads(args.input.read_text(encoding="utf-8"))
    else:
        data = fetch(QUERY)
        RAW.parent.mkdir(parents=True, exist_ok=True)
        RAW.write_text(json.dumps(data), encoding="utf-8")
    if not args.geojson:
        feats = build_suburbs(data["elements"])
    for state in sorted({f["properties"].get("state", "") for f in feats}):
        path = SUBURBS.parent / SUBURBS.name.format(state=(state or "all").lower())
        part = [f for f in feats if f["properties"].get("state", "") == state]
        path.write_text(json.dumps({"type": "FeatureCollection", "features": part}, separators=(",", ":")), encoding="utf-8")
        print(f"wrote {len(part)} {state or 'untagged'} suburbs to {path.name} ({path.stat().st_size // 1024} KB)")
    # Search index: [name, state, bbox] for every suburb, so the page can search all states without
    # downloading their outlines (each state's file is fetched when one of its suburbs is opened).
    index = SUBURBS.parent / "suburbs-index.json"
    index.write_text(json.dumps([[f["properties"]["name"], f["properties"].get("state", ""), f["properties"]["bbox"]]
                                 for f in feats], separators=(",", ":")), encoding="utf-8")
    print(f"wrote {index.name} ({index.stat().st_size // 1024} KB)")
    stores = json.loads(STORES.read_text(encoding="utf-8"))
    assign_suburbs(stores, feats)
    STORES.write_text(json.dumps(stores, ensure_ascii=False, indent=1), encoding="utf-8")
    tagged = sum(1 for s in stores if s["suburb"])
    print(f"{tagged}/{len(stores)} stores tagged with a suburb")


if __name__ == "__main__":
    main()
