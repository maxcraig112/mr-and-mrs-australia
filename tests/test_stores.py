import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
import pytest
from stores import classify, is_business, to_records


@pytest.mark.parametrize("name,kind", [
    ("Mr Burger", "mr"), ("Mister Donut", "mr"), ("Mr. Wolf", "mr"), ("MR.DOT Richmond", "mr"),
    ("Mrs Robinson Cafe", "mrs"), ("Little Miss Chu", "mrs"), ("Ms Frankie", "mrs"),
    ("Mrs. Fields", "mrs"), ("miss meraki", "mrs"),
    ("Mr & Mrs Smith", "both"), ("Mister and Miss", "both"), ("MS&MR Kitchens", "both"),
    ("Mister & Missus M", "both"),
    ("Mission Burrito", None), ("Missy's", None), ("Mrkt", None),
    ("MS Tax Professionals", None), ("Freedom From Ms", None), ("Hamrs", None),
    ("Mstherapy Skin & Beauty", None), ("Msquared Cafe", None),
])
def test_classify(name, kind):
    assert classify(name) == kind


def test_is_business():
    assert is_business({"amenity": "cafe"})
    assert is_business({"shop": "bakery"})
    assert not is_business({"amenity": "parking"})
    assert not is_business({"amenity": "school"})
    assert not is_business({"highway": "residential"})


def el(id, name, lat, lon, type="node", **tags):
    e = {"type": type, "id": id, "tags": {"name": name, **tags}}
    if type == "node":
        e.update(lat=lat, lon=lon)
    else:
        e["center"] = {"lat": lat, "lon": lon}
    return e


def test_to_records_filters_and_shapes():
    recs = to_records([
        el(1, "Mr Wolf", -37.8, 144.9, amenity="restaurant", **{"addr:housenumber": "9", "addr:street": "Inkerman St", "addr:suburb": "St Kilda"}),
        el(2, "Miss Chu", -37.81, 144.96, type="way", amenity="fast_food"),
        el(3, "Mission Burrito", -37.8, 144.9, amenity="restaurant"),
        el(4, "Mr Parking", -37.8, 144.9, amenity="parking"),
    ])
    assert [r["name"] for r in recs] == ["Mr Wolf", "Miss Chu"]
    wolf, chu = recs
    assert wolf == {"id": "node/1", "name": "Mr Wolf", "kind": "mr", "category": "restaurant", "group": "food",
                    "cuisine": "Other restaurant", "lat": -37.8, "lon": 144.9, "address": "9 Inkerman St, St Kilda",
                    "osm_url": "https://www.openstreetmap.org/node/1"}
    assert chu["lat"] == -37.81 and chu["address"] == "" and chu["category"] == "fast food"
    assert chu["osm_url"] == "https://www.openstreetmap.org/way/2"


def test_to_records_dedupes_nearby_same_name():
    recs = to_records([
        el(1, "Mr Wolf", -37.8, 144.9, amenity="restaurant"),
        el(2, "Mr Wolf", -37.8002, 144.9001, type="way", amenity="restaurant"),
        el(3, "Mr Wolf", -37.9, 145.1, amenity="restaurant"),
    ])
    assert len(recs) == 2


def test_is_business_only_food_and_shops():
    assert is_business({"amenity": "restaurant"}) and is_business({"amenity": "fast_food"})
    assert is_business({"amenity": "bar"}) and is_business({"shop": "clothes"})
    assert not is_business({"amenity": "doctors"})
    assert not is_business({"amenity": "dentist"})
    assert not is_business({"craft": "carpenter"})
    assert not is_business({"office": "lawyer"})
    assert not is_business({"shop": "hairdresser"})
    assert not is_business({"shop": "car_repair"})
    assert not is_business({"amenity": "charity"})


from stores import store_group


def test_store_group_osm():
    assert store_group({"amenity": "cafe"}) == "food"
    assert store_group({"amenity": "pub"}) == "food"
    assert store_group({"shop": "bakery"}) == "food"
    assert store_group({"shop": "deli"}) == "food"
    assert store_group({"shop": "clothes"}) == "store"
    assert store_group({"shop": "supermarket"}) == "store"


def test_to_records_sets_group():
    recs = to_records([el(1, "Mr Wolf", -37.8, 144.9, amenity="restaurant"),
                       el(2, "Mr Simple", -37.7, 144.8, shop="clothes")])
    assert [r["group"] for r in recs] == ["food", "store"]
