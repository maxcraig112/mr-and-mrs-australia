"""Turn OSM suburb boundary relations into simplified GeoJSON and tag stores with their suburb."""

SIMPLIFY_DEGREES = 0.0005    # ~50 m: crisp enough at street zoom, keeps the files small
ROUND = 4                    # decimal places in output (~10 m)


def _pts(member):
    return [(g["lon"], g["lat"]) for g in member.get("geometry", [])]


def stitch_rings(members):
    """Join way segments (any direction) into closed rings; unclosable chains are dropped."""
    segs = [_pts(m) for m in members if m.get("type") == "way" and len(m.get("geometry", [])) >= 2]
    rings = []
    while segs:
        ring = list(segs.pop(0))
        progress = True
        while ring[0] != ring[-1] and progress:
            progress = False
            for i, s in enumerate(segs):
                if s[0] == ring[-1]:
                    ring += s[1:]
                elif s[-1] == ring[-1]:
                    ring += s[-2::-1]
                elif s[-1] == ring[0]:
                    ring = s[:-1] + ring
                elif s[0] == ring[0]:
                    ring = s[:0:-1] + ring
                else:
                    continue
                segs.pop(i)
                progress = True
                break
        if ring[0] == ring[-1] and len(ring) >= 4:
            rings.append(ring)
    return rings


def _perp(p, a, b):
    (x, y), (x1, y1), (x2, y2) = p, a, b
    dx, dy = x2 - x1, y2 - y1
    if dx == dy == 0:
        return ((x - x1) ** 2 + (y - y1) ** 2) ** 0.5
    return abs(dy * x - dx * y + x2 * y1 - y2 * x1) / (dx * dx + dy * dy) ** 0.5


def _dp(pts, tol):
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        s, e = stack.pop()
        best, idx = 0.0, None
        for i in range(s + 1, e):
            d = _perp(pts[i], pts[s], pts[e])
            if d > best:
                best, idx = d, i
        if idx is not None and best > tol:
            keep[idx] = True
            stack += [(s, idx), (idx, e)]
    return [p for p, k in zip(pts, keep) if k]


def simplify(ring, tol):
    """Douglas-Peucker on a closed ring (split in two halves so the closing point is stable)."""
    if len(ring) <= 5:
        return ring
    mid = len(ring) // 2
    out = _dp(ring[: mid + 1], tol)[:-1] + _dp(ring[mid:], tol)
    return out if len(out) >= 4 else ring


def point_in_polygon(x, y, polygon):
    """polygon = [outer, hole, ...]; even-odd rule across all rings."""
    inside = False
    for ring in polygon:
        for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                inside = not inside
    return inside


def _contains(outer, ring):
    return point_in_polygon(*ring[0], [outer])


def _feature(name, polys):
    """polys: list of [outer, *holes] rings as (x, y) tuples -> simplified GeoJSON MultiPolygon feature."""
    # Big rural localities can take a coarser outline than small inner suburbs.
    xs0 = [x for p in polys for x, _ in p[0]]
    ys0 = [y for p in polys for _, y in p[0]]
    diag = ((max(xs0) - min(xs0)) ** 2 + (max(ys0) - min(ys0)) ** 2) ** 0.5
    tol = max(SIMPLIFY_DEGREES, diag * 0.004)
    polys = [[[[round(x, ROUND), round(y, ROUND)] for x, y in simplify(r, tol)] for r in p] for p in polys]
    xs = [pt[0] for p in polys for pt in p[0]]
    ys = [pt[1] for p in polys for pt in p[0]]
    return {
        "type": "Feature",
        "properties": {"name": name, "bbox": [min(xs), min(ys), max(xs), max(ys)]},
        "geometry": {"type": "MultiPolygon", "coordinates": polys},
    }


def nice_name(upper):
    """'ST KILDA WEST' -> 'St Kilda West', 'MCKINNON' -> 'McKinnon'."""
    words = []
    for w in upper.title().split(" "):
        if w.startswith("Mc") and len(w) > 2:
            w = "Mc" + w[2].upper() + w[3:]
        words.append(w)
    return " ".join(words)


