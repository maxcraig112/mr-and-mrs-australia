# Mr and Mrs Melbourne Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Static interactive dark map of Greater Melbourne where Mr (blue), Mrs (pink) and both (purple) businesses glow by distance, with clickable dots.

**Architecture:** Python stdlib script turns Overpass JSON into `site/data/stores.json`. Vanilla-JS site: MapLibre GL basemap (restyled CARTO Dark Matter), a custom WebGL layer computing per-pixel nearest-store distance glows, a circle layer for dots with popups.

**Tech Stack:** Python 3 (stdlib, pytest for tests), MapLibre GL JS 4.x via CDN, WebGL1 GLSL.

**Spec:** `docs/superpowers/specs/2026-12-25-mr-and-mrs-melbourne-design.md`

## Global Constraints
- Title and headline exactly: `Mr and Mrs Melbourne`.
- Mr words: `Mr`, `Mr.`, `Mister`. Mrs words: `Mrs`, `Mrs.`, `Ms`, `Miss`, `Missus`. Whole word, case-insensitive.
- Colours: blue `#3fa9ff`, pink `#ff4fa3`, purple = additive blend (dot colour `#b06cff`).
- Bbox: south -38.50, west 144.40, north -37.40, east 145.65.
- No build step; site is `site/` served as static files. Credit line: `Data: © OpenStreetMap contributors (ODbL)`.

## Review Focus
- Names like "Mission Burrito", "Missy's", "Mrkt", "MS Society" (op shop is fine but "Mission" must not match) → classified none for Mission/Missy/Mrkt.
- "Mr & Mrs Smith", "Mr and Miss Kim" → `both`.
- Same store mapped as node and way (duplicate name within 50 m) → kept once.
- Store with no address tags → popup omits address line, still has Google link.
- Zero stores of one kind → shader must not divide by zero / glow from (0,0).

---

### Task 1: Data pipeline

**Files:**
- Create: `scripts/stores.py` (pure functions), `scripts/fetch_stores.py` (CLI), `tests/test_stores.py`
- Output: `site/data/stores.json`

**Interfaces:**
- Produces: `classify(name: str) -> str | None` returning `"mr" | "mrs" | "both" | None`;
  `is_business(tags: dict) -> bool`; `to_records(elements: list[dict]) -> list[dict]`;
  record keys `id, name, kind, category, lat, lon, address, osm_url` (`address` may be `""`).
- CLI: `python scripts/fetch_stores.py [--input raw.json]` writes `site/data/stores.json`
  (fetches Overpass with backoff over mirrors when no `--input`).

- [ ] **Step 1: Write failing tests** in `tests/test_stores.py`:
  `classify("Mr Burger")=="mr"`, `classify("Mister Donut")=="mr"`, `classify("Mr. Wolf")=="mr"`,
  `classify("Mrs Robinson Cafe")=="mrs"`, `classify("Little Miss Chu")=="mrs"`, `classify("Ms Frankie")=="mrs"`,
  `classify("Mr & Mrs Smith")=="both"`, `classify("Mission Burrito") is None`, `classify("Missy's") is None`,
  `classify("Mrkt") is None`,
  `classify("MS Tax Professionals") is None` (all-caps MS alone = acronym), `classify("Freedom From Ms") is None`
  (Ms must be followed by another word), `classify("MS&MR Kitchens")=="both"` (caps MS counts when MR present),
  `classify("Mister and Miss")=="both"`; `is_business({"amenity":"cafe"})` True, `is_business({"amenity":"parking"})` False,
  `is_business({"amenity":"school"})` False, `is_business({"shop":"bakery"})` True;
  `to_records` drops non-matching / non-business, uses `center` for ways, dedupes same name within 50 m,
  builds address from `addr:housenumber addr:street, addr:suburb` (empty string if none),
  `osm_url == "https://www.openstreetmap.org/{type}/{id}"`.
- [ ] **Step 2:** `python -m pytest tests -q` → FAIL (import error).
- [ ] **Step 3:** Implement `scripts/stores.py`. Regex word boundary via `(?<![A-Za-z])(...)(?![A-Za-z])`, IGNORECASE. Business keys: shop, amenity, craft, leisure, tourism, office; amenity excluded set: parking, bench, toilets, school, kindergarten, place_of_worship, bicycle_parking, waste_basket, post_box, telephone, drinking_water, shelter, fountain, grave_yard. Category = value of first business key, underscores→spaces.
- [ ] **Step 4:** Implement `scripts/fetch_stores.py` using the Overpass query
  `nwr["name"~"(^|[^a-z])(mr|mister|mrs|ms|miss|missus)([^a-z]|$)",i](bbox); out center tags;`.
- [ ] **Step 5:** `python -m pytest tests -q` → all pass.
- [ ] **Step 6:** Run CLI, check JSON count per kind printed. Commit.

### Task 2: Site shell, basemap, dots, popups, overlay

**Files:** Create `site/index.html`, `site/style.css`, `site/app.js`

**Interfaces:**
- Consumes: `site/data/stores.json` (Task 1 records).
- Produces: in `app.js`, global `map` (maplibregl.Map) and `stores` array; `addGlowLayer(map, stores)` call-site stub that Task 3 fills (`site/glow.js`).

- [ ] **Step 1:** `index.html`: `<title>Mr and Mrs Melbourne</title>`, MapLibre CDN, full-screen `#map`, overlay `#panel` with `<h1>Mr and Mrs Melbourne</h1>`, counts line (blue/pink/purple spans), credit line. Font: Inter/system, 800 weight like reference.
- [ ] **Step 2:** `app.js`: load CARTO `dark-matter-gl-style`, on load hide symbol layers except a few suburb labels at low opacity, set roads to `#3a3d44`, background/water near-black; center [144.96,-37.81], zoom 9.5, maxBounds around bbox.
- [ ] **Step 3:** GeoJSON source from stores; circle layer radius 3–6 by zoom, colour by kind, white 0.5px stroke; click → popup with name, category, address (if any), "Open in Google Maps" link `https://www.google.com/maps/search/?api=1&query=` + encodeURIComponent(`${name} ${lat},${lon}`); pointer cursor on hover.
- [ ] **Step 4:** Verify: `python -m http.server -d site 8000`, open in browser, dots render, popup works, no console errors. Commit.

### Task 3: Glow layer

**Files:** Create `site/glow.js`; Modify `site/index.html` (script tag), `site/app.js` (call).

**Interfaces:** `addGlowLayer(map, stores)` adds custom layer id `glow` beneath the dots layer.

- [ ] **Step 1:** Convert store lon/lat to Mercator [0..1] coords; pack mr-side (mr+both) and mrs-side (mrs+both) into a float-free RGBA texture (encode x,y as 16-bit across 2 channels each) or uniform arrays if count ≤ 256 per side; pass counts as uniforms (0 → no glow).
- [ ] **Step 2:** Fullscreen quad; vertex shader passes screen pos; fragment shader inverts `matrix` to get mercator of the pixel, loops stores for min distance per side, converts to metres (mercator units × 40075016 × cos(lat)), intensity `exp(-d / R)` with R≈900 m plus a faint wider term `0.25*exp(-d/4000)`; output `blue*iB + pink*iP` with additive blend (`gl.blendFunc(ONE, ONE)`).
- [ ] **Step 3:** Verify visually at zoom 9, 12, 15: smooth halos, purple where overlapping, no seams; tune R. Commit.

### Task 4: Final check
- [ ] Run tests, load site, screenshot, update README with how to refresh data and serve. Commit.
