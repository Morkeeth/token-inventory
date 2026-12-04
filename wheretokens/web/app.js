'use strict';
// Reads api/inventory from this machine's own server. No other request is made.
// A static demo sets window.TOKENS_DEMO = {src, today} before this file: it reads a saved file and treats its own date as today.
const DEMO = window.TOKENS_DEMO || null;
let INV = null, DAYS = 7, POLL = null;
const NOW = () => (DEMO ? new Date(DEMO.today + 'T12:00:00') : new Date());
const $ = (id) => document.getElementById(id);
const money = (x) => '$' + (x >= 1000 ? Math.round(x).toLocaleString('en-US') : x.toFixed(2));
const toks = (n) => n >= 1e9 ? (n / 1e9).toFixed(1) + 'B' : n >= 1e6 ? (n / 1e6).toFixed(1) + 'M' : n >= 1e3 ? (n / 1e3).toFixed(1) + 'k' : String(n);
const pct = (a, b) => b ? Math.round(100 * a / b) + '%' : '0%';
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const REASON = { rule: 'your rule', folder: 'working folder', files: 'files touched', unknown: 'no evidence' };

function localDay(d) {
  const z = new Date(d.getTime() - d.getTimezoneOffset() * 60000);
  return z.toISOString().slice(0, 10);
}

function view() {
  const F = Object.fromEntries(INV.fields.map((f, i) => [f, i]));
  // Calendar days, not 24 h steps, so a daylight-saving change never adds or drops a day.
  const n = NOW();
  const first = DAYS ? localDay(new Date(n.getFullYear(), n.getMonth(), n.getDate() - (DAYS - 1), 12)) : '0000';
  const cells = INV.cells.filter((c) => c[F.day] >= first);
  const sum = (rows, key) => rows.reduce((a, c) => a + c[F[key]], 0);
  const group = (key) => {
    const m = new Map();
    for (const c of cells) {
      const k = c[F[key]];
      if (!m.has(k)) m.set(k, []);
      m.get(k).push(c);
    }
    return m;
  };
  return { F, cells, sum, group, first };
}


const set = (id, f) => { const el = $(id); if (el) f(el); };

// The answer to the one question, in one sentence.
function answer(projects, w, whole) {
  const top = projects.slice().sort((a, b) => w(b) - w(a))[0];
  if (!top || !whole) return '';
  // Compare raw values: a rounded 100% must not claim "all of it" while other rows exist.
  const all = w(top) >= whole * (1 - 1e-12);
  const share = !all && pct(w(top), whole) === '100%' ? '99%' : pct(w(top), whole);
  if (all) return top.name === 'unknown' ? 'None of it has a project yet.' : 'All of it went to <b>' + esc(top.name) + '</b>.';
  if (top.name === 'unknown') return 'The biggest share has no project: <b>' + share + '</b> stays unknown.';
  return 'The biggest share went to <b>' + esc(top.name) + '</b>: ' + share + '.';
}

