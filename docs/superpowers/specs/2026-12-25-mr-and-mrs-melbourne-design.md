# Mr and Mrs Melbourne — Design

## Intent
A fun, shareable interactive map of Greater Melbourne showing the "sphere of influence" of every
business whose name contains Mr/Mister (blue), Mrs/Miss/Ms/Missus (pink), or both (purple).
Visual style follows Tompkins Talks map animations: near-black background, faint grey road
network, bright glowing colour, large bold white headline type.

## Goals
- Every point on the map is tinted by its distance to the nearest Mr store (blue glow) and the
  nearest Mrs store (pink glow); where both are near, the glows blend toward purple.
- Pan and zoom freely across Greater Melbourne; the glow stays smooth at every zoom.
- Each store is a small dot (blue / pink / purple). Clicking shows name, type, address (if known)
  and a "Open in Google Maps" link.
- Page title and headline: "Mr and Mrs Melbourne".
- Static site: plain files, no backend, hostable anywhere (GitHub Pages etc.).

## Non-goals
- Live data fetching from the browser (data is baked into `stores.json` by a script).
- Accounts, search, editing data.
- Google Places data (possible later upgrade if OSM coverage is too thin).

## Anti-goals
- Generic "web map" look (bright basemap, default Leaflet pins).
- False matches like "Mission", "Missy", "Mrkt" — only whole-word matches count.

## Approaches considered
1. **GPU distance-field glow layer (chosen).** Custom MapLibre WebGL layer: fragment shader
   computes per-pixel distance to nearest Mr store and nearest Mrs store, adds blue and pink
   glows with distance falloff. Crisp at all zooms, blends naturally to purple.
2. deck.gl HeatmapLayer — measures density, not distance; single colour ramp. Rejected.
3. Pre-rendered raster tiles — blurry on zoom, rebuild on every data change. Rejected.

## Data
- Source: OpenStreetMap via the Overpass API, bounding box approx. (-38.50, 144.40) to
  (-37.40, 145.65).
- `scripts/fetch_stores.py` queries Overpass, keeps features with a business tag
  (`shop`, `amenity`, `craft`, `leisure`, `tourism`, `office`), excluding non-businesses
  (e.g. amenity=parking/bench/toilets, schools), classifies names, writes `site/data/stores.json`.
- Classification (case-insensitive, whole word): Mr side = `Mr`, `Mr.`, `Mister`;
  Mrs side = `Mrs`, `Mrs.`, `Ms`, `Miss`, `Missus`. Both present → `both`.
  ("Mr & Mrs X", "Mr and Miss Y" → purple.)
- Each record: `id, name, kind (mr|mrs|both), category, lat, lon, address?, osm_url`.
- Google link: `https://www.google.com/maps/search/?api=1&query=<name + lat,lon>`.

## Rendering
- MapLibre GL JS (CDN) with CARTO Dark Matter vector style, restyled: labels mostly off,
  roads thin grey, water near-black, so the glow dominates.
- Glow layer: store positions uploaded as a data texture (two sets: mr, mrs; "both" goes into
  each). Shader loops over stores (fine for a few thousand) and finds nearest distance in metres;
  intensity = exp(-d / radius), radius tuned so a suburb-scale halo shows at city zoom.
  Colours: blue #3fa9ff, pink #ff4fa3, additive blending gives purple overlap.
- Store dots: MapLibre circle layer with a soft halo, coloured by kind; click → popup styled
  to match (dark card, white bold name, Google Maps link).
- Overlay UI (bottom-left, like the reference): big bold "Mr and Mrs Melbourne", coloured
  counts ("143 Mr · 97 Mrs · 12 both"), small data credit "Data: © OpenStreetMap contributors (ODbL)".

## Tech
- `site/index.html`, `site/app.js`, `site/style.css`, `site/data/stores.json` — vanilla JS,
  no build step. Python 3 (stdlib only) for the fetch script.

## Left to the builder
- Exact glow radius/falloff and colour tuning (judge visually).
- Exact category exclusion list.
