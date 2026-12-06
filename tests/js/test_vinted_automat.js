// Automat wtyczki Vinted v1.1 w Node na sztucznym Vinted (uruchamia tests/test_vinted_wtyczka.py):
// „Tylko nowe” → pełny skan z podziałem ceną (limit 960) → paczki w chmurze; Vinted bez filtra ceny → NIE komplet;
// panel (wspólne menu) rysuje każdą zakładkę bez błędów. Czas: przerwy „natychmiast”, liczniki ręcznie.
'use strict';
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const zlib = require('zlib');

const ROOT = path.join(__dirname, '..', '..');
const kod = fs.readFileSync(path.join(ROOT, 'deploy', 'VINTED_BOT_chmura_szablon.js'), 'utf8')
  .replace('/*__RADAR_MENU__*/', () => fs.readFileSync(path.join(ROOT, 'deploy', 'radar_menu.js'), 'utf8'));

function swiat(filtrCeny) {
  let seed = 3;
  const los = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  const kat = {};
  for (const [cat, n] of [[3603, 3000], [3607, 300], [3602, 120], [3599, 50]]) {
    kat[cat] = Array.from({ length: n }, (_, i) => ({ id: cat * 100000 + n - i, title: `Oferta ${cat}/${i}`, url: `/items/${cat * 100000 + n - i}-x`,
      price: { amount: (5 + Math.floor(los() * 60000) / 100).toFixed(2), currency_code: 'PLN' }, item_box: { first_line: 'Marka', second_line: 'Bardzo dobry' },
      user: { id: 1, login: 'sprzedawca', business: false }, photo: { url: 'https://img/x.webp', high_resolution: { x: 1 } }, photos: [1, 2, 3] }));
  }
  const W = { zapytania: 0, wejscia: 0, paczki: [] };
  W.fetch = async (u) => {
    u = new URL(String(u));
    W.zapytania++;
    if (u.hostname === 'api.vinted.pl') {
      const q = u.searchParams;
      let items = kat[+q.get('attribute_ids[catalog]')] || [];
      if (filtrCeny && q.has('price_from')) items = items.filter(i => +i.price.amount >= +q.get('price_from') && +i.price.amount <= +q.get('price_to'));
      const total = Math.min(items.length, 960), page = +q.get('page'), per = +q.get('per_page');
      const body = { items: items.slice((page - 1) * per, Math.min(page * per, total)),
                     pagination: { current_page: page, per_page: per, total_entries: total, total_pages: Math.ceil(total / per) } };
      return { ok: true, status: 200, json: async () => body };
    }
    if (u.pathname.startsWith('/items/')) {
      W.wejscia++;
      const ld = JSON.stringify({ '@type': 'Product', description: 'Opis ' + u.pathname });
      return { ok: true, status: 200, text: async () => `<script type="application/ld+json">${ld}</script>` };
    }
    return { ok: false, status: 404 };
  };
  return W;
}

function el() {
  let html = '';
  const e = { style: {}, dataset: {}, _l: {}, append() {}, appendChild: c => c, setAttribute() {}, remove() {}, click() {},
              addEventListener(t, f) { this._l[t] = f; }, querySelector: () => null, querySelectorAll: () => [], closest: () => null };
  Object.defineProperty(e, 'innerHTML', { set(v) { html = v; }, get: () => html });
  return e;
}

async function uruchom(filtrCeny) {
  const W = swiat(filtrCeny);
  const gm = new Map(), interwaly = [], elementy = [];
  const ctx = {
    console: { log() {}, error() {}, warn() {} },
    setTimeout: (f) => { setImmediate(f); return 1; }, clearTimeout() {},
    setInterval: (f, ms) => { interwaly.push({ f, ms }); return interwaly.length; }, clearInterval() {},
    Date, URL, Blob, Response, AbortController, CompressionStream, Math, JSON, Promise, Map, Set,
    fetch: W.fetch, confirm: () => true,
    location: { origin: 'https://www.vinted.pl', pathname: '/' },
    sessionStorage: { _m: {}, getItem(k) { return this._m[k] ?? null; }, setItem(k, v) { this._m[k] = String(v); } },
    window: { addEventListener() {} },
    GM_getValue: (k, d) => (gm.has(k) ? JSON.parse(gm.get(k)) : d),
    GM_setValue: (k, v) => { gm.set(k, JSON.stringify(v)); },
    GM_info: { script: { version: '1.1' } },
  };
  ctx.document = { createElement: () => { const e = el(); elementy.push(e); return e; }, body: el(),
                   documentElement: { innerHTML: 'x\\"CSRF_TOKEN\\":\\"123e4567-e89b-12d3-a456-426614174000\\",\\"anonId\\":\\"00000000-1111-2222-3333-444444444444\\"' } };
  ctx.GM_xmlhttpRequest = req => {
    const done = (status, text = '') => setImmediate(() => req.onload({ status, responseText: text }));
    if (/releases\/tags\/skrzynka$/.test(req.url)) return done(200, JSON.stringify({ id: 1 }));
    if (/\/assets\?name=/.test(req.url)) {
      req.data.arrayBuffer().then(b => {
        W.paczki.push({ nazwa: decodeURIComponent(req.url.split('name=')[1]), obj: JSON.parse(zlib.gunzipSync(Buffer.from(b)).toString('utf8')) });
        done(201, '{}');
      });
      return;
    }
    if (/dispatches$/.test(req.url)) return done(204);
    if (/contents\/stan\.json$/.test(req.url)) return done(404);
    return done(404);
  };
  vm.createContext(ctx);
  vm.runInContext(kod, ctx, { filename: 'VINTED_BOT.js' });
  const czekaj = async () => { for (let i = 0; i < 3000 && JSON.parse(gm.get('vt_lock') || 'null'); i++) await new Promise(r => setTimeout(r, 20)); };
  await new Promise(r => setTimeout(r, 50));
  await czekaj();
  return { W, gm, interwaly, elementy, ctx, czekaj };
}

