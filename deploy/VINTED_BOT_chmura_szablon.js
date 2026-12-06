// ==UserScript==
// @name         Radar – Vinted Bot
// @namespace    olx-ssd-bot
// @version      1.1
// @description  Zbiera oferty z Vinted (dyski, karty, procesory, RAM): „Tylko nowe” co godzinę i pełny skan działów, wysyła je do Radaru w chmurze (GitHub).
// @match        https://www.vinted.pl/*
// @noframes
// @run-at       document-idle
// @grant        GM_xmlhttpRequest
// @grant        GM_getValue
// @grant        GM_setValue
// @connect      api.github.com
// @connect      uploads.github.com
// ==/UserScript==
// =============================================================================
//  Vinted Bot v1.1 (Etap 2 planu, rozpoznanie: docs/vinted_rekon.md) – to samo co bot OLX, ten sam panel
//  (deploy/radar_menu.js, wysuwany z lewej). Na otwartej karcie vinted.pl:
//  • „Tylko nowe” (co AUTO.quickEveryMin): lista działu „od najnowszych”; NOWA oferta = id, którego ta przeglądarka
//    jeszcze nie widziała (Vinted nie podaje daty na liście, a kolejność mieszają podbicia i oferty ze starych
//    szkiców – dlatego nie „id większe niż”); koniec po AUTO.stronBezNowych stronach bez nowych albo po 10 stronach.
//    W KAŻDĄ nową ofertę wchodzi po opis, „Dodane …”, wysyłkę, rezerwację.
//  • Pełny skan (co AUTO.fullEveryHours, zespół dzieli się działami przez chmurę): Vinted pokazuje najwyżej
//    960 ofert na wyszukiwanie, więc dział dzieli się filtrem ceny na przedziały < 900 ofert (jak OLX).
//    Komplet -> chmura wyłącza oferty Vinted, których już nie ma. Gdy filtr ceny nie działa – skan NIE jest
//    oznaczony jako komplet (nic nie zniknie przez pomyłkę), a dziennik mówi to wprost.
//  Zapytania po kolei, z przerwami, z tej karty, jak człowiek. Niczego nie ukrywa ani nie obchodzi; przy odmowie
//  (401/403/429) robi przerwę AUTO.przerwaPoOdmowieMin.
// =============================================================================
'use strict';

const WERSJA = 'v1.1';
const DZIALY = {                         // dział Radaru -> kategorie Vinted (Elektronika → Komputery → Części)
  dyski: [3607],                         // Wewnętrzne dyski twarde
  karty_graficzne: [3602],               // Karty graficzne
  procesory: [3599],                     // Procesory
  ram: [3603],                           // Pamięci RAM
};
const NAZWY = { dyski: 'Dyski', karty_graficzne: 'Karty graficzne', procesory: 'Procesory', ram: 'RAM' };
const AUTO = {
  quickEveryMin: 60,            // „Tylko nowe” co tyle minut (Ustawienia)
  fullEveryHours: 12,           // pełny skan działu co tyle godzin (Ustawienia)
  profiles: Object.keys(DZIALY),
  perPage: 96,                  // tyle pokazuje strona Vinted
  maxStron: 10,                 // limit Vinted: 960 ofert na wyszukiwanie
  limitWyszukiwania: 900,       // pełny skan: przedział ceny dzielony, gdy ma więcej ofert
  pierwszyRazStron: 2,          // pierwsze „Tylko nowe” (nic jeszcze nie widziano): tylko 2 najnowsze strony
  stronBezNowych: 2,            // koniec po tylu stronach z rzędu bez nowych ofert
  przerwaLista: [2000, 4000],   // ms między stronami listy (Ustawienia)
  przerwaOgloszenie: [3000, 6000],   // ms między wejściami w ogłoszenia (Ustawienia)
  maxSzczegolow: 250,           // najwyżej tyle wejść w ogłoszenia na dział w jednym przebiegu (reszta bez opisu)
  pamiecId: 60000,              // tyle ostatnio widzianych id na dział pamięta przeglądarka
  przerwaPoOdmowieMin: 30,
  ponowPelnyMin: 15,            // nieudany pełny skan działu: ponów najwcześniej po tylu minutach
};

// ---------------------------------------------------------------------------- czyste funkcje (testy: Node)
// „Dodane 31 min.” / „2 godz.” / „3 dni” / „tydzień” / „wczoraj” -> przybliżona data (ISO), albo null
function wzgledna(txt, teraz) {
  if (!txt) return null;
  const t = String(txt).toLowerCase();
  const iso = ms => new Date(ms).toISOString();
  if (/teraz|chwil/.test(t)) return iso(teraz);
  if (/wczoraj/.test(t)) return iso(teraz - 864e5);
  const m = t.match(/(\d+)?\s*(sek|min|godz|dzie|dni|tydz|tyg|mies|rok|lat)/);
  if (!m) return null;
  const n = m[1] ? +m[1] : 1;
  const jedn = { sek: 1e3, min: 6e4, godz: 36e5, dzie: 864e5, dni: 864e5, tydz: 6048e5, tyg: 6048e5, mies: 2592e6, rok: 31536e6, lat: 31536e6 }[m[2]];
  return iso(teraz - n * jedn);
}

// Dane Next.js ze strony (self.__next_f.push([1,"..."])) sklejone w jeden tekst
function rscTekst(html) {
  let out = '';
  const re = /self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)/g;
  let m;
  while ((m = re.exec(html))) { try { out += JSON.parse('"' + m[1] + '"'); } catch (e) { /* uszkodzony kawałek – pomiń */ } }
  return out;
}

