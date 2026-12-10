// Symulator bota OLX (Etap 1 planu): uruchamia PRAWDZIWY kod deploy/OLX_BOT_chmura_szablon.js w Node, na:
//  - udawanym OLX (oferty pojawiają się, są odświeżane i znikają w czasie; lista „od najnowszych” po dacie
//    odświeżenia, wyróżnione na każdej stronie, drobne przestawki w kolejności, opóźnienie indeksu),
//  - udawanej chmurze (skrzynka na paczki + stan.json jak src/chmura.py),
//  - wirtualnym zegarze (doba symulacji trwa kilka sekund).
// Mierzy, ile NOWYCH ofert bot w ogóle przysłał i z jakim opóźnieniem.
//
//   node tests/js/symulator_bota.js [scenariusz] [--skrypt ścieżka] [--json]
//
// Bez sieci, bez OLX, bez GitHuba. Losowość z ziarnem – wyniki powtarzalne.
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..', '..');
const MIN = 60e3, H = 3600e3;

// ---------------------------------------------------------------------------- losowość z ziarnem
function rng(seed) {
  let s = seed >>> 0 || 1;
  return () => { s ^= s << 13; s >>>= 0; s ^= s >>> 17; s ^= s << 5; s >>>= 0; return s / 4294967296; };
}
const expo = (r, perH) => -Math.log(1 - r()) / perH * H;

// ---------------------------------------------------------------------------- wirtualny zegar
function zegar(start) {
  const Z = { T: start, timers: [], id: 0, sen: {} };            // sen: osoba -> [[od, do), ...]
  Z.setTimeout = (fn, ms, kto = null) => { const id = ++Z.id; Z.timers.push({ id, t: Z.T + Math.round(Math.max(0, +ms || 0)), fn, rep: 0, kto }); return id; };
  Z.setInterval = (fn, ms, kto = null) => { const id = ++Z.id; Z.timers.push({ id, t: Z.T + Math.round(ms), fn, rep: Math.max(1, Math.round(ms)), kto }); return id; };
  Z.clear = id => { Z.timers = Z.timers.filter(t => t.id !== id); };
  const RealDate = Date;
  Z.Date = class extends RealDate {
    constructor(...a) { if (a.length) super(...a); else super(Z.T); }
    static now() { return Z.T; }
  };
  // komputer uśpiony w [od, do): liczniki „stoją” i odpalają po przebudzeniu
  const uspiony = (t, kto) => (Z.sen[kto] || []).find(([a, b]) => t >= a && t < b);
  Z.biegnij = async koniec => {
    for (;;) {
      for (let i = 0; i < 30; i++) await new Promise(r => setImmediate(r));
      Z.timers.sort((a, b) => a.t - b.t || a.id - b.id);
      const n = Z.timers[0];
      if (!n || n.t > koniec) { Z.T = Math.max(Z.T, koniec); return; }
      const s = uspiony(n.t, n.kto);
      if (s) { n.t = s[1]; continue; }
      Z.T = Math.max(Z.T, n.t);
      if (n.rep) n.t = Z.T + n.rep; else Z.timers.shift();
      try { n.fn(); } catch (e) { console.error('licznik:', e); }
    }
  };
  return Z;
}

