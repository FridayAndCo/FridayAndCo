// The Gilded Hour frontend. Renders the engine's snapshot; never computes outcomes.
let S = null;
let screen = 'night';
let lastScreen = '';
let modalOpen = false;
let lastSig = '';
// actions that fire their own dedicated success sound - skip the generic click
const CLICKLESS = { open_night: 1, close_night: 1, advance: 1, buy: 1,
                    confirm_book: 1, hire: 1, build_room: 1, buy_imp: 1 };

const $ = (sel) => document.querySelector(sel);
const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

function toast(msg, good, silent) {
  const t = $('#toast');
  if (!silent) GHAudio.play(good ? 'toast_good' : 'toast_bad');
  t.textContent = msg;
  t.className = good ? 'good' : '';
  t.classList.remove('hidden');
  t.style.animation = 'none';  // restart the slide-in even if a toast is already showing
  void t.offsetWidth;
  t.style.animation = '';
  clearTimeout(toast._h);
  toast._h = setTimeout(() => t.classList.add('hidden'), 3200);
}

// ---- OpenLumara module mode ---------------------------------------------
// When served from the harness, this page lives at
// /ext-assets/gilded_hour/www/index.html and its /api/... calls are answered
// by the module single call route (/api/ext/gilded_hour/call) plus a raw
// bytes import route. Standalone (python3 launch.py) nothing changes:
// the flag stays off and every fetch is exactly as written below.
const GH_MODULE = window.location.pathname.indexOf('/ext-assets/gilded_hour/') === 0;
const GH_CALL = '/api/ext/gilded_hour/call';
const GH_IMPORT = '/api/ext/gilded_hour/import';
const GH_IMAGES = '/ext-assets/gilded_hour/images/';

// Inline renderers write standalone absolute image paths; in module mode
// they point at the asset mount instead. No-op standalone.
function ghAsset(url) {
  if (!GH_MODULE) return url;
  if (url.indexOf('/images/') === 0) return GH_IMAGES + url.slice(8);
  return url;
}

// The harness refuses every same-origin /api request that lacks the
// X-OpenLumara CSRF header (its own frontend adds it via a global fetch
// gate). This page lives in its OWN tab, so the gate is not loaded here -
// the adapter adds the header itself. Standalone: no-op.
function ghFetch(url, opts) {
  if (!GH_MODULE) return fetch(url, opts);
  opts = Object.assign({}, opts);
  const h = new Headers(opts.headers || {});
  h.set('x-openlumara', '1');
  opts.headers = h;
  return fetch(url, opts);
}

async function api(path, body) {
  try {
    const res = GH_MODULE
      ? await ghFetch(GH_CALL, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ path: path, body: body || {} }) })
      : await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
    let data = await res.json();
    if (GH_MODULE) { data = data.data || {}; } // harness api envelope
    if (!data.ok) { toast(data.error || 'Something went wrong'); return null; }
    return data.result;
  } catch (e) { toast('Connection lost'); return null; }
}

async function refresh() {
  try {
    const res = GH_MODULE ? await ghFetch('/api/ext/gilded_hour/state') : await fetch('/api/state');
    let data = await res.json();
    if (GH_MODULE) { data = data.data || {}; }
    const sig = JSON.stringify(data);
    if (sig !== lastSig) { lastSig = sig; S = data; render(); }
  } catch (e) { /* server restarting */ }
}

// ---- portraits: gradient + initials, keyed by name (image gen attaches later)
function portraitStyle(name) {
  let h = 0;
  for (const c of String(name)) h = (h * 31 + c.charCodeAt(0)) % 360;
  // ungenerated portraits stay inside the velvet palette (plum->rose->gold)
  // instead of random greens/oranges clashing with the House
  h = 268 + (h % 55);
  const h2 = h + 32;
  return 'background: linear-gradient(135deg, hsl(' + h + ', 62%, 44%), hsl(' + h2 + ', 68%, 27%));';
}
// Fade every game image in as it loads (P0). Capture-phase load listener
// covers every render path, including direct innerHTML in the room viewer.
document.addEventListener('load', function (e) {
  if (e.target && e.target.tagName === 'IMG') e.target.classList.add('img-in');
}, true);

function initials(name) {
  return String(name).split(/\s+/).map((w) => w[0]).slice(0, 2).join('').toUpperCase();
}
function portrait(girl, big) {
  var inner;
  if (girl.portrait_file) {
    inner = '<img loading="lazy" decoding="async" class="pimg" src="' + ghAsset('/images/' + esc(girl.portrait_file)) + '" alt="' + esc(girl.name) + '">';
  } else {
    inner = esc(initials(girl.name));
  }
  return '<div class="portrait' + (big ? ' big' : '') + ' clickable" style="' + portraitStyle(girl.name) + '" data-act="view_portrait" data-girl="' + esc(girl.first) + '" title="View / generate portrait">' + inner + '</div>';
}

function bar(label, val, cls) {
  return '<div class="bar-wrap"><div class="bar-label"><span>' + label + '</span></div>' +
    '<div class="bar ' + cls + '"><div style="width:' + val + '%"></div></div></div>';
}

function satBar(val) {
  const cls = val >= 60 ? 'good' : (val >= 35 ? '' : 'bad');
  return '<div class="bar ' + cls + '" style="margin-top:6px" title="satisfaction ' + val + '/100"><div style="width:' + val + '%"></div></div>' +
    '<div class="dim" style="font-size:11px;margin-top:2px">satisfaction ' + val + '/100' +
    (val <= 0 ? ' - he has stopped coming' : '') + '</div>';
}

function stanceBadge(girl, svc) {
  const vals = svc.tags.map((t) => girl.stances[t] == null ? 0 : girl.stances[t]);
  if (vals.some((v) => v === -2)) return '<span class="badge bad">REFUSES</span>';
  const avg = vals.reduce((a, b) => a + b, 0) / vals.length;
  if (avg >= 1.5) return '<span class="badge good">Loves this</span>';
  if (avg >= 0.5) return '<span class="badge good">Good fit</span>';
  if (avg > -0.5) return '<span class="badge">Neutral</span>';
  return '<span class="badge warn">Tough for her</span>';
}

const TYPE_CLASS = { "one-nighter": "", "regular": "teal", "connoisseur": "gold", "hard": "bad" };
function typeBadge(c) {
  return '<span class="badge ' + (TYPE_CLASS[c.type] || '') + '">' + esc(c.type) + '</span>';
}

function girlBadges(g) {
  let h = '';
  if (g.stage && g.stage !== 'stranger') h += '<span class="badge rose">' + esc(g.stage) + ' - rapport ' + g.rapport + '</span>';
  for (const t of g.traits) h += '<span class="badge">' + esc(t) + '</span>';
  if (g.wish) h += '<span class="badge rose">wishes: ' + esc(g.wish.value) + ' hair</span>';
  if (g.imported) h += '<span class="badge">imported</span>';
  if (g.wearing && g.wearing.length) {
    h += '<span class="badge teal">wearing: ' + esc(g.wearing.join(", ")) + '</span>';
  } else if (g.outfit) {
    h += '<span class="badge teal">wearing: ' + esc(g.outfit) + '</span>';
  }
  return h;
}

// ---- HUD ----
// Tickers: cash and rep COUNT to their new value instead of snapping, with a
// directional glow and a floating +/-$ delta. The displayed value lives here,
// independent of the 2s refresh re-render; reduced-motion users get instant
// sets (no tween, no float).
const hudAnim = { cash: { shown: null, raf: 0 }, rep: { shown: null, raf: 0 } };
const HUD_REDUCED = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

function fmtCash(v) { return '$' + Math.round(v).toLocaleString(); }

function floatDelta(el, text, up) {
  const s = document.createElement('span');
  s.className = 'float-delta ' + (up ? 'up' : 'down');
  s.textContent = text;
  el.appendChild(s);
  setTimeout(() => s.remove(), 1000);
}

function tweenStat(key, el, to, fmt, dfmt) {
  const a = hudAnim[key];
  if (a.shown === null || HUD_REDUCED) {  // first paint, or no motion: just set
    a.shown = to;
    el.textContent = fmt(to);
    return;
  }
  if (a.shown === to) return;
  const from = a.shown;
  const d = to - from;
  cancelAnimationFrame(a.raf);
  const t0 = performance.now();
  const dur = 600;
  el.classList.remove('bump-up', 'bump-down');
  void el.offsetWidth;
  el.classList.add(d > 0 ? 'bump-up' : 'bump-down');
  floatDelta(el, dfmt(d), d > 0);
  function step(now) {
    const p = Math.min((now - t0) / dur, 1);
    const eased = 1 - Math.pow(1 - p, 3);  // ease-out cubic
    a.shown = from + d * eased;
    el.textContent = fmt(a.shown);
    if (p < 1) a.raf = requestAnimationFrame(step);
    else { a.shown = to; el.textContent = fmt(to); }
  }
  a.raf = requestAnimationFrame(step);
}

function resetHudAnims() {
  hudAnim.cash.shown = null;
  hudAnim.rep.shown = null;
}

function renderHud() {
  const st = S.status;
  $('#hud-day').textContent = 'Night ' + st.day;
  tweenStat('cash', $('#hud-cash'), st.cash, fmtCash, (d) => (d > 0 ? '+$' : '-$') + Math.round(Math.abs(d)).toLocaleString());
  tweenStat('rep', $('#hud-rep'), st.rep, (v) => 'Rep ' + Math.round(v), (d) => (d > 0 ? '+' : '') + Math.round(d));
  let stars = '';
  for (let i = 1; i <= st.max_prestige; i++) stars += i <= st.prestige ? '*' : '.';
  $('#hud-prestige').textContent = 'Prestige ' + stars;

  // ---- bills & wages tracker: upkeep + wages owed, with the countdown ----
  const up = st.upkeep || {};
  const upTotal = (up.prestige || 0) + (up.staff || 0) + (up.improvements || 0);
  const wages = st.wages_owed || 0;
  const total = upTotal + wages;
  const n = st.bill_nights_left;
  const bill = $('#hud-bill');
  if (st.bills_tonight) {
    bill.textContent = 'BILLS DUE TONIGHT - $' + total.toLocaleString();
    bill.className = 'stat st-bill due';
  } else {
    bill.textContent = 'BILLS $' + total.toLocaleString() + ' - in ' + n + (n === 1 ? ' night' : ' nights');
    bill.className = 'stat st-bill' + (n <= 2 ? ' soon' : '');
  }
  bill.title = 'House upkeep $' + upTotal + ' (prestige $' + up.prestige + ', staff $' + up.staff +
    ', improvements $' + up.improvements + ') + girls wages owed $' + wages + '. Collected when the night closes.';
}

function configBanner() {
  const errs = (S && S.status && S.status.config_errors) || [];
  const el = document.getElementById('config-banner');
  if (!el) return;
  if (errs.length) {
    el.style.display = 'block';
    el.innerHTML = errs.map((x) => '<div>&#9888; ' + esc(x) + '</div>').join('');
  } else {
    el.style.display = 'none';
  }
}

// ---- screens ----
function applyHouseBg(st) {
  // The generated house image is the game's background: a dark plum veil
  // keeps the UI readable over it. No image -> the velvet gradient shows.
  const app = document.getElementById('app');
  if (!app) return;
  if (st.house_file) {
    // photo lives on #app::before (slow drift, CSS); #app itself only
    // carries a light plum scrim so the UI stays readable over it
    app.style.setProperty('--house-img', 'url(' + ghAsset('/images/' + st.house_file) + ')');
    app.style.background = 'linear-gradient(rgba(29, 11, 38, 0.62), rgba(29, 11, 38, 0.72))';
  } else {
    app.style.removeProperty('--house-img');
    app.style.background = '';
  }
}

function render() {
  if (!S) return;
  if (S.status) applyHouseBg(S.status);
  if (S.status) $('#night-veil').classList.toggle('lit', !!S.status.night_open);
  if (S.status) GHAudio.night(!!S.status.night_open);
  // Defensive: a few flags live at the top level of the snapshot. Mirror them
  // into S.status so a field location change can never again silently hide a
  // feature (this bug made image gen always read as "off").
  if (S.status) {
    if (S.status.image_enabled === undefined && S.image_enabled !== undefined) S.status.image_enabled = S.image_enabled;
    if (S.status.llm_enabled === undefined && S.llm_enabled !== undefined) S.status.llm_enabled = S.llm_enabled;
    if (S.status.date_cost === undefined && S.date_cost !== undefined) S.status.date_cost = S.date_cost;
  }
  renderHud();
  configBanner();
  document.querySelectorAll('.navbtn').forEach((b) => b.classList.toggle('active', b.dataset.screen === screen));
  const el = $('#screen');
  if (screen === 'night') el.innerHTML = viewNight();
  else if (screen === 'roster') el.innerHTML = viewRoster();
  else if (screen === 'market') el.innerHTML = viewMarket();
  else if (screen === 'store') el.innerHTML = viewStore();
  else if (screen === 'house') el.innerHTML = viewHouse();
  else if (screen === 'library') el.innerHTML = viewLibrary();
  else if (screen === 'dressing') el.innerHTML = viewDressing();
  // animate only when the SCREEN changes - refresh() re-renders every 2s
  // and a fade on every data tick would be maddening
  if (screen !== lastScreen) {
    el.classList.remove('screen-enter');
    void el.offsetWidth;
    el.classList.add('screen-enter');
    lastScreen = screen;
  }
  // cached images fire no fresh load event - reveal them at once
  el.querySelectorAll('img').forEach(function (im) { if (im.complete && im.naturalWidth) im.classList.add('img-in'); });
}

// The WEEKLY BILL, always visible on the NIGHT screen: what is owed,
// what it is made of, and how long until the collector arrives.
function billCard() {
  const st = S.status;
  const up = st.upkeep || {};
  const upTotal = (up.prestige || 0) + (up.staff || 0) + (up.improvements || 0);
  const wages = st.wages_owed || 0;
  const total = upTotal + wages;
  const n = st.bill_nights_left;
  let h = '<div class="card' + (st.bills_tonight ? ' danger-hl' : '') + '" style="margin-bottom:16px">';
  h += '<div class="row"><div class="grow">';
  h += '<div class="section-title" style="margin:0 0 8px">Weekly bill</div>';
  h += '<div class="girl-sub">House upkeep <b class="money">$' + upTotal.toLocaleString() + '</b>' +
    ' <span class="dim">(prestige $' + up.prestige + ' + staff $' + up.staff +
    ' + improvements $' + up.improvements + ')</span></div>';
  h += '<div class="girl-sub">Girls wages owed <b class="money">$' + wages.toLocaleString() + '</b>' +
    ' <span class="dim">(their cut, paid when the bill is collected)</span></div>';
  h += '</div><div style="text-align:right;padding-left:12px"><div class="dim">TOTAL</div>' +
    '<div class="gold-text" style="font-size:22px">$' + total.toLocaleString() + '</div></div></div>';
  h += '<div class="dim" style="margin-top:8px">' + (st.bills_tonight
    ? '<b style="color:var(--red)">Due tonight</b> - collected when the house closes.'
    : 'Due in ' + n + (n === 1 ? ' night' : ' nights') + ' - collected when the house closes.') + '</div>';
  h += '</div>';
  return h;
}

