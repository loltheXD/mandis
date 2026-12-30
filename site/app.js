/* India Mandi Directory — static front-end (vanilla JS, no build step) */
(() => {
  'use strict';

  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));
  const nf = new Intl.NumberFormat('en-IN');
  const nf1 = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 1 });
  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const num = (v, d = 0) => (v === null || v === undefined || v === '' || Number.isNaN(Number(v))) ? '—' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: d, minimumFractionDigits: 0 });
  const bytes = (n) => n > 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB';

  const S = { meta: null, states: [], markets: { fields: [], rows: [] }, marketCrops: {}, enam: [], commodities: [], weekly: { items: [] }, tomato: { state_monthly: {}, ap_districts: {} } };

  /* ------------------------------ tabs ------------------------------ */
  $$('#tabs button').forEach((b) => b.addEventListener('click', () => {
    $$('#tabs button').forEach((x) => x.classList.toggle('active', x === b));
    $$('.tab').forEach((sec) => sec.classList.toggle('active', sec.id === 'tab-' + b.dataset.tab));
    history.replaceState(null, '', '#' + b.dataset.tab);
    window.scrollTo(0, 0);
  }));
  function openFromHash() {
    const h = (location.hash || '').replace('#', '');
    const btn = $(`#tabs button[data-tab="${h}"]`);
    if (btn) btn.click();
  }

  async function getJSON(path, optional = false) {
    try {
      const r = await fetch(path, { cache: 'no-store' });
      if (!r.ok) throw new Error(path + ' → HTTP ' + r.status);
      return await r.json();
    } catch (e) {
      if (!optional) console.error(e);
      return optional ? null : Promise.reject(e);
    }
  }

  /* --------------------------- overview ---------------------------- */
  function renderOverview() {
    const m = S.meta || {};
    $('#statYards').textContent = nf.format(m.agmarknet_markets || S.markets.rows.length);
    $('#statStates').textContent = nf.format(m.agmarknet_states_ut || new Set(S.markets.rows.map((r) => r[3])).size);
    $('#statEnam').textContent = nf.format(m.enam_mandis_feb2026 || 1656);
    $('#statEnamDir').textContent = nf.format(m.enam_directory_records || S.enam.length);
    $('#statCommodities').textContent = nf.format(m.agmarknet_commodities || S.commodities.length);
    $('#statUpdated').textContent = (m.generated_at_ist || '—').replace(/ IST$/, '');
    $('#statDuration').textContent = m.duration_s ? `refresh took ${m.duration_s}s` : '';
    const fresh = $('#freshness');
    if (m.generated_at_ist) {
      fresh.textContent = `Data refreshed ${m.generated_at_ist} · Agmarknet reporting yards: ${nf.format(m.agmarknet_markets)} · watchlist ${m.watchlist_ok}/${m.watchlist_pairs} ok`;
      fresh.classList.remove('warn');
    } else {
      fresh.textContent = 'Data metadata unavailable — showing files on disk.';
      fresh.classList.add('warn');
    }
    renderStates();
    $('#stateSearch').addEventListener('input', renderStates);
  }

  function renderStates() {
    const q = ($('#stateSearch').value || '').toLowerCase().trim();
    const rows = S.states.filter((s) => !q || s.name.toLowerCase().includes(q) || s.type.toLowerCase().includes(q));
    $('#stateBody').innerHTML = rows.map((s) => {
      const has = s.enam_mandis_2026 > 0;
      return `<tr>
        <td><strong>${esc(s.name)}</strong></td>
        <td>${esc(s.type)}</td>
        <td class="num">${num(s.agmarknet_yards)}</td>
        <td class="num">${has ? num(s.enam_mandis_2026) : '—'}</td>
        <td class="num">${s.farmers ? num(s.farmers) : '—'}</td>
        <td class="num">${s.volume_mt ? num(s.volume_mt) : '—'}</td>
        <td class="num">${s.value_rs_cr ? num(s.value_rs_cr) : '—'}</td>
        <td>${has ? '<span class="pill">' + esc(s.enam_status.replace('Integrated — ', '')) + '</span>' : '<span class="pill off">Not integrated (Feb 2026)</span>'}</td>
      </tr>`;
    }).join('') || '<tr><td colspan="8" class="muted">No matches</td></tr>';
  }

  /* ------------------------- mandi directory ------------------------ */
  const MD = { page: 1, size: 50, filtered: [] };
  function initMandis() {
    const stSel = $('#mandiState');
    const states = Array.from(new Set(S.markets.rows.map((r) => r[3]))).sort();
    stSel.innerHTML = '<option value="">All states / UTs</option>' + states.map((s) => `<option>${esc(s)}</option>`).join('');
    $('#mandiSearch').addEventListener('input', () => { MD.page = 1; renderMandis(); });
    $('#mandiCrop').addEventListener('input', () => { MD.page = 1; renderMandis(); });
    $('#mandiState').addEventListener('change', () => { populateMandiDistricts($('#mandiState').value); MD.page = 1; renderMandis(); });
    $('#mandiDistrict').addEventListener('change', () => { MD.page = 1; renderMandis(); });
    $('#mandiReset').addEventListener('click', () => {
      $('#mandiSearch').value = ''; $('#mandiCrop').value = ''; $('#mandiState').value = ''; populateMandiDistricts(''); MD.page = 1; renderMandis();
    });
    populateMandiDistricts('');
    renderMandis();
  }
  function populateMandiDistricts(state) {
    const ds = Array.from(new Set(S.markets.rows.filter((r) => !state || r[3] === state).map((r) => r[2]))).sort();
    $('#mandiDistrict').innerHTML = '<option value="">All districts</option>' + ds.map((d) => `<option>${esc(d)}</option>`).join('');
  }
  function filterMandis() {
    const q = ($('#mandiSearch').value || '').toLowerCase().trim();
    const crop = ($('#mandiCrop').value || '').toLowerCase().trim();
    const st = $('#mandiState').value, di = $('#mandiDistrict').value;
    MD.filtered = S.markets.rows.filter((r) => {
      if (st && r[3] !== st) return false;
      if (di && r[2] !== di) return false;
      const cs = S.marketCrops[String(r[0])] || [];
      if (crop && !cs.join(' ').toLowerCase().includes(crop)) return false;
      if (q && !(r[1] + ' ' + r[2] + ' ' + r[3] + ' ' + cs.join(' ')).toLowerCase().includes(q)) return false;
      return true;
    });
  }
  function renderMandis() {
    filterMandis();
    $('#mandiCount').textContent = nf.format(MD.filtered.length) + ' yards';
    const pages = Math.max(1, Math.ceil(MD.filtered.length / MD.size));
    MD.page = Math.min(MD.page, pages);
    const start = (MD.page - 1) * MD.size;
    const slice = MD.filtered.slice(start, start + MD.size);
    $('#mandiBody').innerHTML = slice.map((r, i) => {
      const cs = S.marketCrops[String(r[0])] || [];
      const chips = cs.length
        ? cs.slice(0, 5).map((c) => `<span class="chip">${esc(c)}</span>`).join('') + (cs.length > 5 ? `<span class="chip more" title="${esc(cs.slice(5).join(', '))}">+${cs.length - 5}</span>` : '')
        : '<span class="muted">—</span>';
      return `<tr>
        <td class="muted">${start + i + 1}</td><td>${esc(r[3])}</td><td>${esc(r[2])}</td><td><strong>${esc(r[1])}</strong></td><td title="${esc(cs.join(', '))}">${chips}</td><td class="num mono">${esc(r[0])}</td>
      </tr>`;
    }).join('') || '<tr><td colspan="6" class="muted">No yards match those filters.</td></tr>';
    $('#mandiPager').innerHTML = pagerHTML(MD.page, pages, MD.filtered.length, 'yards');
    $$('#mandiPager [data-p]').forEach((b) => b.addEventListener('click', () => { MD.page = Number(b.dataset.p); renderMandis(); $('.table-wrap', $('#tab-mandis')).scrollTop = 0; }));
  }
  function pagerHTML(page, pages, total, noun) {
    const from = total ? (page - 1) * 50 + 1 : 0;
    return `<button data-p="${page - 1}" ${page <= 1 ? 'disabled' : ''}>← Prev</button>
      <span>Page <strong>${page}</strong> of <strong>${pages}</strong> · ${nf.format(total)} ${noun}</span>
      <button data-p="${page + 1}" ${page >= pages ? 'disabled' : ''}>Next →</button>`;
  }

  /* ------------------------------ e-NAM ----------------------------- */
  const EN = { page: 1, size: 40, filtered: [] };
  function initEnam() {
    const stSel = $('#enamState');
    const states = Array.from(new Set(S.enam.map((x) => x.state))).sort();
    stSel.innerHTML = '<option value="">All states / UTs</option>' + states.map((s) => `<option>${esc(s)}</option>`).join('');
    ['#enamSearch', '#enamState', '#enamCrop'].forEach((id) => $(id).addEventListener('input', () => { EN.page = 1; renderEnam(); }));
    $('#enamReset').addEventListener('click', () => { $('#enamSearch').value = ''; $('#enamState').value = ''; $('#enamCrop').value = ''; EN.page = 1; renderEnam(); });
    renderEnam();
  }
  function renderEnam() {
    const q = ($('#enamSearch').value || '').toLowerCase().trim();
    const crop = ($('#enamCrop').value || '').toLowerCase().trim();
    const st = $('#enamState').value;
    EN.filtered = S.enam.filter((m) => {
      if (st && m.state !== st) return false;
      const hay = (m.mandi + ' ' + m.district + ' ' + m.address + ' ' + m.commodities.join(' ')).toLowerCase();
      if (q && !hay.includes(q)) return false;
      if (crop && !m.commodities.join(' ').toLowerCase().includes(crop)) return false;
      return true;
    });
    $('#enamCount').textContent = nf.format(EN.filtered.length) + ' mandis';
    const pages = Math.max(1, Math.ceil(EN.filtered.length / EN.size));
    EN.page = Math.min(EN.page, pages);
    const start = (EN.page - 1) * EN.size;
    const slice = EN.filtered.slice(start, start + EN.size);
    $('#enamBody').innerHTML = slice.map((m) => {
      const comms = m.commodities;
      const chips = comms.slice(0, 7).map((c) => `<span class="chip">${esc(c)}</span>`).join('');
      const more = comms.length > 7 ? `<span class="chip more" title="${esc(comms.slice(7).join(', '))}">+${comms.length - 7} more</span>` : '';
      return `<tr>
        <td><strong>${esc(m.mandi)}</strong></td>
        <td>${esc(m.district)}</td>
        <td>${esc(m.state)}</td>
        <td title="${esc(comms.join(', '))}">${chips}${more}</td>
        <td class="muted" style="max-width:260px">${esc(m.address)}</td>
        <td class="mono">${esc(m.contact)}</td>
      </tr>`;
    }).join('') || '<tr><td colspan="6" class="muted">No mandis match those filters.</td></tr>';
    $('#enamPager').innerHTML = pagerHTML(EN.page, pages, EN.filtered.length, 'mandis');
    $$('#enamPager [data-p]').forEach((b) => b.addEventListener('click', () => { EN.page = Number(b.dataset.p); renderEnam(); $('.table-wrap', $('#tab-enam')).scrollTop = 0; }));
  }

  /* ---------------------------- weekly ------------------------------ */
  function renderWeekly() {
    const items = S.weekly.items || [];
    if (!items.length) { $('#weeklyGrid').innerHTML = '<div class="panel muted">Weekly prices not available in this build.</div>'; return; }
    $('#weeklyGrid').innerHTML = items.map((it) => {
      if (!it.rows || !it.rows.length) {
        return `<div class="w-card"><div class="w-head"><div><div class="w-crop">${esc(it.crop)}</div><div class="w-market">${esc(it.market)}</div><div class="w-sub">${esc(it.district)}, ${esc(it.state)}</div></div></div><div class="muted small">No rows returned for last week (${esc(it.note || 'no data')}).</div></div>`;
      }
      const dates = it.dates || [];
      const rev = dates.map((d, i) => ({ d, i })).reverse();
      const head = `<tr><th>Variety</th>${rev.map((x) => `<th>${esc(x.d.slice(8, 10) + '/' + x.d.slice(5, 7))}</th>`).join('')}<th>Δ 7d</th></tr>`;
      const rows = it.rows.map((row) => {
        const vals = row.values;
        const latest = [...vals].reverse().find((v) => v !== null && v !== undefined);
        const first = vals.find((v) => v !== null && v !== undefined);
        const chg = (latest !== undefined && first !== undefined && first > 0) ? ((latest - first) / first * 100) : null;
        const cls = chg === null ? 'flat' : chg > 1 ? 'up' : chg < -1 ? 'down' : 'flat';
        const tds = rev.map((x) => `<td>${vals[x.i] === null || vals[x.i] === undefined ? '—' : num(vals[x.i])}</td>`).join('');
        return `<tr><td title="${esc(row.variety)}">${esc(row.variety.replace(it.market + ' - ', '').slice(0, 22))}</td>${tds}<td class="${cls}">${chg === null ? '—' : (chg > 0 ? '+' : '') + chg.toFixed(1) + '%'}</td></tr>`;
      }).join('');
      const latestRow = it.rows[0];
      const lv = [...latestRow.values].reverse().find((v) => v !== null);
      return `<div class="w-card">
        <div class="w-head">
          <div><div class="w-crop">${esc(it.crop)}</div><div class="w-market">${esc(it.market)}</div><div class="w-sub">${esc(it.district)}, ${esc(it.state)} · ${esc(it.unit)}</div></div>
          <div class="w-price">${lv !== undefined ? '₹' + num(lv) : '—'}<small>latest · ${dates.length ? esc(dates[dates.length - 1].split('-').reverse().join('-')) : ''}</small></div>
        </div>
        <table><thead>${head}</thead><tbody>${rows}</tbody></table>
      </div>`;
    }).join('');
  }

  /* ---------------------------- tomato ------------------------------ */
  function renderTomato() {
    const sm = S.tomato.state_monthly || {};
    const ap = sm['Andhra Pradesh'] || {};
    drawChart(ap);
    // AP monthly table years × months
    const years = Array.from(new Set(Object.keys(ap).map((k) => k.slice(0, 4)))).sort();
    const mn = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    let html = '<thead><tr><th>Year</th>' + mn.map((m) => `<th class="num">${m}</th>`).join('') + '</tr></thead><tbody>';
    years.forEach((y) => {
      html += `<tr><td><strong>${y}</strong></td>` + mn.map((_, i) => {
        const mm = String(i + 1).padStart(2, '0');
        const v = ap[`${y}-${mm}`];
        const cls = mm === '05' ? ' style="background:#fdf1e3;font-weight:600"' : (mm === '06' || mm === '07') ? ' style="background:#e8f4ec;font-weight:600"' : '';
        return `<td class="num"${cls}>${v !== undefined ? num(v) : '—'}</td>`;
      }).join('') + '</tr>';
    });
    $('#tomatoTable').innerHTML = html + '</tbody>';

    // districts table (last 18 months? show all with scroll)
    const dm = S.tomato.ap_districts || {};
    const allKeys = Array.from(new Set(Object.values(dm).flatMap((o) => Object.keys(o)))).sort();
    const showKeys = allKeys.slice(-24);
    let dh = '<thead><tr><th>District</th>' + showKeys.map((k) => `<th class="num">${k.slice(2)}</th>`).join('') + '</tr></thead><tbody>';
    Object.keys(dm).sort().forEach((d) => {
      dh += `<tr><td><strong>${esc(d)}</strong></td>` + showKeys.map((k) => `<td class="num">${dm[d][k] !== undefined ? num(dm[d][k]) : '—'}</td>`).join('') + '</tr>';
    });
    $('#districtTable').innerHTML = dh + '</tbody>';
    renderEcon();
  }

  function drawChart(ap) {
    const keys = Object.keys(ap).sort();
    if (!keys.length) { $('#tomatoChart').innerHTML = '<div class="muted">No data</div>'; return; }
    const vals = keys.map((k) => ap[k]);
    const W = 760, H = 290, pad = { l: 46, r: 14, t: 16, b: 28 };
    const max = Math.max(...vals), min = Math.min(...vals);
    const yMax = Math.ceil(max / 1000) * 1000, yMin = 0;
    const x = (i) => pad.l + (W - pad.l - pad.r) * (i / Math.max(1, keys.length - 1));
    const y = (v) => pad.t + (H - pad.t - pad.b) * (1 - (v - yMin) / (yMax - yMin || 1));
    let g = '';
    for (let t = 0; t <= 4; t++) {
      const v = yMin + (yMax - yMin) * t / 4;
      g += `<line class="gridline" x1="${pad.l}" x2="${W - pad.r}" y1="${y(v)}" y2="${y(v)}"/><text class="lbl" x="${pad.l - 6}" y="${y(v) + 3}" text-anchor="end">${num(v)}</text>`;
    }
    const pts = keys.map((k, i) => `${x(i).toFixed(1)},${y(ap[k]).toFixed(1)}`).join(' ');
    let dots = '';
    keys.forEach((k, i) => { dots += `<circle class="dot" cx="${x(i).toFixed(1)}" cy="${y(ap[k]).toFixed(1)}" r="2.4"><title>${k}: ₹${num(ap[k])}/q</title></circle>`; });
    let xl = '';
    keys.forEach((k, i) => { if (k.endsWith('-01')) xl += `<text class="lbl" x="${x(i)}" y="${H - 8}" text-anchor="middle">${k.slice(0, 4)}</text>`; });
    const hi = vals.indexOf(max), lo = vals.indexOf(min);
    const labels = `<text class="lbl" x="${Math.min(W - 70, x(hi) + 4)}" y="${Math.max(12, y(max) - 4)}">${keys[hi]}: ${num(max)}</text>
      <text class="lbl" x="${Math.min(W - 70, x(lo) + 4)}" y="${Math.min(H - 34, y(min) + 14)}">${keys[lo]}: ${num(min)}</text>`;
    $('#tomatoChart').innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Andhra Pradesh monthly tomato wholesale price">
      ${g}<polyline class="line" points="${pts}"/>${dots}${labels}${xl}</svg>`;
  }

  function parseCSV(text) {
    const lines = text.trim().split(/\r?\n/);
    const head = lines.shift().split(',');
    return lines.filter(Boolean).map((l) => { const c = l.split(','); const o = {}; head.forEach((h, i) => o[h] = c[i]); return o; });
  }
  async function renderEcon() {
    try {
      const [jul, jun] = await Promise.all([
        fetch('downloads/unit_economics_may_to_july_AP.csv').then((r) => r.text()),
        fetch('downloads/unit_economics_may_to_june_AP.csv').then((r) => r.text()),
      ]);
      const J = parseCSV(jul), U = parseCSV(jun);
      let h = '<thead><tr><th>Year</th><th class="num">May buy ₹/q</th><th class="num">Jul sell ₹/q</th><th class="num">Purchase ₹/MT</th><th class="num">Other + finance ₹/MT</th><th class="num">Net revenue ₹/MT</th><th class="num">Profit ₹/MT (10 wk)</th><th class="num">ROI</th><th class="num">Break-even Jul ₹/q</th><th class="num">Profit ₹/MT (sell June, 6 wk)</th></tr></thead><tbody>';
      J.forEach((r) => {
        const u = U.find((x) => x.year === r.year) || {};
        const prof = Number(r.profit_rs_per_MT);
        h += `<tr><td><strong>${r.year}</strong></td><td class="num">${num(r.may_rs_per_q, 1)}</td><td class="num">${num(r.jul_rs_per_q, 1)}</td>
          <td class="num">${num(r.purchase_rs_per_MT)}</td><td class="num">${num(Number(r.storage_handling_transport_rs_per_MT) + Number(r.finance_rs_per_MT))}</td>
          <td class="num">${num(r.net_revenue_rs_per_MT)}</td><td class="num ${prof >= 0 ? 'up' : 'down'}"><strong>${prof >= 0 ? '+' : ''}${num(prof)}</strong></td>
          <td class="num ${prof >= 0 ? 'up' : 'down'}">${num(r.roi_pct, 1)}%</td><td class="num">${num(r.breakeven_july_rs_per_q)}</td>
          <td class="num ${Number(u.profit_base_2000mo) >= 0 ? 'up' : 'down'}">${u.profit_base_2000mo ? (Number(u.profit_base_2000mo) >= 0 ? '+' : '') + num(u.profit_base_2000mo) : '—'}</td></tr>`;
      });
      $('#econTable').innerHTML = h + '</tbody>';
    } catch (e) { $('#econTable').innerHTML = '<tbody><tr><td class="muted">Unit economics CSV not found.</td></tr></tbody>'; }
  }

  /* --------------------------- downloads ---------------------------- */
  function renderDownloads() {
    const m = S.meta || {};
    $('#downloadList').innerHTML = (m.downloads || []).map((d) => `<div class="dl-item">
      <div><div class="name"><a href="downloads/${esc(d.file)}">${esc(d.file)}</a></div><div class="desc">${esc(d.label)}</div></div>
      <div class="size">${bytes(d.size || 0)}</div></div>`).join('') || '<div class="muted">No downloads listed.</div>';
    $('#sourceList').innerHTML = (m.sources || []).map((s) => `<li><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.name)}</a> — ${esc(s.note)}</li>`).join('');
    $('#statusLog').textContent = (m.status || []).map((s) => `${s.t}  ${s.ok ? '✓' : '!'}  ${s.msg}`).join('\n') || 'No log';
  }

  /* ------------------------------ boot ------------------------------ */
  async function boot() {
    try {
      const [meta, states, markets, marketCrops, enam, commodities, weekly, tomato] = await Promise.all([
        getJSON('data/meta.json', true),
        getJSON('data/states.json', true),
        getJSON('data/markets.json'),
        getJSON('data/market_commodities.json', true),
        getJSON('data/enam.json'),
        getJSON('data/commodities.json', true),
        getJSON('data/weekly.json', true),
        getJSON('data/tomato.json', true),
      ]);
      S.meta = meta || {}; S.states = states || []; S.markets = markets; S.marketCrops = marketCrops || {}; S.enam = enam || [];
      S.commodities = commodities || []; S.weekly = weekly || { items: [] }; S.tomato = tomato || { state_monthly: {}, ap_districts: {} };
      renderOverview(); initMandis(); initEnam(); renderWeekly(); renderTomato(); renderDownloads();
      openFromHash();
    } catch (e) {
      console.error(e);
      $('#freshness').textContent = 'Failed to load data files: ' + e.message;
      $('#freshness').classList.add('warn');
    }
  }
  window.addEventListener('hashchange', openFromHash);
  boot();
})();
