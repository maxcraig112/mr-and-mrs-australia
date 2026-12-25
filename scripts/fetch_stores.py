"""Fetch Mr/Mrs-named businesses in Greater Melbourne from OpenStreetMap and write site/data/stores.json.

Usage:
    python scripts/fetch_stores.py               # query Overpass (retries across mirrors)
    python scripts/fetch_stores.py --input raw.json   # reuse a saved Overpass response
"""
import argparse
import json
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from stores import to_records  # noqa: E402
from suburbs import assign_suburbs  # noqa: E402
from google_places import merge_stores  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "site" / "data" / "stores.json"
SUBURBS = ROOT / "site" / "data" / "suburbs.geojson"
RAW = ROOT / "data" / "raw" / "overpass.json"
GOOGLE = ROOT / "data" / "google_stores.json"   # written by fetch_google.py
BBOX = (-38.50, 144.40, -37.40, 145.65)  # south, west, north, east
QUERY = (
    "[out:json][timeout:180];"
    'nwr["name"~"(^|[^a-z])(mr|mister|mrs|ms|miss|missus)([^a-z]|$)",i]'
    f"({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]});"
    "out center tags;"
)
MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]


def fetch(query=QUERY, attempts=6):
    body = urllib.parse.urlencode({"data": query}).encode()
    wait = 60
    for attempt in range(1, attempts + 1):
        retry_after = 0
        for url in MIRRORS:
            try:
                req = urllib.request.Request(url, data=body, headers={"User-Agent": "mr-and-mrs-melbourne"})
                with urllib.request.urlopen(req, timeout=200) as resp:
                    raw = resp.read().decode("utf-8")
                if raw.lstrip().startswith("{"):
                    return json.loads(raw)
                print(f"  {url} returned a non-JSON busy page", file=sys.stderr)
            except urllib.error.HTTPError as exc:  # 429 = rate limited, 502/504 = overloaded
                print(f"  {url} failed (HTTP {exc.code})", file=sys.stderr)
                if exc.code == 429:
                    retry_after = max(retry_after, int(exc.headers.get("Retry-After") or 0))
            except Exception as exc:
                print(f"  {url} failed ({exc})", file=sys.stderr)
            time.sleep(5)  # don't hammer the next mirror straight away
        pause = max(wait, retry_after)
        print(f"attempt {attempt}/{attempts} failed; waiting {pause}s", file=sys.stderr)
        time.sleep(pause)
        wait *= 2
    sys.exit("Overpass unavailable; try again later or pass --input")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", type=pathlib.Path)
    args = ap.parse_args()
    if args.input:
        data = json.loads(args.input.read_text(encoding="utf-8"))
    else:
        data = fetch()
        RAW.parent.mkdir(parents=True, exist_ok=True)
        RAW.write_text(json.dumps(data), encoding="utf-8")
    records = to_records(data["elements"])
    if GOOGLE.exists():
        google = json.loads(GOOGLE.read_text(encoding="utf-8"))
        print(f"merging {len(google)} Google stores with {len(records)} OSM stores")
        records = merge_stores(records, google)
    if SUBURBS.exists():
        assign_suburbs(records, json.loads(SUBURBS.read_text(encoding="utf-8"))["features"])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(records, ensure_ascii=False, indent=1), encoding="utf-8")
    counts = Counter(r["kind"] for r in records)
    print(f"wrote {len(records)} stores to {OUT.relative_to(ROOT)}: "
          f"{counts['mr']} mr, {counts['mrs']} mrs, {counts['both']} both")


if __name__ == "__main__":
    main()
