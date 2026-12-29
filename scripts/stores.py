"""Pure helpers: classify business names as Mr / Mrs / both and shape OSM elements into records."""
import math
import re

from cuisine import from_osm

_B = r"(?<![A-Za-z])"
_E = r"(?![A-Za-z])"
MR_RE = re.compile(_B + r"(mister|mr\.?)" + _E, re.I)
MRS_RE = re.compile(_B + r"(missus|miss|mrs\.?)" + _E, re.I)
# "Ms" must be followed by another word (rules out "Freedom From Ms").
MS_RE = re.compile(_B + r"(ms\.?)" + _E + r"(?=[\s&+.]*[A-Za-z])", re.I)

BUSINESS_KEYS = ("shop", "amenity")
# Only restaurants (food & drink) and stores count.
FOOD_AMENITIES = {
    "restaurant", "cafe", "fast_food", "bar", "pub", "biergarten", "ice_cream", "food_court", "nightclub",
}
SERVICE_SHOPS = {
    "hairdresser", "beauty", "massage", "tattoo", "piercing", "car_repair", "car_wash", "laundry",
    "dry_cleaning", "funeral_directors", "travel_agency", "money_lender", "pawnbroker", "repair",
    "shoe_repair", "locksmith", "tailor", "copyshop", "photo_studio", "nails", "cosmetic_clinic",
    "hairdresser_supply", "vacant",
}
FOOD_SHOPS = {"bakery", "pastry", "deli", "confectionery", "chocolate", "coffee", "tea", "ice_cream"}


def store_group(tags):
    """'food' for restaurants, cafes, bars and food shops like bakeries; otherwise 'store'."""
    if tags.get("amenity") in FOOD_AMENITIES or tags.get("shop") in FOOD_SHOPS:
        return "food"
    return "store"


DEDUPE_METRES = 50


def classify(name):
    """Return 'mr', 'mrs', 'both' or None for a business name."""
    mr = bool(MR_RE.search(name))
    mrs = bool(MRS_RE.search(name))
    if not mrs:
        for m in MS_RE.finditer(name):
            # An all-caps "MS" on its own is usually an acronym (MS Society, MS Tax);
            # it only counts as a title alongside "MR" (e.g. "MS&MR Kitchens").
            if m.group(1).rstrip(".") == "MS" and not mr:
                continue
            mrs = True
            break
    if mr and mrs:
        return "both"
    return "mr" if mr else "mrs" if mrs else None


def _category(tags):
    for k in ("amenity", "shop"):
        if k in tags:
            return tags[k].replace("_", " ")
    return None


def is_business(tags):
    """True for restaurants/food & drink (amenity) and stores (shop), not services."""
    if tags.get("amenity") in FOOD_AMENITIES:
        return True
    shop = tags.get("shop")
    return bool(shop) and shop not in SERVICE_SHOPS


def _address(tags):
    street = " ".join(p for p in (tags.get("addr:housenumber"), tags.get("addr:street")) if p)
    return ", ".join(p for p in (street, tags.get("addr:suburb") or tags.get("addr:city")) if p)


def _metres(a, b):
    dlat = math.radians(b["lat"] - a["lat"])
    dlon = math.radians(b["lon"] - a["lon"]) * math.cos(math.radians(a["lat"]))
    return 6371000 * math.hypot(dlat, dlon)


def to_records(elements, state=""):
    records = []
    for e in elements:
        tags = e.get("tags", {})
        name = tags.get("name", "").strip()
        kind = classify(name) if name else None
        if not kind or not is_business(tags):
            continue
        pos = e if "lat" in e else e.get("center")
        if not pos:
            continue
        rec = {
            "id": f"{e['type']}/{e['id']}", "name": name, "kind": kind,
            "category": _category(tags), "group": store_group(tags),
            "cuisine": from_osm(tags, name) if store_group(tags) == "food" else "", "lat": pos["lat"], "lon": pos["lon"],
            "address": _address(tags),
            "osm_url": f"https://www.openstreetmap.org/{e['type']}/{e['id']}",
        }
        if state:
            rec["state"] = state
        if any(r["name"].lower() == name.lower() and _metres(r, rec) < DEDUPE_METRES for r in records):
            continue
        records.append(rec)
    return records