function viewNight() {
  const st = S.status;
  const open = !!st.night_open;

  // ---- PLANNING: the NIGHT tab is one big button. Nothing else. ----
  if (!open) {
    let h = billCard();
    if (st.won) h += '<div class="card hl center gold-text" style="font-size:17px;padding:18px">THE HOUSE IS RESTORED. You made it glorious - keep building if you like.</div>';
    h += '<div class="center" style="padding:40px 20px">' +
      '<div class="gold-text" style="font-size:22px;margin-bottom:10px">Night ' + st.day + '</div>' +
      '<div class="dim" style="margin-bottom:24px;max-width:520px;margin-left:auto;margin-right:auto">' +
      'Prepare the house while you can - shop the boutique, talk to your girls, check the roster. ' +
      'When you begin the night, the doors lock and you work with what you know.</div>' +
      '<button class="btn gold" style="font-size:20px;padding:18px 48px" data-act="open_night">BEGIN NIGHT</button></div>';
    return h;
  }

  // ---- THE FLOOR: blind. No budgets, no tastes, no Spirit, no wages. ----
  let h = billCard();
  h += '<div class="card hl center" style="margin-bottom:8px"><span class="gold-text" style="font-size:16px">THE NIGHT HAS BEGUN.</span>' +
    '<div class="dim">The doors are locked. Book your girls, then close the house.</div></div>';
  h += '<div class="row" style="margin-bottom:4px">';
  h += '<div style="flex:1.2"><button class="btn gold big" data-act="close_night">CLOSE THE HOUSE</button></div>';
  h += '</div>';

  h += '<div class="section-title">The girls</div>';
  h += '<div class="grid">';
  const staffList = S.night_staff || [];
  staffList.forEach((g) => {
    let traits = '';
    for (const t of (g.traits || [])) traits += '<span class="badge">' + esc(t) + '</span>';
    h += '<div class="card"><div class="row">' + portrait(g) +
      '<div class="grow"><div class="girl-name">' + esc(g.name) + '</div>' +
      '<div style="margin:6px 0">' + traits + '</div>' +
      '<div class="btnrow"><button class="btn teal small" data-act="book" data-girl="' + esc(g.first) + '">Book work</button></div>' +
      '</div></div></div>';
  });
  h += '</div>';

  const booked = {};
  for (const b of S.bookings) booked[b.client] = b.girl;
  h += '<div class="section-title">Clients tonight</div><div class="grid wide">';
  for (const c of (S.night_clients || [])) {
    let tags = '';
    for (const t of (c.tags || [])) tags += '<span class="badge">' + esc(t.replace(/_/g, ' ')) + '</span>';
    const taken = booked[c.id];
    const groupBadge = c.group ? '<span class="badge bad">' + esc(c.group_label) + '</span>' : '';
    const regBadge = c.regular ? '<span class="badge rose">regular</span>' : '';
    h += '<div class="card' + (taken ? ' dim-card' : '') + (c.regular ? ' reg-card' : '') + '"><div class="grow"><b>' + esc(c.name) + '</b> ' + regBadge +
      (taken ? ' <span class="badge good">with ' + esc(taken) + '</span>' : '') +
      '<div class="girl-sub">Budget <span class="money">$' + c.budget + '</span></div>' +
      (c.regular && c.regular_satisfaction != null ? satBar(c.regular_satisfaction) : '') +
      (c.regular && c.regular_blurb ? '<div class="dim" style="font-size:12px;margin-top:4px;font-style:italic">' + esc(c.regular_blurb) + '</div>' : '') +
      (groupBadge ? '<div style="margin-top:4px">' + groupBadge + '</div>' : '') +
      reqLine(c, null) +
      '<div style="margin-top:6px">' + tags + '</div></div></div>';
  }
  h += '</div>';

  if (S.bookings.length) {
    h += '<div class="section-title">Tonight\'s bookings</div><div class="grid wide">';
    S.bookings.forEach((b, i) => {
      const svc = S.services.find((s) => s.id === b.service);
      const cl = (S.night_clients || []).find((c) => c.id === b.client);
      h += '<div class="card"><div class="row"><div class="grow"><b>' + esc(b.girl) + '</b> - ' + esc(svc ? svc.name : b.service) +
        ' <span class="dim">for ' + esc(cl ? cl.name : 'a client') + '</span></div>' +
        '<button class="btn small danger" data-act="unbook" data-idx="' + i + '">Cancel</button></div></div>';
    });
    h += '</div>';
  }
  return h;
}

function bodyHeight(g) {
  // body is a one-word list; height is a single word. Plain, one line.
  var a = g.appearance || {};
  var b = Array.isArray(a.body) ? a.body.join(', ') : (a.body || '');
  var h = a.height || 'average';
  return b + ' - ' + h;
}

function viewRoster() {
  let h = '';
  if (!S.staff.length) h += '<div class="card dim">The House is empty. Visit the Market.</div>';
  h += '<div class="grid">';
  for (const g of S.staff) {
    h += '<div class="card"><div class="row">' + portrait(g, true) +
      '<div class="grow"><div class="girl-name">' + esc(g.name) + ', ' + g.appearance.age + '</div>' +
      '<div class="girl-sub">' + esc(bodyHeight(g)) + ' - ' + esc(g.appearance.chest) + ' - ' +
      esc(g.appearance.hair) + ' hair - ' + esc(g.appearance.heritage) + ' - ' + esc(g.appearance.face) + ' face' +
      (g.appearance.marks.length ? '<br>' + esc(g.appearance.marks.join(', ')) : '') + '</div>' +
      '<div>' + girlBadges(g) + '</div></div></div>' +
      bar('Spirit', g.spirit, 'bar-spirit') +
      '<div class="girl-sub" style="margin-top:6px">Skill ' + g.skill + ' / wages owed <span class="money">$' + g.wages_owed + '</span> / gifts: ' +
      '<span class="giftlink" data-act="gift_log" data-girl="' + esc(g.first) + '" title="Gift log">' + g.gifted.length + '</span></div>' +
      '<div class="btnrow">' +
      '<button class="btn rose small" data-act="talk" data-girl="' + esc(g.first) + '"' + (S.status.talks_left < 1 ? ' disabled' : '') + '>Talk</button>' +
      '<button class="btn small" data-act="gift_sheet" data-girl="' + esc(g.first) + '">Give gift</button>' +
      '<button class="btn small" data-act="salon" data-girl="' + esc(g.first) + '">Salon ($' + S.status.salon_cost + ')</button>' +
      '<button class="btn rose small" data-act="date" data-girl="' + esc(g.first) + '"' + (g.date_ready ? '' : ' disabled') +
      ' title="' + esc(g.date_why || 'A night out - the venue is up to fate; you cover the cost') + '">Date</button>' +
      '<button class="btn gold small" data-act="session" data-first="' + esc(g.first) + '"' + (g.session_ready ? '' : ' disabled') +
      ' title="' + esc(g.session_why || 'Spend the night with her - 12 moves, plus bonuses') + '">Room</button>' +
      '<button class="btn small" data-act="shoot_sheet" data-girl="' + esc(g.first) + '" title="Book a photoshoot">Shoot</button>' +
      '<button class="btn small danger" data-act="dismiss" data-girl="' + esc(g.first) + '" title="Let her go">Dismiss</button>' +
      '</div></div>';
  }
  h += '</div>';
  return h;
}

function viewMarket() {
  const st = S.status;
  let h = '<div class="card hl" style="margin-bottom:16px"><span class="gold-text">This week the clients are asking for:</span> ' +
    st.hot.map((x) => '<span class="badge gold">' + esc(x.value) + ' ' + esc(x.dim) + '</span>').join('') +
    ' <span class="dim">- ' + S.staff.length + ' of ' + st.staff_cap + ' rooms occupied. Build rooms on the HOUSE screen to grow the House.</span></div>';
  h += '<div class="grid">';
  S.market.forEach((g, i) => {
    h += '<div class="card"><div class="row">' + portrait(g, true) +
      '<div class="grow"><div class="girl-name">' + esc(g.name) + ', ' + g.appearance.age + '</div>' +
      '<div class="girl-sub">' + esc(bodyHeight(g)) + ' - ' + esc(g.appearance.chest) + ' - ' +
      esc(g.appearance.hair) + ' hair - ' + esc(g.appearance.heritage) + ' - ' + esc(g.appearance.face) + ' face</div>' +
      '<div>' + girlBadges(g) + '</div>' +
      '<div class="girl-sub" style="margin-top:4px">Skill ' + g.skill + '</div>' +
      '<div class="btnrow"><button class="btn gold small" data-act="hire" data-idx="' + i + '">Hire - $' + g.hire_fee + '</button>' +
      (S.image_enabled
        ? '<button class="btn rose small" data-act="gen_market_portrait" data-girl="' + esc(g.first) + '"' + (g.portrait_file ? ' data-regen="1"' : '') + '>' + (g.portrait_file ? 'Re-generate' : 'Generate') + '</button>'
        : '') +
      '</div></div></div></div>';
  });
  h += '</div>';
  return h;
}

function viewStore() {
  let h = '<div class="card dim" style="margin-bottom:16px">The shelves rotate every day. Gifts are a language - learn what each woman is saying without words. ' +
    'You are carrying <b>' + S.inventory.length + '/' + S.inventory_max + '</b>.</div>';
  h += '<div class="section-title">Today\'s shelves</div>';
  if (S.image_enabled && S.store.length) {
    h += '<div class="btnrow" style="margin-bottom:12px"><button class="btn gold small" data-act="gen_all_items">Generate all images</button>' +
      '<span class="dim" style="align-self:center;font-size:12px">Renders a square preview of each piece on its display - one at a time.</span></div>';
  }
  h += '<div class="grid">';
  S.store.forEach((it, i) => {
    const img = it.image_file
      ? '<img loading="lazy" decoding="async" class="itemimg" src="' + ghAsset('/images/' + esc(it.image_file)) + '" alt="' + esc(it.name) + '">'
      : '<div class="itemimg placeholder">' + esc(it.category.replace(/_/g, ' ')) + '</div>';
    const genBtns = S.image_enabled
      ? '<div class="btnrow" style="margin-top:6px">' +
          (it.image_file
            ? '<button class="btn rose small" data-act="gen_item" data-id="' + it.id + '" data-regen="1">Re-generate</button>'
            : '<button class="btn gold small" data-act="gen_item" data-id="' + it.id + '">Generate</button>') +
        '</div>'
      : '';
    const lux = it.tier === 2 ? '<span class="badge gold" style="margin-left:6px">LUXURY</span>' : '';
    h += '<div class="card"><div class="itemcard">' + img +
      '<div class="iteminfo"><b>' + esc(it.name) + '</b>' + lux +
      '<div class="girl-sub">' + esc(it.category.replace(/_/g, ' ')) + ' - <span class="money">$' + it.price + '</span></div>' +
      '<div class="bar bar-reveal" style="margin-top:6px"><div style="width:' + Math.min(100, it.revealing * 10) + '%"></div></div>' +
      '<div class="dim" style="margin-top:3px">revealing: ' + it.revealing + '/10</div>' +
      '<div class="btnrow" style="margin-top:8px"><button class="btn gold small" data-act="buy" data-idx="' + i + '">Buy</button>' + genBtns + '</div>' +
      '</div></div></div>';
  });
  h += '</div>';
  if (S.inventory.length) {
    h += '<div class="section-title">Your hands</div><div class="grid wide">';
    S.inventory.forEach((it, i) => {
      h += '<div class="card"><div class="row"><div class="grow"><b>' + esc(it.name) + '</b>' +
        (it.tier === 2 ? '<span class="badge gold" style="margin-left:6px">LUXURY</span>' : '') +
        '<div class="dim">revealing ' + it.revealing + '/10</div></div>' +
        '<button class="btn rose small" data-act="gift_pick" data-idx="' + i + '">Give to...</button></div></div>';
    });
    h += '</div>';
  }
  return h;
}

function viewHouse() {
  const st = S.status;
  const owned = {};
  for (const id of st.owned_improvements) owned[id] = true;
  let h = '<div class="card hl" style="margin-bottom:16px"><span class="gold-text">THE HOUSE</span>' +
    '<div class="dim">Improvements raise the payout of every booking (currently <b class="money">+' + Math.round((st.profit_multiplier - 1) * 100) + '%</b>)' +
    ' and add <b>$100</b> to the weekly bill each. The house background image transforms as you build.</div></div>';

  h += '<div class="section-title">The rooms</div>';
  h += '<div class="card"><div class="row"><div class="grow">' +
    '<b>' + S.staff.length + ' of ' + st.staff_cap + ' rooms occupied</b>' +
    '<div class="girl-sub">Each room houses one woman. Build rooms to grow the House - up to 6.</div>' +
    '</div>' +
    (st.room_cost !== null
      ? '<button class="btn gold" data-act="build_room">Build a room - $' + st.room_cost + '</button>'
      : '<span class="badge good">Maximum capacity</span>') +
    '</div></div>';

  h += '<div class="section-title">Game background</div>';
  h += '<div class="dim" style="margin:-6px 0 10px">This image is the background of the whole game. ' +
    'The House starts run down - repair, clean and improve it and the background transforms with you.</div>';
  var bgInner = st.house_file
    ? '<img loading="lazy" decoding="async" class="houseimg" src="' + ghAsset('/images/' + esc(st.house_file)) + '" alt="The House">'
    : '<div class="houseimg placeholder">No background generated yet - the velvet dark shows through</div>';
  h += '<div class="card"><div class="row"><div class="grow">' + bgInner +
    (st.image_enabled
      ? '<div class="btnrow">' +
        '<button class="btn gold" data-act="gen_house">Generate background</button>' +
        '<button class="btn rose small" data-act="regen_house">Re-generate</button>' +
        '<button class="btn small danger" data-act="clear_house">Clear</button></div>'
      : '<div class="dim" style="margin-top:8px">Image generation is off - set enabled:true in gilded_hour/image_config.json</div>') +
    '</div></div></div>';

  const regs = S.regulars || [];
  if (regs.length || st.prestige >= 2) {
    h += '<div class="section-title">Regulars</div>';
    if (!regs.length) {
      h += '<div class="card dim"><div class="dim">No regulars yet. Once the House has a name in town (prestige 2+), regulars start hearing about it - and they keep coming back when the nights are good.</div></div>';
    } else {
      h += '<div class="grid">';
      for (const r of regs) {
        const gone = (r.satisfaction || 0) <= 0;
        h += '<div class="card' + (gone ? ' dim-card' : '') + ' reg-card"><div class="grow">' +
          '<b>' + esc(r.name) + '</b>' + (gone ? ' <span class="badge bad">stopped coming</span>' : ' <span class="badge rose">regular</span>') +
          '<div class="girl-sub" style="font-style:italic">' + esc(r.blurb) + '</div>' +
          satBar(r.satisfaction || 0) +
          '<div class="dim" style="margin-top:6px;font-size:12px">' + r.visits + ' visit' + (r.visits === 1 ? '' : 's') +
          (r.last_visit ? ' - last seen Night ' + r.last_visit : '') +
          (r.favourite_girl ? ' - his girl: <b class="gold-text">' + esc(r.favourite_girl) + '</b>' : '') +
          (r.scenario_uses ? ' - ' + r.scenario_uses + ' scenario' + (r.scenario_uses === 1 ? '' : 's') + ' spent' : '') + '</div>' +
          '<div style="margin-top:6px">' + (r.tags || []).map((t) => '<span class="badge">' + esc(t.replace(/_/g, ' ')) + '</span>').join('') + '</div>' +
          '</div></div>';
      }
      h += '</div>';
    }
  }

  h += '<div class="section-title">Improvements</h><div class="grid">';
  for (const imp of st.improvements) {
    const have = owned[imp.id];
    h += '<div class="card' + (have ? ' hl' : '') + '"><div class="row"><div class="grow"><b>' + esc(imp.name) + '</b>' +
      (imp.spirit_bonus ? ' <span class="badge rose">+' + imp.spirit_bonus + ' Spirit/night</span>' : '') +
      '<div class="girl-sub">' + esc(imp.desc) + '</div>' +
      '<div class="dim" style="margin-top:4px"><span class="money">+$' + imp.profit_pct + '% payout</span> - +$100 weekly upkeep</div></div>' +
      (have ? '<span class="badge good">BUILT</span>'
            : '<button class="btn gold small" data-act="buy_imp" data-id="' + imp.id + '">$' + imp.cost + '</button>') +
      '</div></div>';
  }
  h += '</div>';
  return h;
}

