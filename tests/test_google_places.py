import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
from google_places import parse_place, split_rect, page_needs_more, merge_stores


def place(id="abc", name="Mr Wolf", lat=-37.86, lng=144.98, ptype="restaurant", status="OPERATIONAL", **extra):
    p = {"id": id, "displayName": {"text": name}, "location": {"latitude": lat, "longitude": lng},
         "formattedAddress": "9 Inkerman St, St Kilda VIC 3182, Australia", "primaryType": ptype,
         "primaryTypeDisplayName": {"text": "Restaurant"}, "types": [ptype, "establishment"],
         "businessStatus": status, "googleMapsUri": "https://maps.google.com/?cid=1"}
    p.update(extra)
    return p


def test_parse_place_shapes_record():
    r = parse_place(place())
    assert r == {"id": "google/abc", "name": "Mr Wolf", "kind": "mr", "category": "restaurant", "group": "food",
                 "cuisine": "Other restaurant", "lat": -37.86, "lon": 144.98, "address": "9 Inkerman St, St Kilda VIC 3182",
                 "osm_url": "", "place_id": "abc", "google_url": "https://maps.google.com/?cid=1",
                 "source": "google", "state": "VIC"}


def test_parse_place_rejects_non_matches_closed_and_non_business():
    assert parse_place(place(name="Mission Burrito")) is None
    assert parse_place(place(status="CLOSED_PERMANENTLY")) is None
    assert parse_place(place(ptype="school")) is None
    assert parse_place(place(ptype="locality", types=["locality", "political"])) is None
    assert parse_place(place(name="Miss Chu", status="CLOSED_TEMPORARILY"))["kind"] == "mrs"


def test_split_rect_quarters():
    q = split_rect((-38.0, 144.0, -37.0, 145.0))
    assert len(q) == 4
    assert (-38.0, 144.0, -37.5, 144.5) in q and (-37.5, 144.5, -37.0, 145.0) in q


def test_page_needs_more_when_matches_reach_end_of_page():
    names_full = ["Mr A"] * 18 + ["Mr B", "Mr C"]
    assert page_needs_more([place(name=n) for n in names_full], has_next=True)
    tail_junk = ["Mr A"] * 5 + ["Bakery"] * 15
    assert not page_needs_more([place(name=n) for n in tail_junk], has_next=True)
    assert not page_needs_more([place(name=n) for n in names_full], has_next=False)


def test_merge_prefers_google_and_keeps_osm_link():
    osm = [{"id": "node/1", "name": "Mr Wolf", "kind": "mr", "category": "restaurant", "lat": -37.8601, "lon": 144.9801,
            "address": "", "osm_url": "https://www.openstreetmap.org/node/1"},
           {"id": "node/2", "name": "Miss Chu", "kind": "mrs", "category": "restaurant", "lat": -37.81, "lon": 144.96,
            "address": "", "osm_url": "u2"}]
    g = [parse_place(place()), parse_place(place(id="z", name="Mr Natural", lat=-37.7, lng=145.1))]
    out = merge_stores(osm, g)
    names = sorted(r["name"] for r in out)
    assert names == ["Miss Chu", "Mr Natural", "Mr Wolf"]
    wolf = next(r for r in out if r["name"] == "Mr Wolf")
    assert wolf["source"] == "google" and wolf["osm_url"] == "https://www.openstreetmap.org/node/1"
    assert next(r for r in out if r["name"] == "Miss Chu").get("source", "osm") == "osm"


from google_places import is_food_or_retail


def test_is_food_or_retail_keeps_restaurants_and_stores():
    for ptype, types in [("restaurant", []), ("thai_restaurant", []), ("cafe", []), ("coffee_shop", []),
                         ("bakery", []), ("bar", []), ("meal_takeaway", []), ("clothing_store", []),
                         ("store", []), ("supermarket", []), ("florist", []), ("butcher_shop", []),
                         ("liquor_store", []), ("", ["food", "point_of_interest", "establishment"]),
                         ("", ["shoe_store", "store"])]:
        assert is_food_or_retail(ptype, types), ptype or types


def test_is_food_or_retail_drops_doctors_and_services():
    for ptype, types in [("doctor", ["doctor", "health"]), ("medical_center", []), ("physiotherapist", []),
                         ("service", []), ("general_contractor", []), ("lodging", []), ("beauty_salon", []),
                         ("hair_salon", []), ("car_repair", []), ("manufacturer", []), ("wholesaler", []),
                         ("educational_institution", []), ("sculpture", []), ("barber_shop", []), ("tattoo_shop", []), ("", ["point_of_interest", "establishment"])]:
        assert not is_food_or_retail(ptype, types), ptype or types