// Strona ogłoszenia -> szczegóły (rozpoznanie 06.12: opis w ld+json Product, reszta w blokach Next.js)
function szczegoly(html, teraz) {
  const out = { opis: null, dodane_txt: null, dodane: null, zarezerwowana: null, zamknieta: null, wysylka_zl: null, catalog_id: null };
  const ld = html.match(/<script type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/);
  if (ld) {
    try {
      let j;
      try { j = JSON.parse(ld[1]); } catch (e) { j = JSON.parse(ld[1].replace(/[\u0000-\u001f]/g, c => (c === '\n' ? '\\n' : ' '))); }
      const p = Array.isArray(j) ? j.find(x => x && x['@type'] === 'Product') : j;
      if (p && p.description) out.opis = String(p.description);
    } catch (e) { /* bez opisu */ }
  }
  const r = rscTekst(html);
  const g = re => { const m = r.match(re); return m ? m[1] : null; };
  out.dodane_txt = g(/"code":"upload_date","data":\{"title":"[^"]*","value":"([^"]+)"/);
  out.dodane = wzgledna(out.dodane_txt, teraz);
  const rez = g(/"is_reserved":(true|false)/); out.zarezerwowana = rez == null ? null : rez === 'true';
  const zam = g(/"is_closed":(true|false)/); out.zamknieta = zam == null ? null : zam === 'true';
  const w = g(/"shipping":\{"type":"shipping","originalPrice":\{"amount":"([\d.]+)"/); out.wysylka_zl = w == null ? null : +w;
  out.catalog_id = g(/"catalog_id":"(\d+)"/);
  return out;
}

// Tokeny, które strona Vinted dokleja do zapytań API (są w HTML strony)
function tokeny(html) {
  const csrf = (html.match(/CSRF_TOKEN\\*"\s*:\s*\\*"([0-9a-fA-F-]{36})/) || [])[1] || null;
  const anon = (html.match(/anonId\\*"\s*:\s*\\*"([0-9a-fA-F-]{36})/) || [])[1] || null;
  return { csrf, anon };
}

// Jedna strona listy: które oferty są nowe (nie widziane) i czy to już koniec
function nowePozycje(items, widziane, juz) {
  return (items || []).filter(i => i && i.id != null && !widziane.has(+i.id) && !juz.has(+i.id));
}

// Pozycja z listy -> tylko pola potrzebne w chmurze (paczka pełnego skanu bywa na 25 tys. ofert)
function przytnij(i) {
  const u = i.user || {}, p = i.photo || {}, b = i.item_box || {};
  return { id: i.id, title: i.title, url: i.url, price: i.price, total_item_price: i.total_item_price, service_fee: i.service_fee,
           item_box: { first_line: b.first_line, second_line: b.second_line }, user: { id: u.id, login: u.login, business: u.business },
           photo: { url: p.url }, promoted: i.promoted, favourite_count: i.favourite_count, view_count: i.view_count };
}

// Pełny skan: przedział ceny z liczbą ofert ponad limit -> dwie połówki (do pełnych groszy)
function podzielPrzedzial([a, b]) {
  const m = Math.round((a + b) / 2 * 100) / 100;
  return m <= a || m >= b ? null : [[a, m], [m, b]];
}

if (typeof GM_xmlhttpRequest === 'undefined') {
  if (typeof module !== 'undefined') module.exports = { wzgledna, rscTekst, szczegoly, tokeny, nowePozycje, przytnij, podzielPrzedzial, AUTO, DZIALY };
} else {
// =============================================================================
//  Automat (Tampermonkey)
// =============================================================================
  (() => {
    const now = () => Date.now();
    const get = (k, d) => GM_getValue(k, d), set = (k, v) => GM_setValue(k, v);
    const sleep = ms => new Promise(r => setTimeout(r, ms));
    const los = ([a, b]) => a + Math.random() * (b - a);
    const CHM = { repo: '__REPO_DANE__', kod: '__REPO_KOD__', token: '__TOKEN__' };
    const PANEL_URL = '__PANEL_URL__';
    const ALL = Object.keys(DZIALY);
    let M = null;                                       // menu (na końcu)

    // ---------- ustawienia z menu (Ustaw.), zapisane w Tampermonkey ----------
    const DEFAULTS = { quickEveryMin: AUTO.quickEveryMin, fullEveryHours: AUTO.fullEveryHours, listaMin: 2, listaMax: 4,
                       oglMin: 3, oglMax: 6, profiles: [...ALL] };
    const settings = () => ({ ...DEFAULTS, ...get('vt_settings', {}) });
    function applySettings() {
      const s = settings();
      AUTO.quickEveryMin = Math.max(15, +s.quickEveryMin || DEFAULTS.quickEveryMin);
      AUTO.fullEveryHours = Math.max(2, +s.fullEveryHours || DEFAULTS.fullEveryHours);
      const lMin = Math.max(1.5, +s.listaMin || 2), lMax = Math.max(lMin + 0.5, +s.listaMax || 4);
      const oMin = Math.max(2, +s.oglMin || 3), oMax = Math.max(oMin + 0.5, +s.oglMax || 6);
      AUTO.przerwaLista = [lMin * 1000, lMax * 1000];
      AUTO.przerwaOgloszenie = [oMin * 1000, oMax * 1000];
      AUTO.profiles = (s.profiles || []).filter(p => DZIALY[p]);
    }
    applySettings();

    // ---------- dziennik i stan działów ----------
    function note(msg, kind = '') {
      const j = get('vt_journal', []);
      j.push({ t: now(), msg: String(msg).slice(0, 400), kind });
      set('vt_journal', j.slice(-400));
      console.log('%c[Vinted]', 'color:#6E9BFF;font-weight:bold', msg);
      if (M) M.render();
    }
    const profState = () => get('vt_prof', {});
    function setProf(p, patch) { const s = profState(); s[p] = { ...(s[p] || {}), ...patch }; set('vt_prof', s); }
    function pushHist(p, n) { const h = get('vt_hist', {}); h[p] = [...(h[p] || []), { t: now(), n }].slice(-24); set('vt_hist', h); }

    // ---------- blokada kart (jak bot OLX v3.7: liczy się tylko przy postępie) ----------
    const LOCK_MS = 3 * 60e3, ZAWIS_MS = 10 * 60e3;
    let TAB = null;
    try { TAB = sessionStorage.getItem('vt_tab'); } catch (e) { /* bez sessionStorage */ }
    if (!TAB) { TAB = Math.random().toString(36).slice(2) + now().toString(36); try { sessionStorage.setItem('vt_tab', TAB); } catch (e) { /* jw. */ } }
    let postep = 0, busy = false, cur = null, pokolenie = 0;
    const coRobi = () => cur ? `${cur.mode === 'full' ? 'pełny skan' : 'tylko nowe'} · ${NAZWY[cur.profil] || ''}` : '';
    const lock = () => get('vt_lock', null) || { t: 0 };
    const innaKarta = () => { const l = lock(); return !!l.t && now() - l.t < LOCK_MS && l.tab !== TAB && !(l.postep && now() - l.postep > ZAWIS_MS); };
    const wezLock = () => set('vt_lock', { t: now(), tab: TAB, postep: postep || now(), co: coRobi() });
    const puls = () => { if (now() - postep < ZAWIS_MS) wezLock(); };
    const oddajLock = () => { if (lock().tab === TAB) set('vt_lock', null); };
    window.addEventListener('pagehide', () => { if (busy) oddajLock(); });

    // ---------- zapytania do Vinted (z tej karty, jak strona) ----------
    class Odmowa extends Error {}
    async function pobierz(url, opts, jak) {
      for (let proba = 1; ; proba++) {
        if (cur) { cur.requests++; cur.lastAt = now(); }
        const ctl = new AbortController();
        const kill = setTimeout(() => ctl.abort(), 30e3);
        let res = null, blad = null;
        try { res = await fetch(url, { credentials: 'include', signal: ctl.signal, ...opts }); } catch (e) { blad = e.name === 'AbortError' ? 'brak odpowiedzi w 30 s' : 'sieć: ' + e.message; }
        finally { clearTimeout(kill); }
        postep = now(); wezLock();
        if (cur) cur.lastAt = now();
        if (res && res.ok) return jak === 'json' ? res.json() : res.text();
        if (res && (res.status === 401 || res.status === 403 || res.status === 429)) throw new Odmowa('HTTP ' + res.status);
        if (res && res.status === 404) return null;
        if (proba >= 3) throw new Error(blad || 'HTTP ' + (res && res.status));
        await sleep(15000 * proba);
      }
    }
    let TK = null;
    async function tk() {
      if (TK && TK.csrf && TK.anon) return TK;
      TK = tokeny(document.documentElement.innerHTML);
      if (!TK.csrf || !TK.anon) TK = tokeny(await pobierz(location.origin + '/', { headers: { accept: 'text/html' } }, 'text') || '');
      if (!TK.csrf || !TK.anon) throw new Error('brak tokenów strony Vinted (odśwież kartę F5)');
      return TK;
    }
    // cena: [od, do] zł albo null (bez filtra)
    async function lista(catId, page, cena) {
      const t = await tk();
      const u = new URL('https://api.vinted.pl/svc-catalogue/items');
      const p = { page, per_page: AUTO.perPage, search_text: '', order: 'newest_first', 'attribute_ids[catalog]': catId,
                  'attribute_ids[brand]': '', 'attribute_ids[status]': '', 'attribute_ids[color]': '' };
      if (cena) Object.assign(p, { price_from: cena[0], price_to: cena[1], currency: 'PLN' });
      Object.entries(p).forEach(([k, v]) => u.searchParams.set(k, v));
      const j = await pobierz(u, { headers: { accept: 'application/json, text/plain, */*', 'x-csrf-token': t.csrf, 'x-anon-id': t.anon,
                                               'x-next-app': 'marketplace-web', platform: 'web', locale: 'pl-PL' } }, 'json');
      return j || { items: [], pagination: { total_entries: 0, total_pages: 0 } };
    }
    const ileOfert = j => +((j && j.pagination && j.pagination.total_entries) || 0);
    const ileStron = j => +((j && j.pagination && j.pagination.total_pages) || 0);

    // ---------- chmura (prywatne repo GitHub) – jak bot OLX ----------
    function gh(method, url, data, headers, timeoutMs) {
      return new Promise(resolve => {
        try {
          GM_xmlhttpRequest({ method, url, data, timeout: timeoutMs || 120000,
            headers: { Authorization: 'Bearer ' + CHM.token, Accept: 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28', ...(headers || {}) },
            onload: r => resolve({ status: r.status, text: r.responseText }),
            onerror: () => resolve({ status: 0, text: '' }), ontimeout: () => resolve({ status: 0, text: '' }) });
        } catch (e) { resolve({ status: 0, text: String(e) }); }
      });
    }
    let relId = null;
    async function skrzynka() {
      if (relId) return relId;
      const r = await gh('GET', `https://api.github.com/repos/${CHM.repo}/releases/tags/skrzynka`);
      try { relId = JSON.parse(r.text).id; } catch (e) { relId = null; }
      return relId;
    }
    async function wyslij(profil, obj) {
      const id = await skrzynka();
      if (!id) return { error: 'chmura: brak dostępu do repozytorium (zły klucz w skrypcie?)' };
      const blob = await new Response(new Blob([JSON.stringify(obj)]).stream().pipeThrough(new CompressionStream('gzip'))).blob();
      const nazwa = `dump_vinted_${profil}_${obj.mode}_${now()}_${Math.random().toString(36).slice(2, 8)}.json.gz`;
      for (let proba = 1; proba <= 3; proba++) {
        const r = await gh('POST', `https://uploads.github.com/repos/${CHM.repo}/releases/${id}/assets?name=${encodeURIComponent(nazwa)}`, blob,
                           { 'Content-Type': 'application/gzip' }, 10 * 60e3);
        postep = now();
        if (r.status === 201) {
          gh('POST', `https://api.github.com/repos/${CHM.kod}/actions/workflows/chmura.yml/dispatches`, JSON.stringify({ ref: 'main' }),
             { 'Content-Type': 'application/json' });
          return { ok: true };
        }
        if ([401, 403, 404].includes(r.status)) return { error: `chmura: odmowa dostępu (HTTP ${r.status})` };
        await sleep(5000 * proba);
      }
      return { error: 'chmura: nie udało się wysłać paczki (internet?)' };
    }
    let receiver = { ok: null, at: 0, pelne: {}, baza: {} };
    async function refreshReceiver() {
      const r = await gh('GET', `https://api.github.com/repos/${CHM.repo}/contents/stan.json`, null,
                         { Accept: 'application/vnd.github.raw+json' }, 15000);
      if (r.status === 200 || r.status === 404) {
        let j = {};
        try { j = r.status === 200 ? JSON.parse(r.text) : {}; } catch (e) { j = {}; }
        receiver = { ok: true, at: now(), pelne: j.pelne_vinted || {}, baza: j.baza_vinted || {} };
      } else receiver = { ...receiver, ok: false, at: now() };
      return receiver;
    }
    // ostatni pełny skan działu: zespół (chmura) albo ta przeglądarka
    const lastFull = p => Math.max(Date.parse(receiver.pelne[p] || '') || 0, (profState()[p] || {}).lastFull || 0);

    // ---------- wejścia w nowe ogłoszenia (opis, „Dodane”, wysyłka, rezerwacja) ----------
    async function wejdzWNowe(nowe, profil) {
      const kolejka = [...nowe.values()].sort((a, b) => b.id - a.id).slice(0, AUTO.maxSzczegolow);
      cur.etap = 'ogłoszenia'; cur.total = kolejka.length; cur.ads = 0;
      for (const it of kolejka) {
        if (get('vt_paused', false)) throw new Error('wstrzymano');
        await sleep(los(AUTO.przerwaOgloszenie));
        const url = it.url && it.url.startsWith('http') ? it.url : location.origin + (it.url || `/items/${it.id}`);
        const html = await pobierz(url, { headers: { accept: 'text/html' } }, 'text');
        cur.ads++;
        if (html) it.szczegoly = szczegoly(html, now());
        else it.zniknela = true;                    // 404 – już jej nie ma
      }
      if (nowe.size > kolejka.length) note(`${NAZWY[profil]}: ${nowe.size - kolejka.length} nowych bez opisu (limit ${AUTO.maxSzczegolow} wejść na przebieg)`, 'warn');
    }

    // ---------- „Tylko nowe” jednego działu ----------
    async function szybki(profil) {
      const startedAt = new Date(now()).toISOString();
      const widzianeArr = get('vt_seen_' + profil, []);
      const widziane = new Set(widzianeArr);
      const pierwszy = widziane.size === 0;
      const nowe = new Map(), zobaczone = [], jobs = [];
      let error = null, granicaWszedzie = true;
      try {
        for (const cat of DZIALY[profil]) {
          const job = { name: `${NAZWY[profil]} (kat. ${cat})`, strony: 0, pobrane: 0, swieze: 0, granica: false };
          jobs.push(job);
          const maxStron = pierwszy ? AUTO.pierwszyRazStron : AUTO.maxStron;
          let bez = 0;
          for (let page = 1; page <= maxStron; page++) {
            if (get('vt_paused', false)) throw new Error('wstrzymano');
            cur.etap = `lista, strona ${page}`;
            const j = await lista(cat, page);
            const items = j.items || [];
            job.strony++; job.pobrane += items.length; cur.strony++;
            items.forEach(i => zobaczone.push(+i.id));
            const n = nowePozycje(items, widziane, nowe);
            n.forEach(i => nowe.set(+i.id, { ...przytnij(i), catalog_id: String(cat) }));
            job.swieze += n.length;
            if (!items.length || page >= (ileStron(j) || 1)) { job.granica = true; break; }
            bez = n.length ? 0 : bez + 1;
            if (bez >= AUTO.stronBezNowych) { job.granica = true; break; }
            await sleep(los(AUTO.przerwaLista));
          }
          if (pierwszy) job.granica = true;           // start od zera: „od teraz” liczymy od tych stron
          if (!job.granica) { granicaWszedzie = false; note(`${NAZWY[profil]}: ponad ${AUTO.maxStron} stron nowych – część mogła umknąć (zrób pełny skan)`, 'warn'); }
        }
        await wejdzWNowe(nowe, profil);
      } catch (e) {
        error = e.message;
        if (e instanceof Odmowa) { set('vt_przerwa_do', now() + AUTO.przerwaPoOdmowieMin * 60e3); note(`Vinted odmówił (${e.message}) – przerwa ${AUTO.przerwaPoOdmowieMin} min`, 'bad'); }
      }
      const ads = [...nowe.values()].filter(i => !i.zniknela);
      const out = { zrodlo: 'vinted', wersja: WERSJA, profil, mode: 'quick', complete: false, startedAt,
                    finishedAt: new Date(now()).toISOString(), error, jobs, nAds: ads.length, ads,
                    pokrycie: !error && granicaWszedzie ? { od: null, do: startedAt } : null };
      if (!ads.length && error) return { error, out };
      const r = ads.length || out.pokrycie ? await wyslij(profil, out) : { ok: true };
      if (r.error) return { error: r.error, out };
      if (!error) {                                   // pamiętaj widziane TYLKO po udanym przebiegu
        const wszystkie = [...widzianeArr, ...zobaczone.filter(i => !widziane.has(i))];
        set('vt_seen_' + profil, [...new Set(wszystkie)].slice(-AUTO.pamiecId));
      }
      return { out, error };
    }

    // ---------- pełny skan jednego działu: podział ceną (limit 960 ofert na wyszukiwanie) ----------
    async function pelny(profil) {
      const startedAt = new Date(now()).toISOString();
      const widzianeArr = get('vt_seen_' + profil, []);
      const widziane = new Set(widzianeArr);
      const wszystkie = new Map(), jobs = [];
      let error = null, komplet = true;
      try {
        for (const cat of DZIALY[profil]) {
          const job = { name: `${NAZWY[profil]} (kat. ${cat})`, strony: 0, pobrane: 0, przedzialy: 0, ofert: 0, granica: false };
          jobs.push(job);
          const zbierz = (j, cena) => {
            const items = j.items || [];
            job.strony++; job.pobrane += items.length; cur.strony++;
            items.forEach(i => { if (i && i.id != null) wszystkie.set(+i.id, { ...przytnij(i), catalog_id: String(cat) }); });
            cur.ads = wszystkie.size;
            return items.length;
          };
          cur.etap = 'liczę oferty';
          const caly = await lista(cat, 1, null);
          const ile = ileOfert(caly);
          job.ofert = ile; cur.total = (cur.total || 0) + ile;
          let liscie;                                    // [cena, pierwsza strona]
          if (ile <= AUTO.limitWyszukiwania) liscie = [[null, caly]];
          else {
            // czy Vinted przyjmuje filtr ceny? (absurdalnie drogi przedział powinien być prawie pusty)
            await sleep(los(AUTO.przerwaLista));
            const test = await lista(cat, 1, [100000, 10000000]);
            if (ileOfert(test) >= Math.min(ile, AUTO.limitWyszukiwania)) {
              komplet = false;
              note(`${NAZWY[profil]}: Vinted nie przyjął filtra ceny – pełny skan pobierze tylko ${AUTO.maxStron * AUTO.perPage} najnowszych, oferty NIE zostaną wyłączone`, 'bad');
              liscie = [[null, caly]];
            } else {
              liscie = [];
              const stos = [[100000, 10000000, test], [0, 100000, null]];
              while (stos.length) {
                if (get('vt_paused', false)) throw new Error('wstrzymano');
                const [a, b, gotowa] = stos.pop();
                let j = gotowa;
                if (!j) { await sleep(los(AUTO.przerwaLista)); cur.etap = `dzielę ceną ${a}–${b} zł`; j = await lista(cat, 1, [a, b]); }
                const n = ileOfert(j);
                const pol = n > AUTO.limitWyszukiwania ? podzielPrzedzial([a, b]) : null;
                if (pol) { stos.push([...pol[1], null], [...pol[0], null]); continue; }
                if (n > AUTO.limitWyszukiwania) { komplet = false; note(`${NAZWY[profil]}: przedział ${a}–${b} zł ma ponad ${AUTO.limitWyszukiwania} ofert i nie da się go podzielić`, 'warn'); }
                liscie.push([[a, b], j]);
              }
            }
          }
          job.przedzialy = liscie.length;
          for (const [cena, pierwsza] of liscie) {
            if (!zbierz(pierwsza, cena)) continue;
            const stron = Math.min(ileStron(pierwsza) || 1, AUTO.maxStron);
            for (let page = 2; page <= stron; page++) {
              if (get('vt_paused', false)) throw new Error('wstrzymano');
              await sleep(los(AUTO.przerwaLista));
              cur.etap = `${cena ? cena[0] + '–' + cena[1] + ' zł, ' : ''}strona ${page}/${stron}`;
              if (!zbierz(await lista(cat, page, cena), cena)) break;
            }
          }
          job.granica = true;
        }
        const nowe = new Map([...wszystkie].filter(([id]) => !widziane.has(id)));
        if (widziane.size) await wejdzWNowe(nowe, profil);   // pierwszy raz: tysiące „nowych” – bez wejść
      } catch (e) {
        error = e.message;
        if (e instanceof Odmowa) { set('vt_przerwa_do', now() + AUTO.przerwaPoOdmowieMin * 60e3); note(`Vinted odmówił (${e.message}) – przerwa ${AUTO.przerwaPoOdmowieMin} min`, 'bad'); }
      }
      const ads = [...wszystkie.values()].filter(i => !i.zniknela);
      const complete = !error && komplet;
      const out = { zrodlo: 'vinted', wersja: WERSJA, profil, mode: 'full', complete, startedAt,
                    finishedAt: new Date(now()).toISOString(), error, jobs, nAds: ads.length, ads,
                    pokrycie: complete ? { od: null, do: startedAt } : null };
      if (!ads.length) return { error: error || 'pusta lista', out };
      cur.etap = 'wysyłam do chmury';
      const r = await wyslij(profil, out);
      if (r.error) return { error: r.error, out };
      if (!error) set('vt_seen_' + profil, [...new Set([...widzianeArr, ...wszystkie.keys()])].slice(-AUTO.pamiecId));
      return { out, error };
    }

    // ---------- cykl: kilka działów po kolei ----------
    const quickDue = () => now() - (+get('vt_last_quick', 0) || 0) >= AUTO.quickEveryMin * 60e3;
    async function cykl(mode, profile) {
      if (busy) return;
      busy = true;
      if (innaKarta()) { busy = false; note('Inna karta Vinted właśnie pobiera', 'warn'); return; }
      postep = now(); wezLock();
      const moje = ++pokolenie;
      const beat = setInterval(puls, 30e3);
      const podsum = [];
      note(`${mode === 'full' ? 'Pełny skan' : 'Tylko nowe'}: ${profile.map(p => NAZWY[p]).join(', ')}`);
      try {
        for (const p of profile) {
          if (get('vt_paused', false)) { podsum.push('wstrzymano'); break; }
          if (mode === 'full' && p !== profile[0] && quickDue()) { podsum.push('pełny przerwany na „Tylko nowe”'); break; }
          cur = { mode, profil: p, startedAt: now(), lastAt: now(), requests: 0, strony: 0, ads: 0, total: 0, etap: '', kolejka: profile.slice(profile.indexOf(p) + 1).map(x => NAZWY[x]).join(', ') };
          M.render();
          const { out, error } = mode === 'full' ? await pelny(p) : await szybki(p);
          if (moje !== pokolenie) return;
          const n = out ? out.nAds : 0;
          const wejsc = out ? out.ads.filter(a => a.szczegoly).length : 0;
          const strony = out ? out.jobs.reduce((s, j) => s + j.strony, 0) : 0;
          if (error) {
            note(`${NAZWY[p]}: ${error}` + (n ? ` · wysłano ${n} ofert` : ''), 'bad');
            podsum.push(`${NAZWY[p]}: błąd`);
            setProf(p, { error, result: null, t: now() });
            if (mode === 'full') set('vt_full_retry_' + p, now() + AUTO.ponowPelnyMin * 60e3);
          } else if (mode === 'full') {
            const przedz = out.jobs.reduce((s, j) => s + (j.przedzialy || 0), 0);
            note(`${NAZWY[p]}: pełny skan – ${nf(n)} ofert · ${strony} str. · ${przedz} przedz. ceny · ${wejsc} nowych z opisem` + (out.complete ? '' : ' · NIE komplet'), out.complete ? 'good' : 'warn');
            podsum.push(`${NAZWY[p]}: ${nf(n)}`);
            setProf(p, { error: null, result: `pełny: ${nf(n)} ofert`, t: now(), ...(out.complete ? { lastFull: now() } : {}) });
            set('vt_full_retry_' + p, 0);
          } else {
            note(`${NAZWY[p]}: ${n} nowych · ${wejsc} z opisem · ${strony} str.`, 'good');
            podsum.push(`${NAZWY[p]}: +${n}`);
            setProf(p, { error: null, result: `tylko nowe: +${n}`, t: now(), lastQuick: now() });
            pushHist(p, n);
          }
          if (error && /HTTP 40[13]|HTTP 429/.test(error)) break;
        }
      } catch (e) {
        note(`Błąd bota: ${e && e.message || e}`, 'bad');
      } finally {
        clearInterval(beat);
        if (moje === pokolenie) {
          if (mode === 'quick') set('vt_last_quick', now());
          cur = null; oddajLock(); busy = false;
        }
      }
      if (moje !== pokolenie) return;
      set('vt_summary', podsum.join(' | '));
      refreshReceiver().then(() => M.render());
    }

    async function tick() {
      if (busy && postep && now() - postep > 2 * ZAWIS_MS) {
        note(`Bot stał bez postępu ${Math.round((now() - postep) / 60e3)} min (${coRobi()}) – restart cyklu`, 'bad');
        pokolenie++; busy = false; cur = null; oddajLock();
      }
      M.render();
      if (busy || get('vt_paused', false)) return;
      if (now() < (+get('vt_przerwa_do', 0) || 0)) return;
      if (innaKarta()) return;
      if (!AUTO.profiles.length) return;
      if (quickDue()) return cykl('quick', AUTO.profiles);
      await refreshReceiver();
      const due = AUTO.profiles.filter(p => now() >= (+get('vt_full_retry_' + p, 0) || 0) && now() - lastFull(p) >= AUTO.fullEveryHours * 3600e3)
                               .sort((a, b) => lastFull(a) - lastFull(b));
      if (due.length && !busy) return cykl('full', due);
    }

    function start(mode, profile) {
      if (busy) { note('Już trwa pobieranie – poczekaj, aż się skończy', 'warn'); return; }
      if (innaKarta()) { const l = lock(); note(`Inna karta Vinted właśnie pobiera${l.co ? ' (' + l.co + ')' : ''}`, 'warn'); return; }
      set('vt_paused', false); set('vt_przerwa_do', 0);          // ręczne kliknięcie = świadoma decyzja
      note(`${mode === 'full' ? 'Pełny skan' : 'Tylko nowe'} – uruchomione ręcznie`);
      cykl(mode, profile || AUTO.profiles);
    }

    // =========================================================================
    //  MENU: wspólny panel wtyczek Radaru (deploy/radar_menu.js – ten sam co w bocie OLX), wysuwany z lewej.
    // =========================================================================
/*__RADAR_MENU__*/

    let logFilter = 'all';
    function statusLine() {
      const przerwa = +get('vt_przerwa_do', 0) || 0;
      if (get('vt_paused', false)) return { dot: C.muted, text: 'Wstrzymany', sub: 'nic nie pobiera – wznowisz w menu' };
      if (cur && now() - (cur.lastAt || now()) > 90e3) return { dot: C.bad, text: 'Brak odpowiedzi Vinted – ponawiam', sub: 'zapytanie zostanie powtórzone' };
      if (cur) return { dot: C.acc, text: `${cur.mode === 'full' ? 'Pełny skan' : 'Tylko nowe'} · ${NAZWY[cur.profil]}`, sub: cur.etap };
      if (now() < przerwa) return { dot: C.bad, text: `Vinted odmówił – przerwa do ${hhmm(przerwa)}` };
      if (innaKarta()) { const l = lock(); return { dot: C.acc, text: 'Pobiera inna karta Vinted', sub: l.co ? `${l.co} · ta karta czeka` : 'ta karta czeka' }; }
      if (receiver.ok === false) return { dot: C.bad, text: 'Brak połączenia z chmurą', sub: 'sprawdź internet – ponawiam' };
      return { dot: C.good, text: 'Czeka na następną aktualizację', sub: get('vt_summary', '') };
    }
    const progress = () => (cur && cur.total ? Math.min(100, Math.round(cur.ads / cur.total * 100)) : null);
    const lastQuick = () => +get('vt_last_quick', 0) || 0;

    function tabStan() {
      const paused = get('vt_paused', false);
      let b = '';
      if (cur) {
        const pct = progress();
        const mins = (now() - cur.startedAt) / 60e3;
        const rate = mins > 0.5 ? cur.requests / mins : null;
        const stale = now() - (cur.lastAt || now());
        const kind = cur.mode === 'full' ? 'Pełny skan' : 'Tylko nowe';
        const jedn = cur.etap === 'ogłoszenia' ? 'ogłoszeń' : cur.mode === 'full' ? 'ofert' : 'nowych ofert';
        b += `<div style="background:${C.chip};border-radius:18px;padding:18px;display:flex;flex-direction:column;gap:14px">${sec('Teraz')}` +
          `<div><div style="font-size:14px;color:${C.soft}">${esc(kind)}: <b style="color:${C.text}">${esc(NAZWY[cur.profil])}</b></div>` +
          `<div style="display:flex;align-items:baseline;gap:8px;margin-top:4px"><span style="font:700 40px/1 ${HEAD};letter-spacing:-.02em">${nf(cur.ads)}</span>` +
          `<span style="font:14px ${MONO};color:${C.muted}">${cur.total ? '/ ' + nf(cur.total) + ' ' : ''}${jedn}</span>` +
          (pct != null ? `<span style="margin-left:auto;font:700 20px ${HEAD};color:${C.acc}">${pct}%</span>` : '') + `</div></div>` +
          (pct != null ? `<div role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100" style="height:8px;border-radius:99px;background:${C.line};overflow:hidden"><div style="height:8px;width:${pct}%;background:${C.acc};border-radius:99px;transition:width .4s"></div></div>` : '') +
          `<div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px">` +
          stat('tempo', rate ? `${rate.toFixed(0)}/min` : '…') + stat('strony', nf(cur.strony)) + stat('zapytań', nf(cur.requests)) + `</div>` +
          `<div style="font:12px ${MONO};color:${C.muted}">od ${hhmm(cur.startedAt)} · ${esc(cur.etap || '…')}` + (cur.kolejka ? ` · potem: ${esc(cur.kolejka)}` : '') + `</div>` +
          `<div style="font-size:12px;color:${stale > 90e3 ? C.bad : C.muted}">ostatnia odpowiedź Vinted: ${ago(cur.lastAt || now())}</div></div>`;
      } else {
        const st = statusLine();
        b += `<div style="background:${C.chip};border-radius:18px;padding:18px;display:flex;flex-direction:column;gap:8px">${sec('Teraz')}` +
          `<div style="display:flex;align-items:center;gap:10px"><span style="width:10px;height:10px;border-radius:50%;background:${st.dot};box-shadow:0 0 0 4px ${st.dot}2e;flex:none"></span>` +
          `<div style="font:700 18px ${HEAD}">${esc(paused ? 'Wstrzymany – nic nie pobiera' : st.text)}</div></div>` +
          `<div style="font-size:12.5px;color:${C.muted}">${esc(st.sub || '')}</div></div>`;
      }
      const najstarszy = AUTO.profiles.length ? Math.min(...AUTO.profiles.map(lastFull)) : 0;
      b += `<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px">` +
        card(`<div style="font-size:12px;color:${C.muted}">Tylko nowe</div><div style="font:700 18px ${HEAD};margin-top:4px">${paused ? 'wstrzymana' : inMin(lastQuick() + AUTO.quickEveryMin * 60e3)}</div>` +
             `<div style="font-size:12px;color:${C.muted};margin-top:2px">co ${AUTO.quickEveryMin} min · ostatnia ${dayTime(lastQuick())}</div>`) +
        card(`<div style="font-size:12px;color:${C.muted}">Pełny skan</div><div style="font:700 18px ${HEAD};margin-top:4px">co ${AUTO.fullEveryHours} h</div>` +
             `<div style="font-size:12px;color:${C.muted};margin-top:2px">${najstarszy ? 'najstarszy ' + dayTime(najstarszy) : 'zespół dzieli się działami'}</div>`) + `</div>`;
      const last = [...get('vt_journal', [])].reverse().slice(0, 4);
      if (last.length) b += `<div>${sec('Ostatnie zdarzenia')}` + last.map((e, i) => logRow(e, i === last.length - 1, true)).join('') + `</div>`;
      return b;
    }

    function tabDzialy() {
      const ps = profState(), hist = get('vt_hist', {}), baza = receiver.baza || {};
      let b = `<div style="font-size:12px;color:${C.muted}">Działy włączasz w zakładce Ustaw. „Skanuj” robi pełny skan tylko tego działu.</div>`;
      for (const p of ALL) {
        const on = AUTO.profiles.includes(p), s = ps[p] || {}, lf = lastFull(p), working = cur && cur.profil === p;
        const old = lf && now() - lf > 24 * 3600e3;
        const dot = !on ? C.line : working ? C.acc : s.error ? C.bad : old ? C.warn : lf ? C.good : C.muted;
        const bz = baza[p] || {};
        const when = !on ? 'wyłączony' : working ? (cur.mode === 'full' ? 'pełny skan teraz' : 'tylko nowe teraz')
          : `pełny ${dayTime(lf)}` + (old ? ` · dane sprzed ${age(lf)}` : lf ? ` · następny ${inMin(lf + AUTO.fullEveryHours * 3600e3)}` : ' · czeka na pierwszy pełny skan');
        b += `<div style="display:flex;flex-direction:column;gap:10px;padding:12px 14px;border:1px solid ${C.line};border-radius:16px;opacity:${on ? 1 : .5}">` +
          `<div style="display:flex;align-items:center;gap:12px"><span style="width:10px;height:10px;border-radius:50%;background:${dot};flex:none"></span>` +
          `<div style="flex:1;min-width:0"><div style="font-weight:600;font-size:14.5px">${esc(NAZWY[p])}</div><div style="font-size:12px;color:${C.muted};margin-top:1px">${esc(when)}</div></div>` +
          spark(hist[p]) + `</div>` +
          `<div style="display:flex;align-items:center;gap:14px;flex-wrap:wrap">` +
          `<span style="font:12px ${MONO};color:${C.muted}">w bazie <b style="color:${C.text}">${nf(bz.aktywne)}</b></span>` +
          `<span style="font:12px ${MONO};color:${C.muted}">nowe 24 h <b style="color:${C.good}">${bz.nowe_24h != null ? '+' + nf(bz.nowe_24h) : '–'}</b></span>` +
          `<span style="flex:1"></span>` + (on && !working ? smallBtn('scan1', 'Skanuj', `data-p="${p}"`) : '') + `</div>` +
          (s.result ? `<div style="font-size:11.5px;color:${C.muted}">ostatnio: ${esc(s.result)} · ${dayTime(s.t)}</div>` : '') +
          (s.error ? `<div style="font-size:11.5px;color:${C.bad}">${esc(s.error)}</div>` : '') + `</div>`;
      }
      return b;
    }

    function tabBaza() {
      const r = receiver;
      const row = (dot, name, detail) => `<div style="display:flex;gap:12px;align-items:center;padding:12px 14px;border:1px solid ${C.line};border-radius:14px">` +
        `<span style="width:10px;height:10px;border-radius:50%;background:${dot};flex:none"></span><div style="min-width:0"><div style="font-weight:600">${name}</div>` +
        `<div style="font-size:12px;color:${C.muted}">${detail}</div></div></div>`;
      const tot = Object.values(r.baza || {}).reduce((a, x) => ({ a: a.a + (x.aktywne || 0), n: a.n + (x.nowe_24h || 0) }), { a: 0, n: 0 });
      let b = `<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px">` +
        statOut('ofert Vinted w bazie', nf(tot.a)) + statOut('nowe w 24 h', '+' + nf(tot.n), C.good) + `</div>`;
      b += `<a href="${PANEL_URL}" target="_blank" rel="noopener" style="display:flex;align-items:center;justify-content:center;gap:8px;min-height:46px;border-radius:14px;background:${C.acc};color:${C.ink};font-weight:700;font-size:14px;text-decoration:none">Otwórz panel Radar ${ic('ext', 16, 2.2)}</a>`;
      b += sec('Połączenia');
      b += row(r.ok ? C.good : r.ok === false ? C.bad : C.muted, 'Chmura (baza zespołu)',
        r.ok ? `połączona · stan sprawdzony ${hhmm(r.at)}` : r.ok === false ? 'brak połączenia – sprawdź internet albo klucz w skrypcie' : 'sprawdzam…');
      const lastErr = [...get('vt_journal', [])].reverse().find(e => /HTTP|odmówił|brak odpowiedzi|tokenów/.test(e.msg));
      b += row(lastErr && now() - lastErr.t < 3600e3 ? C.warn : C.good, 'Vinted', lastErr ? `ostatni błąd ${dayTime(lastErr.t)}: ${esc(lastErr.msg)}` : 'odpowiada, bez błędów');
      const ost = Object.entries(r.pelne || {}).sort((a, c) => Date.parse(c[1]) - Date.parse(a[1]))[0];
      if (ost) b += card(`<div style="font-size:12px;color:${C.muted}">Ostatni pełny skan Vinted w zespole</div><div style="font-weight:600;margin-top:2px">${esc(NAZWY[ost[0]] || ost[0])} · ${dayTime(Date.parse(ost[1]))}</div>`);
      return b;
    }

    function tabUst() {
      const s = settings();
      const inp = (id, val, min, step, suffix) => `<label style="display:flex;align-items:center;gap:8px;justify-content:space-between;padding:10px 0;border-bottom:1px solid ${C.line2}">` +
        `<span>${suffix[0]}</span><span style="display:flex;align-items:center;gap:6px"><input data-set="${id}" type="number" min="${min}" step="${step}" value="${val}" ` +
        `style="width:84px;min-height:36px;box-sizing:border-box;border-radius:10px;border:1px solid ${C.line};background:${C.chip};color:${C.text};font:500 13px ${MONO};padding:0 10px;text-align:right">` +
        `<span style="color:${C.muted};font-size:12px;width:30px">${suffix[1]}</span></span></label>`;
      let b = sec('Harmonogram') +
        inp('quickEveryMin', s.quickEveryMin, 15, 5, ['Tylko nowe co (najczęściej 15)', 'min']) +
        inp('fullEveryHours', s.fullEveryHours, 2, 1, ['Pełny skan co', 'h']) +
        sec('Tempo') +
        inp('listaMin', s.listaMin, 1.5, 0.5, ['Strony listy: przerwa od', 's']) +
        inp('listaMax', s.listaMax, 2, 0.5, ['Strony listy: przerwa do', 's']) +
        inp('oglMin', s.oglMin, 2, 0.5, ['Ogłoszenia: przerwa od', 's']) +
        inp('oglMax', s.oglMax, 2.5, 0.5, ['Ogłoszenia: przerwa do', 's']) +
        sec('Działy');
      for (const p of ALL) {
        b += `<label style="display:flex;align-items:center;gap:12px;padding:10px 0;border-bottom:1px solid ${C.line2};cursor:pointer">` +
          `<input data-prof="${p}" type="checkbox" ${(s.profiles || []).includes(p) ? 'checked' : ''} style="width:18px;height:18px;accent-color:${C.acc};margin:0">` +
          `<span style="flex:1">${NAZWY[p]}</span></label>`;
      }
      b += `<div style="display:flex;gap:8px;margin-top:12px">${smallBtn('saveset', 'Zapisz ustawienia', '', 'primary')}${smallBtn('resetset', 'Domyślne')}</div>`;
      b += sec('Porządki') + `<div style="display:flex;gap:8px;flex-wrap:wrap">${smallBtn('clearlog', 'Wyczyść dziennik', '', 'danger')}${smallBtn('unlock', 'Zwolnij blokadę kart', '', 'danger')}${smallBtn('forget', 'Zapomnij widziane', '', 'danger')}</div>` +
        `<div style="font-size:12px;color:${C.muted}">„Zwolnij blokadę” – gdy menu pokazuje „pobiera inna karta”, a żadna inna karta Vinted nie jest otwarta. „Zapomnij widziane” – następne „Tylko nowe” zacznie od zera.</div>`;
      return b;
    }

    M = radarMenu({
      nazwa: 'Radar · Vinted', krotka: 'Vinted', prefix: 'vt',
      tabs: [['stan', 'Stan'], ['dzialy', 'Działy'], ['baza', 'Chmura'], ['ust', 'Ustaw.'], ['log', 'Dziennik']],
      body: t => t === 'dzialy' ? tabDzialy() : t === 'baza' ? tabBaza() : t === 'ust' ? tabUst()
        : t === 'log' ? tabLogHtml(get('vt_journal', []), logFilter) : tabStan(),
      footer: () => {
        const paused = get('vt_paused', false);
        return [['quick', 'Tylko nowe', 'primary', 'refresh'], ['full', 'Pełny skan'], ['pause', paused ? 'Wznów' : 'Wstrzymaj', 'ghost', paused ? 'play' : 'pause']];
      },
      status: statusLine, progress,
      uchwyt: () => {
        const pct = progress();
        if (pct != null) return { txt: pct + '%', color: C.acc };
        if (get('vt_paused', false)) return { txt: 'stop', color: C.muted };
        if (now() < (+get('vt_przerwa_do', 0) || 0)) return { txt: 'przerwa', color: C.bad };
        if (cur) return { txt: 'teraz', color: C.acc };
        return { txt: Math.max(0, Math.round((lastQuick() + AUTO.quickEveryMin * 60e3 - now()) / 60e3)) + ' min', color: C.muted };
      },
      onOpen: () => refreshReceiver().then(() => M.render()),
      onTab: t => { if (t === 'baza' || t === 'dzialy') refreshReceiver().then(() => M.render()); },
      zywy: t => t !== 'ust',
      onAction: (t, act) => {
        const p = t.dataset.p;
        if (t.dataset.logf) { logFilter = t.dataset.logf; return; }
        if (act === 'pause') {
          const v = !get('vt_paused', false); set('vt_paused', v);
          note(v ? 'Wstrzymano (z menu) – pobieranie zatrzyma się po bieżącym zapytaniu' : 'Wznowiono (z menu)', 'warn');
          if (!v) setTimeout(tick, 500);
        } else if (act === 'quick') start('quick');
        else if (act === 'full') start('full');
        else if (act === 'scan1' && p) start('full', [p]);
        else if (act === 'saveset' || act === 'resetset') {
          if (act === 'resetset') set('vt_settings', {});
          else {
            const box = t.closest('aside'), v = {};
            box.querySelectorAll('[data-set]').forEach(i => { v[i.dataset.set] = parseFloat(i.value); });
            v.profiles = [...box.querySelectorAll('[data-prof]')].filter(i => i.checked).map(i => i.dataset.prof);
            set('vt_settings', v);
          }
          applySettings();
          note(`Ustawienia: tylko nowe co ${AUTO.quickEveryMin} min, pełny co ${AUTO.fullEveryHours} h, działy: ${AUTO.profiles.map(x => NAZWY[x]).join(', ') || 'żaden'}`, 'good');
        } else if (act === 'clearlog') { if (confirm('Wyczyścić dziennik?')) set('vt_journal', []); }
        else if (act === 'unlock') { set('vt_lock', null); note('Blokada kart zwolniona ręcznie', 'warn'); }
        else if (act === 'forget') {
          if (confirm('Zapomnieć widziane oferty? Następne „Tylko nowe” zacznie od 2 najnowszych stron.')) { ALL.forEach(x => set('vt_seen_' + x, [])); note('Zapomniano widziane oferty', 'warn'); }
        } else if (act === 'dl') pobierzTxt(get('vt_journal', []), 'vinted_bot_dziennik');
      },
    });

    refreshReceiver().then(() => M.render());
    setTimeout(tick, 5000);
    setInterval(tick, 60e3);
  })();
}
