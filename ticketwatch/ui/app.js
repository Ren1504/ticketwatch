/* TicketWatch UI. Talks to Python through window.pywebview.api (see ticketwatch/api.py).
   All page text from ticket sites is inserted with textContent, never as HTML. */
'use strict';

// ------------------------------------------------------------------ tiny DOM helper
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'style' && typeof v === 'object') for (const [sk, sv] of Object.entries(v)) { if (sk.startsWith('--')) el.style.setProperty(sk, sv); else el.style[sk] = sv; }
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === 'value') el.value = v;
    else if (k === 'checked') el.checked = !!v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}
const svg = (path, size = 20) => {
  const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('width', size); s.setAttribute('height', size);
  s.setAttribute('fill', 'none'); s.setAttribute('stroke', 'currentColor'); s.setAttribute('stroke-width', '2');
  s.setAttribute('stroke-linecap', 'round'); s.setAttribute('stroke-linejoin', 'round'); s.setAttribute('aria-hidden', 'true');
  s.innerHTML = path; // static icon paths only
  return s;
};
const ICON = {
  star: '<path d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z"/>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16z"/>',
  pause: '<path d="M8 5v14M16 5v14"/>',
  play: '<path d="M7 5l12 7-12 7z"/>',
  refresh: '<path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7"/>',
  ext: '<path d="M14 4h6v6M20 4l-9 9M18 14v6H4V6h6"/>',
  back: '<path d="M15 6l-6 6 6 6"/>',
  next: '<path d="M9 6l6 6-6 6"/>',
  x: '<path d="M6 6l12 12M18 6L6 18"/>',
};