(async () => {
  // 1) Vinted przyjmuje filtr ceny
  const A = await uruchom(true);
  const szybkie = A.W.paczki.filter(p => p.obj.mode === 'quick');
  assert.strictEqual(szybkie.length, 4, 'pierwsze „Tylko nowe”: paczka na każdy dział');
  const ram = szybkie.find(p => p.obj.profil === 'ram').obj;
  assert.strictEqual(ram.ads.length, 192, 'pierwszy raz: 2 najnowsze strony');
  assert.ok(ram.ads.every(a => a.szczegoly && a.szczegoly.opis), 'każda nowa ma opis');
  assert.ok(!('photos' in ram.ads[0]) && !('high_resolution' in ram.ads[0].photo), 'paczka przycięta');
  assert.ok(/^dump_vinted_ram_quick_\d+_\w+\.json\.gz$/.test(szybkie.find(p => p.obj.profil === 'ram').nazwa));

  // następny licznik (co minutę): „Tylko nowe” niedawno, więc pełne skany (nikt jeszcze nie robił)
  const wejsciaPrzed = A.W.wejscia;
  await A.interwaly.find(x => x.ms === 60e3).f();
  await A.czekaj();
  const pelne = A.W.paczki.filter(p => p.obj.mode === 'full');
  assert.strictEqual(pelne.length, 4, 'pełny skan każdego działu');
  const pr = pelne.find(p => p.obj.profil === 'ram').obj;
  assert.strictEqual(pr.ads.length, 3000, 'pełny skan RAM: wszystkie 3000 ofert mimo limitu 960');
  assert.strictEqual(pr.complete, true);
  assert.ok(pr.jobs[0].przedzialy > 3, 'podział ceną');
  assert.ok(pr.pokrycie && pr.pokrycie.do);
  assert.ok(/^dump_vinted_ram_full_/.test(pelne.find(p => p.obj.profil === 'ram').nazwa));
  assert.strictEqual(A.W.wejscia - wejsciaPrzed, 250 + 108, 'nowe z pełnego skanu: RAM 2808 nowych -> limit 250 wejść; dyski 300-192 = 108');
  assert.strictEqual(pelne.find(p => p.obj.profil === 'procesory').obj.ads.length, 50);

  // panel: uchwyt + każda zakładka się rysuje (bez wyjątków), przyciski akcji działają
  const uchwyt = A.elementy.find(e => e.onclick), panel = A.elementy.find(e => e._l.click);
  assert.ok(uchwyt && panel, 'uchwyt i panel');
  assert.ok(/Vinted/.test(uchwyt.innerHTML));
  uchwyt.onclick();
  for (const tab of ['stan', 'dzialy', 'baza', 'ust', 'log']) {
    const btn = { dataset: { tab }, disabled: false };
    await panel._l.click({ target: { closest: () => btn } });
    assert.ok(panel.innerHTML.includes('Radar · Vinted'), 'nagłówek: ' + tab);
  }
  assert.ok(/Pełny skan/.test(panel.innerHTML) && /Wstrzymaj/.test(panel.innerHTML), 'te same 3 przyciski co OLX');
  await panel._l.click({ target: { closest: () => ({ dataset: { act: 'pause' }, disabled: false }) } });
  assert.strictEqual(JSON.parse(A.gm.get('vt_paused')), true);

  // 2) Vinted ignoruje filtr ceny: pełny skan NIE jest kompletem (nic nie zniknie przez pomyłkę)
  const B = await uruchom(false);
  await B.interwaly.find(x => x.ms === 60e3).f();
  await B.czekaj();
  const br = B.W.paczki.find(p => p.obj.mode === 'full' && p.obj.profil === 'ram').obj;
  assert.strictEqual(br.complete, false);
  assert.strictEqual(br.pokrycie, null);
  assert.strictEqual(br.ads.length, 960);
  assert.ok(JSON.parse(B.gm.get('vt_journal')).some(e => /nie przyjął filtra ceny/.test(e.msg)));
  assert.strictEqual(B.W.paczki.find(p => p.obj.mode === 'full' && p.obj.profil === 'dyski').obj.complete, true, 'mały dział (<900) i tak komplet');
  console.log('ok');
})().catch(e => { console.error(e); process.exit(1); });
