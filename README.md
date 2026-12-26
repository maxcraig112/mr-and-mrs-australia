# Mr and Mrs Melbourne

![Mr and Mrs Melbourne](site/preview.png)

An interactive dark map of Greater Melbourne where every business with **Mr / Mister** (blue),
**Mrs / Miss / Ms / Missus** (pink) or both (purple) in its name floods the map with its colour.
Each pixel takes the colour of the nearer kind of store and fades with distance.

## Run locally

```sh
python -m http.server 8765 -d site
# open http://localhost:8765/
```

## Refresh the store data (OpenStreetMap via Overpass)

```sh
python scripts/fetch_stores.py            # queries Overpass, saves data/raw/overpass.json
python scripts/fetch_stores.py --input data/raw/overpass.json   # rebuild from a saved response
```

Writes `site/data/stores.json`. Name-matching rules live in `scripts/stores.py`; tests:

```sh
python -m pytest tests -q
```

## Google Places stores (fetched once)

```sh
python scripts/fetch_google.py          # needs GOOGLE_PLACES_KEY in .env; hard cap 3000 requests
python scripts/fetch_stores.py --input data/raw/overpass.json   # merges data/google_stores.json + OSM
```

`fetch_google.py` searches "Mr", "Mrs", "Miss", "Mister", "Ms" over a grid of Greater Melbourne, splitting
cells that hit Google's 60-result limit. Every response is cached in `data/raw/google/` and the running
request count is kept in `data/raw/google/usage.json`, so re-running costs nothing. All matching stores
are saved to `data/google_stores.json`. Note Google's terms limit caching place coordinates to 30 days.

## Suburb search data

`site/data/suburbs.geojson` holds Greater Melbourne suburb outlines; each store in `stores.json`
carries its `suburb`. Rebuild from either source:

```sh
python scripts/fetch_suburbs.py --geojson data/raw/suburbs_vic/suburb-10-vic.geojson   # Vicmap/PSMA localities
python scripts/fetch_suburbs.py                                                        # or OSM admin_level=10 via Overpass
```

The current file came from `suburb-10-vic.geojson` in github.com/anthwri/GeoJson-Data (derived from
Vicmap/PSMA locality boundaries; that repo states no licence of its own). Run `fetch_stores.py` first,
then `fetch_suburbs.py`, if you refresh both.

## Tuning the look

`site/glow.js` → `GLOW`: `fillRadius` (how far the flood reaches), `fill` (brightness),
`borderSoftness` (crisp vs blended borders), `roadBoost` (how much roads pick up colour).

Data: © OpenStreetMap contributors (ODbL). Basemap © CARTO.