def locality_key(features):
    """The PSMA locality-name property and its state: 'vic_loca_2' -> ('vic_loca_2', 'VIC'),
    'sa_local_2' -> ('sa_local_2', 'SA')."""
    for f in features:
        for k in (f.get("properties") or {}):
            if k.endswith(("_loca_2", "_local_2")):   # SA's field names are cut short: sa_local_2
                return k, k.split("_")[0].upper()
    return None, ""


def from_geojson(features, bbox=None, name_key=None, state=None):
    """PSMA locality polygons (vic_loca_2 / nsw_loca_2 ...) -> merged, simplified features, tagged
    with their state; with bbox (W, S, E, N), only those whose centre lies inside it."""
    key, detected = locality_key(features)
    name_key = name_key or key
    state = state if state is not None else detected
    groups = {}
    for f in features:
        name = (f.get("properties") or {}).get(name_key)
        g = f.get("geometry") or {}
        if not name or g.get("type") not in ("Polygon", "MultiPolygon"):
            continue
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        groups.setdefault(name, []).extend([[tuple(pt) for pt in r] for r in p] for p in polys)
    feats = []
    for name, polys in groups.items():
        f = _feature(nice_name(name), polys)
        if state:
            f["properties"]["state"] = state
        x0, y0, x1, y1 = f["properties"]["bbox"]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if bbox is None or (bbox[0] <= cx <= bbox[2] and bbox[1] <= cy <= bbox[3]):
            feats.append(f)
    feats.sort(key=lambda f: f["properties"]["name"])
    return feats


def build_suburbs(elements):
    feats = []
    for e in elements:
        name = e.get("tags", {}).get("name")
        if e.get("type") != "relation" or not name:
            continue
        outers = stitch_rings([m for m in e.get("members", []) if m.get("role") in ("outer", "")])
        inners = stitch_rings([m for m in e.get("members", []) if m.get("role") == "inner"])
        if not outers:
            continue
        polys = [[o] for o in outers]
        for h in inners:
            for p in polys:
                if _contains(p[0], h):
                    p.append(h)
                    break
        feats.append(_feature(name, polys))
    feats.sort(key=lambda f: f["properties"]["name"])
    return feats


def assign_suburbs(stores, feats):
    """Set store['suburb'] to the name of the containing suburb ('' if none), and store['state'] to
    that suburb's state when it has one (otherwise any state the store already had is kept)."""
    for s in stores:
        s["suburb"] = ""
        s.setdefault("state", "")
        best, best_area = None, None
        for f in feats:
            x0, y0, x1, y1 = f["properties"]["bbox"]
            if not (x0 <= s["lon"] <= x1 and y0 <= s["lat"] <= y1):
                continue
            # Overlapping localities (QLD's offshore "Coral Sea" reaches the coast): the smallest wins.
            area = (x1 - x0) * (y1 - y0)
            if best is not None and area >= best_area:
                continue
            polys = [[[tuple(pt) for pt in r] for r in p] for p in f["geometry"]["coordinates"]]
            if any(point_in_polygon(s["lon"], s["lat"], p) for p in polys):
                best, best_area = f, area
        if best:
            s["suburb"] = best["properties"]["name"]
            s["state"] = best["properties"].get("state") or s["state"]
        if not s["suburb"]:   # just outside a simplified outline (a pier, the shoreline): nearest suburb
            near = _nearest(s, feats)
            if near:
                s["suburb"] = near["properties"]["name"]
                s["state"] = near["properties"].get("state") or s["state"]
    return stores


NEAREST_DEGREES = 0.005   # ~500 m


def _nearest(s, feats):
    best, best_d = None, NEAREST_DEGREES
    for f in feats:
        x0, y0, x1, y1 = f["properties"]["bbox"]
        if not (x0 - best_d <= s["lon"] <= x1 + best_d and y0 - best_d <= s["lat"] <= y1 + best_d):
            continue
        for p in f["geometry"]["coordinates"]:
            for a, b in zip(p[0], p[0][1:]):
                d = _seg_dist((s["lon"], s["lat"]), a, b)
                if d < best_d:
                    best, best_d = f, d
    return best


def _seg_dist(p, a, b):
    (x, y), (x1, y1), (x2, y2) = p, a, b
    dx, dy = x2 - x1, y2 - y1
    t = 0 if dx == dy == 0 else max(0, min(1, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)))
    return ((x - x1 - t * dx) ** 2 + (y - y1 - t * dy) ** 2) ** 0.5