// ------------------------------------------------------------------ formatting
const pad = n => String(n).padStart(2, '0');
const ymd = d => `${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}`;
const fromYmd = s => new Date(+s.slice(0, 4), +s.slice(4, 6) - 1, +s.slice(6, 8));
const DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const FULL_MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
function dateLabel(s, short) {
  const d = fromYmd(s), t = new Date(); t.setHours(0, 0, 0, 0);
  const diff = Math.round((d - t) / 864e5);
  if (short && diff === 0) return 'Today';
  if (short && diff === 1) return 'Tomorrow';
  return `${DAYS[d.getDay()]} ${d.getDate()} ${MONTHS[d.getMonth()]}`;
}
function datesSummary(dates) {
  const ds = [...dates].sort();
  if (!ds.length) return 'no dates';
  if (ds.length <= 2) return ds.map(d => dateLabel(d)).join(', ');
  return `${dateLabel(ds[0])} – ${dateLabel(ds[ds.length - 1])} (${ds.length} dates)`;
}
function time12(hhmm) {
  let [hh, mm] = hhmm.split(':').map(Number);
  const ap = hh >= 12 ? 'PM' : 'AM'; hh = hh % 12 || 12;
  return `${hh}:${pad(mm)} ${ap}`;
}
function ago(ts) {
  if (!ts) return 'not checked yet';
  const s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} d ago`;
}
function until(ts) {
  if (!ts) return '';
  const s = ts - Date.now() / 1000;
  if (s <= 30) return 'any moment';
  return s < 3600 ? `in ${Math.ceil(s / 60)} min` : `in ${Math.round(s / 3600)} h`;
}
const initials = t => (t || '?').split(/\s+/).filter(w => /[A-Za-z0-9]/.test(w[0] || '')).slice(0, 2).map(w => w[0].toUpperCase()).join('');
const POSTER_BG = ['#3A1D2A', '#1D2A3A', '#2B2A1A', '#1A2B26', '#2A1A2B', '#1A202B'];
const posterBg = t => POSTER_BG[[...(t || '')].reduce((a, c) => a + c.charCodeAt(0), 0) % POSTER_BG.length];
const AVAIL = { available: 'Seats available', filling: 'Filling fast', almost_full: 'Almost full', sold_out: 'Sold out', unknown: 'Unknown' };

// ------------------------------------------------------------------ state
const S = {
  boot: null, live: { watches: [], status: {}, unread: 0 },
  view: 'home', detailId: null, detailDate: null,
  draft: null, theatres: null, recTheatres: [], theatreQuery: '', movieQuery: '', movieResults: null,
  alerts: [], alertFilter: 'all', recShows: null, recMovies: null, recMoviesError: '',
  busy: {},
};
const api = new Proxy({}, { get: (_, name) => (...args) => window.pywebview.api[name](...args) });

function toast(msg, err) {
  const t = h('div', { class: 'toast' + (err ? ' err' : ''), role: err ? 'alert' : 'status' }, msg);
  document.getElementById('toasts').append(t);
  setTimeout(() => t.remove(), err ? 6000 : 3200);
}
async function call(name, ...args) {
  try {
    const r = await api[name](...args);
    if (r && r.ok === false) { toast(r.error || 'Something went wrong', true); return null; }
    return r;
  } catch (e) { toast(String(e), true); return null; }
}
function confirmBox(title, body, okText = 'Delete') {
  const d = document.getElementById('confirm');
  document.getElementById('confirm-title').textContent = title;
  document.getElementById('confirm-body').textContent = body;
  document.getElementById('confirm-ok').textContent = okText;
  return new Promise(res => { d.onclose = () => res(d.returnValue === 'ok'); d.showModal(); });
}

// ------------------------------------------------------------------ navigation
function go(view, opts = {}) {
  S.view = view;
  Object.assign(S, opts);
  if (view === 'alerts') loadAlerts();
  if (view === 'home') { loadRecShows(); if (!S.recMovies) loadRecMovies(); }
  render();
  const main = document.getElementById('main');
  main.scrollTop = 0;
  main.firstElementChild?.classList.add('enter'); // fade in on page change only, not on every re-render
}
function renderNav() {
  const items = [['home', 'Home'], ['edit', 'New watch'], ['alerts', 'Alerts'], ['settings', 'Notifications']];
  const nav = document.getElementById('nav');
  nav.replaceChildren(...items.map(([v, label]) => h('button', {
    'aria-current': (S.view === v || (v === 'home' && S.view === 'detail')) && !(v === 'edit' && S.draft?.id) ? 'page' : null,
    onclick: () => v === 'edit' ? startDraft() : go(v),
  }, h('span', {}, label), v === 'alerts' && S.live.unread ? h('span', { class: 'badge' }, S.live.unread) : null)));
}
// The watcher's status light is a film reel: a disc with five spool holes and a hub, cut out with even-odd fill.
function reel(state) {
  const NS = 'http://www.w3.org/2000/svg', c = 12;
  const ring = (x, y, r) => `M${x - r} ${y}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0Z`;
  let d = ring(c, c, 11) + ring(c, c, 1.6);
  for (let i = 0; i < 5; i++) {
    const a = (i * 72 - 90) * Math.PI / 180;
    d += ring(+(c + 6 * Math.cos(a)).toFixed(2), +(c + 6 * Math.sin(a)).toFixed(2), 2.7);
  }
  const el = document.createElementNS(NS, 'svg'), path = document.createElementNS(NS, 'path');
  el.setAttribute('viewBox', '0 0 24 24'); el.setAttribute('width', 22); el.setAttribute('height', 22);
  el.setAttribute('class', 'reel ' + state); el.setAttribute('aria-hidden', 'true');
  path.setAttribute('d', d); path.setAttribute('fill-rule', 'evenodd'); path.setAttribute('fill', 'currentColor');
  el.append(path);
  return el;
}
function renderWatcher() {
  const st = S.live.status || {}, paused = S.boot?.settings.paused;
  const state = paused ? 'paused' : (st.state || 'starting');
  const label = { idle: 'Watching', checking: 'Checking now', paused: 'Paused', error: 'Problem', starting: 'Starting' }[state] || 'Watching';
  const sub = state === 'checking' ? st.message : state === 'paused' ? 'No checks until you resume' :
    st.next_cycle ? `Next check ${until(st.next_cycle)}` : (st.message || '');
  document.getElementById('watcher').replaceChildren(
    reel(state),
    h('div', { class: 'txt', title: state === 'error' ? st.message : sub },
      h('span', { class: 'msg' }, label), h('span', { class: 'sub' }, state === 'error' ? st.message : sub)),
    h('button', { class: 'icon-btn', 'aria-label': 'Check now', title: 'Check now', onclick: async () => { await call('check_now'); toast('Checking now…'); } }, svg(ICON.refresh, 16)),
    h('button', { class: 'icon-btn', 'aria-label': paused ? 'Resume watching' : 'Pause watching', title: paused ? 'Resume' : 'Pause', onclick: togglePause }, svg(paused ? ICON.play : ICON.pause, 16)));
}
async function togglePause() {
  const paused = !S.boot.settings.paused;
  if (await call('set_paused', paused)) { S.boot.settings.paused = paused; renderWatcher(); toast(paused ? 'Paused watching' : 'Watching again'); }
}
function render() {
  renderNav(); renderWatcher();
  const main = document.getElementById('main');
  const view = { home: viewHome, edit: viewEdit, detail: viewDetail, alerts: viewAlerts, settings: viewSettings }[S.view]();
  main.replaceChildren(view);
}

// ------------------------------------------------------------------ live updates from Python
window.TW = {
  async onPush() {
    const r = await call('refresh'); if (!r) return;
    const before = S.live.unread;
    S.live = r;
    if (S.view === 'home') { loadRecShows(); render(); }
    else if (S.view === 'detail') { await loadDetail(); render(); }
    else if (S.view === 'alerts' && r.unread !== before) { await loadAlerts(); }
    else { renderNav(); renderWatcher(); }
  },
};
setInterval(() => { if (S.boot) renderWatcher(); }, 20000);

// ------------------------------------------------------------------ HOME
function viewHome() {
  const ws = S.live.watches;
  const active = ws.filter(w => w.active !== false).length;
  return h('div', { class: 'view' },
    h('div', { class: 'head' },
      h('div', {}, h('span', { class: 'kicker' }, ws.length ? `${active} active · ${S.boot.settings.city.name}` : 'Nothing watched yet'),
        h('h1', {}, 'Your watches')),
      h('button', { class: 'btn primary', onclick: () => startDraft() }, 'New watch')),
    S.live.browser_error ? h('div', { class: 'banner', role: 'alert' }, S.live.browser_error) : null,
    ws.length ? h('div', { class: 'grid g-watch' }, ws.map(watchCard)) :
      h('div', { class: 'empty' },
        h('h2', {}, 'Watch a movie for tickets'),
        h('span', { class: 'muted' }, 'Pick a movie, your city and dates. TicketWatch checks BookMyShow and District every few minutes and alerts you when booking opens, a theatre is added, a theatre opens another screen, or a new show appears.'),
        h('button', { class: 'btn primary', onclick: () => startDraft() }, 'Create your first watch')),
    recShowsSection(), recMoviesSection());
}
function posterEl(movie, cls = 'poster') {
  const el = h('div', { class: cls, style: { backgroundColor: posterBg(movie.title) }, 'aria-hidden': 'true' });
  if (movie.poster) el.style.backgroundImage = `url("${movie.poster.replace(/"/g, '%22')}")`;
  else el.append(initials(movie.title));
  return el;
}
// A watch is printed as a paper cinema ticket: details on the left, a tear-off stub with the status on the right.
const serial = id => String(parseInt(String(id || '0').slice(0, 6), 16) % 1e6 || 0).padStart(6, '0');
// A printed barcode for the stub: bar widths come from the ticket number, so each ticket's is its own and stable.
function barcode(no, width = 92, height = 26) {
  const NS = 'http://www.w3.org/2000/svg';
  const el = document.createElementNS(NS, 'svg');
  el.setAttribute('class', 'barcode'); el.setAttribute('width', width); el.setAttribute('height', height);
  el.setAttribute('viewBox', `0 0 ${width} ${height}`); el.setAttribute('aria-hidden', 'true');
  let seed = [...String(no)].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7);
  const rnd = () => (seed = (seed * 1103515245 + 12345) >>> 0) / 4294967296;
  for (let x = 2; x < width - 3;) {
    const w = 1 + Math.floor(rnd() * 3);
    const r = document.createElementNS(NS, 'rect');
    r.setAttribute('x', x); r.setAttribute('y', 0); r.setAttribute('width', w); r.setAttribute('height', height); r.setAttribute('fill', 'currentColor');
    el.append(r);
    x += w + 1 + Math.floor(rnd() * 2.4);
  }
  return el;
}
function ticketStub(sm, no) {
  const edge = [barcode(no), h('span', { class: 'no' }, no), h('span', { class: 'vert', 'aria-hidden': 'true' }, 'Admit one')];
  if (sm.tone === 'open') return h('div', { class: 't-stub' }, h('span', { class: 'stamp' }, 'Open'), h('span', { class: 'big' }, sm.count ?? ''), h('span', { class: 'word' }, sm.count === 1 ? 'Theatre' : 'Theatres'), edge);
  const word = (sm.label || '').split(' · ')[0];
  // [line above, big word, line below]
  const [top, big, bottom] = { 'Not open yet': ['Booking', 'Not open', 'yet'], 'Waiting for first check': ['First check', 'Soon', ''],
    Paused: ['Watch', 'Paused', ''], Finished: ['Dates', 'Over', ''], 'Blocked, retrying': ['Site', 'Blocked', 'retrying'], 'Check failed': ['Check', 'Failed', ''] }[word] || ['Status', word, ''];
  return h('div', { class: 't-stub ' + (sm.tone === 'warn' ? 'warn' : 'muted') },
    h('span', { class: 'word' }, top), h('span', { class: 'big' }, big), bottom ? h('span', { class: 'word' }, bottom) : null, edge);
}
// "17, 18 DEC" or "28 DEC – 3 JAN (5)": short enough for a ticket field.
function ticketDates(dates) {
  const ds = [...dates].sort().map(fromYmd);
  if (!ds.length) return '—';
  const sameMonth = ds.every(d => d.getMonth() === ds[0].getMonth());
  if (ds.length <= 3 && sameMonth) return `${ds.map(d => d.getDate()).join(', ')} ${MONTHS[ds[0].getMonth()]}`;
  const f = d => `${d.getDate()} ${MONTHS[d.getMonth()]}`;
  return `${f(ds[0])} – ${f(ds[ds.length - 1])} (${ds.length})`;
}
function watchCard(w, i = 0) {
  const sm = w.summary || {};
  const filters = [...(w.formats || []), ...(w.languages || []), ...(w.times || [])];
  const paused = w.active === false, no = serial(w.id);
  // tossed on the table: alternate left and right, 3.5-5.1 degrees
  const tilt = (i % 2 ? 1 : -1) * (3.5 + (parseInt(no, 10) % 5) * 0.4);
  const field = (label, value) => h('div', { class: 't-field' }, h('span', {}, label), h('b', { title: value }, value));
  return h('article', { class: 'watch' },
    h('div', { class: 'ticket paper' + (paused ? ' paused' : ''), style: { '--tilt': `${tilt}deg` } },
      h('div', { class: 't-main' },
        posterEl(w.movie),
        h('div', { class: 't-body' },
          h('div', { class: 't-top' }, h('span', {}, 'Admit one'), h('span', { class: 'serial' }, `No. ${no}`)),
          h('button', { class: 't-title', onclick: () => openDetail(w.id) }, w.movie.title),
          h('div', { class: 't-fields' },
            field('City', w.city.name),
            field(w.dates.length === 1 ? 'Date' : 'Dates', ticketDates(w.dates)),
            field('Theatre', w.theatre_mode === 'selected' ? `${w.theatres.length} selected` : 'Any'),
            field('Shows', filters.length ? filters.join(', ') : 'All')),
          sm.problem ? h('span', { class: 't-warn' }, sm.problem) : null,
          h('div', { class: 't-foot' },
            (w.sites || []).map(s => h('span', { class: 'site' }, s === 'bms' ? 'BookMyShow' : 'District')),
            h('span', { class: 'grow', title: sm.last_checked ? `Checked ${ago(sm.last_checked)}` : '' }, sm.last_checked ? `Checked ${ago(sm.last_checked)}` : ''),
            h('button', { class: 'icon-btn', 'aria-label': `Edit ${w.movie.title}`, title: 'Edit', onclick: () => startDraft(w) }, svg(ICON.edit, 17)),
            h('button', { class: 'icon-btn', 'aria-label': paused ? `Resume ${w.movie.title}` : `Pause ${w.movie.title}`, title: paused ? 'Resume' : 'Pause', onclick: () => setActive(w, paused) }, svg(paused ? ICON.play : ICON.pause, 17)),
            h('button', { class: 'icon-btn', 'aria-label': `Delete ${w.movie.title}`, title: 'Delete', onclick: () => deleteWatch(w) }, svg(ICON.trash, 17))))),
      ticketStub(sm, no)));
}
async function setActive(w, active) {
  if (await call('set_watch_active', w.id, active)) { toast(active ? 'Watching again' : 'Paused this watch'); TW.onPush(); }
}
async function deleteWatch(w) {
  if (!await confirmBox(`Delete the watch for ${w.movie.title}?`, 'Its alert history stays. You can create the watch again any time.')) return;
  if (await call('delete_watch', w.id)) { toast('Watch deleted'); if (S.view === 'detail') go('home'); else TW.onPush(); }
}
async function loadRecShows() {
  const r = await call('recommended_shows');
  if (r) { S.recShows = r.shows; if (S.view === 'home') { const sec = document.getElementById('rec-shows'); if (sec) sec.replaceWith(recShowsSection()); } }
}
function recShowsSection() {
  const shows = S.recShows || [];
  if (!shows.length) return h('div', { id: 'rec-shows' });
  return h('section', { id: 'rec-shows', class: 'stack' },
    h('div', { class: 'sec-head' }, h('h2', {}, 'Recommended shows'), h('span', { class: 'muted small' }, 'Premium screens, your favourite theatres, evening shows and seats left')),
    h('div', { class: 'grid g-shows' }, shows.map(s => h('button', { class: 'show-card paper', title: `Open ${s.site}`, onclick: () => call('open_url', s.url) },
      h('span', { class: 'time' }, time12(s.start.slice(11, 16)).slice(0, -3), h('small', {}, time12(s.start.slice(11, 16)).slice(-2))),
      h('span', { class: 'th-name' }, s.theatre),
      h('span', { class: 'meta' }, [s.movie, dateLabel(s.date, true), s.format, s.site].filter(Boolean).join(' · ')),
      h('span', { class: 'why' }, s.why + (s.price ? ` · from ₹${Math.round(s.price)}` : ''))))));
}
async function loadRecMovies(force) {
  if (S.busy.movies && !force) return;
  S.busy.movies = true; S.recMoviesError = '';
  const r = await api.recommended_movies(S.boot.settings.city).catch(e => ({ ok: false, error: String(e) }));
  S.busy.movies = false;
  if (r.ok) S.recMovies = r.movies; else { S.recMovies = []; S.recMoviesError = r.error; }
  const sec = document.getElementById('rec-movies'); if (sec) sec.replaceWith(recMoviesSection());
}
function recMoviesSection() {
  let body;
  if (S.busy.movies || S.recMovies === null) body = h('div', { class: 'grid g-movies' }, Array.from({ length: 6 }, () => h('div', { class: 'skeleton', style: { aspectRatio: '2 / 3' } })));
  else if (S.recMoviesError) body = h('div', { class: 'row' }, h('span', { class: 'muted' }, `Couldn't load movies: ${S.recMoviesError}`), h('button', { class: 'btn small', onclick: () => loadRecMovies(true) }, 'Try again'));
  else if (!S.recMovies.length) body = h('span', { class: 'muted' }, 'No suggestions right now.');
  else body = h('div', { class: 'grid g-movies' }, S.recMovies.map(movieCard));
  return h('section', { id: 'rec-movies', class: 'stack' },
    h('div', { class: 'sec-head' }, h('h2', {}, 'Movies to watch for'),
      h('span', { class: 'muted small' }, `Upcoming and now showing in ${S.boot.settings.city.name} on BookMyShow`)),
    body);
}
function movieCard(m) {
  const art = h('div', { class: 'art' + (m.poster ? ' has-img' : ''), style: { backgroundColor: posterBg(m.title) } },
    h('span', { class: 'flag' + (m.status === 'upcoming' ? '' : ' now') }, m.status === 'upcoming' ? 'Upcoming' : 'Now showing'), h('span', { class: 't' }, m.title));
  if (m.poster) art.style.backgroundImage = `url("${m.poster.replace(/"/g, '%22')}")`;
  return h('div', { class: 'movie' }, art,
    h('span', { class: 'name' }, m.title),
    h('span', { class: 'muted small' }, [m.language, m.genre, m.likes].filter(Boolean).join(' · ')),
    h('button', { class: 'btn small', onclick: () => startDraft(null, m) }, 'Watch for tickets'));
}