// ---------------------------------------------------------------------------- udawany OLX
// Jedna „wyszukiwarka” = kategoria (+ fraza). Zdarzenia wygenerowane z góry na cały okres – wynik nie zależy od tego,
// kiedy bot pyta.
class Wyszukiwarka {
  constructor({ catId, n0, nowePerH, odswPerH, znikaPerH, seed, start, koniec, lagMin = 3 }) {
    const r = rng(seed);
    this.catId = catId; this.ads = []; this.start = start;
    let id = catId * 1e6;
    const nowa = (created, promo = false) => {
      const mod = (1 + r() * 4) * MIN;                       // moderacja: odświeżenie ~1–5 min po dodaniu
      const lag = r() * lagMin * MIN;                        // opóźnienie indeksu wyszukiwarki OLX
      const ad = { id: ++id, created, price: Math.round(Math.exp(r() * Math.log(20000)) * 100) / 100, promo,
                   refr: [{ t: created + mod, vis: created + mod + lag, jit: (r() - 0.5) * 3 * MIN }], gone: Infinity };
      this.ads.push(ad); return ad;
    };
    for (let i = 0; i < n0; i++) {                            // stan początkowy: oferty z ostatnich 60 dni
      const c = start - r() * 60 * 24 * H;
      const ad = nowa(c, r() < 0.04);
      ad.refr[0].vis = Math.min(ad.refr[0].vis, start - MIN);
      if (r() < 0.3) { const t = c + r() * (start - c); ad.refr.push({ t, vis: Math.min(t, start - MIN), jit: 0 }); }
    }
    this.nowe = [];                                           // ground truth: oferty dodane w czasie symulacji
    for (let t = start + expo(r, nowePerH); t < koniec; t += expo(r, nowePerH)) this.nowe.push(nowa(t));
    for (let t = start + expo(r, odswPerH); t < koniec; t += expo(r, odswPerH)) {   // podbicia starych ofert
      const ad = this.ads[Math.floor(r() * this.ads.length)];
      if (ad.created < t) ad.refr.push({ t, vis: t + r() * lagMin * MIN, jit: (r() - 0.5) * 3 * MIN });
    }
    for (let t = start + expo(r, znikaPerH); t < koniec; t += expo(r, znikaPerH)) {
      const ad = this.ads[Math.floor(r() * this.ads.length)];
      if (ad.created < t && ad.gone === Infinity) ad.gone = t;
    }
    this.ads.forEach(a => a.refr.sort((x, y) => x.t - y.t));
    this.cache = { T: null };
  }
  _widoczne(T) {
    if (this.cache.T === T) return this.cache;
    const org = [], promo = [];
    for (const a of this.ads) {
      if (a.gone <= T) continue;
      let cur = null;
      for (const rf of a.refr) if (rf.vis <= T) cur = rf;
      if (!cur) continue;
      const v = { a, refresh: cur.t, key: cur.t + cur.jit };
      (a.promo ? promo : org).push(v);
    }
    org.sort((x, y) => y.key - x.key);
    this.cache = { T, org, promo };
    return this.cache;
  }
  strona(T, { offset, limit, from, to }) {
    const { org, promo } = this._widoczne(T);
    const ok = v => (from == null || v.a.price >= from) && (to == null || v.a.price <= to);
    const lista = from == null && to == null ? org : org.filter(ok);
    const iso = t => new Date(t).toISOString();
    const json = v => ({ id: v.a.id, title: `oferta ${v.a.id}`, created_time: iso(v.a.created), last_refresh_time: iso(v.refresh),
                         category: { id: this.catId }, promotion: { top_ad: v.a.promo, highlighted: v.a.promo },
                         params: [{ key: 'price', value: { value: v.a.price } }] });
    const data = offset >= 1000 ? [] : lista.slice(offset, Math.min(offset + limit, 1000)).map(json);
    const pr = promo.filter(ok);
    if (data.length && pr.length) for (let i = 0; i < 3; i++) data.splice(i * 13, 0, json(pr[(offset / limit * 3 + i) % pr.length]));
    return { data, metadata: { visible_total_count: lista.length }, links: offset + limit < Math.min(lista.length, 1000) ? { next: {} } : {} };
  }
}

