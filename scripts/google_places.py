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
MERGE_METRES = 150          # same name: one place even if the two pins are this far apart
FUZZY_METRES = 75           # similar name (e.g. "Mr Squeeze" vs "Mr Squeeze South Yarra")
_TITLE_RE = re.compile(r"(?<![a-z])(mister|missus|mrs|miss|mr|ms)(?![a-z])\.?")
_TITLE_WORDS = {"mr", "mrs", "ms", "miss", "mister", "missus"}
STATE_RE = re.compile(r"\b(VIC|NSW|ACT|SA|TAS|QLD|NT|WA)\s+\d{4}\b")
STATES = ("VIC", "NSW")          # states the map covers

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


def _words(name):
    return re.findall(r"[a-z0-9]+", name.lower().replace("'", "").replace("\u2019", ""))


def _core(name):
    """(title, first word after the title, all words after it) — 'Mister' counts as 'Mr'."""
    low = name.lower().replace("'", "").replace("\u2019", "")
    m = _TITLE_RE.search(low)
    if not m:
        return None
    title = {"mister": "mr", "missus": "mrs"}.get(m.group(1), m.group(1))
    rest = [w for w in _words(low[m.end():]) if w not in _TITLE_WORDS]
    return (title, rest[0] if rest else "", set(rest))


def similar_names(a, b):
    """Same business under two spellings: same title, and the same first word after it, or one
    name's words all appear in the other ('Mr Macedon' / 'Mr. Cafe Macedon')."""
    if _norm(a) == _norm(b):
        return True
    ca, cb = _core(a), _core(b)
    if not ca or not cb or ca[0] != cb[0] or not ca[2] or not cb[2]:
        return False
    return ca[1] == cb[1] or ca[2] <= cb[2] or cb[2] <= ca[2]


def address_state(address):
    """'Albury NSW 2640' -> 'NSW'; '' when the address names no state."""
    m = STATE_RE.search(address or "")
    return m.group(1) if m else ""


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
    state = address_state(address)
    if state and state not in STATES:       # border searches catch SA / ACT / QLD towns
        return None
    return {
        "id": f"google/{p['id']}", "name": name, "kind": kind,
        "category": (ptype or next((t for t in p.get("types") or [] if _food_or_retail_type(t)), "")).replace("_", " "),
        "group": google_group(ptype, types),
        "cuisine": from_google(ptype, types, name) if google_group(ptype, types) == "food" else "",
        "lat": loc["latitude"], "lon": loc["longitude"], "address": address, "osm_url": "",
        "place_id": p["id"], "google_url": p.get("googleMapsUri", ""), "source": "google",
        "state": state,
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
    """Combine OSM and Google records. Same name within MERGE_METRES, or a similar name within
    FUZZY_METRES, is one place: keep the Google record, carry the OSM link, and use the OSM name
    (Google names are often padded with suburbs or keywords, e.g. "Mr Squeeze South Yarra")."""
    out = list(google)
    seen = {}
    for g in out:
        seen.setdefault(_norm(g["name"]), []).append(g)
    for o in osm:
        twin = next((g for g in seen.get(_norm(o["name"]), []) if _metres(g, o) < MERGE_METRES), None)
        if not twin:
            near = [g for g in out if g.get("source") == "google" and not g["osm_url"]
                    and _metres(g, o) < FUZZY_METRES and similar_names(g["name"], o["name"])]
            twin = min(near, key=lambda g: _metres(g, o), default=None)
            if twin:
                twin["name"] = o["name"]
                twin["kind"] = classify(o["name"]) or twin["kind"]
        if twin:
            twin["osm_url"] = twin["osm_url"] or o.get("osm_url", "")
            if twin.get("cuisine") == OTHER and o.get("cuisine") not in (None, "", OTHER):
                twin["cuisine"] = o["cuisine"]
            if not twin["address"]:
                twin["address"] = o.get("address", "")
        else:
            out.append(o)
    return out
