"""Pure helpers for turning Google Places (New) Text Search results into store records."""
import math
import re

from cuisine import OTHER, from_google
from stores import classify

EXCLUDED_TYPES = {
    "school", "primary_school", "secondary_school", "university", "locality", "political", "route",
    "park", "church", "place_of_worship", "parking", "transit_station", "bus_station", "train_station",
    "sublocality", "neighborhood", "postal_code", "street_address", "premise", "cemetery",
}
MERGE_METRES = 150
INTERSTATE = re.compile(r"\b(NSW|ACT|SA|TAS|QLD|NT|WA)\s+\d{4}\b")

FOOD_TYPES = {
    "cafe", "coffee_shop", "bakery", "bar", "pub", "wine_bar", "cocktail_bar", "meal_takeaway", "meal_delivery",
    "ice_cream_shop", "dessert_shop", "donut_shop", "bagel_shop", "sandwich_shop", "juice_shop", "tea_house",
    "cafeteria", "food_court", "deli", "confectionery", "chocolate_shop", "candy_store", "brewery", "winery",
    "night_club", "food", "acai_shop", "dessert_restaurant", "bistro", "diner", "cat_cafe", "dog_cafe",
}
RETAIL_TYPES = {
    "store", "supermarket", "grocery_store", "market", "florist", "butcher_shop", "liquor_store",
    "convenience_store", "shopping_mall", "pharmacy", "drugstore", "gift_shop", "food_store",
}
NOT_RETAIL = {"storage", "self_storage", "barber_shop", "tattoo_shop", "body_shop", "auto_body_shop", "repair_shop"}


def _food_or_retail_type(t):
    if t in NOT_RETAIL:
        return False
    return (t in FOOD_TYPES or t in RETAIL_TYPES or t.endswith("_restaurant") or t == "restaurant"
            or t.endswith("_store") or t.endswith("_shop"))


def _food_type(t):
    return t in FOOD_TYPES or t == "restaurant" or t.endswith("_restaurant")


def google_group(primary_type, types):
    """'food' for restaurants, cafes, bars, bakeries...; otherwise 'store'."""
    if primary_type:
        return "food" if _food_type(primary_type) else "store"
    return "food" if any(_food_type(t) for t in types or []) else "store"


def is_food_or_retail(primary_type, types):
    """Restaurants / food & drink and stores only. Primary type decides; fall back to the type list."""
    if primary_type:
        return _food_or_retail_type(primary_type)
    return any(_food_or_retail_type(t) for t in types or [])


def _metres(a, b):
    dlat = math.radians(b["lat"] - a["lat"])
    dlon = math.radians(b["lon"] - a["lon"]) * math.cos(math.radians(a["lat"]))
    return 6371000 * math.hypot(dlat, dlon)


def _norm(name):
    return "".join(ch for ch in name.lower() if ch.isalnum())


def parse_place(p):
    """Google place JSON -> store record, or None if it isn't an open Mr/Mrs business."""
    name = (p.get("displayName") or {}).get("text", "").strip()
    kind = classify(name) if name else None
    if not kind or p.get("businessStatus") == "CLOSED_PERMANENTLY":
        return None
    types = set(p.get("types") or [])
    ptype = p.get("primaryType") or ""
    if ptype in EXCLUDED_TYPES or types & {"political", "route", "locality"}:
        return None
    if not is_food_or_retail(ptype, types):
        return None
    loc = p.get("location") or {}
    if "latitude" not in loc:
        return None
    address = (p.get("formattedAddress") or "").removesuffix(", Australia")
    if INTERSTATE.search(address):          # Victoria only (border searches catch NSW/SA towns)
        return None
    return {
        "id": f"google/{p['id']}", "name": name, "kind": kind,
        "category": (ptype or next((t for t in p.get("types") or [] if _food_or_retail_type(t)), "")).replace("_", " "),
        "group": google_group(ptype, types),
        "cuisine": from_google(ptype, types, name) if google_group(ptype, types) == "food" else "",
        "lat": loc["latitude"], "lon": loc["longitude"], "address": address, "osm_url": "",
        "place_id": p["id"], "google_url": p.get("googleMapsUri", ""), "source": "google",
    }


def split_rect(rect):
    """(south, west, north, east) -> four quarter rectangles."""
    s, w, n, e = rect
    ms, mw = (s + n) / 2, (w + e) / 2
    return [(s, w, ms, mw), (s, mw, ms, e), (ms, w, n, mw), (ms, mw, n, e)]


def page_needs_more(places, has_next, tail=5):
    """Results are relevance-ranked: if name matches still appear at the end of a page, there are probably more."""
    if not has_next:
        return False
    return any(parse_place(p) for p in places[-tail:])


def merge_stores(osm, google):
    """Combine OSM and Google records; same name within MERGE_METRES -> keep Google, carry the OSM link."""
    out = list(google)
    seen = {}
    for g in out:
        seen.setdefault(_norm(g["name"]), []).append(g)
    for o in osm:
        twin = next((g for g in seen.get(_norm(o["name"]), []) if _metres(g, o) < MERGE_METRES), None)
        if twin:
            twin["osm_url"] = twin["osm_url"] or o.get("osm_url", "")
            if twin.get("cuisine") == OTHER and o.get("cuisine") not in (None, "", OTHER):
                twin["cuisine"] = o["cuisine"]
            if not twin["address"]:
                twin["address"] = o.get("address", "")
        else:
            out.append(o)
    return out
