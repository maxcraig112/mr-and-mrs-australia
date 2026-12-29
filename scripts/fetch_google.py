"""Fetch every Mr / Mrs business in Australia, state by state, from Google Places (New) Text Search, once,
and save them to data/google_stores.json for the website build.

Every API response is cached in data/raw/google/, and the running request count is kept in
data/raw/google/usage.json, so re-running never pays twice and the hard cap holds across runs.

Usage:
    python scripts/fetch_google.py --stop-at 1000      # pause at a checkpoint
    python scripts/fetch_google.py                     # continue (stops at MONTHLY_CAP a month, HARD_CAP in all)
    python scripts/fetch_google.py --cities-only       # new requests only for the fine city grids
Google gives 5000 free Text Search Pro requests a month, so MONTHLY_CAP keeps each month free; months
are counted in US Pacific time (UTC-8), like Google's billing. Re-running after a stop carries on: every
search already made comes from the cache.
Then: python scripts/fetch_stores.py --input data/raw/overpass.json  (merges Google + OSM into the site)
"""
import argparse
import hashlib
from datetime import datetime, timedelta, timezone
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
HARD_CAP = 10000                           # all months together
MONTHLY_CAP = 5000                         # Google's free Text Search Pro requests per month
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
# Later states, searched after NSW: each has fine grids over its cities ((rows), (cols) as above),
# a centre to order cells by, and its bounds for the coarse cells over the rest of the state.
OTHER_STATES = [
    {"code": "act", "grids": [((8, 14), (12, 18))], "centre": (-35.28, 149.13), "bounds": (-36.0, 148.7, -35.1, 149.5)},
    {"code": "tas", "grids": [((-18, -14), (8, 12))], "centre": (-42.88, 147.33), "bounds": (-43.8, 143.7, -39.4, 148.6)},
    {"code": "sa", "grids": [((10, 16), (-22, -16))], "centre": (-34.93, 138.6), "bounds": (-38.2, 128.9, -25.9, 141.1)},
    {"code": "nt", "grids": [((92, 96), (-44, -42))], "centre": (-12.46, 130.84), "bounds": (-26.1, 128.9, -10.9, 138.1)},
    # Perth; then south-east Queensland (Brisbane, Gold Coast, Sunshine Coast), Townsville, Cairns.
    {"code": "wa", "grids": [((20, 26), (-94, -88))], "centre": (-31.95, 115.86), "bounds": (-35.2, 113.0, -14.2, 128.9)},
    {"code": "qld", "grids": [((36, 46), (24, 30)), ((68, 72), (6, 10)), ((76, 80), (2, 6))],
     "centre": (-27.47, 153.03), "bounds": (-29.2, 138.3, -9.1, 153.6)},
]
PACIFIC = timezone(timedelta(hours=-8))   # Google bills Maps by US Pacific months


def localities_path(code):
    return ROOT / "data" / "raw" / f"suburbs_{code}" / f"suburb-10-{code}.geojson"
MIN_CELL_DEG = 0.012                       # ~1.3 km: never split finer than this
MAX_PAGES = 3                              # Google returns at most 60 results (3 x 20) per search


def load_key():
    for line in (ROOT / ".env").read_text(encoding="utf-8-sig").splitlines():
        k, _, v = line.partition("=")
        if k.strip() == "GOOGLE_PLACES_KEY" and v.strip():
            return v.strip().strip('"').strip("'")
    sys.exit("GOOGLE_PLACES_KEY missing from .env")


def this_month():
    return datetime.now(PACIFIC).strftime("%Y-%m")


class Client:
    def __init__(self, key, stop_at):
        self.key = key
        self.stop_at = min(stop_at, HARD_CAP)
        CACHE.mkdir(parents=True, exist_ok=True)
        usage = json.loads(USAGE.read_text()) if USAGE.exists() else {}
        self.used = usage.get("requests", 0)
        self.months = usage.get("months", {})
        self.month = this_month()
        self.new = 0
        self.cached = 0
        self.skipped = 0

    @property
    def month_used(self):
        return self.months.get(self.month, 0)

    def search(self, term, rect, page_token=None, allow_new=True):
        """allow_new=False: answer from the cache only (an empty result if this search was never made)."""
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
        if not allow_new:
            self.skipped += 1
            return {}
        if self.used >= self.stop_at or self.month_used >= MONTHLY_CAP:
            raise StopIteration
        req = urllib.request.Request(URL, data=json.dumps(body).encode(), method="POST", headers={
            "Content-Type": "application/json", "X-Goog-Api-Key": self.key, "X-Goog-FieldMask": FIELDS})
        self.used += 1
        self.new += 1
        self.months[self.month] = self.month_used + 1
        USAGE.write_text(json.dumps({"requests": self.used, "months": self.months}))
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