function render() {
  const { F, cells, sum, group, first } = view();
  const allTokens = INV.cells.reduce((a, c) => a + c[F.total], 0);
  $('empty').hidden = allTokens > 0 || !!INV.partial;
  $('view').hidden = allTokens === 0 && !INV.partial;
  if (!allTokens && !INV.partial) {
    $('looked').innerHTML = Object.entries(INV.sources).map(([k, s]) => '<b>' + esc(k) + '</b>: ' + s.looked_in.map((p) => '<code>' + esc(p) + '</code>').join(', ')).join('<br>');
    return;
  }
  const usd = sum(cells, 'usd'), tokens = sum(cells, 'total');
  const projects = [...group('project')].map(([name, rows]) => ({
    name, usd: sum(rows, 'usd'), tokens: sum(rows, 'total'),
    reasons: [...new Set(rows.map((r) => r[F.reason]))],
  })).sort((a, b) => (a.name === 'unknown') - (b.name === 'unknown') || b.usd - a.usd || b.tokens - a.tokens);
  const unknown = projects.find((p) => p.name === 'unknown');
  // When nothing is priced, tokens decide the width.
  const w = (p) => (usd ? p.usd : p.tokens);
  const whole = usd || tokens;
  $('usd').textContent = money(usd);
  $('span').textContent = DAYS ? 'last ' + DAYS + ' days' : 'all time';
  set('tok', (el) => { el.textContent = toks(tokens); });
  set('answer', (el) => {
    const html = whole ? answer(projects, w, whole) : 'Nothing logged in this window yet.';
    if (el.dataset.html !== html) { el.dataset.html = html; el.innerHTML = html; }  // polling must not make a screen reader repeat it
  });

  set('slab', (el) => {
    const named = projects.filter((p) => p.name !== 'unknown');
    const shades = ['--b1', '--b2', '--b3', '--b4'];
    el.innerHTML = named.concat(unknown ? [unknown] : []).filter((p) => w(p) > 0).map((p, i) =>
      '<span title="' + esc(p.name) + ' · ' + money(p.usd) + '" class="' + (p.name === 'unknown' ? 'unk' : i >= 2 ? 'lt' : '') + '" style="flex-grow:' + w(p) +
      (p.name === 'unknown' ? '' : ';background:var(' + shades[Math.min(i, 3)] + ')') + '">' +
      (w(p) / whole >= 0.09 ? '<b>' + esc(p.name) + '</b>' : '') + '</span>').join('');
  });

  set('projects', (el) => {
    const max = Math.max(...projects.map(w), 1e-9);
    el.tBodies[0].innerHTML = projects.map((p) =>
      '<tr class="' + (p.name === 'unknown' ? 'unk' : '') + '"><td>' + esc(p.name) +
      '<span class="why">' + (p.name === 'unknown' ? 'no evidence of a project' : 'by ' + p.reasons.map((r) => REASON[r] || r).join(', ')) + '</span></td>' +
      '<td class="bar"><div class="meter" style="width:' + (100 * w(p) / max).toFixed(1) + '%"></div></td>' +
      '<td class="n">' + money(p.usd) + '</td><td class="n hide-s">' + toks(p.tokens) + '</td><td class="n">' + pct(w(p), whole) + '</td></tr>').join('');
  });

  set('tools', (el) => {
    el.tBodies[0].innerHTML = [...group('tool')].map(([name, rows]) => {
      const t = sum(rows, 'total');
      const note = name === 'Cursor' ? '<span class="tag">export states ' + money(sum(rows, 'stated_usd')) + '</span>' : '';
      return '<tr><td>' + esc(name) + note + '</td><td class="n">' + toks(t) + '</td><td class="n">' + (name === 'Cursor' ? 'no list price' : money(sum(rows, 'usd'))) +
        '</td><td class="n hide-s">' + toks(sum(rows, 'unpriced_tokens')) + '</td><td class="n hide-s">' + pct(sum(rows, 'cache_read'), t) + '</td></tr>';
    }).join('');
  });

  set('models', (el) => {
    el.tBodies[0].innerHTML = [...group('model')].map(([name, rows]) => ({ name, t: sum(rows, 'total'), u: sum(rows, 'usd'), unpriced: sum(rows, 'unpriced_tokens') }))
      .sort((a, b) => b.u - a.u || b.t - a.t).slice(0, 12)
      .map((m) => '<tr><td>' + esc(m.name) + (m.unpriced && !m.u ? '<span class="tag">no price</span>' : '') + '</td><td class="n">' + toks(m.t) + '</td><td class="n">' + money(m.u) + '</td></tr>').join('');
  });

  if ($('days')) {
    // Every day of the window, zero days included, so a quiet day reads as quiet.
    const byDay = new Map([...group('day')].map(([d, rows]) => [d, usd ? sum(rows, 'usd') : sum(rows, 'total')]));
    const start = DAYS ? first : [...byDay.keys()].sort()[0];
    const list = [];
    const last = localDay(NOW());
    if (start) for (let d = new Date(start + 'T12:00:00'); localDay(d) <= last; d = new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1, 12)) list.push(localDay(d));
    DAYLIST = { list, byDay, usd };
    drawDays();
  }
}

