import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
from shapely.geometry import box
from build_outline import fill_gaps, state_outline


def sq(x0, y0, x1, y1):
    return {"geometry": {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}}


def test_neighbouring_localities_merge_into_one_outline():
    lines, bbox = state_outline([sq(0, 0, 1, 1), sq(1, 0, 2, 1)])
    assert len(lines) == 1 and bbox == [0, 0, 2, 1]


def test_large_gap_is_filled_from_the_state_shape():
    # localities cover the bottom half; the state shape says the top half belongs too
    lines, bbox = state_outline([sq(0, 0, 2, 1)], reference=box(0, 0, 2, 2))
    assert len(lines) == 1 and bbox == [0, 0, 2, 2]


def test_small_differences_along_the_edge_are_left_alone():
    merged = box(0, 0, 2, 1)
    filled, big = fill_gaps(merged, box(0, 0, 2, 1.02))   # coarse shape overshoots a little
    assert big == [] and filled.equals(merged)


from build_outline import land_mask


def way(*pts):
    return {"type": "way", "geometry": [{"lon": x, "lat": y} for x, y in pts]}


def test_localities_reaching_over_the_sea_are_clipped_to_the_coast():
    # coastline: the land is the bottom half (y < 1) of a 2 x 2 box; the locality also covers the sea
    coast = {"elements": [way((2.5, 1), (-0.5, 1))]}
    state = box(-0.5, -0.5, 2.5, 1)   # coarse state shape: all the land in the box
    land = land_mask(coast, (-0.5, -0.5, 2.5, 2.5), reference=state)
    lines, bbox = state_outline([sq(0, 0, 2, 2)], reference=state, land=land)
    assert bbox[3] == 1   # nothing north of the coast (the sea half is gone)


def test_broken_coastline_is_not_used():
    coast = {"elements": [way((0.5, 1), (1.5, 1))]}   # doesn't close any land
    assert land_mask(coast, (-0.5, -0.5, 2.5, 2.5), reference=box(0, 0, 2, 1)) is None
