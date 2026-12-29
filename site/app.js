const COLORS = { mr: '#3fa9ff', mrs: '#ff4fa3', both: '#b06cff' };
const KIND_LABEL = { mr: 'Mr', mrs: 'Mrs / Miss', both: 'Mr & Mrs' };
const KIND_LABEL_LONG = { mr: 'Mr / Mister', mrs: 'Mrs / Miss / Ms', both: 'Both' };

const map = new maplibregl.Map({
  container: 'map',
  style: 'https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json',
  bounds: [[112.9, -43.7], [153.7, -10.6]],   // all of Australia
  fitBoundsOptions: { padding: 30 },
  minZoom: 3,
  maxZoom: 17,
  maxPitch: 0,
  dragRotate: false,
  // Wide enough that a wide, short window can still fit every state (MapLibre zooms in to stay inside).
  maxBounds: [[40.0, -65.0], [180.0, 15.0]],
  attributionControl: { compact: false },
});
map.touchZoomRotate.disableRotation();
map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'bottom-right');

// Strip the basemap down to a dark canvas of faint grey roads (Tompkins Talks look).
function restyleBasemap() {
  const keepLabels = new Set(['place_suburbs', 'place_town']);
  for (const layer of map.getStyle().layers) {
    const { id, type } = layer;
    if (type === 'background') map.setPaintProperty(id, 'background-color', '#0a0b0f');
    else if (type === 'symbol') {
      if (keepLabels.has(id)) {
        map.setPaintProperty(id, 'text-color', '#7d818c');
        map.setPaintProperty(id, 'text-halo-color', 'rgba(10,11,15,0.85)');
        map.setPaintProperty(id, 'text-halo-width', 1.2);
        map.setLayerZoomRange(id, 11.5, 24);
      } else map.setLayoutProperty(id, 'visibility', 'none');
    } else if (id === 'waterway') {
      map.setPaintProperty(id, 'line-color', '#1c1f26');
    } else if (id.startsWith('water')) {
      if (id === 'water') {
        map.setPaintProperty(id, 'fill-color', '#101217');
        // < 1 keeps water in MapLibre's translucent pass, drawn after the glow, so it masks it.
        map.setPaintProperty(id, 'fill-opacity', 0.999);
      } else if (type === 'fill') map.setLayoutProperty(id, 'visibility', 'none');
    } else if (type === 'fill') map.setLayoutProperty(id, 'visibility', 'none');
    else if (type === 'line') {
      if (id === 'boundary_state') {
        // State borders: a soft dashed line, brightest when zoomed out.
        map.setPaintProperty(id, 'line-color', ['interpolate', ['linear'], ['zoom'], 5, '#5a5f6b', 10, '#3a3e48']);
        map.setPaintProperty(id, 'line-width', ['interpolate', ['linear'], ['zoom'], 5, 1, 10, 1.4]);
        map.setPaintProperty(id, 'line-dasharray', [3, 2]);
      }
      else if (/boundary|rail|aeroway|path|_case/.test(id)) map.setLayoutProperty(id, 'visibility', 'none');
      else if (/mot|trunk|pri/.test(id)) {
        // Brighter and a touch thicker when zoomed out, easing back to subtle up close.
        map.setPaintProperty(id, 'line-color', ['interpolate', ['linear'], ['zoom'], 5, '#4b4f5a', 9, '#3a3d46', 12, '#2c2e35']);
        map.setPaintProperty(id, 'line-opacity', 1);
        if (/fill/.test(id)) {
          map.setPaintProperty(id, 'line-width', ['interpolate', ['linear'], ['zoom'],
            5, /mot|trunk/.test(id) ? 0.9 : 0.5, 9, /mot|trunk/.test(id) ? 1.3 : 0.8, 12, 2, 15, 6, 18, 14]);
        }
        map.setLayerZoomRange(id, 5, 24);   // keep arterials visible at state scale
      }
      else if (/sec/.test(id)) map.setPaintProperty(id, 'line-color', ['interpolate', ['linear'], ['zoom'], 8, '#2a2c33', 12, '#202228']);
      else map.setPaintProperty(id, 'line-color', '#17181d');
    }
  }
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

function popupHtml(p) {
  const google = p.google_url ||
    'https://www.google.com/maps/search/?api=1&query=' + encodeURIComponent(`${p.name} ${p.lat},${p.lon}`);
  const meta = [p.cuisine && p.cuisine !== 'Other restaurant' ? p.cuisine : '', p.category].filter(Boolean);
  return `
    <div class="pop-kind" style="color:${COLORS[p.kind]}">${KIND_LABEL[p.kind]}</div>
    <div class="pop-name">${escapeHtml(p.name)}</div>
    ${meta.length ? `<p class="pop-meta">${escapeHtml([...new Set(meta)].join(' · '))}</p>` : ''}
    ${p.address ? `<p class="pop-addr">${escapeHtml(p.address)}</p>` : ''}
    <div class="pop-links">
      <a href="${escapeHtml(google)}" target="_blank" rel="noopener">Open in Google Maps ↗</a>
      ${p.osm_url ? `<a class="osm" href="${escapeHtml(p.osm_url)}" target="_blank" rel="noopener">OSM</a>` : ''}
    </div>`;
}

const storePopup = new maplibregl.Popup({ offset: 10, maxWidth: '280px' });
function showStorePopup(s) {   // used by the place search
  storePopup.setLngLat([s.lon, s.lat]).setHTML(popupHtml(s)).addTo(map);
}

function showCounts(stores) {
  const n = { mr: 0, mrs: 0, both: 0 };
  stores.forEach(s => n[s.kind]++);
  document.getElementById('counts').innerHTML =
    `<span class="mr">${n.mr} Mr</span> · <span class="mrs">${n.mrs} Mrs</span> · <span class="both">${n.both} both</span>`;
}

// --- State: All, or one state (its stores only, and its outline) -----------------------------
const STATE_NAMES = { VIC: 'Victoria', NSW: 'New South Wales', SA: 'South Australia', TAS: 'Tasmania', ACT: 'Australian Capital Territory', NT: 'Northern Territory', QLD: 'Queensland', WA: 'Western Australia' };
// States whose search isn't finished yet (see docs/next-states-qld-wa.md): only their cities so far.
const PARTIAL_STATES = { QLD: 'Brisbane, Gold Coast, Sunshine Coast, Townsville and Cairns', WA: 'Perth' };
let activeState = 'all';
const inState = s => activeState === 'all' || s.state === activeState;
function stateStores() { return allStores.filter(inState); }
function stateLabel() { return activeState === 'all' ? '' : STATE_NAMES[activeState]; }

// --- Filter: click rows in the box to show only those groups / cuisines (multi-select) -------
let allStores = [];
const activeFilters = new Map();   // key "group:food" / "cuisine:Café" -> { type, value }
let glow = null;

const filterKey = (type, value) => `${type}:${value}`;
function matchesOne(s, f) {
  if (f.type === 'kind') return s.kind === f.value;
  if (f.type === 'group') return s.group === f.value;
  return s.group === 'food' && (s.cuisine || 'Other restaurant') === f.value;
}
// Two sections: "who" (Mr / Mrs / Both) and "what" (restaurants, stores, cuisines).
// Within a section a place needs to match ANY selected row; across sections it must match BOTH.
function filtersBySection() {
  const who = [], what = [];
  for (const f of activeFilters.values()) (f.type === 'kind' ? who : what).push(f);
  return { who, what };
}
const matchesSection = (s, list) => !list.length || list.some(f => matchesOne(s, f));
function matchesFilter(s) {
  const { who, what } = filtersBySection();
  return matchesSection(s, who) && matchesSection(s, what);
}
function filteredStores() { return allStores.filter(s => inState(s) && matchesFilter(s)); }
const KIND_NAME = { mr: 'Mr', mrs: 'Mrs', both: 'Both' };
const filterName = f => (f.type === 'kind' ? KIND_NAME[f.value]
  : f.type === 'group' ? (f.value === 'food' ? 'Restaurants & cafés' : 'Stores') : f.value);

// "1 store", "3 restaurants & cafés", "2 Café places", "5 places"
function filterNoun(n) {
  const one = n === 1;
  const { what } = filtersBySection();
  if (what.length === 1) {
    const f = what[0];
    if (f.type === 'group') {
      if (f.value === 'food') return one ? 'restaurant / café' : 'restaurants & cafés';
      return one ? 'store' : 'stores';
    }
    return `${f.value} ${one ? 'place' : 'places'}`;
  }
  return one ? 'place' : 'places';
}

function toggleFilter(type, value) {
  const k = filterKey(type, value);
  if (activeFilters.has(k)) activeFilters.delete(k); else activeFilters.set(k, { type, value });
  applyFilters();
}
function clearFilters() {
  activeFilters.clear();
  applyFilters();
}
function filterExpr() {
  const { who, what } = filtersBySection();
  const one = f => (f.type === 'kind' ? ['==', ['get', 'kind'], f.value]
    : f.type === 'group' ? ['==', ['get', 'group'], f.value]
    : ['all', ['==', ['get', 'group'], 'food'], ['==', ['get', 'cuisine'], f.value]]);
  const parts = [who, what].filter(list => list.length).map(list => ['any', ...list.map(one)]);
  if (activeState !== 'all') parts.unshift(['==', ['get', 'state'], activeState]);
  if (!parts.length) return null;
  return parts.length === 1 ? parts[0] : ['all', ...parts];
}

// Dots cross-fade in step with the glow: places leaving fade out, places arriving fade in.
const DOT_OPACITY = { stores: { 'circle-opacity': 1, 'circle-stroke-opacity': 0.8 }, 'store-halo': { 'circle-opacity': 0.3 } };
let shownExpr = null;      // filter currently on screen
let dotAnim = null;

function setDotFade(oldE, newE, t) {
  const inOld = oldE || true, inNew = newE || true;
  for (const [id, props] of Object.entries(DOT_OPACITY)) {
    for (const [prop, full] of Object.entries(props)) {
      map.setPaintProperty(id, prop, ['case',
        ['all', inOld, inNew], full,
        inNew, full * t,
        inOld, full * (1 - t),
        0]);
    }
  }
}

function fadeDotsTo(newE) {
  if (dotAnim) { cancelAnimationFrame(dotAnim.raf); finishDots(dotAnim.to); }
  const from = shownExpr;
  // Set the starting opacities FIRST (arriving dots at 0), only then make both sets drawable,
  // so arriving dots never render for a frame at full brightness.
  setDotFade(from, newE, 0);
  const both = from && newE ? ['any', from, newE] : null;   // keep both sets drawable while fading
  for (const id of ['stores', 'store-halo']) map.setFilter(id, both);
  const start = performance.now();
  window.dotFadeAt = start;
  const step = now => {
    const t = Math.min(1, (now - start) / GLOW.fadeMs);
    setDotFade(from, newE, t);
    if (t < 1) dotAnim.raf = requestAnimationFrame(step);
    else { finishDots(newE); dotAnim = null; }
  };
  dotAnim = { to: newE, raf: requestAnimationFrame(step) };
}

function finishDots(newE) {
  for (const id of ['stores', 'store-halo']) map.setFilter(id, newE);   // hidden dots aren't clickable
  for (const [id, props] of Object.entries(DOT_OPACITY))
    for (const [prop, full] of Object.entries(props)) map.setPaintProperty(id, prop, full);
  shownExpr = newE;
}

function applyFilters() {
  const expr = filterExpr();
  const visible = filteredStores();
  // Dots wait for the new glow, then both fade together.
  if (glow) glow.setStores(visible, () => fadeDotsTo(expr), glowExtent());
  else fadeDotsTo(expr);
  showCounts(visible);
  if (lastDistribution) showDistribution(...lastDistribution);
  window.dispatchEvent(new Event('filterchange'));
}

// --- "What they are" box: restaurants vs stores, with a cuisine breakdown --------------------
let showAllCuisines = false;
let lastDistribution = null;
const TOP_CUISINES = 6;

// orderBase: all food places in the current area (ignores filters) so the row order and the set of
// rows never change while you click; only the numbers do. counted: the cross-filtered food places.
function cuisineRows(counted, orderBase) {
  const tally = list => {
    const t = {};
    for (const s of list) { const c = s.cuisine || 'Other restaurant'; t[c] = (t[c] || 0) + 1; }
    return t;
  };
  const order = tally(orderBase), counts = tally(counted);
  // Biggest first (by the unfiltered area); the catch-all "Other restaurant" always goes last.
  const names = Object.keys(order).sort((a, b) =>
    (a === 'Other restaurant') - (b === 'Other restaurant') || order[b] - order[a] || a.localeCompare(b));
  const shown = showAllCuisines ? names : names.slice(0, TOP_CUISINES);
  const hidden = names.length - shown.length;
  const n = counted.length;
  const max = Math.max(1, ...names.map(k => counts[k] || 0));
  const pct = x => (n ? Math.round((x / n) * 100) : 0);
  return `
    <ul class="cuisines">
      ${shown.map(name => { const c = counts[name] || 0; return `
        <li class="pick${isActive('cuisine', name)}${c ? '' : ' zero'}"
            data-ftype="cuisine" data-fvalue="${escapeHtml(name)}" title="Show only ${escapeHtml(name)}">
          <span class="c-name">${escapeHtml(name)}</span>
          <span class="c-bar"><i style="width:${(c / max) * 100}%"></i></span>
          <span class="c-num"><b>${c}</b> · ${pct(c)}%</span></li>`; }).join('')}
    </ul>
    ${names.length > TOP_CUISINES ? `<button type="button" class="c-toggle">${showAllCuisines ? 'Show fewer'
      : `+ ${hidden} more ${hidden === 1 ? 'cuisine' : 'cuisines'}${hiddenSelected(shown) ? ` (${hiddenSelected(shown)} selected)` : ''}`}</button>` : ''}`;
}

function hiddenSelected(shown) {
  let n = 0;
  for (const f of activeFilters.values()) if (f.type === 'cuisine' && !shown.includes(f.value)) n++;
  return n;
}

function isActive(type, value) {
  return activeFilters.has(filterKey(type, value)) ? ' active' : '';
}

// place: the suburb or state the box describes (none = everything); isSuburb says which.
function showDistribution(stores, place, isSuburb = true) {
  lastDistribution = [stores, place, isSuburb];
  // Cross-filtering: each section counts the places that match the OTHER section's selection,
  // so picking "Mr" shows what Mr places are, and picking "Café" shows who runs the cafés.
  const { who, what } = filtersBySection();
  const whoBase = stores.filter(s => matchesSection(s, what));    // for the Who rows
  const whatBase = stores.filter(s => matchesSection(s, who));    // for the What rows
  const pctOf = (x, n) => (n ? Math.round((x / n) * 100) : 0);

  const foodPlaces = whatBase.filter(s => s.group === 'food');
  const food = foodPlaces.length;
  const shop = whatBase.length - food;
  const matching = stores.filter(matchesFilter).length;
  const el = document.getElementById('dist');
  el.innerHTML = `
    <div class="d-title">What they are${place ? ` <span class="d-place">· ${escapeHtml(place)}</span>` : ''}</div>
    <div class="d-status">${activeFilters.size
      ? `<div class="d-filter"><span class="d-showing">Showing <b>${[...activeFilters.values()].map(f => escapeHtml(filterName(f))).join(', ')}</b></span>
         <button type="button" class="d-clear">Clear ×</button></div>`
      : '<div class="d-hint">Click rows to filter the map — pick as many as you like</div>'}</div>
    <div class="d-sub">Who${what.length ? ` <span class="d-of">of ${whoBase.length} matching</span>` : ''}</div>
    ${['mr', 'mrs', 'both'].map(k => {
      const c = whoBase.filter(s => s.kind === k).length;
      return `<div class="d-row pick${isActive('kind', k)}" data-ftype="kind" data-fvalue="${k}" title="Show only ${KIND_LABEL_LONG[k]}">
        <span class="d-label"><i class="dot ${k}"></i>${KIND_LABEL_LONG[k]}</span>
        <span class="d-num"><b>${c}</b> · ${pctOf(c, whoBase.length)}%</span></div>`;
    }).join('')}
    <div class="d-sub">What${who.length ? ` <span class="d-of">of ${whatBase.length} matching</span>` : ''}</div>
    <div class="d-row pick${isActive('group', 'food')}" data-ftype="group" data-fvalue="food" title="Show only restaurants & cafés">
      <span class="d-label"><i class="sw food"></i>Restaurants &amp; cafés</span>
      <span class="d-num"><b>${food}</b> · ${pctOf(food, whatBase.length)}%</span></div>
    ${stores.some(s => s.group === 'food') ? cuisineRows(foodPlaces, stores.filter(s => s.group === 'food')) : ''}
    <div class="d-row pick${isActive('group', 'store')}" data-ftype="group" data-fvalue="store" title="Show only stores">
      <span class="d-label"><i class="sw shop"></i>Stores</span>
      <span class="d-num"><b>${shop}</b> · ${pctOf(shop, whatBase.length)}%</span></div>
    <div class="bar d-bar">
      ${food ? `<div class="seg food" style="flex:${food}">${pctOf(food, whatBase.length) >= 12 ? pctOf(food, whatBase.length) + '%' : ''}</div>` : ''}
      ${shop ? `<div class="seg shop" style="flex:${shop}">${pctOf(shop, whatBase.length) >= 12 ? pctOf(shop, whatBase.length) + '%' : ''}</div>` : ''}
      ${!food && !shop ? '<div class="seg empty">Nothing matches</div>' : ''}
    </div>
    <div class="d-total">${activeFilters.size ? `${matching} of ${stores.length} places match` : `${stores.length} ${stores.length === 1 ? 'place' : 'places'} ${!place ? 'in total' : isSuburb ? 'in this suburb' : `in ${escapeHtml(place)}`}`}</div>
    ${partialNote(place, isSuburb)}`;
  el.hidden = false;
}

// QLD and WA are only partly searched so far: say so, so their empty outback reads as "not yet".
function partialNote(place, isSuburb) {
  const codes = activeState === 'all' ? Object.keys(PARTIAL_STATES) : PARTIAL_STATES[activeState] ? [activeState] : [];
  if (!codes.length || (place && isSuburb)) return '';
  const text = activeState === 'all'
    ? 'Queensland and Western Australia: cities only so far, the rest is coming.'
    : `${STATE_NAMES[activeState]}: only ${PARTIAL_STATES[activeState]} so far, the rest is coming.`;
  return `<div class="d-partial">${escapeHtml(text)}</div>`;
}

// Phone drawer: the tab on the left edge of the filter box opens and closes it.
const distTab = document.getElementById('dist-tab');
function setDrawer(open) {
  if (open) {   // drop the box down just below the Filter button (and the suburb card, if one is open)
    const r = distTab.getBoundingClientRect();
    document.documentElement.style.setProperty('--dist-top', `${Math.round(r.bottom + 8)}px`);
  }
  document.body.classList.toggle('dist-open', open);
  distTab.setAttribute('aria-expanded', String(open));
}
distTab.addEventListener('click', () => setDrawer(!document.body.classList.contains('dist-open')));
window.addEventListener('filterchange', () => distTab.classList.toggle('has-filter', activeFilters.size > 0));

document.addEventListener('click', e => {
  if (e.target.closest('#dist .c-toggle') && lastDistribution) {
    showAllCuisines = !showAllCuisines;
    showDistribution(...lastDistribution);
    return;
  }
  if (e.target.closest('#dist .d-clear')) { clearFilters(); return; }
  const row = e.target.closest('#dist .pick');
  if (row) toggleFilter(row.dataset.ftype, row.dataset.fvalue);
});

// The state switch (top-left): filters every count, the glow and the dots to one state, shows only
// that state's outline and zooms to it. "All" shows every state.
let statesData = null;
function stateBounds(code) {
  const feats = statesData ? statesData.features.filter(f => code === 'all' || f.properties.code === code) : [];
  if (!feats.length) return null;
  const b = feats.map(f => f.properties.bbox);
  return [[Math.min(...b.map(x => x[0])), Math.min(...b.map(x => x[1]))], [Math.max(...b.map(x => x[2])), Math.max(...b.map(x => x[3]))]];
}
// The glow is baked over the picked state only (sharper), or over every state for All.
function glowExtent() {
  const b = activeState === 'all' ? null : stateBounds(activeState);
  return b ? { W: b[0][0] - 1, S: b[0][1] - 1, E: b[1][0] + 1, N: b[1][1] + 1 } : undefined;
}
function showStateOutline() {
  const f = activeState === 'all' ? null : ['==', ['get', 'code'], activeState];
  for (const id of ['state-glow', 'state-line']) if (map.getLayer(id)) map.setFilter(id, f);
}
function setState(code) {
  if (code === activeState) return;
  activeState = code;
  document.querySelectorAll('#state-switch button').forEach(b => {
    const on = b.dataset.state === code;
    b.classList.toggle('active', on);
    b.setAttribute('aria-pressed', String(on));
  });
  document.getElementById('state-select').value = code;
  showStateOutline();
  const bounds = stateBounds(code);
  if (bounds) {
    const wide = window.innerWidth > 760;
    map.fitBounds(bounds, { padding: { top: 80, bottom: 40, left: 40, right: wide ? 400 : 40 }, duration: 900 });
  }
  // The suburb search drops a suburb from another state; otherwise the box describes the state.
  lastDistribution = [stateStores(), stateLabel(), false];
  window.dispatchEvent(new Event('statechange'));
  applyFilters();
}
document.getElementById('state-switch').addEventListener('click', e => {
  const b = e.target.closest('button[data-state]');
  if (b) setState(b.dataset.state);
});
// Phones get a dropdown instead (nine buttons don't fit).
document.getElementById('state-select').addEventListener('change', e => setState(e.target.value));

const storesPromise = fetch(`data/stores.json?v=${V}`).then(r => r.json());

map.on('load', async () => {
  restyleBasemap();
  // Faint coastline so the bay and ocean edges read at every zoom.
  map.addLayer({
    id: 'coastline', type: 'line', source: 'protomaps', 'source-layer': 'water',
    filter: ['==', ['geometry-type'], 'Polygon'],
    paint: {
      'line-color': ['interpolate', ['linear'], ['zoom'], 5, '#4a4f5c', 10, '#2c3039', 14, '#23262e'],
      'line-width': ['interpolate', ['linear'], ['zoom'], 5, 0.8, 10, 1, 14, 1.4],
    },
  }, map.getStyle().layers.find(l => l.type === 'symbol')?.id);

  // State outlines: the main shapes on the map, drawn as white lines with a soft glow
  // (only the chosen state's when one is picked).
  fetch(`data/states.geojson?v=${V}`).then(r => r.json()).then(states => {
    statesData = states;
    map.addSource('states', { type: 'geojson', data: states });
    const below = map.getLayer('store-halo') ? 'store-halo' : undefined;
    map.addLayer({ id: 'state-glow', type: 'line', source: 'states',
      layout: { 'line-join': 'round' },
      paint: { 'line-color': '#ffffff', 'line-opacity': 0.18,
        'line-width': ['interpolate', ['linear'], ['zoom'], 5, 6, 10, 10], 'line-blur': ['interpolate', ['linear'], ['zoom'], 5, 4, 10, 8] } }, below);
    map.addLayer({ id: 'state-line', type: 'line', source: 'states',
      layout: { 'line-join': 'round' },
      paint: { 'line-color': '#ffffff', 'line-opacity': 0.85,
        'line-width': ['interpolate', ['linear'], ['zoom'], 5, 1.2, 10, 1.6, 14, 2] } }, below);
    showStateOutline();
  }).catch(() => {});

  const stores = await storesPromise;
  allStores = stores;
  showCounts(filteredStores());
  showDistribution(stateStores(), stateLabel(), false);

  map.addSource('stores', {
    type: 'geojson',
    data: {
      type: 'FeatureCollection',
      features: stores.map(s => ({ type: 'Feature', properties: s, geometry: { type: 'Point', coordinates: [s.lon, s.lat] } })),
    },
  });
  const color = ['match', ['get', 'kind'], 'mr', COLORS.mr, 'mrs', COLORS.mrs, COLORS.both];
  map.addLayer({
    id: 'store-halo', type: 'circle', source: 'stores',
    paint: {
      'circle-color': color, 'circle-blur': 1, 'circle-opacity': 0.3,
      'circle-radius': ['interpolate', ['linear'], ['zoom'], 8, 4, 13, 8, 17, 12],
    },
  });
  map.addLayer({
    id: 'stores', type: 'circle', source: 'stores',
    paint: {
      'circle-color': color,
      'circle-radius': ['interpolate', ['linear'], ['zoom'], 8, 2, 13, 4.5, 17, 7],
      'circle-stroke-color': '#ffffff', 'circle-stroke-width': ['interpolate', ['linear'], ['zoom'], 8, 0.3, 14, 1],
      'circle-stroke-opacity': 0.8,
    },
  });

  // Our own fade drives dot opacity; switch off MapLibre's built-in paint transitions so
  // they can't add a flicker on top.
  for (const [id, props] of Object.entries(DOT_OPACITY))
    for (const prop of Object.keys(props)) map.setPaintProperty(id, `${prop}-transition`, { duration: 0, delay: 0 });

  // Glow sits beneath the water layers, so the bay and rivers mask it: land only.
  glow = addGlowLayer(map, filteredStores(), 'waterway');
  finishDots(filterExpr());   // in case a state was picked while the stores loaded

  initSuburbSearch(map, stores);


  map.on('click', () => setDrawer(false));   // tapping the map closes the phone filter drop-down
  map.on('click', ['stores', 'store-halo'], e => {
    const p = e.features[0].properties;
    storePopup.setLngLat(e.features[0].geometry.coordinates).setHTML(popupHtml(p)).addTo(map);
  });
  map.on('mouseenter', ['stores', 'store-halo'], () => { map.getCanvas().style.cursor = 'pointer'; });
  map.on('mouseleave', ['stores', 'store-halo'], () => { map.getCanvas().style.cursor = ''; });
});
