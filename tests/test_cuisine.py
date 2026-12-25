import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
from cuisine import from_google, from_osm


def test_google_specific_restaurant_types():
    assert from_google("vietnamese_restaurant", [], "Mr Pho") == "Vietnamese"
    assert from_google("thai_restaurant", [], "Miss Siam") == "Thai"
    assert from_google("sushi_restaurant", [], "Mr Sushi") == "Japanese"
    assert from_google("ramen_restaurant", [], "Mr Ramen") == "Japanese"
    assert from_google("pizza_restaurant", [], "Mr Pizza") == "Pizza"
    assert from_google("lebanese_restaurant", [], "Mr Falafel") == "Middle Eastern"
    assert from_google("hamburger_restaurant", [], "Mr Burger") == "Burgers & fast food"


def test_google_food_groups():
    assert from_google("cafe", [], "Miss Lucy") == "Café"
    assert from_google("coffee_shop", [], "Mr Bean") == "Café"
    assert from_google("bakery", [], "Mr Crumb") == "Bakery & desserts"
    assert from_google("ice_cream_shop", [], "Miss Gelato") == "Bakery & desserts"
    assert from_google("bar", [], "Miss Collins") == "Bar & pub"
    assert from_google("meal_takeaway", [], "Mr Chook") == "Burgers & fast food"


def test_google_generic_restaurant_uses_types_then_name():
    assert from_google("restaurant", ["restaurant", "korean_restaurant"], "Mr Kim") == "Korean"
    assert from_google("restaurant", ["restaurant"], "Mr Ramen San") == "Japanese"
    assert from_google("restaurant", ["restaurant"], "Mr PHO Hoa") == "Vietnamese"
    assert from_google("restaurant", ["restaurant"], "Mr Wolf") == "Other restaurant"


def test_osm():
    assert from_osm({"amenity": "restaurant", "cuisine": "vietnamese;asian"}, "Mr Minh") == "Vietnamese"
    assert from_osm({"amenity": "cafe"}, "Miss Marie") == "Café"
    assert from_osm({"amenity": "fast_food", "cuisine": "chicken"}, "Mr Chook") == "Burgers & fast food"
    assert from_osm({"amenity": "fast_food", "cuisine": "pizza"}, "Mr Natural") == "Pizza"
    assert from_osm({"amenity": "pub"}, "Miss Moses") == "Bar & pub"
    assert from_osm({"shop": "bakery"}, "Mr Baker") == "Bakery & desserts"
    assert from_osm({"amenity": "restaurant"}, "Mr Dosa") == "Indian"
    assert from_osm({"amenity": "restaurant"}, "Mr Wolf") == "Other restaurant"


def test_aliases_fold_stragglers():
    assert from_google("shawarma_restaurant", [], "Mr Shawarma") == "Middle Eastern"
    assert from_google("korean_barbecue_restaurant", [], "Mrs Kim's Grill") == "Korean"
    assert from_google("chicken_wings_restaurant", [], "Mr Wings") == "Burgers & fast food"
    assert from_google("hot_pot_restaurant", [], "Mr Hot Pot") == "Chinese"
    assert from_osm({"amenity": "cafe", "cuisine": "coffee_shop"}, "Mr Bean") == "Café"
    assert from_osm({"amenity": "cafe", "cuisine": "juice"}, "Mr Squeeze") == "Café"
    assert from_google("restaurant", ["restaurant"], "Miss Frank Cafe") == "Café"
    assert from_google("restaurant", ["restaurant"], "Miss Chocolatte") == "Bakery & desserts"
