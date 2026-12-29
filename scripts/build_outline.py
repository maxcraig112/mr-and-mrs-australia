"""Write site/data/states.geojson: each state's outline (state borders + coast + islands), built by
merging its PSMA locality polygons, one feature per state with its code, name and a bbox to zoom to.
Needs shapely (pip install shapely): some states' localities don't share exact vertices with their
neighbours, so they are merged with a tiny overlap that closes the gaps.

Localities don't cover every state completely: SA's leave out the Maralinga Tjarutja lands in the
north-west. Large gaps are filled from coarse state boundaries (australian-states.min.geojson from
github.com/anthwri/GeoJson-Data, saved in data/raw/), so the detailed coastline is kept.

Some localities reach out over the sea (the NT's coastal ones do), which hides the coast and joins the
islands to the mainland. For those states the outline is clipped to land, built from OpenStreetMap's
coastline (data/raw/coastline_<state>.json, an Overpass response for COASTLINES' box):
    way["natural"="coastline"](south,west,north,east);out geom;

Usage: python scripts/build_outline.py [locality.geojson ...]
"""
import json
import pathlib
import sys

from shapely.geometry import LineString, Polygon, box
from shapely.ops import polygonize, unary_union

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from suburbs import locality_key  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCES = [ROOT / "data" / "raw" / f"suburbs_{st}" / f"suburb-10-{st}.geojson" for st in ("vic", "nsw", "sa", "tas", "act", "nt", "qld", "wa")]
OUT = ROOT / "site" / "data" / "states.geojson"
STATE_SHAPES = ROOT / "data" / "raw" / "australian-states.min.geojson"   # coarse, for filling gaps
COASTLINE = ROOT / "data" / "raw" / "coastline_{state}.json"   # OSM coastline, for states whose localities reach the sea
COASTLINES = {                                                 # south, west, north, east of each Overpass query
    "NT": (-17.3, 128.8, -10.6, 138.3),
    "QLD": (-29.3, 137.9, -9.0, 153.8),
    "WA": (-35.3, 112.8, -13.5, 129.1),
}
NAMES = {"VIC": "Victoria", "NSW": "New South Wales", "SA": "South Australia", "TAS": "Tasmania",
         "ACT": "Australian Capital Territory", "NT": "Northern Territory", "QLD": "Queensland",
         "WA": "Western Australia"}
MIN_SPAN_DEG = 0.05      # drop slivers smaller than ~5 km
TOLERANCE_DEG = 0.0015   # ~150 m
GAP_DEG = 0.0005         # ~50 m overlap that closes slivers between neighbouring localities
FILL_MIN_AREA = 0.05     # square degrees (~500 km²): smaller differences are just the coarse coastline
FILL_MARGIN_DEG = 0.01   # ~1 km: the coarse boundary's own error along the localities' edge
SEA_LIMIT_DEG = 0.1      # ~10 km: clipped states also lose anything this far beyond the coarse shape
                         # (sea outside the coastline's box, e.g. QLD's offshore localities west of 137.9)


def _polygons(geometry):
    out = []
    for poly in ([geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]):
        if len(poly[0]) < 4:
            continue
        shape = Polygon(poly[0], [r for r in poly[1:] if len(r) >= 4]).buffer(0)   # buffer(0) repairs rings
        if not shape.is_empty:
            out.append(shape)
    return out


def fill_gaps(merged, reference, land=None):
    """Add the parts of the coarse state shape that the localities leave out, if they are large.
    With `land`, only land is added (the coarse shape's rough coast bulges over the sea in places)."""
    if reference is None:
        return merged, []
    if land is not None:
        reference = reference.intersection(land)
    gap = reference.difference(merged.buffer(FILL_MARGIN_DEG))
    big = [g for g in getattr(gap, "geoms", [gap]) if g.area >= FILL_MIN_AREA]
    if not big:
        return merged, []
    # Grow each gap back by the margin so it meets the localities without a seam.
    filled = unary_union([merged] + [g.buffer(FILL_MARGIN_DEG * 1.5, join_style="mitre").intersection(reference)
                                     for g in big])
    return filled, big