function heritageSelect(g) {
  const cur = g.appearance.heritage || '';
  const vocab = (S.status.vocab && S.status.vocab.heritage) || [];
  const opts = vocab.slice();
  if (cur && opts.indexOf(cur) < 0) opts.unshift(cur);
  let h = '<select id="libheritage" style="width:180px">';
  for (const v of opts) {
    h += '<option value="' + esc(v) + '"' + (v === cur ? ' selected' : '') + '>' + esc(v) + '</option>';
  }
  h += '</select>';
  return h;
}

function viewLibrary() {
  let h = '<div class="card dim" style="margin-bottom:16px">Import SillyTavern character cards (PNG). They live here forever - across every run, even if the House falls. ' +
    'Imported women work the market\'s rotation - review her sheet (the machine reads the card, you make it true), then watch the market for her.</div>';
  h += '<div class="btnrow" style="margin-bottom:14px"><label class="btn gold small" style="display:inline-block">Import card PNG<input type="file" accept=".png" id="importfile" style="display:none"></label>' +
    (S.library.length ? '<button class="btn small danger" data-act="lib_clear">Clear library</button>' : '') + '</div>';
  if (!S.library.length) h += '<div class="card dim center" style="padding:30px">The library is empty.</div>';
  h += '<div class="grid">';
  for (const g of S.library) {
    h += '<div class="card"><div class="row">' + portrait(g) +
      '<div class="grow"><div class="girl-name">' + esc(g.name) + ', ' + g.appearance.age + '</div>' +
      '<div class="girl-sub">' + esc(bodyHeight(g)) + ' - ' + esc(g.appearance.chest || '') + ' - ' + esc(g.appearance.hair) + ' hair - ' +
      esc(g.temperament) + '</div><div>' + girlBadges(g) + '</div>' +
      '<div class="btnrow"><button class="btn small" data-act="lib_review" data-first="' + esc(g.first) + '">Review sheet</button>' +
      (g.portrait_file
        ? '<button class="btn rose small" data-act="gen_portrait" data-girl="' + esc(g.first) + '" data-regen="1">Re-generate</button>'
        : '<button class="btn small" data-act="gen_portrait" data-girl="' + esc(g.first) + '">Generate image</button>') +
      (S.market.some((m) => m.first === g.first)
        ? '<span class="badge teal">in the market now</span>'
        : '<span class="badge dim">awaits the market rotation</span>') +
      '<button class="btn small danger" data-act="lib_del" data-first="' + esc(g.first) + '">Remove</button></div></div></div></div>';
  }
  h += '</div>';
  return h;
}

// ---- DRESSING ROOM: the gallery. Every dated moment, kept and browsable.
// Pictorials will live here too - this screen is the cinema the House keeps
// its pictures in. ----
var dressState = { first: null, idx: 0, pic: null, beat: 0, ksbeat: null };

function dressGirl() {
  const girls = S.staff || [];
  if (!girls.length) return null;
  let g = girls.find((x) => x.first === dressState.first);
  if (!g) { g = girls[0]; dressState.first = g.first; dressState.idx = 0; }
  return g;
}

function viewDressing() {
  const girls = S.staff || [];
  let h = '<div class="card dim" style="margin-bottom:16px">The room where the House keeps its memories. Every date leaves a keepsake here - pick a woman to browse her evenings, and develop the pictures when you are ready to see them properly.</div>';
  if (!girls.length) {
    h += '<div class="card dim center" style="padding:30px">No one works at the House yet.</div>';
    return h;
  }
  // girl selector
  h += '<div class="dress-girls">';
  for (const g of girls) {
    const n = (g.keepsakes || []).length;
    h += '<button class="dress-girl' + (g.first === dressState.first ? ' active' : '') + '" data-act="dress_pick" data-girl="' + esc(g.first) + '">' +
      '<div class="dress-face" style="' + portraitStyle(g.first) + '">' +
      (g.portrait_file ? '<img loading="lazy" decoding="async" src="' + ghAsset('/images/' + esc(g.portrait_file)) + '" alt="">' : esc(initials(g.name))) + '</div>' +
      '<div class="dress-girl-name">' + esc(g.first) + '</div>' +
      '<div class="dim" style="font-size:11px">' + (n ? n + ' kept ' + (n === 1 ? 'moment' : 'moments') : 'no moments yet') + '</div></button>';
  }
  h += '</div>';
  const g = dressGirl();
  h += dressWardrobe(g);
  // the memory viewer does double duty (v0.7.41): keepsakes by default,
  // and a shot pictorial album opens right here too - one viewing spot,
  // no album buried in a section at the bottom of the page
  h += dressAlbumViewer(g);
  if (!S.image_enabled) h += '<div class="dim center" style="margin-top:8px">Image generation is off - set enabled:true in gilded_hour/image_config.json</div>';
  // her looks ALWAYS render too - same wiring rule as the pictorials
  h += dressSets(g);
  // pictorials ALWAYS render - they are the reason to look at a woman who
  // has no keepsakes yet (playtest find: an early return hid them entirely)
  h += dressPictorials(g);
  h += dressShoots(g);
  // room nights ALWAYS render too - the kept shots from the nights that
  // were hers (same wiring rule: no early return above this)
  h += dressRoomLog(g);
  // the regulars: the faces the town keeps, and the moments they make
  h += dressRegulars(g);
  return h;
}

// the memory viewer under the girl selector does double duty (v0.7.41):
// keepsakes by default, and a shot pictorial album opens right here too -
// one viewing spot, right where the memories already live.
function dressAlbumViewer(g) {
  const pics = [].concat(g.pictorials || [], g.shoots || []);
  const open = dressState.pic
    ? pics.find((x) => x.id === dressState.pic && (x.unlocked || x.shot))
    : null;
  if (open) return dressPicViewer(g, open);
  return dressKeepsakeViewer(g);
}

// THE DRESSING ROOM proper (v0.7.64): pick what she wears tonight.
// Locked until the improvement is built (HOUSE screen). The spirit
// preview is computed with the same math as a gift, so the cost is
// visible BEFORE you pay it.
function dressWardrobe(g) {
  const owned = (S.status.owned_improvements || []).indexOf('dressing_room') >= 0;
  let h = '<div class="section-title">What she wears tonight</div>';
  if (!owned) {
    h += '<div class="card dim">Build the Dressing Room on the HOUSE screen ($350) and you can pick her outfit yourself. Until then, she dresses herself each morning.</div>';
    return h;
  }
  const pieces = g.dress_wardrobe || [];
  if (!pieces.length) {
    h += '<div class="card dim">She owns no outfits yet. Gift her a top or a bottom from the BOUTIQUE first.</div>';
    return h;
  }
  h += '<div class="dim" style="margin:-6px 0 10px">Picking a piece that is too revealing for her costs Spirit - the number on the button is what it costs, right now.</div><div class="grid">';
  for (const p of pieces) {
    const rev = p.revealing, tol = g.tolerance;
    const delta = rev <= tol ? p.favor : (rev <= tol + 2 ? Math.max(1, Math.floor(p.favor / 2)) : -(3 + (rev - tol)));
    h += '<div class="card' + (p.worn ? ' hl' : '') + '"><div class="row"><div class="grow"><b>' + esc(p.name) + '</b>' +
      '<div class="dim" style="font-size:12px">revealing ' + rev + ' - her comfort ' + tol + '</div></div>' +
      (p.worn ? '<span class="badge good">Wearing tonight</span>'
              : '<button class="btn gold small" data-act="dress_do" data-girl="' + esc(g.first) + '" data-idx="' + p.idx + '">Put it on' + (delta ? ' (' + (delta > 0 ? '+' : '') + delta + ' Spirit)' : '') + '</button>') +
      '</div></div>';
  }
  h += '</div>';
  return h;
}

function dressKeepsakeViewer(g) {
  const ks = (g && g.keepsakes) || [];
  if (!ks.length) {
    return '<div class="card dim center" style="padding:40px;margin-top:4px">' + esc(g.first) + ' has no keepsakes yet.<br><span class="dim">Take her on a date and the moments will keep themselves.</span></div>';
  }
  // clamp the cursor (a quit or a reset can shrink the list under us)
  if (dressState.idx >= ks.length) dressState.idx = ks.length - 1;
  if (dressState.idx < 0) dressState.idx = 0;
  const ksx = ks[dressState.idx];
  const bfiles = ksx.beat_files || {};
  // v0.7.50: a developed beat opens IN the big viewer. Before this, a
  // developed closer/scandal existed only as a strip thumbnail whose button
  // re-developed it - the beat could be won but never seen. Re-developing
  // moved to an explicit button inside the beat view.
  const bview = dressState.ksbeat && bfiles[dressState.ksbeat] ? dressState.ksbeat : null;
  let h = '<div class="dress-viewer card">';
  if (bview) {
    const bfile = bfiles[bview];
    h += '<div class="dress-caption"><span class="dress-title">' + esc(ksx.name || '') + '</span>' +
      '<span class="dim"> - the ' + bview + ' beat &nbsp;(Night ' + (ksx.day == null ? '?' : ksx.day) + ')</span></div>';
    h += '<img loading="lazy" decoding="async" class="bigimg dress-img" src="' + ghAsset('/images/' + esc(bfile) + '?t=' + encodeURIComponent(bfile)) + '" alt="' + esc((ksx.name || 'keepsake') + ' - ' + bview + ' beat') + '">';
    h += '<div class="btnrow center" style="margin-top:14px">' +
      (S.image_enabled
        ? '<button class="btn rose small" data-act="gen_keepsake" data-girl="' + esc(g.first) + '" data-idx="' + dressState.idx + '" data-beat="' + bview + '" data-regen="1">Re-develop</button>'
        : '') +
      '<button class="btn small" data-act="ksbeat_view" data-beat="">Back to the memory</button></div>';
  } else {
    h += '<div class="dress-caption"><span class="dress-title">' + esc(ksx.name || '') + '</span>' +
      '<span class="dim"> - Night ' + (ksx.day == null ? '?' : ksx.day) +
      ' &nbsp;(' + (dressState.idx + 1) + ' of ' + ks.length + ')</span></div>';
    h += ksx.file
      ? '<img loading="lazy" decoding="async" class="bigimg dress-img" src="' + ghAsset('/images/' + esc(ksx.file) + '?t=' + encodeURIComponent(ksx.file)) + '" alt="' + esc(ksx.name || 'keepsake') + '">'
      : '<div class="bigimg placeholder">Not developed yet - develop the picture below.</div>';
    h += '<div class="btnrow center" style="margin-top:14px">' +
      '<button class="btn small" data-act="dress_nav" data-dir="-1"' + (dressState.idx === 0 ? ' disabled' : '') + '>&#9664; Previous</button>';
    if (S.image_enabled) {
      h += ksx.file
        ? '<button class="btn rose small" data-act="gen_keepsake" data-girl="' + esc(g.first) + '" data-idx="' + dressState.idx + '" data-regen="1">Re-generate</button>'
        : '<button class="btn gold small" data-act="gen_keepsake" data-girl="' + esc(g.first) + '" data-idx="' + dressState.idx + '">Develop picture</button>';
    }
    h += '<button class="btn small" data-act="dress_nav" data-dir="1"' + (dressState.idx === ks.length - 1 ? ' disabled' : '') + '>Next &#9654;</button></div>';
  }
  // beats (v0.7.51): the unlock IS the read count - two moments open the
  // closer, a perfect three open the scandal. Legacy memories carry no
  // reads; the snapshot resolves them through the old tier promise. A
  // developed beat VIEWS (v0.7.50); an undeveloped one develops on click.
  // Developed beats stay visible even if image gen is off later.
  const beats = [];
  const kreads = ksx.reads != null ? ksx.reads : ((ksx.tier || 1) >= 2 ? 3 : 2);
  if (bfiles.closer || (kreads >= 2 && S.image_enabled)) beats.push('closer');
  if (bfiles.scandal || (kreads >= 3 && S.image_enabled)) beats.push('scandal');
  if (beats.length) {
    h += '<div class="dress-strip" style="margin-top:8px">';
    for (const b of beats) {
      const bf = bfiles[b];
      h += bf
        ? '<button class="dress-thumb' + (bview === b ? ' active' : '') + '" data-act="ksbeat_view" data-beat="' + b + '" title="View the ' + b + ' beat">' +
          '<img loading="lazy" decoding="async" src="' + ghAsset('/images/' + esc(bf)) + '" alt=""></button>'
        : '<button class="dress-thumb" data-act="gen_keepsake" data-girl="' + esc(g.first) + '" data-idx="' + dressState.idx + '" data-beat="' + b + '" title="Develop the ' + b + ' beat">' +
          '<span class="dim">' + (b === 'closer' ? 'C' : 'S') + '</span></button>';
    }
    h += '</div>';
  }
  // filmstrip
  h += '<div class="dress-strip">';
  ks.forEach((k, i2) => {
    h += '<button class="dress-thumb' + (i2 === dressState.idx ? ' active' : '') + '" data-act="dress_sel" data-idx="' + i2 + '" title="' + esc(k.name || '') + '">' +
      (k.file ? '<img loading="lazy" decoding="async" src="' + ghAsset('/images/' + esc(k.file)) + '" alt="">' : '<span class="dim">?</span>') + '</button>';
  });
  h += '</div></div>';
  return h;
}

function dressPicViewer(g, open) {
  const n = open.beats.length;
  const genAct = open.kind === 'shoot' ? 'shoot_gen' : 'pic_gen';
  if (dressState.beat >= n) dressState.beat = 0;
  if (dressState.beat < 0) dressState.beat = 0;
  let h = '<div class="dress-viewer card" style="margin-top:4px">';
  h += '<div class="dress-caption"><span class="dress-title">' + esc(open.name) + '</span>' +
    '<span class="dim"> - frame ' + (dressState.beat + 1) + ' of ' + n +
    (open.last_day ? ' &nbsp;- last shot Night ' + open.last_day : '') + '</span></div>';
  const f = (open.files || [])[dressState.beat] || null;
  h += f
    ? '<img loading="lazy" decoding="async" class="bigimg dress-img" src="' + ghAsset('/images/' + esc(f) + '?t=' + encodeURIComponent(f)) + '" alt="' + esc(open.name) + ' frame ' + (dressState.beat + 1) + '">'
    : '<div class="bigimg placeholder">Frame ' + (dressState.beat + 1) + ' not developed yet.</div>';
  h += '<div class="btnrow center" style="margin-top:14px">' +
    '<button class="btn small" data-act="pic_nav" data-dir="-1"' + (dressState.beat === 0 ? ' disabled' : '') + '>&#9664; Previous</button>';
  if (S.image_enabled) {
    h += f
      ? '<button class="btn rose small" data-act="' + genAct + '" data-girl="' + esc(g.first) + '" data-id="' + esc(open.id) + '" data-beat="' + dressState.beat + '" data-regen="1">Re-generate</button>'
      : '<button class="btn gold small" data-act="' + genAct + '" data-girl="' + esc(g.first) + '" data-id="' + esc(open.id) + '" data-beat="' + dressState.beat + '">Develop frame</button>';
  }
  h += '<button class="btn small" data-act="pic_nav" data-dir="1"' + (dressState.beat === n - 1 ? ' disabled' : '') + '>Next &#9654;</button>' +
    '<button class="btn small danger" data-act="pic_close">Close</button></div>';
  h += '<div class="dress-strip">';
  for (let b = 0; b < n; b++) {
    const bf = (open.files || [])[b] || null;
    h += '<button class="dress-thumb' + (b === dressState.beat ? ' active' : '') + '" data-act="pic_sel" data-beat="' + b + '">' +
      (bf ? '<img loading="lazy" decoding="async" src="' + ghAsset('/images/' + esc(bf)) + '" alt="">' : '<span class="dim">' + (b + 1) + '</span>') + '</button>';
  }
  h += '</div></div>';
  return h;
}