// ------------------------------------------------------------------ WATCH EDITOR
function upcomingDates(n = 21) {
  const out = [], d = new Date();
  for (let i = 0; i < n; i++) { out.push(ymd(d)); d.setDate(d.getDate() + 1); }
  return out;
}
function startDraft(w, movie) {
  S.draft = w ? JSON.parse(JSON.stringify({
    id: w.id, movie: w.movie, city: w.city, dates: w.dates, sites: w.sites, theatre_mode: w.theatre_mode,
    theatres: w.theatres, formats: w.formats, languages: w.languages, times: w.times, preset: w.preset || '',
  })) : {
    movie: movie || null, city: S.boot.settings.city, dates: [], sites: ['bms', 'district'], theatre_mode: 'any',
    theatres: [], formats: [], languages: [], times: [], preset: '',
  };
  S.calMonth = null; S.movieQuery = ''; S.movieResults = null; S.theatreQuery = ''; S.previewMsg = '';
  go('edit');
  loadTheatres();
}
async function loadTheatres() {
  const r = await call('theatres', S.draft.city);
  if (r) { S.theatres = r.theatres; S.recTheatres = r.recommended; if (S.view === 'edit') rerenderTheatres(); }
}
let searchTimer = null;
function onMovieSearch(e) {
  S.movieQuery = e.target.value;
  clearTimeout(searchTimer);
  if (!S.movieQuery.trim()) { S.movieResults = null; rerenderResults(); return; }
  searchTimer = setTimeout(async () => {
    S.busy.search = true; rerenderResults();
    const q = S.movieQuery;
    const r = await call('search_movies', q, S.draft.city);
    S.busy.search = false;
    if (q !== S.movieQuery) return;
    S.movieResults = r ? r.movies : [];
    rerenderResults();
  }, 450);
}
function rerenderResults() { const el = document.getElementById('results'); if (el) el.replaceWith(resultsEl()); }
function resultsEl() {
  if (S.busy.search) return h('div', { id: 'results', class: 'loading' }, h('div', { class: 'spinner' }), 'Searching BookMyShow… (the first search in a city takes a few seconds)');
  if (S.movieResults === null) return h('div', { id: 'results' });
  if (!S.movieResults.length) return h('div', { id: 'results', class: 'muted' }, 'No movies match. Try another spelling, or paste the movie’s BookMyShow link.');
  return h('div', { id: 'results', class: 'results' }, S.movieResults.map(m => h('button', { class: 'result', onclick: () => pickMovie(m) },
    h('div', { class: 'thumb', style: m.poster ? { backgroundImage: `url("${m.poster.replace(/"/g, '%22')}")` } : {} }),
    h('div', { class: 'stack', style: { gap: '2px' } }, h('b', {}, m.title),
      h('span', { class: 'muted small' }, [m.status === 'upcoming' ? 'Upcoming' : m.status === 'now' ? 'Now showing' : '', m.language].filter(Boolean).join(' · '))))));
}
function pickMovie(m) { S.draft.movie = m; S.movieResults = null; S.movieQuery = ''; render(); }
function toggleIn(list, v) { const i = list.indexOf(v); if (i >= 0) list.splice(i, 1); else list.push(v); }
function chips(label, options, selected, onToggle, labelFn = x => x) {
  return h('div', { class: 'chips', role: 'group', 'aria-label': label },
    h('span', { class: 'lbl' }, label),
    options.map(o => h('button', { class: 'chip', 'aria-pressed': selected.includes(o) ? 'true' : 'false', onclick: () => { onToggle(o); render(); } }, labelFn(o))));
}
const PRESETS = [
  { id: 'fdfs', name: 'First day, first show', d: 'One date, any theatre. Alerts the moment booking opens.' },
  { id: 'premium', name: 'Premium formats only', d: 'IMAX, 4DX, ScreenX, PXL and laser screens anywhere in the city.' },
  { id: 'favs', name: 'My favourite theatres', d: 'Only your starred theatres, every format.' },
  { id: 'weekend', name: 'Weekend evenings', d: 'The coming Saturday and Sunday, shows after 4 PM.' },
];
function applyPreset(id) {
  const d = S.draft;
  d.preset = id;
  if (id === 'fdfs') { d.dates = [d.dates.slice().sort()[0] || ymd(new Date())]; d.theatre_mode = 'any'; d.formats = []; d.times = []; }
  if (id === 'premium') { d.theatre_mode = 'any'; d.formats = ['IMAX', '4DX', 'ScreenX', 'PXL', 'Laser']; }
  if (id === 'favs') {
    const favs = (S.theatres || []).filter(t => t.favourite).map(t => t.name);
    if (!favs.length) { toast('Star some theatres below first, then pick this preset.'); d.preset = ''; }
    else { d.theatre_mode = 'selected'; d.theatres = favs; d.formats = []; }
  }
  if (id === 'weekend') {
    const ds = upcomingDates(9).filter(x => [0, 6].includes(fromYmd(x).getDay())).slice(0, 2);
    d.dates = ds; d.times = ['Evening', 'Late night'];
  }
  render();
}
function viewEdit() {
  const d = S.draft, B = S.boot;
  const movieStep = h('section', { class: 'card step' },
    h('h2', {}, h('span', { class: 'n' }, '01'), 'Movie, city and dates'),
    d.movie ? h('div', { class: 'picked' },
      h('div', { class: 'thumb', style: d.movie.poster ? { backgroundImage: `url("${d.movie.poster.replace(/"/g, '%22')}")` } : { backgroundColor: posterBg(d.movie.title) } }),
      h('div', { class: 'stack', style: { gap: '2px', flex: 1 } }, h('b', { style: { fontSize: '16px' } }, d.movie.title),
        h('span', { class: 'muted small' }, [d.movie.status === 'upcoming' ? 'Upcoming' : d.movie.status === 'now' ? 'Now showing' : '', d.movie.language, d.movie.bms?.code].filter(Boolean).join(' · '))),
      h('button', { class: 'btn small', onclick: () => { d.movie = null; render(); setTimeout(() => document.getElementById('movie-q')?.focus(), 0); } }, 'Change')) :
      h('div', { class: 'search-wrap' },
        h('label', { class: 'field', for: 'movie-q' }, 'Search for a movie, or paste its BookMyShow link'),
        h('input', { id: 'movie-q', class: 'input', type: 'search', autocomplete: 'off', placeholder: 'e.g. Avengers', value: S.movieQuery, oninput: onMovieSearch }),
        resultsEl()),
    h('div', { class: 'when' },
      datePicker(),
      h('div', { class: 'when-side' },
        h('label', { class: 'field' }, 'City',
          h('select', { onchange: e => { d.city = B.cities.find(c => c.bms === e.target.value); S.theatres = null; d.theatres = []; loadTheatres(); render(); } },
            B.cities.map(c => h('option', { value: c.bms, selected: c.bms === d.city.bms ? true : null }, c.name)))),
        h('div', { class: 'stack', style: { gap: '8px' } }, h('span', { class: 'field' }, 'Sites'),
          h('div', { class: 'chips' }, ['bms', 'district'].map(v => h('button', { class: 'chip', 'aria-pressed': d.sites.includes(v) ? 'true' : 'false', onclick: () => { toggleIn(d.sites, v); render(); } }, v === 'bms' ? 'BookMyShow' : 'District')))),
        pickedDates())));

  const presets = h('section', { class: 'step' },
    h('div', { class: 'spread' }, h('h2', {}, h('span', { class: 'n' }, '02'), 'Recommended presets'),
      h('span', { class: 'muted small' }, 'One click sets dates, theatres and filters. You can still change them.')),
    h('div', { class: 'grid g-presets' }, PRESETS.map(p => h('button', { class: 'preset', 'aria-pressed': d.preset === p.id ? 'true' : 'false', onclick: () => applyPreset(p.id) },
      h('b', {}, p.name), h('span', { class: 'd' }, p.d)))));

  const filters = h('section', { class: 'card step' },
    h('h2', {}, h('span', { class: 'n' }, '04'), 'Filters'),
    chips('Format', B.formats, d.formats, v => { toggleIn(d.formats, v); d.preset = ''; }),
    chips('Language', B.languages, d.languages, v => toggleIn(d.languages, v)),
    chips('Show time', B.times, d.times, v => { toggleIn(d.times, v); d.preset = ''; }),
    h('span', { class: 'hint' }, 'Nothing selected means everything counts. Filters apply to all alerts for this watch.'));

  const m = B.settings.matrix;
  const kinds = Object.entries(B.kinds).map(([k, label]) => {
    const on = Object.entries(m[k] || {}).filter(([c, v]) => v && B.channels[c]).map(([c]) => B.channels[c]);
    return h('li', {}, h('b', {}, label), ': ', on.length ? on.join(', ') : 'off');
  });
  const alertsStep = h('section', { class: 'card step' },
    h('div', { class: 'spread' }, h('h2', {}, h('span', { class: 'n' }, '05'), 'How you’ll be told'),
      h('button', { class: 'btn ghost small', onclick: () => go('settings') }, 'Change in Notifications')),
    h('ul', { class: 'muted', style: { margin: 0, paddingLeft: '18px', lineHeight: 1.9 } }, kinds));

  const selCount = d.theatres.length;
  const summary = `${d.movie ? d.movie.title : 'No movie yet'} · ${d.city.name} · ${datesSummary(d.dates)} · ${d.theatre_mode === 'any' ? 'any theatre' : selCount + ' theatres'} · ${d.sites.map(s => s === 'bms' ? 'BookMyShow' : 'District').join(' + ') || 'no site'}`;
  return h('div', { class: 'view' },
    h('div', { class: 'head' }, h('div', {}, h('span', { class: 'kicker' }, d.id ? 'Change what this watch looks for' : 'Five steps, about a minute'), h('h1', {}, d.id ? 'Edit watch' : 'New watch'),
      h('span', { class: 'muted' }, 'Pick a movie, where and when. TicketWatch alerts you the moment something opens.'))),
    movieStep, presets, theatreStep(), filters, alertsStep,
    h('div', { class: 'savebar' }, h('span', { class: 'muted' }, summary),
      h('div', { class: 'row' }, h('button', { class: 'btn ghost', onclick: () => go(d.id ? 'detail' : 'home', d.id ? { detailId: d.id } : {}) }, 'Cancel'),
        h('button', { class: 'btn primary', onclick: saveDraft, disabled: S.busy.save ? true : null }, d.id ? 'Save changes' : 'Start watching'))));
}
// Inline month calendar: tap days to toggle them. Past days are disabled; up to 6 months ahead.
function datePicker() {
  const d = S.draft, today = new Date(); today.setHours(0, 0, 0, 0);
  if (!S.calMonth) {
    const first = d.dates.slice().sort()[0], base = first ? fromYmd(first) : today;
    S.calMonth = new Date(base.getFullYear(), base.getMonth(), 1);
  }
  const m = S.calMonth, y = m.getFullYear(), mo = m.getMonth();
  const minM = new Date(today.getFullYear(), today.getMonth(), 1), maxM = new Date(today.getFullYear(), today.getMonth() + 6, 1);
  const move = n => { S.calMonth = new Date(y, mo + n, 1); rerenderDates(); };
  const lead = (new Date(y, mo, 1).getDay() + 6) % 7, nDays = new Date(y, mo + 1, 0).getDate();
  const cells = Array.from({ length: lead }, () => h('span', {}));
  for (let i = 1; i <= nDays; i++) {
    const day = new Date(y, mo, i), key = ymd(day), on = d.dates.includes(key);
    cells.push(h('button', {
      class: 'day' + (+day === +today ? ' today' : '') + ([0, 6].includes(day.getDay()) ? ' weekend' : ''),
      disabled: day < today ? true : null, 'aria-pressed': on ? 'true' : 'false',
      'aria-label': `${DAYS[day.getDay()]} ${i} ${FULL_MONTHS[mo]}${+day === +today ? ' (today)' : ''}`,
      onclick: () => { toggleIn(d.dates, key); d.preset = ''; rerenderDates(); },
    }, i));
  }
  return h('div', { id: 'date-picker', class: 'cal' },
    h('div', { class: 'cal-head' },
      h('button', { class: 'icon-btn', 'aria-label': 'Previous month', disabled: m <= minM ? true : null, onclick: () => move(-1) }, svg(ICON.back, 18)),
      h('b', { 'aria-live': 'polite' }, `${FULL_MONTHS[mo]} ${y}`),
      h('button', { class: 'icon-btn', 'aria-label': 'Next month', disabled: m >= maxM ? true : null, onclick: () => move(1) }, svg(ICON.next, 18))),
    h('div', { class: 'cal-grid', role: 'group', 'aria-label': 'Dates to watch' },
      ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su'].map(x => h('span', { class: 'cal-dow', 'aria-hidden': 'true' }, x)), cells),
    h('div', { class: 'cal-foot' },
      h('button', { class: 'btn ghost small', onclick: () => { S.calMonth = minM; rerenderDates(); } }, 'Today'),
      d.dates.length ? h('button', { class: 'btn ghost small', onclick: () => { d.dates = []; d.preset = ''; rerenderDates(); } }, 'Clear') : null));
}
function pickedDates() {
  const d = S.draft, ds = d.dates.slice().sort();
  return h('div', { id: 'picked-dates', class: 'stack', style: { gap: '8px' } },
    h('span', { class: 'field' }, ds.length ? `Watching ${ds.length} date${ds.length === 1 ? '' : 's'}` : 'Dates'),
    ds.length ? h('div', { class: 'picked-dates' }, ds.map(x => h('span', { class: 'dchip' }, dateLabel(x, true),
      h('button', { 'aria-label': `Remove ${dateLabel(x)}`, onclick: () => { toggleIn(d.dates, x); d.preset = ''; rerenderDates(); } }, svg(ICON.x, 14))))) :
      h('span', { class: 'hint' }, 'Tap days in the calendar. Pick the release date to hear the moment booking opens.'));
}
function rerenderDates() {
  document.getElementById('date-picker')?.replaceWith(datePicker());
  document.getElementById('picked-dates')?.replaceWith(pickedDates());
  renderSavebar();
  if (S.theatres !== null) rerenderTheatres(); // the preview button names the first date
}
function theatreStep() {
  const d = S.draft;
  return h('section', { id: 'theatre-step', class: 'card step' },
    h('div', { class: 'spread', style: { alignItems: 'center' } },
      h('h2', {}, h('span', { class: 'n' }, '03'), 'Theatres'),
      h('div', { class: 'seg', role: 'group', 'aria-label': 'Which theatres' },
        h('button', { 'aria-pressed': d.theatre_mode === 'any' ? 'true' : 'false', onclick: () => { d.theatre_mode = 'any'; d.preset = ''; render(); } }, 'Any theatre'),
        h('button', { 'aria-pressed': d.theatre_mode === 'selected' ? 'true' : 'false', onclick: () => { d.theatre_mode = 'selected'; d.preset = ''; render(); } }, `Only selected (${d.theatres.length})`))),
    theatreBody());
}
function rerenderTheatres() { const el = document.getElementById('theatre-step'); if (el) el.replaceWith(theatreStep()); }
function theatreBody() {
  const d = S.draft;
  if (S.theatres === null) return h('div', { class: 'loading' }, h('div', { class: 'spinner' }), 'Loading theatres…');
  const q = S.theatreQuery.trim().toLowerCase();
  const isSel = name => d.theatres.includes(name);
  const toggle = name => { toggleIn(d.theatres, name); if (d.theatres.length) d.theatre_mode = 'selected'; d.preset = ''; rerenderTheatres(); renderSavebar(); };
  const star = async t => { const r = await call('toggle_favourite', d.city, t.name); if (r) { t.favourite = r.favourite; loadTheatres(); } };
  const rows = S.theatres.filter(t => !q || t.name.toLowerCase().includes(q) || (t.area || '').toLowerCase().includes(q));
  const previewDate = d.dates.slice().sort()[0];
  return h('div', { class: 'stack', style: { gap: '16px' } },
    S.recTheatres.length ? h('div', { class: 'stack', style: { gap: '10px' } },
      h('span', { class: 'section-title' }, 'Recommended for you'),
      h('div', { class: 'grid g-rec' }, S.recTheatres.map(t => h('div', { class: 'rec' },
        h('div', { class: 'info' }, h('span', { class: 'nm', title: t.name }, t.name), h('span', { class: 'why' }, t.why)),
        h('button', { class: isSel(t.name) ? 'btn small primary' : 'btn small', 'aria-pressed': isSel(t.name) ? 'true' : 'false', onclick: () => toggle(t.name) }, isSel(t.name) ? 'Added' : 'Add'))))) : null,
    h('div', { class: 'row', style: { alignItems: 'flex-end' } },
      h('label', { class: 'field', style: { flex: '1 1 280px' } }, `Search theatres in ${d.city.name}`,
        h('input', { type: 'search', placeholder: 'Name or area, e.g. Velachery', value: S.theatreQuery, oninput: e => { S.theatreQuery = e.target.value; const pos = e.target.selectionStart; rerenderTheatres(); const i = document.querySelector('#theatre-step input[type=search]'); i.focus(); i.setSelectionRange(pos, pos); } })),
      d.movie && previewDate ? h('button', { class: 'btn', disabled: S.busy.preview ? true : null, onclick: preview },
        S.busy.preview ? h('div', { class: 'spinner' }) : svg(ICON.refresh, 16), `Load theatres showing ${dateLabel(previewDate, true)}`) : null),
    S.previewMsg ? h('span', { class: 'hint' }, S.previewMsg) : null,
    rows.length ? h('div', { class: 'tlist' }, rows.map(t => h('div', { class: 'trow' + (isSel(t.name) ? ' on' : '') },
      h('label', {}, h('input', { type: 'checkbox', checked: isSel(t.name), onchange: () => toggle(t.name) }),
        h('span', { class: 'nm' }, h('span', { style: { fontWeight: 500 } }, t.name),
          h('span', { class: 'muted small' }, [t.area, t.distance_km != null ? `${t.distance_km} km` : '', t.sites.join(' + ')].filter(Boolean).join(' · ')))),
      h('div', { class: 'tags' }, t.tags.map(x => h('span', { class: 'tag' }, x))),
      h('button', { class: 'star', 'aria-pressed': t.favourite ? 'true' : 'false', 'aria-label': (t.favourite ? 'Unstar ' : 'Star ') + t.name, title: t.favourite ? 'Favourite' : 'Add to favourites', onclick: () => star(t) }, svg(ICON.star))))) :
      h('div', { class: 'muted', style: { padding: '8px 0' } }, S.theatres.length ? `No theatre matches “${S.theatreQuery}”.` :
        'No theatres known for this city yet. Pick a movie and date, then “Load theatres”, or keep “Any theatre”: the list fills up as TicketWatch checks.'),
    h('span', { class: 'hint' }, 'Starred theatres are recommended first and used by the “My favourite theatres” preset. Names are matched across BookMyShow and District.'));
}
function renderSavebar() { const el = document.querySelector('.savebar'); if (el && S.view === 'edit') { const fresh = viewEdit().querySelector('.savebar'); el.replaceWith(fresh); } }
async function preview() {
  const d = S.draft, date = d.dates.slice().sort()[0];
  S.busy.preview = true; S.previewMsg = 'Opening BookMyShow… this takes about 15 seconds.'; rerenderTheatres();
  const r = await call('preview', d.movie, d.city, date);
  S.busy.preview = false;
  if (r) {
    S.theatres = r.theatres; S.recTheatres = r.recommended;
    S.previewMsg = r.status === 'open' ? `${r.count} theatres are showing it on ${dateLabel(date)}.` :
      `Booking isn’t open for ${dateLabel(date)} yet. The list shows theatres seen before; “Any theatre” is safest.`;
  } else S.previewMsg = '';
  rerenderTheatres();
}
async function saveDraft() {
  S.busy.save = true;
  const r = await call('save_watch', S.draft);
  S.busy.save = false;
  if (!r) { render(); return; }
  toast(S.draft.id ? 'Watch updated. Checking now…' : 'Watching! The first check starts now.');
  const id = r.watch.id; S.draft = null;
  const live = await call('refresh'); if (live) S.live = live;
  openDetail(id);
}

// ------------------------------------------------------------------ DETAIL
async function openDetail(id) { S.detailId = id; S.detail = null; go('detail'); await loadDetail(); render(); }
async function loadDetail() {
  const r = await call('watch_detail', S.detailId);
  if (!r) { go('home'); return; }
  S.detail = r;
  if (!S.detailDate || !r.dates.some(x => x.date === S.detailDate)) {
    const firstOpen = r.dates.find(x => x.sites.some(s => s.status === 'open'));
    S.detailDate = (firstOpen || r.dates[0])?.date;
  }
}
function viewDetail() {
  if (!S.detail) return h('div', { class: 'view' }, h('div', { class: 'loading' }, h('div', { class: 'spinner' }), 'Loading…'));
  const w = S.detail.watch, sm = w.summary;
  const day = S.detail.dates.find(x => x.date === S.detailDate) || S.detail.dates[0];
  return h('div', { class: 'view' },
    h('button', { class: 'btn ghost small', style: { alignSelf: 'flex-start' }, onclick: () => go('home') }, svg(ICON.back, 16), 'All watches'),
    h('div', { class: 'row', style: { alignItems: 'flex-start', gap: '20px' } },
      posterEl(w.movie, 'poster lg'),
      h('div', { class: 'stack', style: { flex: 1, gap: '8px' } },
        h('span', { class: 'kicker' }, `Admit one · No. ${serial(w.id)}`),
        h('div', { class: 'row' }, h('h1', {}, w.movie.title), h('span', { class: 'pill ' + sm.tone }, sm.label)),
        h('span', { class: 'muted' }, `${w.city.name} · ${datesSummary(w.dates)} · ${w.theatre_mode === 'any' ? 'any theatre' : w.theatres.length + ' selected theatres'}`),
        [...w.formats, ...w.languages, ...w.times].length ? h('span', { class: 'muted' }, 'Filters: ' + [...w.formats, ...w.languages, ...w.times].join(', ')) : null,
        h('div', { class: 'row', style: { marginTop: '6px' } },
          h('button', { class: 'btn small', onclick: async () => { await call('check_now'); toast('Checking now…'); } }, svg(ICON.refresh, 16), 'Check now'),
          h('button', { class: 'btn small', onclick: () => startDraft(w) }, svg(ICON.edit, 16), 'Edit'),
          h('button', { class: 'btn small', onclick: () => setActive(w, w.active === false) }, svg(w.active === false ? ICON.play : ICON.pause, 16), w.active === false ? 'Resume' : 'Pause'),
          h('button', { class: 'btn small danger', onclick: () => deleteWatch(w) }, svg(ICON.trash, 16), 'Delete')))),
    h('div', { class: 'tabs', role: 'tablist' }, S.detail.dates.map(x => {
      const open = x.sites.some(s => s.status === 'open');
      return h('button', { role: 'tab', 'aria-selected': x.date === day.date ? 'true' : 'false', onclick: () => { S.detailDate = x.date; render(); } },
        dateLabel(x.date, true), open ? h('span', { class: 'dot idle', style: { display: 'inline-block', marginLeft: '8px' }, title: 'Booking open' }) : null);
    })),
    h('div', { class: 'legend' }, ['available', 'filling', 'almost_full', 'sold_out'].map(a =>
      h('span', {}, h('i', { style: { background: { available: 'var(--ok)', filling: 'var(--fill)', almost_full: 'var(--full)', sold_out: 'var(--gone)' }[a] } }), AVAIL[a]))),
    day.sites.map(siteBlock));
}
function siteBlock(s) {
  const statusText = { open: `Open · ${s.theatres.length} theatre${s.theatres.length === 1 ? '' : 's'}`, not_open: 'Not open yet', blocked: 'Blocked, retrying', error: 'Check failed', not_listed: 'Not listed yet', pending: 'Waiting for first check' }[s.status] || s.status;
  return h('section', { class: 'stack' },
    h('div', { class: 'spread', style: { alignItems: 'center' } },
      h('div', { class: 'row' }, h('h2', {}, s.site_name), h('span', { class: 'pill ' + (s.status === 'open' ? 'open' : ['blocked', 'error'].includes(s.status) ? 'warn' : '') }, statusText),
        h('span', { class: 'muted small' }, s.checked ? `checked ${ago(s.checked)}` : '')),
      s.url ? h('button', { class: 'btn small', onclick: () => call('open_url', s.url) }, `Open ${s.site_name}`, svg(ICON.ext, 14)) : null),
    s.message ? h('span', { class: 'small', style: { color: 'var(--warn)' } }, s.message) : null,
    s.theatres.length ? h('div', { class: 'stack', style: { gap: '10px' } }, s.theatres.map(t => h('div', { class: 'th' },
      h('div', { class: 'spread' }, h('span', { class: 'tn' }, t.favourite ? '★ ' : '', t.name), t.distance_km != null ? h('span', { class: 'muted small' }, `${t.distance_km} km away`) : null),
      h('div', { class: 'shows' }, t.shows.map(x => h('div', { class: 'sp ' + x.availability, title: AVAIL[x.availability] },
        h('b', {}, time12(x.time)), h('span', {}, x.screen || x.format || ''), x.price ? h('span', {}, `from ₹${Math.round(x.price)}`) : null)))))) :
      s.status === 'open' ? h('span', { class: 'muted' }, 'No shows match this watch’s theatres and filters yet.') : null);
}

// ------------------------------------------------------------------ ALERTS
async function loadAlerts() {
  const r = await call('alerts');
  if (r) { S.alerts = r.alerts; if (S.view === 'alerts') render(); }
  if (S.live.unread) { await call('mark_read'); S.live.unread = 0; renderNav(); }
}
function viewAlerts() {
  const kinds = S.boot.kinds;
  const list = S.alerts.filter(a => S.alertFilter === 'all' || a.kind === S.alertFilter);
  return h('div', { class: 'view' },
    h('div', { class: 'head' }, h('div', {}, h('span', { class: 'kicker' }, 'Newest first'), h('h1', {}, 'Alerts'), h('span', { class: 'muted' }, 'Everything TicketWatch has told you.')),
      S.alerts.length ? h('button', { class: 'btn small', onclick: async () => { if (await confirmBox('Clear all alerts?', 'This empties the list. Your watches keep running.', 'Clear')) { await call('clear_alerts'); loadAlerts(); } } }, 'Clear all') : null),
    h('div', { class: 'chips' }, [['all', 'All'], ...Object.entries(kinds)].map(([k, l]) =>
      h('button', { class: 'chip', 'aria-pressed': S.alertFilter === k ? 'true' : 'false', onclick: () => { S.alertFilter = k; render(); } }, l))),
    list.length ? h('div', { class: 'stack', style: { gap: '10px' } }, list.map(a => h('article', { class: 'alert' + (a.read ? '' : ' unread') },
      h('span', { class: 'pill k-' + a.kind }, a.label),
      h('div', { class: 'main-col' }, h('b', {}, a.title), h('span', { class: 'muted' }, a.detail),
        h('span', { class: 'muted small' }, `${a.movie} · ${a.date_label} · ${a.site_name}`),
        h('span', { class: 'muted small' }, a.sent && a.sent.length ? 'Sent to: ' + a.sent.map(c => S.boot.channels[c] || c).join(', ') : 'Not sent anywhere (no channel on for this alert type)')),
      h('div', { class: 'side-col' }, h('span', { class: 'muted small' }, ago(a.time)),
        a.url ? h('button', { class: 'btn small', onclick: () => call('open_url', a.url) }, `Open ${a.site_name}`) : null)))) :
      h('div', { class: 'empty' }, h('h2', {}, 'No alerts yet'), h('span', { class: 'muted' }, 'When booking opens or something new appears for a watch, it shows up here.')));
}

// ------------------------------------------------------------------ SETTINGS
let saveTimer = null;
function saveSettings(patch, quiet) {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(async () => {
    const r = await call('save_settings', patch);
    if (r) { S.boot.settings = r.settings; if (!quiet) toast('Saved'); if (S.view === 'settings') render(); }
  }, 350);
}
function viewSettings() {
  const s = S.boot.settings, B = S.boot;
  const chs = Object.keys(B.channels);
  const matrix = h('section', { class: 'card stack' },
    h('h2', {}, 'What you get, and where'),
    h('span', { class: 'hint' }, 'Tick how each kind of alert should reach you. “New screen” means a theatre already showing the movie runs it on another screen. “New showtime” is an extra show on a screen already listed.'),
    h('div', { class: 'scroll-x' }, h('table', { class: 'matrix' },
      h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, 'Alert'), chs.map(c => h('th', { scope: 'col' }, B.channels[c])))),
      h('tbody', {}, Object.entries(B.kinds).map(([k, label]) => h('tr', {},
        h('th', { scope: 'row' }, label),
        chs.map(c => h('td', {}, h('label', {}, h('input', { type: 'checkbox', 'aria-label': `${label} by ${B.channels[c]}`, checked: s.matrix[k][c],
          onchange: e => { s.matrix[k][c] = e.target.checked; saveSettings({ matrix: { [k]: { [c]: e.target.checked } } }); } }))))))))));
  const field = (label, value, onchange, attrs = {}) => h('label', { class: 'field' }, label,
    h('input', { value: value ?? '', onchange: e => onchange(e.target.value), ...attrs }));
  const select = (label, value, options, onchange) => h('label', { class: 'field' }, label,
    h('select', { onchange: e => onchange(e.target.value) }, options.map(([v, l]) => h('option', { value: v, selected: String(v) === String(value) ? true : null }, l))));
  const test = ch => h('button', { class: 'btn small', style: { alignSelf: 'flex-start' }, onclick: async () => { const r = await call('test_channel', ch); if (r) toast(r.message); } }, 'Send a test');
  const screens = [['primary', 'Main monitor'], ['secondary', 'Second monitor'], ...(B.screens || []).map(x => [String(x.n), `Monitor ${x.n} (${x.width}×${x.height})`])];
  const cards = h('div', { class: 'grid g-cards' },
    h('section', { class: 'card stack' }, h('h3', {}, 'Full-screen alarm'),
      select('Monitor', s.alarm.display, screens, v => saveSettings({ alarm: { display: v } })),
      select('Sound output', s.alarm.audio_device, [['', 'Default speakers'], ...(B.devices || []).map(d => [d, d])], v => saveSettings({ alarm: { audio_device: v } })),
      test('alarm')),
    h('section', { class: 'card stack' }, h('h3', {}, 'Windows notification'),
      h('span', { class: 'hint' }, 'A normal Windows notification with a button that opens the booking page. It stays on screen until you dismiss it.'),
      test('toast')),
    B.channels.push && h('section', { class: 'card stack' }, h('h3', {}, 'Phone push'),
      h('span', { class: 'hint' }, 'Easiest: install the free ntfy app, subscribe to a topic name nobody would guess, and put it here.'),
      field('ntfy topic', s.ntfy.topic, v => saveSettings({ ntfy: { topic: v.trim() } }), { placeholder: 'a-hard-to-guess-topic' }),
      field('Telegram bot token', '', v => saveSettings({ telegram: { bot_token: v.trim() } }), { type: 'password', placeholder: s.telegram.bot_token_set ? 'Saved (type to replace)' : 'From @BotFather', autocomplete: 'off' }),
      field('Telegram chat ID', s.telegram.chat_id, v => saveSettings({ telegram: { chat_id: v.trim() } }), { placeholder: 'Your chat ID' }),
      test('push')),
    B.channels.email && h('section', { class: 'card stack' }, h('h3', {}, 'Email'),
      h('span', { class: 'hint' }, 'For Gmail use smtp.gmail.com, port 587, your address and a Google “app password”. Passwords are encrypted for your Windows account.'),
      field('Send alerts to', s.email.to, v => saveSettings({ email: { to: v.trim() } }), { type: 'email', placeholder: 'you@example.com' }),
      h('div', { class: 'row', style: { flexWrap: 'nowrap' } },
        h('div', { style: { flex: 3 } }, field('Mail server', s.email.host, v => saveSettings({ email: { host: v.trim() } }))),
        h('div', { style: { flex: 1 } }, field('Port', s.email.port, v => saveSettings({ email: { port: +v || 587 } }), { inputmode: 'numeric' }))),
      field('Sign-in name', s.email.username, v => saveSettings({ email: { username: v.trim() } }), { placeholder: 'Usually your email address' }),
      field('Password', '', v => saveSettings({ email: { password: v } }), { type: 'password', placeholder: s.email.password_set ? 'Saved (type to replace)' : 'App password', autocomplete: 'off' }),
      test('email')),
    h('section', { class: 'card stack' }, h('h3', {}, 'Watching'),
      select('Check every', s.interval_minutes, [[3, '3 minutes'], [5, '5 minutes (recommended)'], [10, '10 minutes'], [15, '15 minutes'], [30, '30 minutes']], v => saveSettings({ interval_minutes: +v })),
      select('Default city', s.city.bms, B.cities.map(c => [c.bms, c.name]), v => { saveSettings({ city: B.cities.find(c => c.bms === v) }); S.recMovies = null; }),
      h('label', { class: 'check' }, h('input', { type: 'checkbox', checked: s.autostart, onchange: e => saveSettings({ autostart: e.target.checked }) }), 'Start with Windows (in the tray)'),
      h('label', { class: 'check' }, h('input', { type: 'checkbox', checked: s.close_to_tray, onchange: e => saveSettings({ close_to_tray: e.target.checked }) }), 'Keep watching in the tray when the window is closed'),
      h('label', { class: 'check' }, h('input', { type: 'checkbox', checked: s.browser.visible, onchange: e => saveSettings({ browser: { visible: e.target.checked } }) }), 'Show the checking browser window (for troubleshooting)'),
      h('span', { class: 'hint' }, 'Checking more often than every 5 minutes makes the sites more likely to block you.')),
  );
  return h('div', { class: 'view' },
    h('div', { class: 'head' }, h('div', {}, h('span', { class: 'kicker' }, 'Changes save automatically'), h('h1', {}, 'Notifications'), h('span', { class: 'muted' }, 'Choose how each kind of alert reaches you.'))),
    matrix, cards,
    h('span', { class: 'version' }, `TicketWatch ${B.version}`));
}

// ------------------------------------------------------------------ start
async function boot() {
  const r = await call('bootstrap');
  if (!r) { document.getElementById('main').replaceChildren(h('div', { class: 'loading-screen' }, 'TicketWatch couldn’t start. See the log in %APPDATA%\\TicketWatch.')); return; }
  S.boot = r; S.live = { watches: r.watches, status: r.status, unread: r.unread, browser_error: r.browser_error };
  go('home');
}
document.addEventListener('keydown', e => {
  if (e.key === 'n' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); startDraft(); }
});
if (window.pywebview && window.pywebview.api) boot();
else window.addEventListener('pywebviewready', boot);
