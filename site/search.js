// Suburb search: type a suburb, see its outline and how its Mr / Mrs stores split.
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

  // One file per state, fetched together.
  Promise.all(['vic', 'nsw'].map(st => fetch(`data/suburbs-${st}.geojson`)
    .then(r => r.ok ? r.json() : Promise.reject(r.status)))).then(files => {
    suburbs = files.flatMap(fc => fc.features);
    map.addSource('suburb', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    map.addLayer({ id: 'suburb-glow', type: 'line', source: 'suburb',
      paint: { 'line-color': '#ffffff', 'line-width': 8, 'line-blur': 6, 'line-opacity': 0.25 } }, 'store-halo');
    map.addLayer({ id: 'suburb-line', type: 'line', source: 'suburb',
      paint: { 'line-color': '#ffffff', 'line-width': 1.6, 'line-opacity': 0.9 } }, 'store-halo');
    input.disabled = false;
    input.placeholder = 'Search a suburb…';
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
    return starts.concat(contains).slice(0, 8);
  }

  function renderList() {
    const found = matches(input.value);
    active = found.length ? 0 : -1;
    list.innerHTML = found.map((f, i) => {
      const n = total(countsFor(f));
      const st = activeState === 'all' ? ` <span class="st">${escapeHtml(f.properties.state)}</span>` : '';
      return `<li role="option" data-i="${i}" class="${i === 0 ? 'active' : ''}">
        <span>${escapeHtml(f.properties.name)}${st}</span><span class="n">${n}</span></li>`;
    }).join('');
    list.hidden = !found.length;
    list._found = found;
  }

  function setActive(i) {
    const items = list.querySelectorAll('li');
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
    map.getSource('suburb').setData(f);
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
    else if (e.key === 'Enter' && list._found?.[active]) select(list._found[active]);
    else if (e.key === 'Escape') clear();
  });
  list.addEventListener('mousedown', e => {
    const li = e.target.closest('li');
    if (li) { e.preventDefault(); select(list._found[+li.dataset.i]); }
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