// ---------------------------------------------------------------------------- udawana chmura (src/chmura.py + importer)
class Chmura {
  constructor(Z, model) { this.Z = Z; this.model = model; this.paczki = []; this.runs = []; this.chunks = {}; this.widziane = new Map(); this.zaplanowane = false; }
  // stan.json – tak jak src/chmura.py:stan()
  stan() {
    const ost = {}, pel = {}, pok = {};
    for (const r of this.runs) {
      ost[r.profil] = ost[r.profil] > r.run_ts ? ost[r.profil] : r.run_ts;
      if (r.complete) pel[r.profil] = pel[r.profil] > r.run_ts ? pel[r.profil] : r.run_ts;
      if (r.pokrycie) pok[r.profil] = pok[r.profil] > r.pokrycie ? pok[r.profil] : r.pokrycie;
    }
    const ostatnia = this.model === 'v36' ? { ...ost, ...pok } : ost;
    if (this.model === 'v36') for (const p of Object.keys(ost)) if (!pok[p]) delete ostatnia[p];
    return { pelne: pel, ostatnia };
  }
  przetworz() {
    const T = this.Z.T;
    for (const { nazwa, obj } of this.paczki.splice(0)) {
      if (nazwa.startsWith('skan_') && !nazwa.endsWith('_koniec.json.gz')) {
        const id = nazwa.replace(/^skan_/, '').replace(/_cz\d+_.*$/, '');
        (this.chunks[id] = this.chunks[id] || []).push(...obj.ads); continue;
      }
      let dump = obj;
      if (nazwa.endsWith('_koniec.json.gz')) {
        const id = nazwa.replace(/^skan_/, '').replace(/_koniec\.json\.gz$/, '');
        dump = { ...obj.meta, ads: this.chunks[id] || [] }; delete this.chunks[id];
      }
      const run_ts = dump.finishedAt;
      for (const ad of dump.ads) if (ad && ad.id != null && !this.widziane.has(ad.id)) this.widziane.set(ad.id, T);
      // ad z paczki szybkiej ma pełne dane; z pełnego skanu też (kawałki) – liczymy id
      this.kontroluj(dump, run_ts, T);
      const pokr = dump.pokrycie && dump.pokrycie.do;
      this.runs.push({ profil: dump.profil, run_ts, complete: !!dump.complete, mode: dump.mode, pokrycie: pokr || null,
                       n: dump.ads.length, meta: { ...dump, ads: undefined } });
    }
  }
}

// v3.30 kontrola zniknięć – ta sama reguła co src/importer.kontrola_znikniec (okno, zapasy, dwa razy z rzędu, bezpiecznik);
// prawda z symulowanego OLX mówi, czy usunięta oferta naprawdę zniknęła (fałszywe usunięcie = błąd)
Chmura.prototype.kontroluj = function (dump, run_ts, T) {
  const baza = this.baza || (this.baza = new Map()), kand = this.kand || (this.kand = new Map());
  const promo = this.promo || (this.promo = new Set()), pelne = this.pelne || (this.pelne = new Set());
  for (const ad of dump.ads) if (ad && ad.promotion && ad.promotion.top_ad) promo.add(ad.id);
  ((dump.kontrola || {}).promo || []).forEach(id => promo.add(id));
  if (dump.complete && dump.wersja >= '3.30') pelne.add(dump.profil);
  const k = this.kontrola || (this.kontrola = { usuniete: 0, falszywe: [], opoznienia: [], bezpiecznik: 0, kontroli: 0 });
  const sw = a => Math.max(Date.parse(a.last_refresh_time || '') || 0, Date.parse(a.created_time || '') || 0);
  for (const ad of dump.ads) if (ad && ad.id != null) {
    const b = baza.get(ad.id);
    baza.set(ad.id, { profil: dump.profil, fresh: Math.max(sw(ad), b ? b.fresh : 0), aktywna: true, seen: Date.parse(run_ts) });
  }
  if (dump.complete) for (const b of baza.values()) if (b.profil === dump.profil && b.seen < Date.parse(run_ts)) b.aktywna = false;
  const kt = dump.kontrola;
  if (dump.complete || !kt || !this.prawda || !pelne.has(dump.profil)) return;
  k.kontroli++;
  const ids = new Set([...kt.ids, ...dump.ads.map(a => a.id)]);
  const gora = Date.parse(kt.do) - 5 * MIN, dol = kt.pelna_lista ? -Infinity : Date.parse(kt.od) + 10 * MIN;
  let wOknie = 0; const brak = [];
  for (const [id, b] of baza) {
    if (b.profil !== dump.profil || !b.aktywna || promo.has(id) || b.fresh > gora || b.fresh < dol) continue;
    wOknie++; if (!ids.has(id)) brak.push(id);
  }
  for (const id of [...kand.keys()]) if (ids.has(id) || !baza.get(id).aktywna) kand.delete(id);
  if (brak.length > 30 && brak.length > 0.2 * wOknie) { k.bezpiecznik++; return; }
  for (const id of brak) {
    if (!kand.has(id)) { kand.set(id, run_ts); continue; }
    baza.get(id).aktywna = false; kand.delete(id); k.usuniete++;
    const ad = this.prawda.get(id);
    if (ad.gone > Date.parse(kt.do)) k.falszywe.push(id);                    // dalej była na OLX – błąd
    else k.opoznienia.push((T - ad.gone) / MIN);
  }
};