// room nights: the shots you kept from the nights that were hers. Every
// kept entry already carries its file - capture happens before Keep.
function dressRoomLog(g) {
  const log = g.room_log || [];
  if (!log.length) return '';
  let h = '<div class="section-title" style="margin-top:22px">Room nights</div>';
  h += '<div class="dim" style="margin-bottom:8px">The moments you kept from the nights that were yours.</div>';
  h += '<div class="grid wide">';
  for (const r of log) {
    h += '<div class="card" style="padding:8px">' +
      (r.file ? '<img loading="lazy" decoding="async" src="' + ghAsset('/images/' + esc(r.file) + '?t=' + encodeURIComponent(r.file)) + '" style="width:100%;border-radius:8px" alt="">' : '') +
      '<div class="dim" style="font-size:11px;margin-top:6px">Night ' + (r.day == null ? '?' : r.day) +
      (r.direction ? ' &middot; ' + esc(r.direction) : '') + '</div></div>';
  }
  h += '</div>';
  return h;
}

// her looks: the set bonuses. Complete looks glow; incomplete ones show
// exactly which pieces are missing, so the boutique reads as a to-do list.
function dressSets(g) {
  const sets = g.sets || [];
  if (!sets.length) return '';
  const done = sets.filter(function (s) { return s.complete; }).length;
  let h = '<div class="section-title" style="margin-top:22px">Her looks</div>';
  h += '<div class="dim" style="margin-bottom:8px">Complete looks are unmistakably hers - ' +
    done + ' of ' + sets.length + ' pulled together.</div>';
  h += '<div class="grid wide">';
  for (const s of sets) {
    h += '<div class="card' + (s.complete ? ' hl' : ' dim-card') + '"><b>' + esc(s.name) + '</b>' +
      (s.complete ? ' <span class="badge good">complete</span>' : '') +
      '<div class="dim" style="font-size:12px;font-style:italic;margin:4px 0">' + esc(s.blurb) + '</div>' +
      (s.complete ? '' : '<div class="girl-sub">Still needs: ' + s.missing.map(esc).join(', ') + '</div>') +
      '</div>';
  }
  h += '</div>';
  return h;
}

// ---- regulars in the Dressing Room: each regular's bar, story beats, and
// the scenario moment - rendered when the player develops it. The scenario
// is the image hook: a regular's night is a STORY, and the story has a
// picture. ----
function dressRegulars(g) {
  const regs = S.regulars || [];
  if (!regs.length) return '';
  let h = '<div class="section-title" style="margin-top:22px">Regulars</div>';
  h += '<div class="grid wide">';
  for (const r of regs) {
    const gone = (r.satisfaction || 0) <= 0;
    const his = r.favourite_girl === g.first;
    h += '<div class="card' + (gone ? ' dim-card' : '') + (his ? ' hl' : '') + ' reg-card"><div class="grow">' +
      '<b>' + esc(r.name) + '</b>' +
      (gone ? ' <span class="badge bad">stopped coming</span>'
            : his ? ' <span class="badge rose">his girl</span>'
            : ' <span class="badge">regular</span>') +
      '<div class="girl-sub" style="font-style:italic">' + esc(r.blurb) + '</div>' +
      satBar(r.satisfaction || 0) +
      '<div class="dim" style="margin-top:6px;font-size:12px">' + r.visits + ' visit' + (r.visits === 1 ? '' : 's') +
      (r.last_visit ? ' - last seen Night ' + r.last_visit : '') +
      (r.favourite_girl ? ' - his girl: <b class="gold-text">' + esc(r.favourite_girl) + '</b>' : '') + '</div>' +
      '</div></div>';
    // the scenario moment: developed renders live here
    if (r.scenario) {
      h += '<div class="card" style="margin-top:8px"><div class="row"><div class="grow">' +
        '<b>' + esc(r.scenario.title) + '</b> <span class="dim">- ' + esc(r.name) + ' - scenario</span>' +
        '<div class="girl-sub" style="margin-top:4px">' + esc(r.scenario.text) + '</div>';
      if (r.scenario_file) {
        h += '<img loading="lazy" decoding="async" class="bigimg" style="margin-top:10px" src="' + ghAsset('/images/' + esc(r.scenario_file) + '?t=' + encodeURIComponent(r.scenario_file)) + '" alt="' + esc(r.scenario.title) + '">';
      }
      if (S.image_enabled) {
        h += '<div class="btnrow" style="margin-top:10px">' +
          (r.scenario_file
            ? '<button class="btn rose small" data-act="gen_regular" data-id="' + esc(r.id) + '" data-regen="1">Re-generate scene</button>'
            : '<button class="btn gold small" data-act="gen_regular" data-id="' + esc(r.id) + '">Develop scene</button>') +
          '</div>';
      }
      h += '</div></div></div>';
    }
  }
  h += '</div>';
  return h;
}

async function genRegularScene(id, regen) {
  showProgress((regen ? 'Re-developing ' : 'Developing ') + 'the scene... this can take a minute.');
  const r = await api('/api/image', { kind: 'regular_scenario', regular_id: id, regen: !!regen });
  hideProgress();
  if (r) {
    toast('Scene developed.', true);
    lastSig = ''; refresh();
  }
}

// ---- pictorials: the sequences. Unlocked ones are shoots - pure memory,
// no gameplay bonuses (v0.7.44); locked ones show what stands between
// her and the set. Developed beats persist in the manifest, so the filmstrip
// survives page refreshes. ----
function dressPictorials(g) {
  const pics = g.pictorials || [];
  if (!pics.length) return '';
  let h = '<div class="section-title">Pictorials</div>';
  h += '<div class="grid wide">';
  for (const p of pics) {
    if (p.unlocked || p.shot) {
      h += '<div class="card pic-card"><div class="row">' +
        '<div class="grow"><div class="girl-name">' + esc(p.name) + '</div>' +
        '<div class="girl-sub">' + esc(p.blurb) + '</div>' +
        '<div class="dim" style="margin-top:4px;font-size:12px">' + p.beats.length + ' frames' +
        (p.files ? ' - ' + p.files.filter(Boolean).length + ' developed' : '') +
        (p.last_day ? ' - last shot Night ' + p.last_day : ' - never shot') + '</div></div>' +
        '<div style="display:flex;flex-direction:column;gap:6px;align-items:flex-end">' +
        '<button class="btn teal small" data-act="pic_view" data-girl="' + esc(g.first) + '" data-id="' + esc(p.id) + '">View album</button>' +
        (p.can_shoot
          ? '<button class="btn gold small" data-act="pic_shoot" data-girl="' + esc(g.first) + '" data-id="' + esc(p.id) + '">Shoot</button>'
          : p.cooldown_why
            ? '<button class="btn gold small" disabled title="' + esc(p.cooldown_why) + '">' + esc(p.cooldown_why) + '</button>'
            : p.shot
              ? '<span class="dim" style="font-size:11px" title="' + esc(p.why) + '">album yours - a re-shoot needs: ' + esc(p.why) + '</span>'
              : '<span class="dim" style="font-size:11px" title="' + esc(p.why) + '">re-shoot: ' + esc(p.why) + '</span>') +
        '</div>' +
        '</div></div>';
    } else {
      h += '<div class="card dim-card pic-card"><div class="row">' +
        '<div class="grow"><div class="girl-name dim-text">' + esc(p.name) + '</div>' +
        '<div class="girl-sub">' + esc(p.blurb) + '</div>' +
        '<div class="dim" style="margin-top:4px;font-size:12px">Locked - needs: ' + esc(p.why) + '</div></div>' +
        '</div></div>';
    }
  }
  h += '</div>';
  return h;
}

// ---- photoshoots (v0.7.54) ----
// Booking lives on the roster; the albums live in the Dressing Room.

function shootSheet(first) {
  const g = S.staff.find((x) => x.first === first);
  const shoots = (g && g.shoots) || [];
  let h = '<div class="sheet-title">Book a photoshoot for ' + esc(first) + '</div>';
  h += '<div class="dim" style="margin-bottom:10px">You pay the studio. She gets paid when the shoot is done. Three photographs come back for her album - but a shoot outside her comfort costs her Spirit. Develop the pictures in the Dressing Room.</div>';
  for (const sh of shoots) {
    if (sh.can_shoot || sh.shot) {
      h += '<div class="card" style="margin-bottom:8px"><div class="row"><div class="grow"><b>' + esc(sh.name) + '</b>' +
        '<div class="dim">' + esc(sh.blurb) + '</div>' +
        '<div class="dim" style="margin-top:4px;font-size:12px">Studio $' + sh.studio_fee + ' - she earns $' + sh.her_fee +
        (sh.shot ? ' - last shot Night ' + sh.last_day : '') + '</div></div>' +
        '<div style="display:flex;flex-direction:column;gap:6px">' +
        (sh.can_shoot
          ? '<button class="btn gold small" data-act="shoot_book" data-girl="' + esc(first) + '" data-id="' + esc(sh.id) + '">' + (sh.shot ? 'Shoot again' : 'Book') + '</button>'
          : '<button class="btn gold small" disabled title="' + esc(sh.cooldown_why) + '">' + esc(sh.cooldown_why) + '</button>') +
        (sh.shot
          ? '<button class="btn teal small" data-act="shoot_view" data-girl="' + esc(first) + '" data-id="' + esc(sh.id) + '">Album</button>'
          : '') +
        '</div></div></div>';
    } else {
      h += '<div class="card dim-card" style="margin-bottom:8px"><div class="row"><div class="grow"><div class="girl-name dim-text">' + esc(sh.name) + '</div>' +
        '<div class="dim">' + esc(sh.blurb) + '</div>' +
        '<div class="dim" style="margin-top:4px;font-size:12px">Locked - ' + esc(sh.why) + '</div></div></div></div>';
    }
  }
  h += '<div class="btnrow"><button class="btn small" onclick="closeSheet()">Close</button></div>';
  openSheet(h);
}

function shootRefusedSheet(first, r) {
  let h = '<div class="sheet-title">She refuses</div>';
  h += '<div class="card dim" style="margin-bottom:10px">' + esc(first) + ' will not pose for ' + esc(r.name) +
    '. The studio fee ($' + r.fee_lost + ') is gone either way.</div>';
  h += '<div class="btnrow"><button class="btn danger" data-act="shoot_press" data-girl="' + esc(first) + '">Press her</button>' +
    '<button class="btn small" data-act="shoot_drop" data-girl="' + esc(first) + '">Let it go</button></div>';
  openSheet(h);
}

function dressShoots(g) {
  const visible = ((g && g.shoots) || []).filter((sh) => sh.shot);
  if (!visible.length) return '';
  let h = '<div class="section-title">Photoshoots</div>';
  h += '<div class="grid wide">';
  for (const sh of visible) {
    h += '<div class="card pic-card"><div class="row"><div class="grow"><div class="girl-name">' + esc(sh.name) + '</div>' +
      '<div class="girl-sub">' + esc(sh.blurb) + '</div>' +
      '<div class="dim" style="margin-top:4px;font-size:12px">' + sh.beats.length + ' frames' +
      (sh.files ? ' - ' + sh.files.filter(Boolean).length + ' developed' : '') +
      ' - last shot Night ' + sh.last_day + '</div></div>' +
      '<div style="display:flex;flex-direction:column;gap:6px;align-items:flex-end">' +
      '<button class="btn teal small" data-act="shoot_view" data-girl="' + esc(g.first) + '" data-id="' + esc(sh.id) + '">View album</button>' +
      (sh.can_shoot
        ? '<button class="btn gold small" data-act="shoot_book" data-girl="' + esc(g.first) + '" data-id="' + esc(sh.id) + '">Shoot again</button>'
        : '') +
      '</div></div></div>';
  }
  h += '</div>';
  return h;
}

async function genShootFrame(girl, id, beat, regen) {
  showProgress((regen ? 'Re-developing ' : 'Developing ') + 'frame ' + (beat + 1) + '... this can take a minute.');
  const r = await api('/api/image', { kind: 'shoot', girl: girl, pic_id: id, beat: beat, regen: !!regen });
  hideProgress();
  if (r) {
    toast('Frame developed.', true);
    lastSig = ''; refresh();
  }
}

async function shootPictorial(girl, id) {
  const r = await api('/api/pictorial', { girl: girl, id: id });
  if (!r) return;
  dressState.pic = id; dressState.beat = 0;
  toast(r.first_time ? (r.name + " - the House will be talking about this one.") : (r.name + " - shot."), true);
  lastSig = ''; refresh();
}

async function genPictorialFrame(girl, id, beat, regen) {
  showProgress((regen ? 'Re-developing ' : 'Developing ') + 'frame ' + (beat + 1) + '... this can take a minute.');
  const r = await api('/api/image', { kind: 'pictorial', girl: girl, pic_id: id, beat: beat, regen: !!regen });
  hideProgress();
  if (r) {
    toast('Frame developed.', true);
    lastSig = ''; refresh();
  }
}

async function genKeepsake(girl, idx, regen, beat) {
  const what = beat ? 'the ' + beat + ' beat' : 'the memory';
  showProgress((regen ? 'Re-developing ' : 'Developing ') + what + '... this can take a minute.');
  const r = await api('/api/image', { kind: 'keepsake', girl: girl, ks_index: idx, regen: !!regen, beat: beat || undefined });
  hideProgress();
  if (r) { toast('The memory is developed.', true); if (beat) dressState.ksbeat = beat; lastSig = ''; refresh(); }
}

// ---- modals ----
function openSheet(html) {
  modalOpen = true;
  clearTimeout(openSheet._t);  // cancel any pending close animation
  const ov = $('#overlay');
  const sh = $('#sheet');
  ov.classList.remove('closing');
  sh.innerHTML = html;
  ov.classList.remove('hidden');
  sh.style.animation = 'none';  // restart sheet-in even when swapping sheet->sheet
  void sh.offsetWidth;
  sh.style.animation = '';
}
function closeSheet() {
  if (!modalOpen) return;
  modalOpen = false;
  const ov = $('#overlay');
  if (ov.classList.contains('hidden')) return;
  ov.classList.add('closing');  // brief exit animation, then actually hide
  openSheet._t = setTimeout(() => {
    ov.classList.add('hidden');
    ov.classList.remove('closing');
  }, 170);
}
$('#overlay').addEventListener('click', (e) => { if (e.target.id === 'overlay') closeSheet(); });

function bookSheet(first) {
  const g = S.staff.find((x) => x.first === first);
  if (!g) return;
  const blind = !!(S.status && S.status.night_open);
  // During the night, use night_staff (which has the refuses list)
  const ng = blind ? (S.night_staff || []).find((x) => x.first === first) : null;
  let h = '<div class="sheet-title">Book ' + esc(g.name) + '</div>';
  if (blind) h += '<div class="dim" style="margin-bottom:8px">You know her types. You do not know his wallet.</div>';
  if (blind) {
    const refuses = ng ? (ng.refuses || []) : [];
    for (const svc of S.services) {
      const blocked = svc.tags.some((t) => refuses.includes(t));
      let tags = '';
      for (const t of svc.tags) tags += '<span class="badge">' + esc(t.replace(/_/g, ' ')) + '</span>';
      h += '<div class="card" style="margin-bottom:8px"><div class="row"><div class="grow"><b>' + esc(svc.name) + '</b> ' +
        '<span class="money">$' + svc.price + '</span>' +
        '<div style="margin-top:6px">' + tags + '</div></div>' +
        (blocked
          ? '<button class="btn small" disabled>Refuses</button>'
          : '<button class="btn small gold" data-act="pick_service" data-girl="' + esc(first) + '" data-svc="' + svc.id + '">Choose</button>') +
        '</div></div>';
    }
    openSheet(h);
    return;
  }
  for (const svc of S.services) {
    const refuses = svc.tags.some((t) => g.stances[t] === -2);
    const vals = svc.tags.map((t) => g.stances[t] == null ? 0 : g.stances[t]);
    const avg = vals.reduce((a, b) => a + b, 0) / vals.length;
    const loved = avg >= 1.5;
    const toll = svc.intensity === 'light' ? 2 : 4;
    const spiritTxt = loved ? '+5 Spirit (she loves this)'
      : '-' + toll + ' Spirit' + (svc.intensity === 'intense' ? ' (intense)' : '');
    const spiritCls = loved ? 'good' : (svc.intensity === 'intense' ? 'bad' : 'warn');
    h += '<div class="card" style="margin-bottom:8px"><div class="row"><div class="grow"><b>' + esc(svc.name) + '</b> ' +
      '<span class="money">$' + svc.price + '</span><div class="dim"><span class="badge ' + spiritCls + '">' + spiritTxt + '</span></div>' +
      '<div>' + stanceBadge(g, svc) + '</div></div>' +
      (refuses
        ? '<button class="btn small" disabled>Refuses</button>'
        : '<button class="btn small gold" data-act="pick_service" data-girl="' + esc(first) + '" data-svc="' + svc.id + '">Choose</button>') +
      '</div></div>';
  }
  openSheet(h);
}

