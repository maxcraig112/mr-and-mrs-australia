"""Fetch every Mr / Mrs business in Victoria and New South Wales from Google Places (New) Text Search, once,
and save them to data/google_stores.json for the website build.

Every API response is cached in data/raw/google/, and the running request count is kept in
data/raw/google/usage.json, so re-running never pays twice and the hard cap holds across runs.

Usage:
    python scripts/fetch_google.py --stop-at 1000      # pause at a checkpoint
    python scripts/fetch_google.py                     # continue (hard cap: 5000 requests total)
Then: python scripts/fetch_stores.py --input data/raw/overpass.json  (merges Google + OSM into the site)
"""
import argparse
import hashlib
import json
import pathlib
import sys
import urllib.error
import urllib.request
from collections import deque

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from google_places import page_needs_more, parse_place, split_rect  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "raw" / "google"
USAGE = CACHE / "usage.json"
OUT = ROOT / "data" / "google_stores.json"
HARD_CAP = 5000
URL = "https://places.googleapis.com/v1/places:searchText"
FIELDS = ",".join([
    "places.id", "places.displayName", "places.location", "places.formattedAddress", "places.primaryType",
    "places.types", "places.businessStatus", "places.googleMapsUri", "nextPageToken",
])
TERMS = ["Mr", "Mrs", "Miss", "Mister", "Ms"]
BBOX = (-38.50, 144.40, -37.40, 145.65)   # south, west, north, east (same as the OSM fetch)
GRID = 4                                   # 4x4 grid over BBOX, quarter cells that overflow
# Regional ring around Greater Melbourne, in whole grid cells (rows south/north, columns west/east):
# reaches Phillip Island & Wonthaggi, Geelong & Ballarat, Bendigo & Seymour, Warragul & Traralgon.
RING = {"south": 1, "north": 3, "west": 3, "east": 3}
CENTRE = (-37.81, 144.96)
REGION = (-38.775, 143.4625, -36.575, 146.5875)   # south, west, north, east of BBOX + RING
# Rest of Victoria: coarser cells (2x2 of the grid above), only where Victorian localities exist.
STATE = (-39.25, 140.9, -33.9, 150.1)
LOCALITIES = ROOT / "data" / "raw" / "suburbs_vic" / "suburb-10-vic.geojson"
# New South Wales, on the same grid (so cells along the border are shared with Victoria's, and cached).
# Greater Sydney, from Kiama to Port Stephens and out to the Blue Mountains, gets the fine grid, in
# whole grid rows / columns counted from BBOX's south-west corner (even, so coarse cells line up).
SYDNEY_ROWS, SYDNEY_COLS = (12, 22), (16, 26)
SYDNEY = (-33.87, 151.21)
NSW_STATE = (-37.6, 140.9, -28.1, 159.2)   # includes Lord Howe Island
NSW_LOCALITIES = ROOT / "data" / "raw" / "suburbs_nsw" / "suburb-10-nsw.geojson"
MIN_CELL_DEG = 0.012                       # ~1.3 km: never split finer than this
MAX_PAGES = 3                              # Google returns at most 60 results (3 x 20) per search


def load_key():
    for line in (ROOT / ".env").read_text(encoding="utf-8-sig").splitlines():
        k, _, v = line.partition("=")
        if k.strip() == "GOOGLE_PLACES_KEY" and v.strip():
            return v.strip().strip('"').strip("'")
    sys.exit("GOOGLE_PLACES_KEY missing from .env")


class Client:
    def __init__(self, key, stop_at):
        self.key = key
        self.stop_at = min(stop_at, HARD_CAP)
        CACHE.mkdir(parents=True, exist_ok=True)
        self.used = json.loads(USAGE.read_text())["requests"] if USAGE.exists() else 0
        self.new = 0
        self.cached = 0

    def search(self, term, rect, page_token=None):
        body = {"textQuery": term, "pageSize": 20, "languageCode": "en", "regionCode": "AU",
                "locationRestriction": {"rectangle": {"low": {"latitude": rect[0], "longitude": rect[1]},
                                                      "high": {"latitude": rect[2], "longitude": rect[3]}}}}
        if page_token:
            body["pageToken"] = page_token
        key = hashlib.sha1(json.dumps([term, rect, page_token]).encode()).hexdigest()
        path = CACHE / f"{key}.json"
        if path.exists():
            self.cached += 1
            return json.loads(path.read_text(encoding="utf-8"))
        if self.used >= self.stop_at:
            raise StopIteration
        req = urllib.request.Request(URL, data=json.dumps(body).encode(), method="POST", headers={
            "Content-Type": "application/json", "X-Goog-Api-Key": self.key, "X-Goog-FieldMask": FIELDS})
        self.used += 1
        self.new += 1
        USAGE.write_text(json.dumps({"requests": self.used}))
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            sys.exit(f"Google API error {exc.code}: {exc.read().decode('utf-8', 'replace')[:500]}")
        path.write_text(json.dumps(data), encoding="utf-8")
        if self.new % 100 == 0:
            print(f"  ... {self.used} requests used", flush=True)
        return data


