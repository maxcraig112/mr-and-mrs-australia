"""Turn OSM suburb boundary relations into simplified GeoJSON and tag stores with their suburb."""

SIMPLIFY_DEGREES = 0.0003    # ~30 m: crisp enough at street zoom, keeps the file small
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
    tol = max(SIMPLIFY_DEGREES, diag * 0.003)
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


def from_geojson(features, bbox, name_key="vic_loca_2"):
    """Vicmap/PSMA locality polygons -> merged, simplified features whose centre lies in bbox (W, S, E, N)."""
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
        x0, y0, x1, y1 = f["properties"]["bbox"]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if bbox[0] <= cx <= bbox[2] and bbox[1] <= cy <= bbox[3]:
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
    """Set store['suburb'] to the name of the containing suburb ('' if none)."""
    for s in stores:
        s["suburb"] = ""
        for f in feats:
            x0, y0, x1, y1 = f["properties"]["bbox"]
            if not (x0 <= s["lon"] <= x1 and y0 <= s["lat"] <= y1):
                continue
            polys = [[[tuple(pt) for pt in r] for r in p] for p in f["geometry"]["coordinates"]]
            if any(point_in_polygon(s["lon"], s["lat"], p) for p in polys):
                s["suburb"] = f["properties"]["name"]
                break
    return stores