function clientSheet(first, svcId) {
  const g = S.staff.find((x) => x.first === first);
  const svc = S.services.find((s) => s.id === svcId);
  const blind = !!(S.status && S.status.night_open);
  const list = blind ? (S.night_clients || []) : S.clients;
  const booked = {};
  for (const b of S.bookings) booked[b.client] = b.girl;
  let h = '<div class="sheet-title">' + esc(svc.name) + ' - who is the client?</div>';
  if (blind) h += '<div class="dim" style="margin-bottom:8px">Whoever you put here, you cannot take back.</div>';
  for (const c of list) {
    const taken = booked[c.id];
    if (blind) {
      const ok = c.budget >= svc.price;
      let tags = '';
      for (const t of (c.tags || [])) tags += '<span class="badge">' + esc(t.replace(/_/g, ' ')) + '</span>';
      h += '<div class="card' + (c.regular ? ' reg-card' : '') + '" style="margin-bottom:8px"><div class="row"><div class="grow"><b>' + esc(c.name) + '</b>' +
        (c.regular ? ' <span class="badge rose">regular</span>' : '') +
        (taken ? ' <span class="badge good">already with ' + esc(taken) + '</span>' : '') +
        '<div class="girl-sub">Budget <span class="money">$' + c.budget + '</span></div>' +
        (c.regular && c.regular_satisfaction != null ? satBar(c.regular_satisfaction) : '') +
        (c.regular && c.regular_blurb ? '<div class="dim" style="font-size:12px;margin-top:4px;font-style:italic">' + esc(c.regular_blurb) + '</div>' : '') +
        reqLine(c, first) +
        '<div style="margin-top:6px">' + tags + '</div></div>' +
        '<button class="btn small' + (ok && !taken ? ' gold' : '') + '" data-act="confirm_book" data-girl="' + esc(first) + '" data-svc="' + svcId + '" data-client="' + c.id + '"' +
        (ok && !taken ? '' : ' disabled') + '>' + (taken ? 'Taken' : (ok ? 'Book' : 'Too poor')) + '</button></div></div>';
      continue;
    }
    const ok = c.budget >= svc.price;
    const overlap = c.tags.filter((t) => svc.tags.includes(t)).length;
    h += '<div class="card' + (c.regular ? ' reg-card' : '') + '" style="margin-bottom:8px"><div class="row"><div class="grow"><b>' + esc(c.name) + '</b> <span class="badge">' + esc(c.type) + '</span>' +
      (c.regular ? ' <span class="badge rose">regular</span>' : '') +
      (taken ? ' <span class="badge good">already with ' + esc(taken) + '</span>' : '') +
      '<div class="girl-sub">Budget $' + c.budget + (overlap ? ' - <span class="badge good">wants ' + overlap + ' of these tags</span>' : '') + '</div>' +
      (c.regular && c.regular_satisfaction != null ? satBar(c.regular_satisfaction) : '') +
      (c.regular && c.regular_blurb ? '<div class="dim" style="font-size:12px;margin-top:4px;font-style:italic">' + esc(c.regular_blurb) + '</div>' : '') +
      reqLine(c, first) + '</div>' +
      '<button class="btn small' + (ok && !taken ? ' gold' : '') + '" data-act="confirm_book" data-girl="' + esc(first) + '" data-svc="' + svcId + '" data-client="' + c.id + '"' +
      (ok && !taken ? '' : ' disabled') + '>' + (taken ? 'Taken' : (ok ? 'Book' : 'Too poor')) + '</button></div></div>';
  }
  openSheet(h);
}

function portraitSheet(first) {
  const g = S.staff.find((x) => x.first === first) || S.library.find((x) => x.first === first);
  if (!g) return;
  let h = '<div class="sheet-title">' + esc(g.name) + '</div>';
  var img = g.portrait_file
    ? '<img loading="lazy" decoding="async" class="bigimg" src="' + ghAsset('/images/' + esc(g.portrait_file) + '?t=' + encodeURIComponent(g.portrait_file)) + '" alt="' + esc(g.name) + '">'
    : '<div class="bigimg placeholder">No portrait yet - her gradient placeholder stands in.</div>';
  h += '<div class="center" style="margin-bottom:12px">' + img + '</div>';
  h += '<div class="lora-row"><label>LoRA tag</label>' +
    '<input type="text" id="lorainput" data-girl="' + esc(first) + '" value="' + esc(g.lora_tag || '') + '" placeholder="<lora:person:1>"> ' +
    '<span class="dim">applies to every portrait she gets - procgen or imported</span></div>';
  if (S.status.image_enabled) {
    h += '<div class="btnrow">' +
      '<button class="btn gold big" data-act="gen_portrait" data-girl="' + esc(first) + '">Generate portrait</button>' +
      '<button class="btn rose" data-act="regen_portrait" data-girl="' + esc(first) + '">Re-generate</button>' +
      '<button class="btn small danger" data-act="clear_portrait" data-girl="' + esc(first) + '">Clear image</button></div>';
    h += '<div class="dim center" style="margin-top:6px">Re-generate renders her a NEW image - a fresh roll, even from the same prompt. Clearing removes her image(s) so you can start over.</div>';
  } else {
    h += '<div class="dim center">Image generation is off - set enabled:true in gilded_hour/image_config.json</div>';
  }
  openSheet(h);
  wireLoraInput('lorainput', first, false);
}

function wireLoraInput(id, first, library) {
  const inp = document.getElementById(id);
  if (!inp) return;
  let saved = inp.value;  // what the server holds; only post actual edits
  const post = async function () {
    if (inp.value === saved) return;
    const r = await api('/api/lora', { girl: first, tag: inp.value, library: library });
    if (r !== null) {
      saved = inp.value;
      toast('LoRA tag saved for ' + first + '.', true);
      lastSig = ''; refresh();
    }
  };
  inp.addEventListener('change', post);
  inp.addEventListener('blur', post);
  inp.addEventListener('keydown', async function (ev) {
    if (ev.key === 'Enter') { ev.preventDefault(); await post(); inp.blur(); }
  });
}

async function saveLibraryLora(first, tag) {
  const r = await api('/api/lora', { girl: first, tag: tag, library: true });
  if (r !== null) { toast('LoRA tag saved for ' + first + '.', true); lastSig = ''; refresh(); }
}

async function saveLora(first, tag) {
  const r = await api('/api/lora', { girl: first, tag: tag });
  if (r !== null) { toast('LoRA tag saved for ' + first + '.', true); lastSig = ''; refresh(); }
}

function showProgress(text) {
  var el = document.getElementById('genprog');
  if (!el) {
    el = document.createElement('div');
    el.id = 'genprog';
    el.innerHTML = '<div class="genprog-box"><div class="spinner"></div><div id="genprogtxt"></div></div>';
    document.body.appendChild(el);
  }
  document.getElementById('genprogtxt').textContent = text;
  el.classList.remove('hidden');
}
function hideProgress() {
  var el = document.getElementById('genprog');
  if (el) el.classList.add('hidden');
}

async function genImage(kind, girl, regen) {
  const label = girl ? girl + "'s image" : 'The house background';
  showProgress((regen ? 'Re-generating ' : 'Generating ') + label + '... this can take a minute.');
  const r = await api('/api/image', { kind: kind, girl: girl, regen: !!regen });
  hideProgress();
  if (r) { toast('Image ready.', true); lastSig = ''; refresh(); }
}

async function genItem(id, regen) {
  showProgress((regen ? 'Re-generating ' : 'Generating ') + 'item preview... this can take a moment.');
  const r = await api('/api/image', { kind: 'item', item_id: id, regen: !!regen });
  hideProgress();
  if (r) { toast('Item preview ready.', true); lastSig = ''; refresh(); }
}

// Generate previews for every store item ONE AT A TIME (sequential) so we never
// flood the image backend with parallel requests. Stops early if one fails or
// the user navigates away (S changes).
async function genAllItems() {
  const items = (S && S.store) ? S.store.slice() : [];
  if (!items.length) return;
  let done = 0, failed = 0;
  for (const it of items) {
    if (it.image_file) { done++; continue; }  // already have one, skip
    showProgress('Generating item ' + (done + 1) + ' of ' + items.length + ': ' + it.name + '...');
    const r = await api('/api/image', { kind: 'item', item_id: it.id });
    if (r) { done++; lastSig = ''; refresh(); } else { failed++; }
  }
  hideProgress();
  toast('Generated ' + done + ' item preview' + (done === 1 ? '' : 's') + (failed ? ' (' + failed + ' failed)' : '') + '.', true);
}

async function clearImage(girl) {
  if (!confirm('Clear ' + (girl ? girl + "'s" : 'the house') + ' generated image(s)? The placeholder comes back until you generate again.')) return;
  const r = await api('/api/image_clear', { girl: girl || null });
  if (r) { toast('Cleared ' + r.removed + ' image(s).', true); lastSig = ''; refresh(); }
}

var chatState = null;  // {girl, scene, messages: [{role, content}], busy}

function chatInfoStrip(g) {
  // use the pair-aware worn list (the API's `wearing` field), NOT every
  // gifted item - a top with no bottom should not read as 'wearing' it
  var outfits = g.wearing || [];
  var h = '<div class="dim" style="margin-bottom:10px;font-size:12.5px">' +
    esc(g.stage) +
    (outfits.length ? ' - wearing: ' + esc(outfits.join(', ')) : '') +
    ' - ' + esc(g.appearance.hair) + ' hair, ' + esc(g.appearance.chest) + ', ' + esc(bodyHeight(g)) +
    ' - ' + esc(g.traits.join(', ')) + '</div>';
  return h;
}

function renderChat() {
  var box = document.getElementById('chatlog');
  if (!box || !chatState) return;
  var h = '';
  for (var i = 0; i < chatState.messages.length; i++) {
    var m = chatState.messages[i];
    var cls = m.role === 'user' ? 'msg user' : 'msg ai';
    h += '<div class="' + cls + '">' + esc(m.content).replace(/\n/g, '<br>') + '</div>';
  }
  if (chatState.busy) h += '<div class="msg ai dim">...she is thinking...</div>';
  box.innerHTML = h;
  box.scrollTop = box.scrollHeight;
}

function sessionSheet(first) {
  const g = S.staff.find((x) => x.first === first);
  if (!g) return;
  chatState = { girl: first, scene: 'session', messages: [], busy: false };
  let h = '<div class="sheet-title">' + esc(g.name) + '</div>';
  h += chatInfoStrip(g);
  h += '<div id="chatlog" class="chatlog"></div>';
  h += '<div class="row" style="margin-top:10px"><input id="chatinput" type="text" placeholder="Say something to her..." style="flex:1" ' +
    ' onkeydown="if(event.key===\'Enter\')chatSend()">' +
    '<button class="btn rose small" id="chatsend" onclick="chatSend()">Send</button></div>';
  h += '<div class="btnrow" style="margin-top:8px"><button class="btn gold small" data-act="gen_date_img" data-girl="' + esc(first) + '">Generate scene image</button>' +
    '<button class="btn rose small" data-act="regen_date_img" data-girl="' + esc(first) + '">Re-generate</button>' +
    '<button class="btn small" data-act="chat_clear" data-girl="' + esc(first) + '">Start fresh</button>' +
    '<button class="btn small" onclick="closeSheet()">Close</button></div>';
  if (!S.status.llm_enabled) {
    h += '<div class="dim center" style="margin-top:8px">Chat is off - set enabled:true in gilded_hour/llm_config.json (image gen works either way)</div>';
  }
  openSheet(h);
  renderChat();
  api('/api/session_load', { girl: first }).then((r) => {
    if (r && r.messages && chatState && chatState.girl === first) {
      chatState.messages = r.messages.filter((m) => m.role === 'user' || m.role === 'assistant');
      renderChat();
    }
  });
  var input = document.getElementById('chatinput');
  if (input) input.focus();
}

async function chatSend() {
  if (!chatState || chatState.busy) return;
  var input = document.getElementById('chatinput');
  var text = input ? input.value.trim() : '';
  if (!text) return;
  chatState.messages.push({ role: 'user', content: text });
  chatState.busy = true;
  if (input) input.value = '';
  renderChat();
  var r = await api('/api/session', { girl: chatState.girl, scene: chatState.scene, messages: chatState.messages });
  chatState.busy = false;
  if (r && r.reply) {
    chatState.messages.push({ role: 'assistant', content: r.reply });
  }
  renderChat();
}

// ---- conversation modal (talk VN, v0.6) ----
let convState = null;

function dateSheet(first) {
  const g = S.staff.find((x) => x.first === first);
  if (!g) return;
  const whyById = {};
  for (const dv of (g.date_venues || [])) whyById[dv.id] = dv.why;
  let h = '<div class="sheet-title">Pick a venue for ' + esc(first) + '</div>';
  h += '<div class="dim" style="margin-bottom:10px">You cover the cost. Three moments tonight - every read keeps one more photograph.</div>';
  for (const v of (S.venues || [])) {
    const why = whyById[v.id];
    if (why) {
      h += '<div class="card dim" style="margin-bottom:6px"><div class="row"><div class="grow"><b>' + esc(v.name) + '</b>' +
        '<div class="dim">' + esc(why) + '</div></div><span class="badge">Locked</span></div></div>';
    } else {
      const spiritTxt = v.spirit >= 0 ? '+' + v.spirit : '' + v.spirit;
      const rapTxt = v.rapport >= 0 ? '+' + v.rapport : '' + v.rapport;
      h += '<div class="card" style="margin-bottom:6px"><div class="row"><div class="grow"><b>' + esc(v.name) + '</b>' +
        '<div class="dim">$' + v.cost + ' - Spirit ' + spiritTxt + ', rapport ' + rapTxt + (v.edgy ? ' - the photo is the only prize' : '') + '</div></div>' +
        '<button class="btn rose small" data-act="date_go" data-girl="' + esc(first) + '" data-venue="' + esc(v.id) + '">Go</button></div></div>';
    }
  }
  h += '<div class="btnrow" style="margin-top:8px"><button class="btn small" onclick="closeSheet()">Cancel</button></div>';
  openSheet(h);
}

// ---- the evening out (v0.7.47): three moments, three tones each. The
// engine owns the shape and the scoring; the LLM dresses the options in the
// player's own voice when it can reach one. Read her and the memory keeps
// itself - one read opens the closer beat, three open the scandal beat, and
// a night where nothing landed costs her Spirit. ----
let dateState = null;

async function openDate(first, venueId) {
  const r = await api("/api/date_open", { girl: first, venue: venueId || undefined });
  if (!r) return;
  dateState = { girl: first, venue: r.venue, reads: 0 };
  await dateMomentStep(first);
}

