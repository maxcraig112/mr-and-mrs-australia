import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
from suburbs import stitch_rings, simplify, point_in_polygon, build_suburbs, assign_suburbs

SQUARE = [(0, 0), (2, 0), (2, 2), (0, 2), (0, 0)]


def way(*pts, role="outer"):
    return {"type": "way", "role": role, "geometry": [{"lon": x, "lat": y} for x, y in pts]}


def test_stitch_rings_joins_reversed_segments():
    rings = stitch_rings([way((0, 0), (2, 0)), way((0, 2), (2, 2)), way((2, 0), (2, 2)), way((0, 2), (0, 0))])
    assert len(rings) == 1
    r = rings[0]
    assert r[0] == r[-1] and len(r) == 5
    assert set(r) == {(0, 0), (2, 0), (2, 2), (0, 2)}


def test_stitch_rings_drops_unclosed():
    assert stitch_rings([way((0, 0), (1, 0)), way((5, 5), (6, 6))]) == []


def test_simplify_removes_collinear_points_and_keeps_closed():
    ring = [(0, 0), (1, 0), (2, 0), (2, 2), (0, 2), (0, 0)]
    out = simplify(ring, 0.01)
    assert (1, 0) not in out and out[0] == out[-1] and len(out) == 5


def test_point_in_polygon_with_hole():
    poly = [SQUARE, [(0.5, 0.5), (1.5, 0.5), (1.5, 1.5), (0.5, 1.5), (0.5, 0.5)]]
    assert point_in_polygon(0.25, 0.25, poly)
    assert not point_in_polygon(1, 1, poly)      # in the hole
    assert not point_in_polygon(3, 3, poly)


def rel(name, outer_pts, id=1):
    return {"type": "relation", "id": id, "tags": {"name": name, "boundary": "administrative", "admin_level": "10"},
            "members": [way(*outer_pts)]}


def test_build_suburbs_and_assign():
    feats = build_suburbs([rel("Fitzroy", SQUARE, 1), rel("Carlton", [(2, 0), (4, 0), (4, 2), (2, 2), (2, 0)], 2),
                           {"type": "relation", "id": 3, "tags": {"name": "Broken"}, "members": [way((9, 9), (8, 8))]}])
    assert [f["properties"]["name"] for f in feats] == ["Carlton", "Fitzroy"]   # sorted, broken dropped
    f = feats[1]
    assert f["type"] == "Feature" and f["geometry"]["type"] == "MultiPolygon"
    assert f["properties"]["bbox"] == [0, 0, 2, 2]
    stores = [{"name": "A", "lon": 1, "lat": 1}, {"name": "B", "lon": 3, "lat": 1}, {"name": "C", "lon": 9, "lat": 9}]
    assign_suburbs(stores, feats)
    assert [s["suburb"] for s in stores] == ["Fitzroy", "Carlton", ""]


from suburbs import from_geojson, nice_name


def test_nice_name():
    assert nice_name("ST KILDA WEST") == "St Kilda West"
    assert nice_name("MCKINNON") == "McKinnon"
    assert nice_name("FITZROY NORTH") == "Fitzroy North"


def gj(name, ring):
    return {"type": "Feature", "properties": {"vic_loca_2": name},
            "geometry": {"type": "Polygon", "coordinates": [[list(p) for p in ring]]}}


def test_from_geojson_filters_merges_and_names():
    far = [(150, -30), (151, -30), (151, -29), (150, -29), (150, -30)]
    a = [(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)]
    b = [(5, 5), (6, 5), (6, 6), (5, 6), (5, 5)]
    feats = from_geojson([gj("ST KILDA", a), gj("ST KILDA", b), gj("UNDERBOOL", far)], bbox=(-1, -1, 10, 10))
    assert len(feats) == 1
    f = feats[0]
    assert f["properties"]["name"] == "St Kilda"
    assert len(f["geometry"]["coordinates"]) == 2
    assert f["properties"]["bbox"] == [0, 0, 6, 6]


def test_from_geojson_tags_state_from_property_prefix():
    a = [(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)]
    nsw = {"type": "Feature", "properties": {"nsw_loca_2": "RICHMOND"},
           "geometry": {"type": "Polygon", "coordinates": [[list(p) for p in a]]}}
    [f] = from_geojson([nsw])
    assert f["properties"]["name"] == "Richmond" and f["properties"]["state"] == "NSW"
    [v] = from_geojson([gj("RICHMOND", a)])
    assert v["properties"]["state"] == "VIC"


def test_assign_suburbs_sets_state_and_keeps_existing_when_outside():
    a = [(0, 0), (2, 0), (2, 2), (0, 2), (0, 0)]
    feats = from_geojson([gj("FITZROY", a)])
    stores = [{"lon": 1, "lat": 1}, {"lon": 9, "lat": 9, "state": "NSW"}, {"lon": 9, "lat": 9}]
    assign_suburbs(stores, feats)
    assert [(s["suburb"], s["state"]) for s in stores] == [("Fitzroy", "VIC"), ("", "NSW"), ("", "")]


def test_assign_suburbs_falls_back_to_a_suburb_just_outside():
    a = [(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)]
    feats = from_geojson([gj("PORT MELBOURNE", a)])
    stores = [{"lon": 1.003, "lat": 0.5}, {"lon": 1.2, "lat": 0.5}]
    assign_suburbs(stores, feats)
    assert [s["suburb"] for s in stores] == ["Port Melbourne", ""]


def test_assign_suburbs_prefers_the_smallest_of_overlapping_suburbs():
    sea = [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]
    town = [(1, 1), (2, 1), (2, 2), (1, 2), (1, 1)]
    feats = from_geojson([gj("CORAL SEA", sea), gj("TOWNSVILLE CITY", town)])
    stores = [{"lon": 1.5, "lat": 1.5}, {"lon": 5, "lat": 5}]
    assign_suburbs(stores, feats)
    assert [s["suburb"] for s in stores] == ["Townsville City", "Coral Sea"]