def initial_cells(with_kind=False):
    """Victoria first (Greater Melbourne plus the regional ring, nearest to the CBD first, then the
    rest of the state), then New South Wales (Greater Sydney, then the rest), then OTHER_STATES. Cells are computed from
    the original grid origin so cells already searched match the cache. with_kind: (cell, is_city)
    pairs, is_city for the fine city grids."""
    vic = [_cell(i, j) for i in range(-RING["south"], GRID + RING["north"])
           for j in range(-RING["west"], GRID + RING["east"])]
    nsw_centres = _locality_centres(NSW_LOCALITIES)
    sydney = [c for c in (_cell(i, j) for i in range(*SYDNEY_ROWS) for j in range(*SYDNEY_COLS))
              if _has_locality(c, nsw_centres)]
    sydney_area = _cell(SYDNEY_ROWS[0], SYDNEY_COLS[0])[:2] + _cell(SYDNEY_ROWS[1] - 1, SYDNEY_COLS[1] - 1)[2:]
    city = lambda cells: [(c, True) for c in cells]
    rest = lambda cells: [(c, False) for c in cells]
    cells = (city(sorted(vic, key=lambda c: _dist(c, CENTRE)))
             + rest(sorted(state_cells(), key=lambda c: _dist(c, CENTRE)))
             + city(sorted(sydney, key=lambda c: _dist(c, SYDNEY)))
             + rest(sorted(state_cells(NSW_STATE, nsw_centres, sydney_area), key=lambda c: _dist(c, SYDNEY))))
    for st in OTHER_STATES:
        centres = _locality_centres(localities_path(st["code"]))
        if not centres:
            continue
        fine, areas = [], []
        for rows, cols in st["grids"]:
            fine += [c for c in (_cell(i, j) for i in range(*rows) for j in range(*cols)) if _has_locality(c, centres)]
            areas.append(_cell(rows[0], cols[0])[:2] + _cell(rows[1] - 1, cols[1] - 1)[2:])
        coarse = [c for c in state_cells(st["bounds"], centres, (0, 0, 0, 0)) if not any(_inside(c, a) for a in areas)]
        cells += (city(sorted(fine, key=lambda c: _dist(c, st["centre"])))
                  + rest(sorted(coarse, key=lambda c: _dist(c, st["centre"]))))
    kinds = {}
    for c, is_city in cells:                # cells shared by neighbouring states are searched once
        kinds[c] = kinds.get(c, False) or is_city
    return list(kinds.items()) if with_kind else list(kinds)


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
    ap.add_argument("--cities-only", action="store_true",
                    help="make new requests only for the fine city grids (the rest is answered from the cache)")
    args = ap.parse_args()
    client = Client(load_key(), args.stop_at)
    print(f"requests used so far: {client.used} ({client.month_used} in {client.month}, free up to {MONTHLY_CAP}); "
          f"will stop at {client.stop_at} in all")

    found = {}
    queue = deque((term, cell, is_city or not args.cities_only)
                  for cell, is_city in initial_cells(with_kind=True) for term in TERMS)
    done = True
    try:
        while queue:
            term, rect, allow_new = queue.popleft()
            token, overflow = None, False
            for page in range(MAX_PAGES):
                data = client.search(term, rect, token, allow_new)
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
                queue.extend((term, q, allow_new) for q in split_rect(rect))
    except StopIteration:
        done = False
    if client.skipped:
        done = False

    stores = sorted(found.values(), key=lambda r: r["name"].lower())
    OUT.write_text(json.dumps(stores, ensure_ascii=False, indent=1), encoding="utf-8")
    counts = {k: sum(1 for s in stores if s["kind"] == k) for k in ("mr", "mrs", "both")}
    print(f"{'DONE' if done else 'PAUSED'}: {client.used} requests used in total "
          f"({client.new} new, {client.cached} from cache), {len(queue)} searches still queued"
          + (f", {client.skipped} skipped (not cities)" if client.skipped else "")
          + f"; {client.month_used} used in {client.month}")
    print(f"saved {len(stores)} stores to {OUT.relative_to(ROOT)}: {counts['mr']} mr, {counts['mrs']} mrs, {counts['both']} both")


if __name__ == "__main__":
    main()