// Day bars. A bar narrower than 3 px is noise, so a long window draws one bar per week, or per 4 weeks, instead.
// Buckets are counted back from today, so the last bar always ends today. A 2 px gap sits between bars.
let DAYLIST = null;
function drawDays() {
  const el = $('days');
  if (!el || !DAYLIST || !el.clientWidth) return;
  const { byDay, usd } = DAYLIST;
  let list = DAYLIST.list;
  const step = [1, 7, 28].find((s) => el.clientWidth / Math.ceil(list.length / s) >= 5) || 28;
  // Whole buckets only: earlier quiet days fill the first one, so no bar looks low for holding fewer days.
  const pad = (step - list.length % step) % step;
  if (pad) {
    const lead = [];
    const f = new Date(list[0] + 'T12:00:00');
    for (let i = pad; i > 0; i--) lead.push(localDay(new Date(f.getFullYear(), f.getMonth(), f.getDate() - i, 12)));
    list = lead.concat(list);
  }
  const buckets = [];
  for (let end = list.length; end > 0; end -= step) {
    const days = list.slice(Math.max(0, end - step), end);
    buckets.unshift({ days, v: days.reduce((a, d) => a + (byDay.get(d) || 0), 0) });
  }
  const top = Math.max(...buckets.map((b) => b.v), 1e-9);
  el.style.gap = el.clientWidth / buckets.length >= 5 ? '2px' : '0';
  el.innerHTML = buckets.map((b) => {
    const label = b.days.length > 1 ? b.days[0] + ' to ' + b.days[b.days.length - 1] : b.days[0];
    return '<i class="' + (b.v ? '' : 'zero') + '" title="' + label + ' · ' + (usd ? money(b.v) : toks(b.v)) + '" style="height:' + (b.v ? Math.max(2, 100 * b.v / top) : 1) + '%"></i>';
  }).join('');
  set('unit', (u) => { u.textContent = step === 1 ? '' : 'Each bar is ' + (step === 7 ? 'one week' : 'four weeks') + ', so every bar stays readable.'; });
  $('d0').textContent = list[0] || '';
  $('d1').textContent = list[list.length - 1] || '';
}
window.addEventListener('resize', drawDays);

function meta() {
  const s = INV.sources;
  const parts = Object.entries(s).map(([k, v]) => k + ': ' + (k === 'Cursor' ? (v.imported ? v.rows + ' rows imported' : 'no export imported') : v.files + ' files'));
  const when = INV.scanned_at.replace('T', ' ').slice(0, 16);
  $('meta').textContent = (DEMO ? 'Invented data, generated ' + when + '. ' : 'Scanned ' + when + ' in ' + INV.seconds + 's. ' + parts.join(' · ') + '. ') + 'Prices dated ' + INV.prices.claude.date + '.';
  set('folder', (el) => { el.textContent = INV.data_folder || ''; });
}

// A first run answers from the last 7 days while the full history is still being read.
function partial() {
  const busy = !!INV.partial;
  document.querySelectorAll('.seg button').forEach((b) => {
    b.disabled = busy && b.dataset.days !== '7';
    b.title = b.disabled ? 'Still reading older records' : '';
  });
  if (busy) {
    DAYS = 7;
    document.querySelectorAll('.seg button').forEach((x) => x.setAttribute('aria-pressed', String(x.dataset.days === '7')));
  }
  // Rescan waits for the first full read, so it would only queue a second one.
  set('rescan', (b) => { if (b.textContent === 'Rescan') b.disabled = busy; });
  set('note', (el) => {
    el.hidden = !busy;
    el.textContent = INV.full_error ? 'Could not read the older records (' + INV.full_error + '). The last 7 days are complete.'
      : 'The last 7 days are complete. Still reading older records for 30 days and all time…';
  });
  clearTimeout(POLL);
  if (busy && !INV.full_error) POLL = setTimeout(() => load().catch(() => {}), 1500);
}

async function load() {
  const r = await fetch(DEMO ? DEMO.src : 'api/inventory', { cache: 'no-store' });
  INV = await r.json();
  meta();
  partial();
  render();
}

document.querySelectorAll('.seg button').forEach((b) => b.addEventListener('click', () => {
  DAYS = Number(b.dataset.days);
  document.querySelectorAll('.seg button').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
  render();
}));

set('rescan', (b) => {
  if (DEMO) { b.hidden = true; return; }
  b.addEventListener('click', async () => {
    b.disabled = true; b.textContent = 'Reading…';
    try { await fetch('api/scan', { method: 'POST' }); await load(); } finally { b.disabled = false; b.textContent = 'Rescan'; }
  });
});

load().catch(() => { $('meta').textContent = DEMO ? 'Could not read the demo data.' : 'Could not read the inventory. Is tokens serve still running?'; });