def land_mask(coast, area, reference):
    """Land inside `area` (a box) from OSM coastline ways, plus everything outside the box (left as is).
    Faces of the coastline + box edges are land when the coarse state shape mostly covers them, or,
    for small ones (islands the coarse shape leaves out), when the localities do. None if the
    coastline looks broken (its land covers too little of the coarse shape)."""
    frame = box(area[1], area[0], area[3], area[2])
    lines = [LineString([(g["lon"], g["lat"]) for g in w["geometry"]]) for w in coast["elements"]
             if w.get("type") == "way" and len(w.get("geometry", [])) >= 2]
    edges = unary_union([ln.intersection(frame) for ln in lines] + [frame.exterior])
    land = []
    for face in polygonize(edges):
        if face.intersection(reference).area > 0.5 * face.area:
            land.append(face)
    land = unary_union(land)
    # The frame can take in a neighbour's land too (harmless: only this state's localities are clipped),
    # so check how much of the state the land covers.
    expected = reference.intersection(frame).area
    covered = land.intersection(reference).area
    if covered < 0.9 * expected:
        print(f"  coastline land covers {covered:.2f} of the state shape's {expected:.2f} sq deg: not clipping")
        return None
    return unary_union([land, box(-180, -90, 180, 90).difference(frame)])


def state_outline(features, reference=None, land=None):
    """Lines (outer rings and holes) of the merged localities (large gaps filled from `reference`),
    and the bbox of the largest piece (the mainland, so far-off islands like Lord Howe don't zoom
    the map out)."""
    polys = [p.buffer(GAP_DEG, join_style="mitre") for f in features for p in _polygons(f["geometry"])]
    merged = unary_union(polys).buffer(-GAP_DEG, join_style="mitre")
    if land is not None:
        sea = merged.difference(land).area
        merged = merged.intersection(land).intersection(reference.buffer(SEA_LIMIT_DEG)).buffer(0)
        print(f"  clipped {sea:.2f} sq deg of sea off the localities")
    merged, filled = fill_gaps(merged, reference, land)
    for g in filled:
        print(f"  filled a gap of {g.area:.2f} sq deg at {[round(v, 2) for v in g.bounds]} from the state shape")
    parts = list(getattr(merged, "geoms", [merged]))
    lines = []
    for part in parts:
        for ring in [part.exterior, *part.interiors]:
            x0, y0, x1, y1 = ring.bounds
            if max(x1 - x0, y1 - y0) < MIN_SPAN_DEG:
                continue
            lines.append([[round(x, 4), round(y, 4)] for x, y in ring.simplify(TOLERANCE_DEG).coords])
    main = max(parts, key=lambda p: p.area)
    return lines, [round(v, 4) for v in main.bounds]


def main():
    sources = [pathlib.Path(a) for a in sys.argv[1:]] or SOURCES
    shapes = {}
    if STATE_SHAPES.exists():
        for f in json.loads(STATE_SHAPES.read_text(encoding="utf-8"))["features"]:
            shapes[f["properties"]["STATE_NAME"]] = unary_union(_polygons(f["geometry"]))
    else:
        print(f"note: {STATE_SHAPES.relative_to(ROOT)} missing, so gaps in the localities are not filled")
    feats = []
    for src in sources:
        features = json.loads(src.read_text(encoding="utf-8"))["features"]
        code = locality_key(features)[1]
        reference = shapes.get(NAMES.get(code))
        land = None
        coast_path = pathlib.Path(str(COASTLINE).format(state=code.lower()))
        if code in COASTLINES and reference is not None and coast_path.exists():
            land = land_mask(json.loads(coast_path.read_text(encoding="utf-8")), COASTLINES[code], reference)
        lines, bbox = state_outline(features, reference, land)
        feats.append({"type": "Feature",
                      "properties": {"code": code, "name": NAMES.get(code, code), "bbox": bbox},
                      "geometry": {"type": "MultiLineString", "coordinates": lines}})
        print(f"{code}: {len(lines)} outline parts ({sum(map(len, lines))} points)")
    OUT.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, separators=(",", ":")),
                   encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
