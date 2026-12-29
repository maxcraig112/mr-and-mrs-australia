# Mr and Mrs Australia

![Mr and Mrs Australia](site/preview.png)

An interactive dark map of Australia where every business with **Mr / Mister** (blue),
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
python scripts/fetch_stores.py            # queries Overpass, saves data/raw/overpass.json (+ overpass_<state>.json)
python scripts/fetch_stores.py --input data/raw/overpass.json   # rebuild from saved responses
```

OSM covers Greater Melbourne (bounding box) and all of NSW, SA, TAS, the ACT and the NT (`area["ISO3166-2"="AU-NSW"]` ...);
those responses are reused from `data/raw/overpass_<state>.json` unless you pass `--refresh-states`. Writes
`site/data/stores.json`; every store carries a `state`, and stores outside the six are dropped. Name-matching rules live in `scripts/stores.py`; tests:

```sh
python -m pytest tests -q
```

## Google Places stores (fetched once)

```sh
python scripts/fetch_google.py          # needs GOOGLE_PLACES_KEY in .env; stops at 5000 requests a month (Google's free tier)
python scripts/fetch_stores.py --input data/raw/overpass.json   # merges data/google_stores.json + OSM
```

`fetch_google.py` searches "Mr", "Mrs", "Miss", "Mister", "Ms" over a fine grid of Melbourne, Sydney,
Adelaide, Hobart, Canberra and Darwin and coarser cells over the rest of each state (only cells with localities), splitting
cells that hit Google's 60-result limit. Every response is cached in `data/raw/google/` and the running
request count is kept in `data/raw/google/usage.json`, so re-running costs nothing. All matching stores
are saved to `data/google_stores.json`. Note Google's terms limit caching place coordinates to 30 days.

Queensland and Western Australia have only their cities from Google so far (the site says so): see
[docs/next-states-qld-wa.md](docs/next-states-qld-wa.md) for finishing them.

## Suburb search data

`site/data/suburbs-<state>.geojson` hold the suburb (locality) outlines of each state, and
`suburbs-index.json` their names for search (a state's outlines load when one of its suburbs is opened).
Each store in `stores.json` carries its `suburb` and `state` (suburbs are told apart by both, as names
like Richmond exist in several states). Rebuild them, and the state outlines in `site/data/states.geojson`
(`build_outline.py` needs `pip install shapely`):

```sh
python scripts/fetch_suburbs.py --geojson data/raw/suburbs_*/suburb-10-*.geojson
python scripts/build_outline.py
```

Localities don't cover every state completely (SA's leave out the Maralinga Tjarutja lands), so
`build_outline.py` fills large gaps from coarse state boundaries in `data/raw/australian-states.min.geojson`
(same repo, `australian-states.min.geojson`), keeping the detailed locality coastline. The NT's coastal
localities reach out over the sea, so its outline is also clipped to land using OpenStreetMap's coastline,
saved as `data/raw/coastline_nt.json` (the Overpass query is in `build_outline.py`).

The files came from `suburb-10-<state>.geojson` in github.com/anthwri/GeoJson-Data
(derived from PSMA locality boundaries; that repo states no licence of its own). Run `fetch_suburbs.py`
before `fetch_stores.py` if you refresh both (the stores are tagged from the suburb files).

## Tuning the look

`site/glow.js` → `GLOW`: `fillRadius` (how far the flood reaches), `fill` (brightness),
`borderSoftness` (crisp vs blended borders), `roadBoost` (how much roads pick up colour).

Data: © OpenStreetMap contributors (ODbL). Basemap © CARTO.

**Deploying:** bump the version date in `site/index.html` (`window.V` and the `?v=` on the CSS/JS links) so visitors' browsers load the new files instead of cached ones.
