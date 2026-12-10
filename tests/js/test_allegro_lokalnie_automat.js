// Automat wtyczki Allegro Lokalnie v1.0 w Node na sztucznym Allegro Lokalnie (uruchamia tests/test_allegro_lokalnie.py):
// „Tylko nowe” → pełny skan (dział ponad 100 stron dzielony ceną) → paczki w chmurze; filtr ceny nie działa → NIE komplet;
// captcha → stop i przerwa 30 min, bez ponawiania; panel (wspólne menu) rysuje każdą zakładkę. Przerwy „natychmiast”.
'use strict';
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const zlib = require('zlib');

const ROOT = path.join(__dirname, '..', '..');
const kod = fs.readFileSync(path.join(ROOT, 'deploy', 'ALLEGRO_LOKALNIE_BOT_chmura_szablon.js'), 'utf8')
  .replace('/*__RADAR_MENU__*/', () => fs.readFileSync(path.join(ROOT, 'deploy', 'radar_menu.js'), 'utf8'));

const NA_STRONE = 60, PROMO = 5;
const esc = s => String(s).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
const zl = n => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ' ');

function artykul(o) {
  const an = esc(JSON.stringify({ offer_id: null, category_id: String(o.kat), lokalnie_offer_id: o.uuid }));
  return `<article class="mlc-itembox__container">` +
    (o.promo ? `<div data-mlc-sponsor-modal-button="${esc(JSON.stringify({ offerId: o.uuid }))}"><button>Promowane</button></div>` : '') +
    `<a data-experiment-analytics="${an}" data-card-analytics-click="${o.uuid}" href="/oferta/${o.slug}?navCategoryId=${o.kat}"  itemprop="url" class="mlc-card mlc-itembox" target="" rel="">` +
    `<h3 class="mlc-itembox__title" itemprop="itemOffered">${esc(o.tytul)}</h3>` +
    `<span class="mlc-itembox__offer-type mlc-itembox__offer-type--${o.typ}">x</span>` +
    `<span class="ml-offer-price__dollars">${zl(o.cena)}</span><span class="ml-offer-price__currency">&nbsp;zł</span>` +
    `<li class="ml-badges__badge ml-badges__badge--c2c">Sprzedający: osoba prywatna</li>` +
    `<address itemprop="address">Kraków, Krowodrza</address></a></article>`;
}

function strona(oferty, page, kat) {
  const stron = Math.ceil(oferty.length / NA_STRONE);
  let karty = oferty.slice((page - 1) * NA_STRONE, page * NA_STRONE);
  if (page === 1) karty = [...oferty.slice(-PROMO).map(o => ({ ...o, promo: true })), ...karty];     // blok promowanych na górze
  const ld = { '@context': 'https://schema.org', '@type': 'ItemList', itemListElement: karty.map((o, i) => ({ position: i + 1,
    item: { '@type': 'Product', url: 'https://allegrolokalnie.pl/oferta/' + o.slug, itemCondition: 'https://schema.org/' + o.stan } })) };
  const pag = { page, has_next_page: page < stron, pages_count: stron, next_page_url: `/oferty/x-${kat}?page=${page + 1}` };
  return `<html><head><script type="application/ld+json">${JSON.stringify(ld)}</script></head><body>` +
    `<main class="mlc-listing-layout"><p class="mlc-listing__offer-count"><span class="mlc-listing__offer-count__number">${oferty.length}</span> ogłoszeń</p>` +
    karty.map(artykul).join('\n') + `<div data-mlc-listing-bottom-pagination="${esc(JSON.stringify(pag))}"></div></main></body></html>`;
}