// ---------------------------------------------------------------------------- jedna przeglądarka z Tampermonkey
function przegladarka({ Z, kod, chmura, swiaty, gm = new Map(), awarie = () => null, nazwa = 'A', zawies = () => false }) {
  const log = [];
  const ctx = {
    console: { log: (...a) => log.push(a.filter(x => typeof x === 'string' && !x.startsWith('%c')).join(' ')), error: () => {}, warn: () => {} },
    setTimeout: (f, ms) => Z.setTimeout(f, ms, nazwa), setInterval: (f, ms) => Z.setInterval(f, ms, nazwa), clearTimeout: Z.clear, clearInterval: Z.clear,
    Date: Z.Date, URL, URLSearchParams, Blob, Response, TransformStream, AbortController, TextEncoder, TextDecoder,
    CompressionStream: class { constructor() { return new TransformStream(); } },
    location: { origin: 'https://www.olx.pl', pathname: '/elektronika/komputery/', search: '' },
    sessionStorage: { _m: {}, getItem(k) { return this._m[k] ?? null; }, setItem(k, v) { this._m[k] = String(v); } },
    confirm: () => true,
    GM_getValue: (k, d) => (gm.has(k) ? JSON.parse(gm.get(k)) : d),
    GM_setValue: (k, v) => { gm.set(k, JSON.stringify(v)); },
    statystyka: { zapytania: 0, odmowy: 0, porZapytan: [] },
  };
  const st = ctx.statystyka;
  const el = () => {
    const e = { style: {}, dataset: {}, append() {}, appendChild: c => c, setAttribute() {}, addEventListener() {}, remove() {}, click() {},
                querySelector: () => null, querySelectorAll: () => [], closest: () => null, focus() {} };
    Object.defineProperty(e, 'innerHTML', { set() {}, get: () => '' });
    return e;
  };
  ctx.document = { createElement: el, body: el(), head: el(), querySelector: () => null, addEventListener() {} };
  ctx.window = { addEventListener() {} };
  ctx.fetch = async (u, opt) => {
    u = new URL(String(u));
    st.zapytania++; st.porZapytan.push(Z.T);
    const q = u.searchParams;
    const blad = awarie({ T: Z.T, url: u, q });
    if (blad) { st.odmowy++; return { ok: false, status: blad, json: async () => ({}) }; }
    const m = u.pathname.match(/^\/api\/v1\/offers\/(\d+)\/$/);
    if (m) return { ok: false, status: 404, json: async () => ({}) };
    const key = q.get('category_id') + '|' + (q.get('query') || '');
    const sw = swiaty[key];
    if (!sw) return { ok: true, status: 200, json: async () => ({ data: [], metadata: { visible_total_count: 0 } }) };
    const num = k => (q.has(k) ? +q.get(k) : null);
    const body = sw.strona(Z.T, { offset: +q.get('offset'), limit: +q.get('limit'),
                                  from: num('filter_float_price:from'), to: num('filter_float_price:to') });
    return { ok: true, status: 200, json: async () => body };
  };
  ctx.GM_xmlhttpRequest = req => {
    const done = (status, text = '') => Promise.resolve().then(() => req.onload({ status, responseText: text }));
    const u = req.url;
    if (/releases\/tags\/skrzynka$/.test(u)) return done(200, JSON.stringify({ id: 1 }));
    if (/\/assets\?name=/.test(u) && zawies(Z.T)) return;          // wysyłka zawisła na zawsze (bez onload/ontimeout)
    if (/\/assets\?name=/.test(u)) {
      const nazwa = decodeURIComponent(u.split('name=')[1]);
      Promise.resolve(req.data.text()).then(t => { chmura.paczki.push({ nazwa, obj: JSON.parse(t), od: nazwa }); req.onload({ status: 201, responseText: '{}' }); });
      return;
    }
    if (/dispatches$/.test(u)) {                       // automat w chmurze rusza po ~4 min
      if (!chmura.zaplanowane) { chmura.zaplanowane = true; Z.setTimeout(() => { chmura.zaplanowane = false; chmura.przetworz(); }, 4 * MIN); }
      return done(204);
    }
    if (/contents\/stan\.json$/.test(u)) return done(200, JSON.stringify(chmura.stan()));
    return done(404);
  };
  vm.createContext(ctx);
  vm.runInContext(kod, ctx, { filename: 'OLX_BOT.js' });
  return { ctx, gm, log, nazwa, journal: () => ctx.GM_getValue('olx_journal', []) };
}