async function dateMomentStep(first, feedbackHtml) {
  const m = await api("/api/date_moment", { girl: first });
  if (!m) return;
  const g = S.staff.find((x) => x.first === first);
  let h = '<div class="sheet-title">A night out - ' + esc(dateState.venue.name) + '</div>';
  h += '<div class="row" style="margin-bottom:6px">' + portrait(g, true) +
    '<div class="grow"><div class="girl-name">' + esc(g ? g.name : first) + '</div>' +
    '<div class="girl-sub">Moment ' + m.n + ' of ' + m.total +
    (dateState.reads ? ' - reads so far: ' + dateState.reads : '') + '</div></div></div>';
  h += '<div class="card hl" style="margin-bottom:10px;font-style:italic;font-size:15px">' +
    esc(m.scene || m.theme) + '</div>';
  if (m.tell) h += '<div class="dim" style="margin:-6px 0 10px;font-size:13px">' + esc(m.tell) + '</div>';
  if (feedbackHtml) h += feedbackHtml;
  for (let i = 0; i < m.options.length; i++) {
    h += '<div class="card" style="margin-bottom:8px"><div class="row"><div class="grow">' + esc(m.options[i]) + '</div>' +
      '<button class="btn gold small" data-act="date_pick" data-girl="' + esc(first) + '" data-idx="' + i + '">Say it</button></div></div>';
  }
  h += '<div class="btnrow" style="margin-top:8px"><button class="btn small" data-act="date_bye" data-girl="' + esc(first) + '">Call it a night</button></div>';
  openSheet(h);
}

async function datePick(first, idx) {
  const r = await api("/api/date_choose", { girl: first, idx: idx });
  if (!r) return;
  dateState.reads += r.read ? 1 : 0;
  if (r.done) { renderDateResolution(first, r); return; }
  const fb = '<div class="card" style="margin-bottom:10px"><b>' + esc(r.read_line) + '</b>' +
    (r.why && r.why.length ? '<div class="dim" style="font-size:12px;margin-top:4px">' + esc(r.why.join(" ")) + '</div>' : '') +
    (!r.read && r.miss_spirit ? '<div style="font-size:12px;margin-top:4px">Spirit ' + r.miss_spirit + (r.miss_rapport ? ', rapport ' + r.miss_rapport : '') + '</div>' : '') +
    (r.streak_photo ? '<div style="font-size:12px;margin-top:4px"><b>Streak - a bonus photograph is yours.</b></div>' : '') + '</div>';
  await dateMomentStep(first, fb);
}

function renderDateResolution(first, r) {
  const s = r.summary;
  let h = '<div class="sheet-title">The evening ends</div>';
  if (s.reads === 0) {
    h += '<div class="card hl" style="margin-bottom:10px">Not one moment landed. She will remember the silence. <b>(Spirit ' + s.spirit_delta + ')</b></div>';
  } else {
    h += '<div class="card hl" style="margin-bottom:10px"><b>' + s.reads + ' of 3 moments read.</b> (Spirit ' + (s.spirit_delta >= 0 ? '+' : '') + s.spirit_delta + ', rapport +' + s.rapport_gain + ')';
    // v0.7.51: one read, one photograph - say what the evening unlocked
    if (s.edgy) h += '<div style="margin-top:6px">Edgy night: the photo was the prize. Spirit and rapport paid the bill.</div>';
    if (s.streak_photo) h += '<div style="margin-top:6px"><b>Streak photo banked.</b></div>';
    h += '<div class="dim" style="margin-top:6px">' + (s.reads >= 3
      ? 'A perfect evening - the memory, the closer AND the scandal beat are hers to develop in the Dressing Room.'
      : (s.reads === 2
        ? 'The memory and the closer beat are hers to develop in the Dressing Room.'
        : 'The memory is hers to develop. One more perfect read would have opened the closer beat too.')) + '</div>';
    h += '</div>';
  }
  h += '<div class="btnrow">' + (S.image_enabled && s.keepsake ? '<button class="btn gold small" data-act="date_develop" data-girl="' + esc(first) + '">Develop the memory</button>' : '') +
    '<button class="btn small" onclick="closeSheet(); refresh();">Home</button></div>';
  openSheet(h);
}

async function dateBye(first) {
  const r = await api("/api/conversation_close", { girl: first });
  if (r) {
    closeSheet();
    toast("You call it a night early. The evening keeps its secret.", true);
    refresh();
  }
}

async function openRoom(first) {
  const r = await api("/api/room_open", { girl: first });
  if (!r) return;
  openConvModal(first, r.moves_left, "room", r.bonuses);
}

function talkSheet(first) {
  const g = S.staff.find((x) => x.first === first);
  if (!g) return;
  const conv = S.conversation;
  if (conv && conv.girl === first && conv.option) {
    openConvModal(first, conv.moves_left, "talk");
    return;
  }
  if (conv) { toast("You are already with " + conv.girl + " tonight"); return; }
  api("/api/conversation_open", { girl: first }).then((r) => {
    if (!r) return;
    let h = '<div class="sheet-title">Time with ' + esc(g.name) + '</div>';
    h += '<div class="dim" style="margin-bottom:12px">One conversation tonight - ' + r.turns +
      ' exchanges. Pick what you will talk about.</div>';
    for (const t of r.topics) {
      h += '<div class="card" style="margin-bottom:8px"><div class="row"><div class="grow"><b>' + esc(t.label) + '</b>' +
        '<div class="dim">' + esc(t.desc) + '</div></div>' +
        '<button class="btn rose small" data-act="conv_choose" data-girl="' + esc(first) + '" data-option="' + esc(t.option) + '">Start</button></div></div>';
    }
    h += '<div class="btnrow"><button class="btn small" onclick="closeSheet()">Not tonight</button></div>';
    openSheet(h);
  });
}

async function convChoose(first, option) {
  const r = await api("/api/conversation_choose", { girl: first, option: option });
  if (r) openConvModal(first, r.moves_left, "talk");
}

function openConvModal(first, movesLeft, kind, bonuses) {
  GHAudio.play('talk');
  const g = S.staff.find((x) => x.first === first);
  if (!g) return;
  convState = { girl: first, kind: kind || "talk", bonuses: bonuses || [],
                messages: [], busy: false, done: false,
                shots: [], shot: null };
  let h = '<div class="sheet-title">' + (convState.kind === "room" ? "The night is yours - " : "") + esc(g.name) + "</div>";
  if (convState.kind === "room" && convState.bonuses.length) {
    h += '<div class="dim" style="margin-bottom:6px">Extra time tonight: ' +
      esc(convState.bonuses.map((b) => b.label + " +" + b.n).join(", ")) + "</div>";
  }
  h += '<div class="row" style="margin-bottom:6px"><div class="grow dim">Moves left: <b id="convmoves">' + movesLeft + '</b></div>' +
    '<span id="convwarn" class="badge rose hidden"></span></div>';
  // v0.7.62: her portrait leads the conversation on the LEFT; the chat gets
  // the width. Generated close-ups (and room captures) render in this slot
  // instead of spawning a second image above the chat.
  h += '<div class="conv-stage">' +
    '<div class="conv-side">' + portrait(g, true) +
    '<div id="convimg" class="center"></div></div>' +
    '<div id="chatlog" class="chatlog"></div></div>';
  h += '<div class="row" style="margin-top:10px"><input id="chatinput" type="text" placeholder="Say something to her..." style="flex:1" ' +
    ' onkeydown="if(event.key===\'Enter\')convSend()">' +
    '<button class="btn rose small" id="chatsend" onclick="convSend()">Send</button></div>';
  if (convState.kind === "room" && S.status.image_enabled) {
    h += roomComposer(g);
  }
  h += '<div class="btnrow" style="margin-top:8px">' +
    (S.status.image_enabled && convState.kind !== "room"
      ? '<button class="btn gold small" onclick="convImage(false)">Generate close-up</button>' +
        '<button class="btn small" onclick="convImage(true)">Re-generate</button>'
      : "") +
    '<button class="btn small" onclick="convBye()">' +
    (convState.kind === "room" ? "Say goodbye - end the night (no reward)" : "Say goodbye") +
    "</button></div>";
  if (!S.status.llm_enabled) {
    h += '<div class="dim center" style="margin-top:8px">Her voice needs an LLM - set enabled:true in gilded_hour/llm_config.json</div>';
  }
  openSheet(h);
  renderConvChat();
  var input = document.getElementById("chatinput");
  if (input) input.focus();
}

function renderConvChat() {
  var box = document.getElementById("chatlog");
  if (!box || !convState) return;
  var h = '';
  for (var i = 0; i < convState.messages.length; i++) {
    var m = convState.messages[i];
    var cls = m.role === "user" ? "msg user" : "msg ai";
    h += '<div class="' + cls + '">' + esc(m.content).replace(/\n/g, "<br>") + '</div>';
  }
  if (convState.busy) h += '<div class="msg ai dim">...she is thinking...</div>';
  box.innerHTML = h;
  box.scrollTop = box.scrollHeight;
}

async function convBye() {
  if (!convState || convState.busy || convState.done) return;
  const r = await api("/api/conversation_close", { girl: convState.girl });
  if (!r) return;
  convState.done = true;
  const input = document.getElementById("chatinput");
  const send = document.getElementById("chatsend");
  if (input) input.disabled = true;
  if (send) send.disabled = true;
  const log = document.getElementById("chatlog");
  if (log) {
    let msg;
    if (convState.kind === "room") {
      msg = "You slip out early. The night keeps its secret - nothing gained, nothing lost.";
    } else if (convState.kind === "date") {
      msg = "You call it a night early. The evening keeps its secret - nothing gained, nothing lost.";
    } else {
      const sgn = r.delta >= 0 ? "+" : "";
      msg = "You say your goodbyes. (Spirit " + sgn + r.delta + ", rapport " + r.rapport + ")";
    }
    log.innerHTML += '<div class="msg ai dim">' + esc(msg) + "</div>";
    log.scrollTop = log.scrollHeight;
  }
  toast(convState.kind === "room" ? "The night ended early." : "Goodnight.", r.delta >= 0);
  refresh();
}

// ---- the room-night composer (v0.7.40) ----
// The engine owns who she is; the player owns the moment. Wardrobe is a
// row of checkboxes (uncheck to take a piece off), 'Nude' is the reverse
// check that strips the garments but keeps the jewelry, and the direction
// line is free text - or one tap of 'Develop the moment' and the LLM
// drafts it from the conversation you just had.

function roomComposer(g) {
  const pieces = g.room_pieces || [];
  let h = '<div class="card" style="margin-top:10px" id="roomcomposer">';
  h += '<div class="section-title" style="margin-top:0">The moment, as you see it</div>';
  h += '<div class="dim" style="margin-bottom:6px">Capture her as the night unfolds - or uncheck what comes off along the way.</div>';
  h += '<div class="row" style="flex-wrap:wrap;gap:8px;margin-bottom:8px">';
  h += '<label class="badge rose" style="cursor:pointer"><input type="checkbox" id="roomnude" onchange="roomNudeToggle()" style="margin-right:4px">Nude</label>';
  for (const p of pieces) {
    const cloth = p.kind === "outfit" ? ' data-roomcloth="1"' : '';
    h += '<label style="cursor:pointer;font-size:12px"><input type="checkbox" checked value="' + esc(p.name) + '"' + cloth + ' onchange="roomNudeToggle()" style="margin-right:3px">' + esc(p.name) + '</label>';
  }
  h += '</div>';
  h += '<div class="row" style="margin-bottom:6px"><input id="roomdir" type="text" placeholder="Describe the moment..." style="flex:1" onkeydown="if(event.key===\'Enter\')roomCapture(false)"></div>';
  h += '<div class="row" style="flex-wrap:wrap;gap:6px;margin-bottom:8px">';
  const chips = ["her back to you", "looking over her shoulder", "candlelight on her skin",
                 "caught mid-laugh", "lost in the moment", "head tilted back",
                 "close, whispering", "morning light through sheer curtains"];
  for (const c of chips) {
    h += '<button class="btn small" style="font-size:11px" data-chip="' + esc(c) + '" onclick="roomChip(this)">' + esc(c) + '</button>';
  }
  h += '</div>';
  h += '<div class="btnrow" style="flex-wrap:wrap">' +
    (S.status.llm_enabled ? '<button class="btn small" onclick="roomIdea()">Develop the moment</button>' : '') +
    '<button class="btn gold small" onclick="roomCapture(false)">Capture</button>' +
    '<button class="btn small" onclick="roomCapture(true)">Re-generate</button>' +
    '<button class="btn rose small" onclick="roomKeep()">Keep this one</button>' +
    '</div>';
  h += '<div id="roomstrip" class="dress-strip" style="margin-top:8px"></div>';
  h += '</div>';
  return h;
}

function roomNudeToggle() {
  // the reverse check: nude strips the garments but keeps the jewelry -
  // garment boxes gray out (state preserved), accessory boxes stay live
  const nudeEl = document.getElementById("roomnude");
  if (!nudeEl) return;
  document.querySelectorAll('[data-roomcloth]').forEach(function (cb) {
    cb.disabled = nudeEl.checked;
    if (cb.parentElement) cb.parentElement.classList.toggle("dim", nudeEl.checked);
  });
}

function roomChip(btn) {
  const inp = document.getElementById("roomdir");
  if (!inp) return;
  const c = btn.getAttribute("data-chip") || "";
  inp.value = inp.value ? inp.value.replace(/,?\s*$/, "") + ", " + c : c;
}

function roomChecked() {
  const keep = [];
  document.querySelectorAll('#roomcomposer input[type=checkbox]').forEach(function (cb) {
    if (cb.id !== "roomnude" && cb.checked && cb.value) keep.push(cb.value);
  });
  const nudeEl = document.getElementById("roomnude");
  return { keep: keep, nude: !!(nudeEl && nudeEl.checked) };
}

async function roomCapture(regen) {
  if (!convState) return;
  const w = roomChecked();
  const dirEl = document.getElementById("roomdir");
  const dir = dirEl ? dirEl.value : "";
  showProgress("Capturing the moment... this can take a minute.");
  const r = await api("/api/image", { kind: "room", girl: convState.girl,
    regen: !!regen, direction: dir, keep: w.keep, nude: w.nude });
  hideProgress();
  if (r) {
    convState.shots.push({ file: r.file, direction: dir, nude: w.nude });
    roomShow(convState.shots.length - 1);
    toast("The moment is yours.", true);
  }
}

function roomShow(i) {
  if (!convState || !convState.shots[i]) return;
  convState.shot = i;
  const s = convState.shots[i];
  convShowImg(s.file);
  const strip = document.getElementById("roomstrip");
  if (strip) {
    let h = '';
    convState.shots.forEach(function (sh, j) {
      h += '<button class="dress-thumb' + (j === i ? ' active' : '') +
        '" onclick="roomShow(' + j + ')"><img loading="lazy" decoding="async" src="' + ghAsset('/images/' + encodeURIComponent(sh.file)) + '" alt=""></button>';
    });
    strip.innerHTML = h;
  }
}

async function roomIdea() {
  if (!convState) return;
  showProgress("She is thinking of the moment...");
  const r = await api("/api/room_idea", { girl: convState.girl,
    messages: (convState.messages || []).slice(-10) });
  hideProgress();
  if (r && r.idea) {
    const inp = document.getElementById("roomdir");
    if (inp) inp.value = r.idea;
    toast("Her suggestion - edit it, or capture as it is.", true);
  }
}

async function roomKeep() {
  if (!convState || convState.shot == null || !convState.shots[convState.shot]) {
    toast("Capture a moment first");
    return;
  }
  const s = convState.shots[convState.shot];
  const r = await api("/api/room_keep", { girl: convState.girl, file: s.file,
    direction: s.direction, nude: s.nude });
  if (r) toast("Kept - it will wait for her in the Dressing Room.", true);
}

async function convImage(regen) {
  if (!convState) return;
  const kind = convState.kind === "date" ? "keepsake" : "conversation";
  showProgress("Generating the moment... this can take a minute.");
  const r = await api("/api/image", { kind: kind, girl: convState.girl, regen: !!regen });
  hideProgress();
  if (r) {
    convShowImg(r.file);
    toast("Image ready.", true);
  }
}