function swiat({ filtrCeny = true, captchaOd = Infinity } = {}) {
  let seed = 7;
  const los = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  const typy = ['buy_now', 'buy_now', 'buy_now', 'classified', 'bidding'];
  const stany = ['UsedCondition', 'UsedCondition', 'UsedCondition', 'NewCondition', 'DamagedCondition'];
  const W = { zapytania: 0, adresy: [], paczki: [], kat: {} };
  let nr = 0;
  W.dodaj = (kat, n) => {
    for (let i = 0; i < n; i++, nr++) {
      W.kat[kat].unshift({ kat, uuid: `00000000-0000-4000-8000-${String(nr).padStart(12, '0')}`, slug: `oferta-${kat}-${nr}`,
        tytul: `Oferta ${kat} nr ${nr}`, cena: 20 + Math.floor(los() * 4000), typ: typy[nr % 5], stan: stany[nr % 5] });
    }
  };
  for (const [kat, n] of [[260019, 300], [257226, 7000], [257222, 50], [4228, 40], [257335, 30], [486, 20]]) { W.kat[kat] = []; W.dodaj(kat, n); }
  W.fetch = async u => {
    u = new URL(String(u));
    W.zapytania++; W.adresy.push(u);
    if (W.zapytania >= captchaOd) return { ok: true, status: 200, text: async () => '<html><body><div class="captcha">Potwierdź, że nie jesteś robotem</div></body></html>' };
    const kat = +(u.pathname.match(/-(\d+)$/) || [])[1];
    if (u.hostname !== 'allegrolokalnie.pl' || !W.kat[kat]) return { ok: false, status: 404 };
    const q = u.searchParams;
    let oferty = W.kat[kat];
    if (filtrCeny && q.has('price_from')) oferty = oferty.filter(o => o.cena >= +q.get('price_from') && o.cena <= +q.get('price_to'));
    const html = strona(oferty, +(q.get('page') || 1), kat);
    return { ok: true, status: 200, text: async () => html };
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

async function uruchom(opcje) {
  const W = swiat(opcje);
  const gm = new Map(), interwaly = [], elementy = [];
  const ctx = {
    console: { log() {}, error() {}, warn() {} },
    setTimeout: (f) => { setImmediate(f); return 1; }, clearTimeout() {},
    setInterval: (f, ms) => { interwaly.push({ f, ms }); return interwaly.length; }, clearInterval() {},
    Date, URL, Blob, Response, AbortController, CompressionStream, Math, JSON, Promise, Map, Set,
    fetch: W.fetch, confirm: () => true,
    location: { origin: 'https://allegrolokalnie.pl', pathname: '/' },
    sessionStorage: { _m: {}, getItem(k) { return this._m[k] ?? null; }, setItem(k, v) { this._m[k] = String(v); } },
    window: { addEventListener() {} },
    GM_getValue: (k, d) => (gm.has(k) ? JSON.parse(gm.get(k)) : d),
    GM_setValue: (k, v) => { gm.set(k, JSON.stringify(v)); },
    GM_info: { script: { version: '1.0' } },
  };
  ctx.document = { createElement: () => { const e = el(); elementy.push(e); return e; }, body: el(), documentElement: { innerHTML: '' } };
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
    return done(404);
  };
  vm.createContext(ctx);
  vm.runInContext(kod, ctx, { filename: 'ALLEGRO_LOKALNIE_BOT.js' });
  const czekaj = async () => { for (let i = 0; i < 5000 && JSON.parse(gm.get('al_lock') || 'null'); i++) await new Promise(r => setTimeout(r, 20)); };
  await new Promise(r => setTimeout(r, 50));
  await czekaj();
  const tick = async () => { await interwaly.find(x => x.ms === 60e3).f(); await czekaj(); };
  return { W, gm, interwaly, elementy, czekaj, tick };
}

(async () => {
  // 1) start: „Tylko nowe” sam (automat domyślnie włączony), pierwszy raz 2 strony na dział
  const A = await uruchom();
  const szybkie = A.W.paczki.filter(p => p.obj.mode === 'quick');
  assert.strictEqual(szybkie.length, 6, 'pierwsze „Tylko nowe”: paczka na każdy dział');
  const karty = szybkie.find(p => p.obj.profil === 'karty_graficzne');
  assert.ok(/^dump_allegro_lokalnie_karty_graficzne_quick_\d+_\w+\.json\.gz$/.test(karty.nazwa), karty.nazwa);
  assert.strictEqual(karty.obj.zrodlo, 'allegro_lokalnie');
  assert.strictEqual(karty.obj.ads.length, 2 * NA_STRONE + PROMO, 'pierwszy raz: 2 najnowsze strony + blok promowanych');
  assert.ok(karty.obj.ads.every(a => a.uuid && a.slug && a.cena > 0 && a.kategoria === '260019' && a.stan && a.typ && !a.nowa));
  assert.ok(A.W.adresy.every(u => u.hostname === 'allegrolokalnie.pl' && u.searchParams.get('zrodlo') === 'lokalnie' &&
                                  u.searchParams.get('sort') === 'startingTime-desc'), 'tylko zrodlo=lokalnie, od najnowszych');

  // 2) następny licznik: pełne skany (nikt jeszcze nie robił) – RAM 7000 ofert = 117 stron -> podział ceną
  await A.tick();
  const pelne = A.W.paczki.filter(p => p.obj.mode === 'full');
  assert.strictEqual(pelne.length, 6, 'pełny skan każdego działu');
  const ram = pelne.find(p => p.obj.profil === 'ram').obj;
  assert.strictEqual(ram.ads.length, 7000, 'pełny skan RAM: wszystkie oferty mimo limitu 100 stron');
  assert.strictEqual(ram.complete, true);
  assert.ok(ram.jobs[0].przedzialy > 1, 'podział ceną');
  assert.ok(ram.pokrycie && ram.pokrycie.do);
  const kg = pelne.find(p => p.obj.profil === 'karty_graficzne').obj;
  assert.strictEqual(kg.ads.length, 300);
  assert.strictEqual(kg.jobs[0].przedzialy, 1, 'mały dział bez podziału');

  // 3) nowe oferty: „Tylko nowe” oznacza je jako nowe (nie promowane), kończy po 2 stronach bez nowych
  A.W.dodaj(260019, 7);
  A.gm.set('al_last_quick', '0');
  const przed = A.W.zapytania;
  await A.tick();
  const q2 = A.W.paczki.filter(p => p.obj.mode === 'quick' && p.obj.profil === 'karty_graficzne').pop().obj;
  assert.strictEqual(q2.nNowych, 7);
  assert.strictEqual(q2.ads.filter(a => a.nowa).length, 7);
  assert.ok(A.W.zapytania - przed <= 6 * 3, 'po 1 stronie z nowymi i 2 bez nowych koniec (każdy dział)');

  // panel: uchwyt + każda zakładka się rysuje (bez wyjątków), przyciski akcji działają
  const uchwyt = A.elementy.find(e => e.onclick), panel = A.elementy.find(e => e._l.click);
  assert.ok(uchwyt && panel, 'uchwyt i panel');
  assert.ok(/Lokalnie/.test(uchwyt.innerHTML));
  uchwyt.onclick();
  for (const tab of ['stan', 'dzialy', 'baza', 'ust', 'log']) {
    const btn = { dataset: { tab }, disabled: false };
    await panel._l.click({ target: { closest: () => btn } });
    assert.ok(panel.innerHTML.includes('Radar · Allegro Lokalnie'), 'nagłówek: ' + tab);
  }
  assert.ok(/Pełny skan/.test(panel.innerHTML) && /Wstrzymaj/.test(panel.innerHTML), 'te same 3 przyciski co OLX');
  await panel._l.click({ target: { closest: () => ({ dataset: { act: 'pause' }, disabled: false }) } });
  assert.strictEqual(JSON.parse(A.gm.get('al_paused')), true);

  // 4) filtr ceny nie działa: pełny skan RAM NIE jest kompletem (nic nie zniknie przez pomyłkę)
  const B = await uruchom({ filtrCeny: false });
  await B.tick();
  const br = B.W.paczki.find(p => p.obj.mode === 'full' && p.obj.profil === 'ram').obj;
  assert.strictEqual(br.complete, false);
  assert.strictEqual(br.pokrycie, null);
  assert.ok(JSON.parse(B.gm.get('al_journal')).some(e => /filtr ceny nie zadziałał/.test(e.msg)));
  assert.strictEqual(B.W.paczki.find(p => p.obj.mode === 'full' && p.obj.profil === 'procesory').obj.complete, true);

  // 5) captcha w trakcie: stop, przerwa 30 min, żadnych dalszych zapytań (nic nie obchodzimy)
  const C = await uruchom({ captchaOd: 3 });
  assert.strictEqual(C.W.zapytania, 3, 'po captcha koniec zapytań');
  const przerwa = JSON.parse(C.gm.get('al_przerwa_do'));
  assert.ok(przerwa - Date.now() > 29 * 60e3, 'przerwa 30 min');
  assert.ok(JSON.parse(C.gm.get('al_journal')).some(e => /odmówiło.*captcha/.test(e.msg)));
  await C.tick();                                         // licznik w czasie przerwy nic nie robi
  assert.strictEqual(C.W.zapytania, 3);
  console.log('ok');
})().catch(e => { console.error(e); process.exit(1); });