// ---------------------------------------------------------------------------- scenariusze
const START = Date.parse('2026-12-01T06:00:00Z');
const WIELKOSC = {                     // [kategoria, fraza, ofert na start, nowych/h, podbić/h, znika/h]
  dyski: [[2182, '', 5000, 25, 15, 20], [1845, 'ssd', 800, 4, 3, 3]],
  karty_graficzne: [[2184, '', 6000, 45, 25, 40]],
  procesory: [[2189, '', 3000, 20, 10, 15]],
  ram: [[2187, '', 5000, 35, 20, 30]],
  komputery: [[1197, '', 12000, 70, 50, 60]],
  plyty_glowne: [[2188, '', 1000, 15, 8, 12]],
};
const SCENARIUSZE = {
  // zwykła doba: karta otwarta cały czas, zespół = 1 osoba, chmura działa
  normalna: { godzin: 24 },
  // komputer śpi 8 h (np. noc), potem wraca
  noc: { godzin: 24, sen: [[10, 18]] },
  // OLX odmawia (403) zapytań z filtrem ceny przez 6 h – pełny skan nie może się skończyć
  odmowa_pelnego: { godzin: 12, pelneTemu: 23, awarie: ({ T, q }) => (q.has('filter_float_price:from') && T > START + 1 * H + 3 * MIN && T < START + 7 * H ? 403 : null) },
  // wiszący od 2 dni niedokończony skan działu „komputery” (po awarii komputera)
  stary_checkpoint: { godzin: 12, gm: { olx_scan_komputery: { scanId: 'komputery_x', profil: 'komputery', created: START - 50 * H,
                      startedAt: new Date(START - 50 * H).toISOString(), done: [], jobs: null, sent: 3000, requests: 80 } } },
  // pełne skany należne od razu, duże działy (jak prawdziwe „komputery” ~30 tys. ofert: skan trwa długo)
  duzy_pelny: { godzin: 12, pelneTemu: 25, mnoznik: 2.5 },
  // dwie karty OLX; w pierwszej od 2. godziny każda wysyłka paczki zawisa na zawsze (v3.6: blokada wisiała, nic nie szło)
  zawieszona_karta: { godzin: 12, osoby: [{ karty: [{ zawies: T => T > START + 2 * H }, {}] }] },
  // v3.10: o 09:00 ktoś na liście „Karty graficzne” klika „Synchronizuj tę kategorię” (do 25 stron)
  klik_sync: { godzin: 6, klik: { T: 3 * H, sciezka: '/elektronika/komputery/podzespoly-i-czesci/karty-graficzne/' } },
  // v3.29: klik w trakcie pełnego skanu – synchronizacja od razu (pełny skan ustępuje), pełny skan kończy się potem
  klik_w_pelnym: { godzin: 8, pelneTemu: 30, klik: { T: 20 * MIN, sciezka: '/elektronika/komputery/podzespoly-i-czesci/karty-graficzne/' } },
  // dwie osoby z botem, różne godziny pracy
  zespol: { godzin: 24, osoby: [{ sen: [[0, 8], [16, 24]] }, { sen: [[8, 16]] }] },
};