def test_parse_place_applies_food_or_retail_filter():
    assert parse_place(place(name="Mr Charles Han", ptype="doctor", types=["doctor", "health"])) is None


from google_places import google_group


def test_google_group():
    assert google_group("thai_restaurant", []) == "food"
    assert google_group("bakery", []) == "food"
    assert google_group("cafe", []) == "food"
    assert google_group("clothing_store", []) == "store"
    assert google_group("supermarket", []) == "store"
    assert google_group("", ["food", "establishment"]) == "food"
    assert parse_place(place())["group"] == "food"
    assert parse_place(place(name="Mr Simple", ptype="clothing_store"))["group"] == "store"


def test_merge_takes_specific_osm_cuisine_over_generic_google():
    osm = [{"id": "node/1", "name": "Mr Wolf", "kind": "mr", "category": "restaurant", "group": "food",
            "cuisine": "Italian", "lat": -37.8601, "lon": 144.9801, "address": "", "osm_url": "u"}]
    out = merge_stores(osm, [parse_place(place())])
    assert len(out) == 1 and out[0]["cuisine"] == "Italian"


def test_store_has_no_cuisine():
    assert parse_place(place(name="Mr Simple", ptype="clothing_store"))["cuisine"] == ""


def test_parse_place_keeps_vic_and_nsw_and_tags_the_state():
    assert parse_place(place(formattedAddress="1 Dean St, Albury NSW 2640, Australia"))["state"] == "NSW"
    assert parse_place(place(formattedAddress="5 Hume St, Wodonga VIC 3690, Australia"))["state"] == "VIC"
    assert parse_place(place(formattedAddress="Shop 2, Mildura"))["state"] == ""   # no state given: keep


def test_parse_place_keeps_qld_and_wa():
    assert parse_place(place(formattedAddress="2 Griffith St, Coolangatta QLD 4225, Australia"))["state"] == "QLD"
    assert parse_place(place(formattedAddress="4 Hay St, Perth WA 6000, Australia"))["state"] == "WA"


def test_parse_place_keeps_sa_tas_act():
    assert parse_place(place(formattedAddress="3 Main St, Mount Gambier SA 5290, Australia"))["state"] == "SA"
    assert parse_place(place(formattedAddress="9 Bunda St, Canberra ACT 2601, Australia"))["state"] == "ACT"
    assert parse_place(place(formattedAddress="1 Elizabeth St, Hobart TAS 7000, Australia"))["state"] == "TAS"
    assert parse_place(place(formattedAddress="1 Smith St, Darwin NT 0800, Australia"))["state"] == "NT"


def _osm(name, lat=-37.8601, lon=144.9801, id="node/1"):
    return {"id": id, "name": name, "kind": "mr", "category": "cafe", "group": "food", "cuisine": "Cafe",
            "lat": lat, "lon": lon, "address": "", "osm_url": "https://www.openstreetmap.org/" + id}


def test_merge_matches_google_names_padded_with_suburb_or_category():
    pairs = [("Mr Squeeze South Yarra", "Mr Squeeze"), ("Mr Crumb - Indian Restaurant in Hoppers Crossing.", "Mr Crumb"),
             ("Mister Minh", "Mr Minh"), ("Mr. Cafe Macedon", "Mr Macedon"), ("Mr Martins", "Mr Martins Cafe"),
             ("Mr Lee's Foods", "이선생 분식 Mr. Lee's BunSik"), ("Mr Dad Asian Supermarket", "Mr. Dad Super Market")]
    for gname, oname in pairs:
        out = merge_stores([_osm(oname)], [parse_place(place(name=gname))])
        assert len(out) == 1, (gname, oname)
        assert out[0]["source"] == "google" and out[0]["osm_url"].endswith("node/1")
        assert out[0]["name"] == oname   # the shopfront name from OSM, not Google's SEO title


def test_merge_keeps_different_businesses_apart():
    # different first word after the title
    assert len(merge_stores([_osm("Mr Panda")], [parse_place(place(name="Miss Pickle 1971"))])) == 2
    # same name but too far away for a fuzzy match
    assert len(merge_stores([_osm("Mr Squeeze", lat=-37.8611)], [parse_place(place(name="Mr Squeeze Prahran"))])) == 2