def _cell(i, j, size=1):
    """Grid cell (south, west, north, east) at row i, column j of a grid `size` times as coarse."""
    s, w, n, e = BBOX
    dy, dx = size * (n - s) / GRID, size * (e - w) / GRID
    return (round(s + i * dy, 6), round(w + j * dx, 6), round(s + (i + 1) * dy, 6), round(w + (j + 1) * dx, 6))


def _dist(c, centre):
    return (((c[0] + c[2]) / 2 - centre[0]) ** 2 + ((c[1] + c[3]) / 2 - centre[1]) ** 2) ** 0.5


def _has_locality(c, centres):
    return any(c[0] <= la < c[2] and c[1] <= lo < c[3] for la, lo in centres)


def _inside(c, area):
    return c[0] >= area[0] and c[1] >= area[1] and c[2] <= area[2] and c[3] <= area[3]


def initial_cells():
    """Victoria first (Greater Melbourne plus the regional ring, nearest to the CBD first, then the
    rest of the state), then New South Wales (Greater Sydney, then the rest). Cells are computed from
    the original grid origin so cells already searched match the cache."""
    vic = [_cell(i, j) for i in range(-RING["south"], GRID + RING["north"])
           for j in range(-RING["west"], GRID + RING["east"])]
    nsw_centres = _locality_centres(NSW_LOCALITIES)
    sydney = [c for c in (_cell(i, j) for i in range(*SYDNEY_ROWS) for j in range(*SYDNEY_COLS))
              if _has_locality(c, nsw_centres)]
    sydney_area = _cell(SYDNEY_ROWS[0], SYDNEY_COLS[0])[:2] + _cell(SYDNEY_ROWS[1] - 1, SYDNEY_COLS[1] - 1)[2:]
    cells = (sorted(vic, key=lambda c: _dist(c, CENTRE))
             + sorted(state_cells(), key=lambda c: _dist(c, CENTRE))
             + sorted(sydney, key=lambda c: _dist(c, SYDNEY))
             + sorted(state_cells(NSW_STATE, nsw_centres, sydney_area), key=lambda c: _dist(c, SYDNEY)))
    return list(dict.fromkeys(cells))   # border cells shared by both states are searched once


def _locality_centres(path=LOCALITIES):
    if not path.exists():
        return []
    out = []
    for f in json.loads(path.read_text(encoding="utf-8"))["features"]:
        g = f.get("geometry") or {}
        rings = [g["coordinates"][0]] if g.get("type") == "Polygon" else [p[0] for p in g.get("coordinates", [])]
        pts = [pt for r in rings for pt in r]
        if pts:
            xs, ys = [pt[0] for pt in pts], [pt[1] for pt in pts]
            out.append(((min(ys) + max(ys)) / 2, (min(xs) + max(xs)) / 2))
    return out


def state_cells(state=STATE, centres=None, fine_area=REGION):
    """Coarse cells (2x2 of the grid) over a state that contain at least one of its localities and
    are not already inside fine_area (which the fine grid covers)."""
    s, w, n, e = BBOX
    dy, dx = 2 * (n - s) / GRID, 2 * (e - w) / GRID
    centres = _locality_centres() if centres is None else centres
    cells = []
    i = int((state[0] - s) // dy)
    while s + i * dy < state[2]:
        j = int((state[1] - w) // dx)
        while w + j * dx < state[3]:
            c = _cell(i, j, size=2)
            if not _inside(c, fine_area) and _has_locality(c, centres):
                cells.append(c)
            j += 1
        i += 1
    return cells


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stop-at", type=int, default=HARD_CAP, help=f"pause once this many requests are used (max {HARD_CAP})")
    args = ap.parse_args()
    client = Client(load_key(), args.stop_at)
    print(f"requests used so far: {client.used}; will stop at {client.stop_at}")

    found = {}
    queue = deque((term, cell) for cell in initial_cells() for term in TERMS)
    done = True
    try:
        while queue:
            term, rect = queue.popleft()
            token, overflow = None, False
            for page in range(MAX_PAGES):
                data = client.search(term, rect, token)
                places = data.get("places", [])
                for p in places:
                    rec = parse_place(p)
                    if rec:
                        found[rec["place_id"]] = rec
                token = data.get("nextPageToken")
                if not page_needs_more(places, bool(token)):
                    break
                if page == MAX_PAGES - 1:
                    overflow = True
            if overflow and rect[2] - rect[0] > MIN_CELL_DEG:
                queue.extend((term, q) for q in split_rect(rect))
    except StopIteration:
        done = False

    stores = sorted(found.values(), key=lambda r: r["name"].lower())
    OUT.write_text(json.dumps(stores, ensure_ascii=False, indent=1), encoding="utf-8")
    counts = {k: sum(1 for s in stores if s["kind"] == k) for k in ("mr", "mrs", "both")}
    print(f"{'DONE' if done else 'PAUSED'}: {client.used} requests used in total "
          f"({client.new} new, {client.cached} from cache), {len(queue)} searches still queued")
    print(f"saved {len(stores)} stores to {OUT.relative_to(ROOT)}: {counts['mr']} mr, {counts['mrs']} mrs, {counts['both']} both")


if __name__ == "__main__":
    main()