async function symuluj(nazwa, { skrypt, model }) {
  const sc = SCENARIUSZE[nazwa];
  if (!sc) throw new Error('nie ma scenariusza ' + nazwa);
  const koniec = START + sc.godzin * H;
  const Z = zegar(START);
  const swiaty = {};
  let seed = 7;
  for (const [, jobs] of Object.entries(WIELKOSC))
    for (const [cat, fr, n0, nowe, odsw, znika] of jobs)
      swiaty[cat + '|' + fr] = new Wyszukiwarka({ catId: cat, n0: Math.round(n0 * (sc.mnoznik || 1)), nowePerH: nowe, odswPerH: odsw, znikaPerH: znika, seed: seed++, start: START, koniec });
  const chmura = new Chmura(Z, model);
  chmura.prawda = new Map(Object.values(swiaty).flatMap(sw => sw.ads.map(a => [a.id, a])));
  Z.setInterval(() => chmura.przetworz(), 30 * MIN);               // automat w chmurze co pół godziny
  const kod = fs.readFileSync(skrypt, 'utf8')            // wspólne menu wklejane jak w src/chmura.skrypt()
    .replace('/*__RADAR_MENU__*/', () => fs.readFileSync(path.join(ROOT, 'deploy', 'radar_menu.js'), 'utf8'))
    .replace('/*__RADAR_NAKLADKA__*/', () => fs.readFileSync(path.join(ROOT, 'deploy', 'radar_nakladka.js'), 'utf8'))
    .replace('radarNakladka({ sync:', 'radarNakladka(globalThis.__rnOpc = { sync:');   // przycisk z paska na stronie OLX
  const osoby = sc.osoby || [{ sen: sc.sen || [] }];
  const bots = [];
  // stan „po wczoraj”: pełne skany zrobione wczoraj wieczorem (żeby doba nie zaczynała się od 5 pełnych skanów)
  const pt = sc.pelneTemu || 10;
  for (const p of Object.keys(WIELKOSC)) chmura.runs.push({ profil: p, run_ts: new Date(START - pt * H).toISOString(), complete: true,
                                                              pokrycie: new Date(START - (pt + 1) * H).toISOString() });
  // ...i dzisiejsze szybkie z 05:30 (pokrycie do 05:30)
  for (const p of Object.keys(WIELKOSC)) chmura.runs.push({ profil: p, run_ts: new Date(START - 30 * MIN).toISOString(), complete: false,
                                                              pokrycie: new Date(START - 31 * MIN).toISOString() });
  osoby.forEach((o, i) => {
    const gm = new Map();
    gm.set('olx_settings', JSON.stringify({}));
    gm.set('olx_last_quick', JSON.stringify(new Date(START - 30 * MIN).toISOString()));
    Object.entries(sc.gm || {}).forEach(([k, v]) => gm.set(k, JSON.stringify(v)));
    (o.karty || [{}]).forEach((k, j) => {                       // kilka kart OLX jednej osoby = wspólny Tampermonkey
      const kto = String.fromCharCode(65 + i) + (j ? j + 1 : '');
      Z.sen[kto] = (o.sen || []).map(([a, b]) => [START + a * H, START + b * H]);
      bots.push(przegladarka({ Z, kod, chmura, swiaty, gm, awarie: sc.awarie, nazwa: kto, zawies: k.zawies }));
    });
  });
  let klikProb = 0;
  if (sc.klik) Z.setTimeout(() => {
    const b = bots[0].ctx; b.location.pathname = sc.klik.sciezka;
    const proba = () => {                                      // jak wtyczka: „czeka” = trwający skan ustępuje, ponów za 3 s
      klikProb++;
      if (!(b.__rnOpc && b.__rnOpc.sync.mozna())) return;
      Promise.resolve(b.__rnOpc.sync.start()).then(w => { if ((w === 'czeka' || w === 'zajety') && klikProb < 200) Z.setTimeout(proba, 3000, bots[0].nazwa); });
    };
    proba();
  }, sc.klik.T, bots[0].nazwa);
  await Z.biegnij(koniec);
  chmura.przetworz();

  // ---- wynik: nowe oferty dodane między START+1h a koniec−2h
  const okno = [START + 1 * H, koniec - 2 * H];
  // nie do złapania: zniknęła przed następnym skanem (co ~60 min) albo gdy komputer(y) spał(y)
  const snyWszystkich = t => Object.values(Z.sen).length >= osoby.length && Object.values(Z.sen).every(ws => ws.some(([x, y]) => t >= x && t < y));
  const doZlapania = (ad, vis) => {                // ≥ 75 min widoczna, kiedy choć jeden komputer nie spał
    let czuwa = 0;
    for (let t = vis; t < Math.min(ad.gone, koniec); t += MIN) if (!snyWszystkich(t) && (czuwa += MIN) >= 75 * MIN) return true;
    return false;
  };
  const wynik = { scenariusz: nazwa, skrypt: path.basename(skrypt), model, dzialy: {}, razem: { nowe: 0, zlapane: 0 } };
  for (const [p, jobs] of Object.entries(WIELKOSC)) {
    let n = 0, z = 0; const opo = [];
    for (const [cat, fr] of jobs) {
      for (const ad of swiaty[cat + '|' + fr].nowe) {
        const vis = ad.refr[0].vis;
        if (vis < okno[0] || vis > okno[1]) continue;
        if (ad.gone <= vis + 30 * MIN) continue;             // zniknęła zaraz po dodaniu – nie do złapania
        n++;
        if (chmura.widziane.has(ad.id)) { z++; opo.push((chmura.widziane.get(ad.id) - vis) / MIN); }
        else if (!doZlapania(ad, vis)) wynik.niedozlapania = (wynik.niedozlapania || 0) + 1;
        else (wynik.pominiete = wynik.pominiete || []).push({ profil: p, id: ad.id, vis: new Date(vis).toISOString().slice(11, 19),
          refr: ad.refr.map(r => new Date(r.t).toISOString().slice(11, 19) + '/' + new Date(r.vis).toISOString().slice(11, 19)).join(' '),
          znikla: ad.gone === Infinity ? '-' : new Date(ad.gone).toISOString().slice(11, 19) });
      }
    }
    opo.sort((a, b) => a - b);
    wynik.dzialy[p] = { nowe: n, zlapane: z, pominiete: n - z, pct_pominietych: n ? +(100 * (n - z) / n).toFixed(1) : 0,
                        opoznienie_med_min: opo.length ? Math.round(opo[opo.length >> 1]) : null,
                        opoznienie_max_min: opo.length ? Math.round(opo[opo.length - 1]) : null };
    wynik.razem.nowe += n; wynik.razem.zlapane += z;
  }
  wynik.unikniete_bledy = wynik.pominiete || [];
  wynik.razem.pct_pominietych = +(100 * (wynik.razem.nowe - wynik.razem.zlapane) / Math.max(1, wynik.razem.nowe)).toFixed(1);
  wynik.paczki = chmura.runs.filter(r => r.meta).map(r => `${new Date(r.run_ts).toISOString().slice(11, 16)} ${r.profil} ${r.mode}${r.complete ? ' komplet' : ''} n=${r.n}`);
  wynik.sync = chmura.runs.filter(r => r.meta && r.meta.zrodlo_strony).map(r => ({ profil: r.profil, n: r.n, zrodlo: r.meta.zrodlo_strony }));
  wynik.sync_stan = bots[0].ctx.__rnOpc ? bots[0].ctx.__rnOpc.sync.stan() : null;
  if (sc.klik && wynik.sync_stan) wynik.sync_start_po_s = Math.round((wynik.sync_stan.start - (START + sc.klik.T)) / 1000);
  wynik.klik_prob = klikProb;
  if (chmura.kontrola) {
    const o = chmura.kontrola.opoznienia.sort((a, b) => a - b);
    wynik.kontrola = { kontroli: chmura.kontrola.kontroli, usuniete: chmura.kontrola.usuniete, falszywe: chmura.kontrola.falszywe.length,
                       bezpiecznik: chmura.kontrola.bezpiecznik, opoznienie_med_min: o.length ? Math.round(o[o.length >> 1]) : null };
  }
  wynik.zapytania = bots.map(b => b.ctx.statystyka.zapytania);
  wynik.odmowy = bots.map(b => b.ctx.statystyka.odmowy);
  wynik.dziennik = bots.map(b => b.journal().map(j => `${new Date(j.t).toISOString().slice(11, 16)} ${j.kind ? '[' + j.kind + '] ' : ''}${j.msg}`));
  return wynik;
}

