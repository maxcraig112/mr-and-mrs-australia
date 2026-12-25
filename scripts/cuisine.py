"""Cuisine labels for food places, from Google place types or OSM tags (falling back to the name)."""
import re

CAFE = "Café"
SWEET = "Bakery & desserts"
BAR = "Bar & pub"
FAST = "Burgers & fast food"
OTHER = "Other restaurant"

# Google/OSM cuisine words -> display label (anything else is title-cased as-is).
ALIASES = {
    "sushi": "Japanese", "ramen": "Japanese", "japanese": "Japanese", "izakaya": "Japanese",
    "dim_sum": "Chinese", "chinese": "Chinese", "cantonese": "Chinese", "sichuan": "Chinese", "dumpling": "Chinese",
    "pizza": "Pizza", "italian": "Italian", "pasta": "Italian",
    "lebanese": "Middle Eastern", "turkish": "Middle Eastern", "middle_eastern": "Middle Eastern",
    "kebab": "Middle Eastern", "afghan": "Middle Eastern", "persian": "Middle Eastern",
    "hamburger": FAST, "burger": FAST, "fast_food": FAST, "chicken": FAST, "fried_chicken": FAST,
    "sandwich": FAST, "fish_and_chips": FAST, "hot_dog": FAST,
    "vegan": "Vegetarian", "vegetarian": "Vegetarian", "steak_house": "Steakhouse", "steak": "Steakhouse",
    "seafood": "Seafood", "barbecue": "BBQ", "bbq": "BBQ", "breakfast": CAFE, "brunch": CAFE,
    "coffee_shop": CAFE, "cafe": CAFE, "ice_cream": SWEET, "dessert": SWEET, "cake": SWEET, "donut": SWEET,
    "indian": "Indian", "nepalese": "Indian", "sri_lankan": "Indian", "vietnamese": "Vietnamese",
    "thai": "Thai", "korean": "Korean", "mexican": "Mexican", "latin_american": "Latin American",
    "greek": "Greek", "spanish": "Spanish", "french": "French", "american": "American",
    "shawarma": "Middle Eastern", "falafel": "Middle Eastern", "korean_barbecue": "Korean",
    "chicken_wings": FAST, "wings": FAST, "hot_pot": "Chinese", "coffee": CAFE, "juice": CAFE, "tea": CAFE,
    "south_american": "Latin American", "colombian": "Latin American", "brazilian": "Latin American",
    "peruvian": "Latin American", "argentinian": "Latin American",
    "malaysian": "Malaysian", "indonesian": "Indonesian", "filipino": "Filipino", "asian": "Asian",
}
GENERIC = {"restaurant", "fine_dining", "family", "regional", "international", "local", "modern", "bistro",
           "diner", "brunch", "breakfast", "australian"}
CAFE_TYPES = {"cafe", "coffee_shop", "tea_house", "cat_cafe", "dog_cafe", "cafeteria", "juice_shop", "acai_shop"}
SWEET_TYPES = {"bakery", "dessert_shop", "ice_cream_shop", "donut_shop", "bagel_shop", "confectionery",
               "chocolate_shop", "candy_store", "dessert_restaurant", "cake_shop", "pastry"}
BAR_TYPES = {"bar", "pub", "wine_bar", "cocktail_bar", "brewery", "winery", "night_club", "biergarten", "nightclub", "beer_garden"}
FAST_TYPES = {"meal_takeaway", "fast_food_restaurant", "sandwich_shop", "fast_food", "food_court", "meal_delivery"}
# Words in a name that give the cuisine away when the type doesn't.
NAME_HINTS = [
    (r"caf[eé]|coffee|espresso", CAFE),
    (r"chocolat|gelato|cake|donut|patisserie", SWEET),
    (r"ramen|sushi|izakaya|teriyaki|katsu|udon|japan", "Japanese"),
    (r"\bpho\b|banh ?mi|viet|saigon", "Vietnamese"),
    (r"thai|siam", "Thai"),
    (r"dosa|biryani|curry|tandoor|india", "Indian"),
    (r"dumpling|bao\b|chinese|szechuan|wok|dim sum", "Chinese"),
    (r"korea|bibimbap|bbq chicken", "Korean"),
    (r"pizza", "Pizza"),
    (r"pasta|trattoria|osteria|italian", "Italian"),
    (r"shawarma|kebab|falafel|lebanese|turkish|gozleme", "Middle Eastern"),
    (r"taco|burrito|mexican|cantina|latino", "Mexican"),
    (r"burger|chips|chook|chicken|fried|hot dog|sandwich", FAST),
    (r"souvlaki|greek|gyros", "Greek"),
]


def _label(word):
    word = word.strip().lower().replace(" ", "_")
    if word in ALIASES:
        return ALIASES[word]
    if not word or word in GENERIC:
        return None
    return word.replace("_", " ").title()


def _from_name(name):
    low = name.lower()
    for pattern, label in NAME_HINTS:
        if re.search(pattern, low):
            return label
    return None


def _from_type(t):
    if t in CAFE_TYPES:
        return CAFE
    if t in SWEET_TYPES:
        return SWEET
    if t in BAR_TYPES:
        return BAR
    if t in FAST_TYPES:
        return FAST
    if t.endswith("_restaurant"):
        return _label(t[: -len("_restaurant")])
    return None


def from_google(primary_type, types, name):
    for t in [primary_type] + [t for t in types or [] if t != primary_type]:
        if t and (label := _from_type(t)):
            return label
    return _from_name(name) or OTHER


def from_osm(tags, name):
    for c in (tags.get("cuisine") or "").split(";"):
        if label := _label(c):
            return label
    t = tags.get("amenity") or tags.get("shop") or ""
    if t == "restaurant":
        return _from_name(name) or OTHER
    return _from_type({"ice_cream": "ice_cream_shop", "deli": "fast_food", "coffee": "cafe", "tea": "tea_house",
                       "chocolate": "chocolate_shop", "food_court": "food_court"}.get(t, t)) or _from_name(name) or OTHER
