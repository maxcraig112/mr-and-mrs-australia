# Mr and Mrs Australia

![Mr and Mrs Australia](site/preview.png)

An interactive dark map of Victoria and New South Wales where every business with **Mr / Mister** (blue),
**Mrs / Miss / Ms / Missus** (pink) or both (purple) in its name floods the map with its colour.
Each pixel takes the colour of the nearer kind of store and fades with distance. The switch under the
search box shows all states or one state (its stores, its counts and its outline).

## Run locally

```sh
python -m http.server 8765 -d site
# open http://localhost:8765/
```

## Refresh the store data (OpenStreetMap via Overpass)

```sh
python scripts/fetch_stores.py            # queries Overpass, saves data/raw/overpass.json (+ overpass_nsw.json)
python scripts/fetch_stores.py --input data/raw/overpass.json   # rebuild from saved responses
```

OSM covers Greater Melbourne (bounding box) and all of NSW (`area["ISO3166-2"="AU-NSW"]`); the NSW response
is reused from `data/raw/overpass_nsw.json` unless you pass `--refresh-nsw`. Writes `site/data/stores.json`;
every store carries a `state` (VIC or NSW), and stores outside both are dropped. Name-matching rules live in `scripts/stores.py`; tests:

```sh
python -m pytest tests -q
```

## Google Places stores (fetched once)

```sh
python scripts/fetch_google.py          # needs GOOGLE_PLACES_KEY in .env; hard cap 5000 requests
python scripts/fetch_stores.py --input data/raw/overpass.json   # merges data/google_stores.json + OSM
```

`fetch_google.py` searches "Mr", "Mrs", "Miss", "Mister", "Ms" over a fine grid of Greater Melbourne and
Greater Sydney and coarser cells over the rest of Victoria and NSW (only cells with localities), splitting
cells that hit Google's 60-result limit. Every response is cached in `data/raw/google/` and the running
request count is kept in `data/raw/google/usage.json`, so re-running costs nothing. All matching stores
are saved to `data/google_stores.json`. Note Google's terms limit caching place coordinates to 30 days.

## Suburb search data

`site/data/suburbs-vic.geojson` and `suburbs-nsw.geojson` hold the suburb (locality) outlines of each
state; each store in `stores.json` carries its `suburb` and `state` (suburbs are told apart by both, as
names like Richmond exist in each state). Rebuild them, and the state outlines in `site/data/states.geojson`:

```sh
python scripts/fetch_suburbs.py --geojson data/raw/suburbs_vic/suburb-10-vic.geojson data/raw/suburbs_nsw/suburb-10-nsw.geojson
python scripts/build_outline.py
```

The files came from `suburb-10-vic.geojson` and `suburb-10-nsw.geojson` in github.com/anthwri/GeoJson-Data
(derived from PSMA locality boundaries; that repo states no licence of its own). Run `fetch_suburbs.py`
before `fetch_stores.py` if you refresh both (the stores are tagged from the suburb files).

## Tuning the look

`site/glow.js` → `GLOW`: `fillRadius` (how far the flood reaches), `fill` (brightness),
`borderSoftness` (crisp vs blended borders), `roadBoost` (how much roads pick up colour).

Data: © OpenStreetMap contributors (ODbL). Basemap © CARTO.
