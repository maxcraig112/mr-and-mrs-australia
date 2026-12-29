// Search: type a suburb or a place (a store's name). Suburbs show their outline and how their Mr / Mrs
// stores split; places fly to the store and open its popup. The list shows suburbs first, then places.
// Suburbs are told apart by name AND state (there is a Richmond in both Victoria and NSW).

function initSuburbSearch(map, stores) {
  const input = document.getElementById('suburb-input');
  const list = document.getElementById('suburb-list');
  const card = document.getElementById('suburb-card');
  const clearBtn = document.getElementById('suburb-clear');
  let suburbs = [];
  let active = -1;

  let selected = null;   // currently selected suburb feature

  const inSuburb = (s, f) => s.suburb === f.properties.name && s.state === f.properties.state;
  // Counts honour the active box filter and state (filteredStores() lives in app.js).
  function countsFor(f) {
    const c = { mr: 0, mrs: 0, both: 0 };
    for (const s of filteredStores()) if (inSuburb(s, f)) c[s.kind]++;
    return c;
  }
  const total = c => c.mr + c.mrs + c.both;

  // Search runs on a small index ([name, state, bbox] per suburb); a state's outlines
  // (suburbs-vic.geojson ...) are fetched the first time one of its suburbs is opened.
  const outlines = {};
  const outlinesFor = state => (outlines[state] ||= fetch(`data/suburbs-${state.toLowerCase()}.geojson?v=${V}`)
    .then(r => r.ok ? r.json() : Promise.reject(r.status)));
  fetch(`data/suburbs-index.json?v=${V}`).then(r => r.ok ? r.json() : Promise.reject(r.status)).then(index => {
    suburbs = index.map(([name, state, bbox]) => ({ properties: { name, state, bbox } }));
    map.addSource('suburb', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    map.addLayer({ id: 'suburb-glow', type: 'line', source: 'suburb',
      paint: { 'line-color': '#ffffff', 'line-width': 8, 'line-blur': 6, 'line-opacity': 0.25 } }, 'store-halo');
    map.addLayer({ id: 'suburb-line', type: 'line', source: 'suburb',
      paint: { 'line-color': '#ffffff', 'line-width': 1.6, 'line-opacity': 0.9 } }, 'store-halo');
    input.disabled = false;
    input.placeholder = 'Search a suburb or place…';
  }).catch(() => { input.placeholder = 'Suburb data unavailable'; });

  function matches(q) {
    q = q.trim().toLowerCase();
    if (!q) return [];
    const starts = [], contains = [];
    for (const f of suburbs) {
      if (activeState !== 'all' && f.properties.state !== activeState) continue;
      const n = f.properties.name.toLowerCase();
      if (n.startsWith(q)) starts.push(f); else if (n.includes(q)) contains.push(f);
    }
    return starts.concat(contains).slice(0, MAX_SUBURBS);
  }

  // Places: stores whose name matches, among those on the map (state + box filter).
  const MAX_SUBURBS = 6, MAX_PLACES = 30;
  function placeMatches(q) {
    q = q.trim().toLowerCase();
    if (!q) return { shown: [], more: 0 };
    const starts = [], contains = [];
    for (const s of filteredStores()) {
      const n = s.name.toLowerCase();
      if (n.startsWith(q)) starts.push(s); else if (n.includes(q)) contains.push(s);
    }
    const byName = (a, b) => a.name.localeCompare(b.name);
    const all = starts.sort(byName).concat(contains.sort(byName));
    return { shown: all.slice(0, MAX_PLACES), more: Math.max(0, all.length - MAX_PLACES) };
  }

  function renderList() {
    const subs = matches(input.value);
    const places = placeMatches(input.value);
    const items = [...subs.map(f => ({ type: 'suburb', f })), ...places.shown.map(s => ({ type: 'place', s }))];
    const st = code => (activeState === 'all' ? ` <span class="st">${escapeHtml(code)}</span>` : '');
    const row = (item, k) => item.type === 'suburb'
      ? `<li role="option" data-k="${k}"><span>${escapeHtml(item.f.properties.name)}${st(item.f.properties.state)}</span>
           <span class="n">${total(countsFor(item.f))}</span></li>`
      : `<li role="option" data-k="${k}" class="place"><i class="dot ${item.s.kind}"></i>
           <span class="p-name">${escapeHtml(item.s.name)}</span>
           <span class="p-where">${escapeHtml(item.s.suburb)}${st(item.s.state)}</span></li>`;
    let html = '';
    if (subs.length) html += '<li class="hdr" role="presentation">Suburbs</li>' + subs.map((f, k) => row(items[k], k)).join('');
    if (places.shown.length) {
      html += `<li class="hdr" role="presentation">Places <span class="n">${places.shown.length + places.more}</span></li>`
        + places.shown.map((s, k) => row(items[subs.length + k], subs.length + k)).join('');
      if (places.more) html += `<li class="more" role="presentation">+ ${places.more} more — keep typing to narrow it down</li>`;
    }
    list.innerHTML = html;
    list.hidden = !items.length;
    list._items = items;
    active = -1;
    setActive(0);
  }

  function pick(item) {
    if (item.type === 'suburb') select(item.f); else selectPlace(item.s);
  }

  // A place: fly to the store and open its popup (any open suburb is closed).
  function selectPlace(s) {
    if (selected) clear(false);
    input.value = s.name;
    list.hidden = true;
    clearBtn.hidden = false;
    map.flyTo({ center: [s.lon, s.lat], zoom: Math.max(map.getZoom(), 15), duration: 1100 });
    showStorePopup(s);
  }

  function setActive(i) {
    const items = list.querySelectorAll('li[data-k]');
    if (!items.length) return;
    active = (i + items.length) % items.length;
    items.forEach((li, j) => li.classList.toggle('active', j === active));
  }

  function select(f) {
    const name = f.properties.name;
    selected = f;
    input.value = name;
    list.hidden = true;
    clearBtn.hidden = false;
    map.getSource('suburb').setData({ type: 'FeatureCollection', features: [] });
    outlinesFor(f.properties.state).then(fc => {
      if (selected !== f) return;   // another suburb was picked meanwhile
      const shape = fc.features.find(g => g.properties.name === f.properties.name);
      if (shape) map.getSource('suburb').setData(shape);
    }).catch(() => {});
    const [x0, y0, x1, y1] = f.properties.bbox;
    map.fitBounds([[x0, y0], [x1, y1]], { padding: { top: 240, bottom: 60, left: 60, right: 60 }, maxZoom: 15, duration: 900 });
    showCard(f);
    showDistribution(stores.filter(s => inSuburb(s, f)), name);
  }

  function showCard(f) {
    const name = f.properties.name, c = countsFor(f);
    const n = total(c);
    const pct = k => (n ? Math.round((c[k] / n) * 100) : 0);
    const pool = filteredStores().length;
    const share = pool ? ((n / pool) * 100).toFixed(1) : '0';
    const seg = k => c[k] ? `<div class="seg ${k}" style="flex:${c[k]}" title="${c[k]} ${k}">${pct(k) >= 12 ? pct(k) + '%' : ''}</div>` : '';
    card.innerHTML = `
      <div class="sc-name">${escapeHtml(name)} <span class="sc-state">${escapeHtml(STATE_NAMES[f.properties.state] || '')}</span></div>
      <div class="sc-total"><b>${n}</b> ${escapeHtml(filterNoun(n))} <span class="sc-share">· ${share}% of all ${pool}</span></div>
      <div class="bar">${n ? seg('mr') + seg('mrs') + seg('both') : `<div class="seg empty">No Mr or Mrs ${escapeHtml(filterNoun(2))} here yet</div>`}</div>
      <div class="sc-legend">
        <span class="mr">${c.mr} Mr · ${pct('mr')}%</span>
        <span class="mrs">${c.mrs} Mrs · ${pct('mrs')}%</span>
        <span class="both">${c.both} both · ${pct('both')}%</span>
      </div>`;
    card.hidden = false;
  }

  function clear(focus = true) {
    selected = null;
    input.value = '';
    list.hidden = true;
    card.hidden = true;
    clearBtn.hidden = true;
    showDistribution(stateStores(), stateLabel(), false);
    map.getSource('suburb')?.setData({ type: 'FeatureCollection', features: [] });
    if (focus) input.focus();
  }

  input.addEventListener('input', renderList);
  input.addEventListener('keydown', e => {
    if (e.key === 'ArrowDown') { setActive(active + 1); e.preventDefault(); }
    else if (e.key === 'ArrowUp') { setActive(active - 1); e.preventDefault(); }
    else if (e.key === 'Enter' && list._items?.[active]) pick(list._items[active]);
    else if (e.key === 'Escape') clear();
  });
  list.addEventListener('mousedown', e => {
    const li = e.target.closest('li[data-k]');
    if (li) { e.preventDefault(); pick(list._items[+li.dataset.k]); }
    else e.preventDefault();   // headers: keep the list open
  });
  input.addEventListener('blur', () => setTimeout(() => { list.hidden = true; }, 100));
  clearBtn.addEventListener('click', () => clear());
  // When the box filter changes, refresh the open suburb card.
  window.addEventListener('filterchange', () => {
    if (selected) showCard(selected);
  });
  // Picking a state drops a suburb from another state (and any suggestions on screen).
  window.addEventListener('statechange', () => {
    if (selected && activeState !== 'all' && selected.properties.state !== activeState) clear(false);
    else if (selected) showDistribution(stores.filter(s => inSuburb(s, selected)), selected.properties.name);
    if (!list.hidden) renderList();
  });
}