// The generated close-up replaces her card image in the conversation's
// portrait slot (v0.7.62). 'Show her card' switches back without regenerating.
function convShowImg(file) {
  const box = document.getElementById("convimg");
  if (!box) return;
  box.innerHTML = '<img loading="lazy" decoding="async" class="bigimg convimg" src="' + ghAsset('/images/' + encodeURIComponent(file)) +
    '?t=' + encodeURIComponent(file) + '" alt="' + esc(convState ? convState.girl : '') + '">' +
    '<div class="dim" style="margin-top:6px;font-size:12px"><a href="#" style="color:var(--gold)" onclick="convShowCard();return false;">Show her card</a></div>';
}

function convShowCard() {
  const box = document.getElementById("convimg");
  if (box) box.innerHTML = '';
}

async function convSend() {
  const input = document.getElementById("chatinput");
  if (!input || !convState || convState.busy || convState.done) return;
  const text = input.value.trim();
  if (!text) return;
  convState.messages.push({ role: "user", content: text });
  input.value = "";
  convState.busy = true;
  renderConvChat();
  const r = await api("/api/conversation_send", { girl: convState.girl, messages: convState.messages });
  convState.busy = false;
  if (!r) { renderConvChat(); return; }
  convState.messages.push({ role: "assistant", content: r.reply });
  const mv = document.getElementById("convmoves");
  if (mv) mv.textContent = r.moves_left;
  const warn = document.getElementById("convwarn");
  if (warn && r.moves_left === 1) {
    warn.textContent = "Last move - the night ends after this.";
    warn.classList.remove("hidden");
  }
  if (r.closed) {
    convState.done = true;
    const c = r.closed;
    const log = document.getElementById("chatlog");
    let msg;
    if (convState.kind === "room") {
      msg = "The night closes. (Spirit " + c.delta + ", rapport +" + (c.rapport_gain || 0) + ")";
    } else if (convState.kind === "date") {
      msg = "The evening ends. (Spirit " + (c.delta >= 0 ? "+" : "") + c.delta + ")" +
        (c.keepsake ? " A keepsake for the album." : "");
    } else {
      const sgn = c.delta >= 0 ? "+" : "";
      msg = "You part ways. (Spirit " + sgn + c.delta + ", rapport " + c.rapport + ")";
    }
    if (log) log.innerHTML += '<div class="msg ai dim">' + esc(msg) + "</div>";
    if (input) input.disabled = true;
    toast(convState.kind === "room" ? "The night was worth it."
          : (c.delta >= 0 ? "A good talk." : "That did not land."), c.delta >= 0);
  }
  renderConvChat();
  refresh();
}

function giftSheet(first) {
  if (!S.inventory.length) { toast('Your hands are empty - visit the Boutique'); return; }
  let h = '<div class="sheet-title">Give to ' + esc(first) + '</div>';
  S.inventory.forEach((it, i) => {
    h += '<div class="card" style="margin-bottom:8px"><div class="row"><div class="grow"><b>' + esc(it.name) + '</b>' +
      '<div class="dim">revealing ' + it.revealing + '/10</div></div>' +
      '<button class="btn rose small" data-act="gift" data-girl="' + esc(first) + '" data-idx="' + i + '">Give</button></div></div>';
  });
  openSheet(h);
}

function dismissSheet(first) {
  const others = S.staff.length - 1;
  let h = '<div class="sheet-title">Dismiss ' + esc(first) + '?</div>';
  h += '<div class="card dim" style="margin-bottom:10px">She leaves the House. Her gifts and her wage debt go with her.' +
    (others > 0 ? ' The other girls will hear about it - each of the ' + others + ' left loses a little Spirit.' : '') + '</div>';
  h += '<div class="btnrow"><button class="btn danger" data-act="dismiss_do" data-girl="' + esc(first) + '">Yes, dismiss her</button>' +
    '<button class="btn small" onclick="closeSheet()">Keep her</button></div>';
  openSheet(h);
}

// The gift log: everything she has received from the player, modest to
// bold. One heart marks the boldest gift she truly loved - a single mark
// the player can remember, DOAX-style, instead of a stat sheet.
function giftLogSheet(first) {
  const g = S.staff.find((x) => x.first === first);
  const items = (g && g.gifted) ? g.gifted.slice() : [];
  let h = '<div class="sheet-title">Gifts for ' + esc(first) + '</div>';
  if (!items.length) {
    h += '<div class="card dim">Nothing yet. She has not received a gift from you.</div>';
  } else {
    items.sort((a, b) => (a.revealing || 0) - (b.revealing || 0));
    let heart = -1;
    items.forEach((it, i) => {
      if (it.reaction === 'loved') heart = i;  // sorted, so the LAST loved is the boldest
    });
    h += '<div class="dim" style="margin-bottom:8px">Everything she has received, shy to bold. ' +
      'The heart marks the boldest gift she loved.</div>';
    items.forEach((it, i) => {
      h += '<div class="card" style="margin-bottom:6px"><div class="row"><div class="grow"><b>' +
        esc(it.name) + '</b>' + (i === heart ? ' <span class="heart">&#9829;</span>' : '') +
        '<div class="dim">' + esc((it.category || '').replace(/_/g, ' ')) +
        ' - revealing ' + (it.revealing || 0) + '/10</div></div></div></div>';
    });
  }
  h += '<div class="btnrow"><button class="btn gold small" onclick="closeSheet()">Close</button></div>';
  openSheet(h);
}

function salonSheet(first) {
  const g = S.staff.find((x) => x.first === first);
  let h = '<div class="sheet-title">Salon for ' + esc(first) + ' - $' + S.status.salon_cost + '</div>';
  h += '<div class="dim" style="margin-bottom:10px">Her hair is her hair. Changing it unasked costs Spirit - unless it happens to be exactly what she has been wanting. Pay attention when she talks.</div>';
  h += '<div class="dim" style="margin-bottom:4px"><b>Color</b> (current: ' + esc(g.appearance.hair) + ')</div>';
  h += '<div class="btnrow" style="flex-wrap:wrap;margin-bottom:12px">';
  for (const hair of S.hair_options) {
    h += '<button class="btn small" data-act="salon_do" data-girl="' + esc(first) + '" data-hair="' + esc(hair) + '">' + esc(hair) + '</button>';
  }
  h += '</div>';
  h += '<div class="dim" style="margin-bottom:4px"><b>Style</b> (current: ' + esc(g.appearance.hair_style || "?") + ')</div>';
  h += '<div class="btnrow" style="flex-wrap:wrap">';
  for (const style of (S.hair_style_options || [])) {
    h += '<button class="btn small" data-act="salon_do" data-girl="' + esc(first) + '" data-style="' + esc(style) + '">' + esc(style) + '</button>';
  }
  h += '</div>';
  openSheet(h);
}

function libReviewSheet(first) {
  const g = S.library.find((x) => x.first === first);
  if (!g) return;
  const V = S.vocab || {};
  let h = '<div class="sheet-title">' + esc(g.name) + ' - review her sheet</div>';
  h += '<div class="dim" style="margin-bottom:8px">The machine read her card - make it true. Anything wrong, fix it here before hiring.</div>';
  if (g.card && g.card.description) h += '<div class="card dim" style="font-size:12px;max-height:80px;overflow:auto">' + esc(g.card.description.slice(0, 300)) + '</div>';
  // appearance
  h += '<div class="section-title">Appearance</div><div class="stance-pick">';
  const sel = (label, id, opts, cur) => {
    let r = '<div class="stance-row"><span>' + label + '</span><select id="' + id + '">';
    for (const o of opts) r += '<option value="' + esc(o) + '"' + (o === cur ? ' selected' : '') + '>' + esc(o) + '</option>';
    return r + '</select></div>';
  };
  h += sel('Hair', 'libhair', V.hair || [], g.appearance.hair);
  h += sel('Chest', 'libchest', V.chest || [], g.appearance.chest);
  h += sel('Face', 'libface', V.face || [], g.appearance.face);
  h += sel('Gift taste', 'libgift', V.gifts || [], g.gift_taste);
  h += '<div class="stance-row"><span>Age</span><input type="number" id="libage" min="18" max="65" value="' + g.appearance.age + '" style="width:70px"></div>';
  h += '<div class="stance-row"><span>Heritage</span>' + heritageSelect(g) + '</div>';
  h += sel('Body', 'libbody', V.body || [], (g.appearance.body || [])[0] || 'average');
  h += sel('Height', 'libheight', V.height || ['short', 'average', 'tall'], g.appearance.height || 'average');
  h += '<div class="stance-row"><span>Revealing tolerance (0-10)</span><input type="number" id="libtol" min="0" max="10" value="' + (g.tolerance != null ? g.tolerance : 4) + '" style="width:70px"></div>';
  h += '</div>';
  // traits (multi-select chips)
  h += '<div class="section-title">Personality traits (up to 4)</div><div class="btnrow" style="flex-wrap:wrap;gap:6px">';
  for (const t of V.traits || []) {
    const on = (g.traits || []).includes(t);
    h += '<button class="btn small' + (on ? ' gold' : '') + '" data-act="lib_trait" data-trait="' + esc(t) + '" data-on="' + (on ? '1' : '0') + '">' + esc(t) + '</button>';
  }
  h += '</div>';
  // lora
  h += '<div class="lora-row" style="margin-top:10px"><label>LoRA tag</label>' +
    '<input type="text" id="liblorainput" data-girl="' + esc(first) + '" data-library="1" value="' + esc(g.lora_tag || '') + '" placeholder="<lora:person:1>"> ' +
    '<span class="dim">used when her portrait is generated after hiring</span></div>';
  // stances
  h += '<div class="section-title">Her stance on the menu</div><div class="stance-pick">';
  for (const t of S.tag_vocab) {
    h += '<div class="stance-row"><span>' + esc(t.replace(/_/g, ' ')) + '</span>' +
      '<select data-stance="' + t + '" data-first="' + esc(first) + '">';
    for (const v of [-2, -1, 0, 1, 2]) {
      h += '<option value="' + v + '"' + (g.stances[t] === v ? ' selected' : '') + '>' + S.stance_labels[v] + '</option>';
    }
    h += '</select></div>';
  }
  h += '</div><div class="btnrow"><button class="btn gold" data-act="lib_save" data-first="' + esc(first) + '">Save sheet</button></div>';
  openSheet(h);
  wireLoraInput('liblorainput', first, true);
}

// toggle a trait chip inside the open review sheet (no server round-trip until Save)
function libTraitToggle(btn) {
  const t = btn.dataset.trait;
  const on = btn.dataset.on === '1';
  const chips = Array.from(document.querySelectorAll('#sheet [data-act="lib_trait"]'));
  const active = chips.filter((c) => c.dataset.on === '1').length;
  if (!on && active >= 4) { toast('Up to four traits.', false); return; }
  btn.dataset.on = on ? '0' : '1';
  btn.classList.toggle('gold', !on);
}

function giftPickSheet(idx) {
  let h = '<div class="sheet-title">Give to whom?</div>';
  for (const g of S.staff) {
    h += '<div class="card" style="margin-bottom:8px"><div class="row">' + portrait(g) +
      '<div class="grow"><b>' + esc(g.name) + '</b><div class="dim">' + esc(g.temperament) + '</div></div>' +
      '<button class="btn rose small" data-act="gift" data-girl="' + esc(g.first) + '" data-idx="' + idx + '">Give</button></div></div>';
  }
  openSheet(h);
}

// a client's stated mood: gold italic on the card, with a badge saying who
// fits it right now (the girl being booked, if she fits, or the matchers)
function reqLine(c, girlFirst) {
  if (!c.request) return '';
  const fits = girlFirst && (c.request_matches || []).indexOf(girlFirst) >= 0;
  let badge;
  if (fits) badge = '<span class="badge good">' + esc(girlFirst) + ' fits</span>';
  else if (c.request_matches && c.request_matches.length) {
    badge = '<span class="badge teal">' + esc(c.request_matches.join(', ')) + ' fits</span>';
  } else {
    badge = '<span class="badge">no match tonight</span>';
  }
  return '<div style="margin-top:5px;font-style:italic;color:var(--gold);font-size:13px">' +
    esc(c.request.text) + ' ' + badge + '</div>';
}

// ---- night title card: one beat of ceremony before the doors lock ----
function showTitleCard(day) {
  GHAudio.play('night');
  GHAudio.night(true);
  let h = '<div class="title-card">' +
    '<div class="tc-night">NIGHT ' + day + '</div>' +
    '<div class="tc-sub">The doors lock. Book your girls, then close the house.</div>' +
    '<div class="btnrow"><button class="btn gold big" id="tc-go">OPEN THE DOORS</button></div></div>';
  openSheet(h);
  document.getElementById('tc-go').onclick = function () { closeSheet(); refresh(); };
}

// ---- word from the floor: one booked girl speaks before the doors close ----
// After the jobs are set and before the night resolves, ONE random booked
// girl gives a one-or-two-sentence take on tonight's assignment. The engine
// caches the pick, so a second press never rerolls who speaks. No bookings,
// no feedback - the night just closes.
async function closeTheHouse() {
  let fb = null;
  if ((S.bookings || []).length) {
    fb = await api('/api/job_feedback');
  }
  if (fb) { showFeedback(fb); return; }
  await finishClose();
}

async function finishClose() {
  const r = await api('/api/close_night');
  if (r) {
    closeSheet();
    showDigest(r.digest, r.results);
  }
}

function showFeedback(fb) {
  GHAudio.play('whisper');
  const g = (S.staff || []).find((x) => x.first === fb.first);
  let h = '<div class="sheet-title">Word from the floor</div>';
  h += '<div class="dim" style="margin-bottom:8px">One of your girls gives her take on the bookings before the doors close.</div>';
  if (g) {
    h += '<div class="row">' + portrait(g, true) + '<div class="grow"><div class="girl-name">' + esc(g.name) + '</div>' +
      '<div class="girl-sub">' + esc(fb.service) + ' for ' + esc(fb.client) + '</div></div></div>';
  }
  h += '<div class="card hl" style="margin-top:8px"><div style="font-style:italic;font-size:15px">"' + esc(fb.text) + '"</div></div>';
  h += '<div class="btnrow"><button class="btn gold big" id="fb-go">SEND HER IN</button></div>';
  openSheet(h);
  const els = document.querySelectorAll('#sheet .sheet-title, #sheet .card, #sheet .btnrow');
  els.forEach((c, i) => {
    c.style.animationDelay = (i * 80) + 'ms';
    c.classList.add('reveal');
  });
  document.getElementById('fb-go').onclick = function () { finishClose(); };
}