module.exports = { symuluj, SCENARIUSZE };

if (require.main === module) {
  const a = process.argv.slice(2);
  const opt = { skrypt: path.join(ROOT, 'deploy', 'OLX_BOT_chmura_szablon.js'), model: 'v36' };
  const i = a.indexOf('--skrypt'); if (i >= 0) { opt.skrypt = path.resolve(a[i + 1]); a.splice(i, 2); }
  const m = a.indexOf('--model'); if (m >= 0) { opt.model = a[m + 1]; a.splice(m, 2); }
  const json = a.includes('--json');
  const nazwy = a.filter(x => !x.startsWith('--'));
  (async () => {
    for (const n of nazwy.length ? nazwy : Object.keys(SCENARIUSZE)) {
      const w = await symuluj(n, opt);
      if (json) { console.log(JSON.stringify(w)); continue; }
      console.log(`\n=== ${n} (${w.skrypt}, chmura ${w.model}) — pominięte nowe: ${w.razem.nowe - w.razem.zlapane}/${w.razem.nowe} = ${w.razem.pct_pominietych}% · zapytań ${w.zapytania} · odmów ${w.odmowy}`);
      for (const [p, d] of Object.entries(w.dzialy)) console.log(`  ${p.padEnd(16)} nowe ${String(d.nowe).padStart(5)} · pominięte ${String(d.pominiete).padStart(4)} (${d.pct_pominietych}%) · opóźnienie med ${d.opoznienie_med_min} / max ${d.opoznienie_max_min} min`);
      if (a.includes('--pominiete')) (w.pominiete || []).forEach(x => console.log('    POMINIĘTA', JSON.stringify(x)));
      if (a.includes('--paczki')) w.paczki.forEach(x => console.log('    ' + x));
      if (a.includes('--dziennik')) w.dziennik[0].forEach(x => console.log('    ' + x));
    }
  })().catch(e => { console.error(e); process.exit(1); });
}