// ---- evening digest: the full nightly ledger ----
function showDigest(dg, results) {
  if (!dg) { refresh(); return; }
  GHAudio.night(false);  // dawn: the bed lifts back out of the muffle
  GHAudio.play('digest');
  // the foreclosure gets its own sting, layered under the closing bell
  if (dg.foreclosed) setTimeout(function () { GHAudio.duck(2.0); GHAudio.play('foreclosure'); }, 500);
  // the night's quality gets a voice (v0.7.45): a warm resolution when
  // everything landed, the ledger's sigh on bill night, a sparse minor fall
  // when nothing clicked. Bill outranks the outcome - the ledger is the
  // bigger story. Mixed/WORKABLE nights ride the plain bell alone.
  const outs = (results || []).map(function (r) { return r.outcome; });
  const hasBill = (dg.lines || []).some(function (l) { return l.kind === 'bill'; });
  if (!dg.foreclosed) {
    if (hasBill) {
      setTimeout(function () { GHAudio.duck(1.2); GHAudio.play('bill'); }, 800);
    } else if (outs.length && outs.indexOf('MISS') === -1 && outs.indexOf('MATCH') > -1) {
      setTimeout(function () { GHAudio.duck(1.0); GHAudio.play('goodnight'); }, 800);
    } else if (outs.indexOf('MISS') > -1 && outs.indexOf('MATCH') === -1) {
      setTimeout(function () { GHAudio.duck(1.0); GHAudio.play('missnight'); }, 800);
    }
  }
  // a girl stepped up a stage today: the rise chime, just after the bell
  if (dg.stage_advances && dg.stage_advances.length) {
    setTimeout(function () { GHAudio.duck(1.0); GHAudio.play('stage'); }, 1100);
  }
  // a new regular walked in: the door chime, a beat later
  if (dg.new_regular) {
    setTimeout(function () { GHAudio.play('arrival'); }, 1700);
  }
  const mark = { money: '$', match: '*', workable: '-', miss: 'x', warn: '!',
                 quit: 'x', bill: '$', quiet: '.', foreclose: '!' };
  let h = '<div class="sheet-title">' + (dg.foreclosed ? 'The morning after' : 'Night ' + dg.night + ' closes') + '</div>';

  // ---- the night's work: income and outcomes ----
  if (dg.total_house > 0) {
    h += '<div class="card hl" style="margin-bottom:8px"><div class="gold-text">The House earned <b class="money">$' +
      dg.total_house + '</b> tonight</div></div>';
  }
  for (const ln of (dg.lines || [])) {
    h += '<div class="card" style="margin-bottom:6px"><div class="row"><b style="min-width:20px">' +
      (mark[ln.kind] || '.') + '</b><div class="grow">' + esc(ln.text) + '</div></div></div>';
  }

  // ---- per-girl Spirit after the night ----
  const tags = [];
  for (const r of (results || [])) {
    const word = r.spirit_delta > 0 ? 'a good night' : (r.spirit_delta < 0 ? 'a rough night' : 'a quiet night');
    tags.push(esc(r.girl.split(' ')[0]) + ' <span class="dim">' + word + '</span>');
  }
  if (tags.length) h += '<div class="dim" style="margin:8px 0">' + tags.join(' &nbsp; ') + '</div>';

  // ---- the planning-phase ledger: gifts, talks, salon, hires, everything ----
  const ledger = dg.ledger || [];
  if (ledger.length) {
    h += '<div class="section-title" style="margin-top:10px">Before the doors opened</div>';
    for (const line of ledger) {
      h += '<div class="card" style="margin-bottom:4px"><div class="grow dim">' + esc(line) + '</div></div>';
    }
  }

  h += '<div class="btnrow"><button class="btn gold big" onclick="closeSheet(); refresh()">OK</button></div>';
  openSheet(h);
  // the evening's aftermath unfolds in sections: title, the money, the
  // night's work line by line, the girls' spirits, then what happened
  // before the doors opened - the OK button arrives last, with the news
  let delay = 0, inLedger = false;
  document.querySelectorAll('#sheet > *').forEach((c) => {
    if (c.classList.contains('sheet-title')) delay = 0;
    else if (c.classList.contains('section-title')) { inLedger = true; delay += 220; }
    else if (c.classList.contains('btnrow')) delay += 320;
    else if (c.classList.contains('dim')) delay += 170;
    else if (inLedger) delay += 90;
    else delay += 115;
    c.style.animationDelay = delay + 'ms';
    c.classList.add('reveal');
  });
}

// ---- actions ----
async function act(name, el) {
  const d = el.dataset;
  if (name === 'open_night') {
    const r = await api('/api/open_night');
    if (r !== null) { showTitleCard(S.status.day); }
  } else if (name === 'close_night') {
    await closeTheHouse();
  } else if (name === 'advance') {
    const r = await api('/api/advance');
    if (r) {
      closeSheet();
      showDigest(r.digest, r.results);
    }
  } else if (name === 'talk') { talkSheet(d.girl); }
  else if (name === 'conv_choose') { convChoose(d.girl, d.option); }
  else if (name === 'book') { bookSheet(d.girl); }
  else if (name === 'pick_service') { clientSheet(d.girl, d.svc); }
  else if (name === 'confirm_book') {
    const r = await api('/api/book', { girl: d.girl, service: d.svc, client: Number(d.client) });
    if (r !== null) { toast('Booked.', true, true); GHAudio.play('book'); closeSheet(); }
  } else if (name === 'unbook') { await api('/api/unbook', { idx: Number(d.idx) }); }
  else if (name === 'hire') {
    const r = await api('/api/hire', { idx: Number(d.idx) });
    if (r !== null) { toast('Welcome to the House.', true, true); GHAudio.play('confirm'); }
  } else if (name === 'reroll_starting') {
    const r = await api('/api/reroll', { slot: Number(d.slot) });
    if (r) toast('A new girl takes her place: ' + r.name + '.', true);
  }
  else if (name === 'buy') {
    const r = await api('/api/buy', { idx: Number(d.idx) });
    if (r !== null) { toast('Purchased.', true, true); GHAudio.play('cash'); }
  } else if (name === 'gift') {
    const r = await api('/api/gift', { girl: d.girl, idx: Number(d.idx) });  // idx always set by pickers
    if (r) { toast(r.note, r.delta >= 0); closeSheet(); }
  } else if (name === 'gift_pick') { giftPickSheet(Number(d.idx)); }
  else if (name === 'gift_sheet') { giftSheet(d.girl); }
  else if (name === 'gift_log') { giftLogSheet(d.girl); }
  else if (name === 'dismiss') { dismissSheet(d.girl); }
  else if (name === 'dismiss_do') {
    const r = await api('/api/dismiss', { girl: d.girl });
    if (r) { toast(r.dismissed + ' is gone.', false); closeSheet(); refresh(); }
  }
  else if (name === 'shoot_sheet') { shootSheet(d.girl); }
  else if (name === 'shoot_book') {
    const r = await api('/api/shoot', { girl: d.girl, id: d.id });
    closeSheet();
    if (r) {
      if (r.outcome === 'refused') { shootRefusedSheet(d.girl, r); }
      else {
        const msg = r.quality === 'great' ? 'She was a natural in front of the camera.'
          : r.quality === 'bored' ? 'She found the whole thing beneath her.'
          : r.quality === 'pressed' ? 'She posed under protest.'
          : 'She got through it, but it showed.';
        toast(msg, r.quality === 'great');
      }
      refresh();
    }
  }
  else if (name === 'shoot_press') {
    const r = await api('/api/shoot_press', {});
    closeSheet();
    if (r) {
      toast(r.outcome === 'walkout' ? r.name + ' walked out on the House.' : 'She posed under protest. It cost her.', false);
      refresh();
    }
  }
  else if (name === 'shoot_drop') {
    const r = await api('/api/shoot_drop', {});
    closeSheet();
    if (r) { toast('You let it go.', true); refresh(); }
  }
  else if (name === 'shoot_view') {
    screen = 'dressing'; dressState.first = d.girl; dressState.pic = d.id; dressState.beat = 0;
    closeSheet(); render();
  }
  else if (name === 'shoot_gen') { await genShootFrame(d.girl, d.id, Number(d.beat), d.regen === '1'); }
  else if (name === 'salon') { salonSheet(d.girl); }
  else if (name === 'salon_do') {
    const r = await api('/api/salon', { girl: d.girl, hair: d.hair, style: d.style });
    if (r) { toast(r.wish_hit ? 'Her whole face lights up.' : 'It is a bold choice.', r.wish_hit); closeSheet(); }
  } else if (name === 'view_portrait') { portraitSheet(d.girl); }
  else if (name === 'gen_portrait') { await genImage('portrait', d.girl, d.regen === '1'); }
  else if (name === 'gen_market_portrait') { await genImage('portrait', d.girl, d.regen === '1'); }
  else if (name === 'regen_portrait') { await genImage('portrait', d.girl, true); }
  else if (name === 'clear_portrait') { await clearImage(d.girl); }
  else if (name === 'gen_item') { await genItem(Number(d.id), d.regen === '1'); }
  else if (name === 'gen_all_items') { await genAllItems(); }
  else if (name === 'dress_do') { const r = await api('/api/dress', { girl: d.girl, idx: Number(d.idx) }); if (r) toast('Spirit ' + (r.delta > 0 ? '+' : '') + r.delta + ' - ' + r.note, r.delta >= 0); }
  else if (name === 'dress_pick') { dressState.first = d.girl; dressState.idx = 0; dressState.pic = null; dressState.beat = 0; dressState.ksbeat = null; render(); }
  else if (name === 'dress_sel') { dressState.idx = Number(d.idx); dressState.ksbeat = null; render(); }
  else if (name === 'dress_nav') { dressState.idx += Number(d.dir); dressState.ksbeat = null; render(); }
  else if (name === 'gen_keepsake') { await genKeepsake(d.girl, Number(d.idx), d.regen === '1', d.beat || ''); }
  else if (name === 'ksbeat_view') { dressState.ksbeat = d.beat || null; render(); }
  else if (name === 'date_pick') { await datePick(d.girl, Number(d.idx)); }
  else if (name === 'date_bye') { await dateBye(d.girl); }
  else if (name === 'date_develop') { await genKeepsake(d.girl, undefined, false, ''); }
  else if (name === 'pic_shoot') { await shootPictorial(d.girl, d.id); }
  else if (name === 'pic_view') { dressState.pic = d.id; dressState.beat = 0; render();
    // the album opens in the viewer up top - bring it into view
    const v = document.querySelector('.dress-viewer');
    if (v && v.scrollIntoView) v.scrollIntoView({ behavior: 'smooth', block: 'start' }); }
  else if (name === 'pic_gen') { await genPictorialFrame(d.girl, d.id, Number(d.beat), d.regen === '1'); }
  else if (name === 'pic_sel') { dressState.beat = Number(d.beat); render(); }
  else if (name === 'pic_nav') { dressState.beat += Number(d.dir); render(); }
  else if (name === 'pic_close') { dressState.pic = null; render(); }
  else if (name === 'gen_regular') { await genRegularScene(d.id, d.regen === '1'); }
  else if (name === 'gen_house') { await genImage('house', null, false); }
  else if (name === 'regen_house') { await genImage('house', null, true); }
  else if (name === 'clear_house') { await clearImage(null); }
  else if (name === 'gen_date_img') { await genImage('date', d.girl, false); }
  else if (name === 'regen_date_img') { await genImage('date', d.girl, true); }
  else if (name === 'build_room') {
    const r = await api('/api/build_room');
    if (r !== null) { toast('A new room is ready.', true, true); GHAudio.play('fanfare'); }
  } else if (name === 'buy_imp') {
    const r = await api('/api/buy_improvement', { id: d.id });
    if (r !== null) { toast('The House improves.', true, true); GHAudio.play('fanfare'); }
  } else if (name === 'date_go') { openDate(d.girl, d.venue);
  } else if (name === 'date') { dateSheet(d.girl);
  } else if (name === 'session') { openRoom(d.first); }
  else if (name === 'chat_clear') {
    if (confirm('Start the conversation over? Her saved transcript stays until her next reply.')) {
      chatState = { girl: d.girl, scene: 'session', messages: [], busy: false };
      renderChat();
    }
  } else if (name === 'lib_review') { libReviewSheet(d.first); }
  else if (name === 'lib_trait') { libTraitToggle(el); return; }
  else if (name === 'lib_save') {
    const stances = {};
    document.querySelectorAll('#sheet select[data-stance]').forEach((s) => { stances[s.dataset.stance] = Number(s.value); });
    const traits = [];
    document.querySelectorAll('#sheet [data-act="lib_trait"]').forEach((b) => { if (b.dataset.on === '1') traits.push(b.dataset.trait); });
    const gv = (id) => { const el2 = document.getElementById(id); return el2 ? el2.value : ''; };
    const appearance = {
      hair: gv('libhair'), chest: gv('libchest'), face: gv('libface'),
      age: Number(gv('libage')) || undefined,
      heritage: gv('libheritage'),
      body: [gv('libbody')],
      height: [gv('libheight')],
    };
    const tol = Number(gv('libtol'));
    const r = await api('/api/library_update', {
      first: d.first, stances, traits, appearance,
      tolerance: isNaN(tol) ? undefined : tol,
      gift_taste: gv('libgift'),
    });
    if (r !== null) {
      // flush any un-posted LoRA edit before the sheet closes
      const loraEl = document.getElementById('liblorainput');
      if (loraEl) await api('/api/lora', { girl: d.first, tag: loraEl.value, library: true });
      toast('Sheet saved.', true);
      closeSheet();
    }
  } else if (name === 'lib_del') {
    if (confirm('Remove her from the library for good?')) await api('/api/library_delete', { first: d.first });
  } else if (name === 'lib_clear') {
    if (confirm('Clear the ENTIRE library? This cannot be undone.')) await api('/api/library_clear');
  }
}

document.addEventListener('click', (e) => {
  const nav = e.target.closest('.navbtn');
  if (nav) {
    GHAudio.play('click');
    // committed night: only the NIGHT screen stays reachable until the
    // evening resolves - prep screens are locked
    if (S.status && S.status.night_open && nav.dataset.screen !== 'night') {
      toast('The night has begun - finish the evening first.', false);
      return;
    }
    screen = nav.dataset.screen; render(); return;
  }
  if (e.target.id === 'hud-audio') { GHAudio.toggle(); return; }
  if (e.target.id === 'hud-reset') { resetGame(); return; }
  const btn = e.target.closest('[data-act]');
  if (btn && !btn.disabled) {
    // the camera shutter stands in for the click on every action
    // that renders a picture - the button press IS the exposure
    const isShutter = /^(gen_|regen_|pic_gen$|pic_shoot$|shoot_gen$)/.test(btn.dataset.act);
    if (!CLICKLESS[btn.dataset.act]) GHAudio.play(isShutter ? 'shutter' : 'click');
    act(btn.dataset.act, btn);
  }
});

async function resetGame() {
  if (!confirm('Reset the entire game? This starts a brand new House and wipes your saved session transcripts. This cannot be undone.')) return;
  const r = await api('/api/new', {});
  if (r) { toast('A new House awaits. Night 1.', true); chatState = null; lastSig = ''; screen = 'night'; resetHudAnims(); refresh(); }
}

// dressing-room keyboard browsing: left/right arrows walk the filmstrip
// (never while typing, never while a modal is open)
document.addEventListener('keydown', function (e) {
  if (screen !== 'dressing' || modalOpen) return;
  const tag = (e.target.tagName || '').toLowerCase();
  if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
  const openPic = dressState.pic && (dressGirl() || {}).pictorials
    && (dressGirl().pictorials || []).find((x) => x.id === dressState.pic && (x.unlocked || x.shot));
  if (openPic) {
    // an album is open: arrows walk ITS frames, not the keepsake strip
    if (e.key === 'ArrowLeft') { dressState.beat = Math.max(0, dressState.beat - 1); render(); }
    else if (e.key === 'ArrowRight') { dressState.beat += 1; render(); }
    return;
  }
  if (e.key === 'ArrowLeft') { dressState.idx -= 1; render(); }
  else if (e.key === 'ArrowRight') { dressState.idx += 1; render(); }
});

document.addEventListener('change', async (e) => {
  if (e.target.id === 'importfile' && e.target.files.length) {
    const file = e.target.files[0];
    const buf = await file.arrayBuffer();
    try {
      let res;
      if (GH_MODULE) {
        // the harness JSON-decodes request bodies, so raw bytes go as base64
        const bytes = new Uint8Array(buf); let bin = '';
        for (let i = 0; i < bytes.length; i += 8192) { bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 8192)); }
        res = await ghFetch(GH_IMPORT, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: file.name, data_b64: btoa(bin) }) });
      } else {
        res = await fetch('/api/import?name=' + encodeURIComponent(file.name), { method: 'POST', body: buf });
      }
      let data = await res.json();
      if (GH_MODULE) { data = data.data || {}; }
      if (data.ok) {
        const by = data.result.read_by;
        const how = by === 'llm' ? ' (LLM read the card)'
                  : by === 'llm-failed' ? ' (LLM did not return a usable patch - keyword sheet used; see toast below)'
                  : ' (keyword sheet)';
        toast('Imported ' + data.result.name + how + '. Review her sheet.', true);
        if (data.result.config_error) toast('CONFIG: ' + data.result.config_error, false);
        if (data.result.llm_error) toast('LLM ERROR: ' + data.result.llm_error, false);
      } else toast(data.error || 'Import failed');
    } catch (err) { toast('Import failed'); }
    e.target.value = '';
  }
});

refresh();
setInterval(refresh, 2000);
