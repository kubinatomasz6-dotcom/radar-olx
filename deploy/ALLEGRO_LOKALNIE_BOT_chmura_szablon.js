// ==UserScript==
// @name         Radar – Allegro Lokalnie Bot
// @namespace    olx-ssd-bot
// @version      1.0
// @description  Zbiera oferty z Allegro Lokalnie (karty, RAM, procesory, płyty, dyski SSD, komputery): „Tylko nowe” co godzinę i pełny skan działów raz na dobę, wysyła je do Radaru w chmurze (GitHub).
// @match        https://allegrolokalnie.pl/*
// @noframes
// @run-at       document-idle
// @grant        GM_xmlhttpRequest
// @grant        GM_getValue
// @grant        GM_setValue
// @connect      api.github.com
// @connect      uploads.github.com
// ==/UserScript==
// =============================================================================
//  Allegro Lokalnie Bot v1.0 (10.12) – to samo co bot OLX i wtyczka Vinted, ten sam panel (deploy/radar_menu.js,
//  wysuwany z lewej). Na otwartej karcie allegrolokalnie.pl:
//  • Lista kategorii jest w HTML z serwera (56–60 kart na stronę, ?page=N, stronicowanie w atrybucie
//    data-mlc-listing-bottom-pagination, stan oferty w ld+json ItemList). Wtyczka pobiera TE SAME strony listy co
//    przeglądarka (fetch z tej karty, ta sama domena) – zawsze tylko zrodlo=lokalnie (bez wmieszanych ofert allegro.pl).
//  • „Tylko nowe” (co AUTO.quickEveryMin): lista działu od najnowszych (sort=startingTime-desc); NOWA = uuid, którego ta
//    przeglądarka jeszcze nie widziała; koniec po AUTO.stronBezNowych stronach bez nowych (pierwszy raz: 2 strony).
//  • Pełny skan (co AUTO.fullEveryHours, zespół dzieli się działami przez chmurę): wszystkie strony działu; dział ponad
//    AUTO.maxStron stron dzielony filtrem ceny (price_from / price_to). Komplet -> chmura wyłącza oferty AL, których
//    już nie ma. Gdy filtr ceny nie działa albo strona wraca inna niż prosiliśmy – skan NIE jest kompletem.
//  • W ogłoszenia v1.0 nie wchodzi (tytuł, cena, typ, stan, miasto są na liście).
//  Zapytania po kolei, z przerwami 2–4 s, z tej karty, jak człowiek. Niczego nie ukrywa ani nie obchodzi: przy odmowie
//  (403/429) albo stronie z captcha – stop, komunikat i AUTO.przerwaPoOdmowieMin minut bez zapytań.
// =============================================================================
'use strict';

const WERSJA = 'v1.0';
const KATEGORIE = {                      // id kategorii Allegro -> ścieżka listy (drzewo jak na allegro.pl)
  260019: '/oferty/podzespoly-komputerowe/karty-graficzne-260019',
  257226: '/oferty/podzespoly-komputerowe/pamiec-ram-257226',
  257222: '/oferty/podzespoly-komputerowe/procesory-257222',
  4228: '/oferty/podzespoly-komputerowe/plyty-glowne-4228',
  257335: '/oferty/dyski-i-pamieci-przenosne/dyski-ssd-257335',
  486: '/oferty/komputery/komputery-stacjonarne-486',
};
const DZIALY = {                         // dział Radaru -> kategorie Allegro Lokalnie
  karty_graficzne: [260019],
  ram: [257226],
  procesory: [257222],
  plyty_glowne: [4228],
  dyski: [257335],                       // tylko SSD (kategoria HDD – id do ustalenia)
  komputery: [486],
};
const NAZWY = { karty_graficzne: 'Karty graficzne', ram: 'RAM', procesory: 'Procesory', plyty_glowne: 'Płyty główne',
                dyski: 'Dyski SSD', komputery: 'Komputery' };
const AUTO = {
  quickEveryMin: 60,            // „Tylko nowe” co tyle minut (Ustawienia)
  fullEveryHours: 24,           // pełny skan działu co tyle godzin (Ustawienia)
  profiles: Object.keys(DZIALY),
  maxStron: 100,                // pełny skan: więcej stron w jednym wyszukiwaniu -> podział ceną (limit serwisu nieznany)
  maxStronSzybki: 10,           // „Tylko nowe”: najwyżej tyle stron na dział
  pierwszyRazStron: 2,          // pierwsze „Tylko nowe” (nic jeszcze nie widziano): tylko 2 najnowsze strony
  stronBezNowych: 2,            // koniec po tylu stronach z rzędu bez nowych ofert
  przerwaLista: [2000, 4000],   // ms między stronami listy (Ustawienia)
  pamiecId: 60000,              // tyle ostatnio widzianych ofert na dział pamięta przeglądarka
  przerwaPoOdmowieMin: 30,
  ponowPelnyMin: 15,            // nieudany pełny skan działu: ponów najwcześniej po tylu minutach
};
const ORIGIN = 'https://allegrolokalnie.pl';

// ---------------------------------------------------------------------------- czyste funkcje (testy: Node)
const ENCJE = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ', '#39': "'" };
function encje(s) {
  return String(s ?? '').replace(/&(#x[0-9a-f]+|#\d+|[a-z0-9]+);/gi, (m, e) => {
    if (e[0] === '#') {
      const n = e[1] === 'x' || e[1] === 'X' ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10);
      return n === 160 ? ' ' : String.fromCodePoint(n);
    }
    return ENCJE[e.toLowerCase()] ?? m;
  });
}
const tekst = html => encje(String(html ?? '').replace(/<[^>]*>/g, ' ')).replace(/[\s  ]+/g, ' ').trim();
const atrybut = (tag, nazwa) => { const m = tag.match(new RegExp('\\s' + nazwa + '="([^"]*)"')); return m ? encje(m[1]) : null; };
const json = s => { try { return JSON.parse(s); } catch (e) { return null; } };

// „1 750” / „1 750,50” / „30 000” -> liczba (zł) albo null
function cenaZl(txt) {
  const t = String(txt ?? '').replace(/[\s  ]/g, '').replace(/zł$/i, '').replace(',', '.');
  return /^\d+(\.\d+)?$/.test(t) ? +t : null;
}

const STAN_LD = { NewCondition: 'nowy', UsedCondition: 'uzywany', DamagedCondition: 'uszkodzony', RefurbishedCondition: 'uzywany' };
const TYP = { buy_now: 'kup_teraz', bidding: 'licytacja', classified: 'ogloszenie' };
const slugZ = href => { const m = String(href || '').match(/\/oferta\/([^/?#]+)/); return m ? m[1] : null; };

// Stan ofert z ld+json strony (ItemList): slug -> nowy / uzywany / uszkodzony
function stanyLd(html) {
  const out = {};
  const re = /<script[^>]*application\/ld\+json[^>]*>([\s\S]*?)<\/script>/g;
  let m;
  while ((m = re.exec(html))) {
    const j = json(m[1]);
    for (const e of (j && j['@type'] === 'ItemList' && j.itemListElement) || []) {
      const it = (e && e.item) || {};
      const slug = slugZ(it.url), st = String(it.itemCondition || '').split('/').pop();
      if (slug && STAN_LD[st]) out[slug] = STAN_LD[st];
    }
  }
  return out;
}

// Jedna karta oferty (<article> listy) -> pola dla Radaru, albo null (oferta z allegro.pl / nie-oferta)
function karta(art, stany) {
  const a = art.match(/<a\b[^>]*class="mlc-card mlc-itembox"[^>]*>/);
  if (!a) return null;
  const href = atrybut(a[0], 'href') || '';
  if (!href.startsWith('/oferta/')) return null;               // „oferta z allegro” – link na allegro.pl
  const slug = slugZ(href);
  const an = json(atrybut(a[0], 'data-experiment-analytics') || '') || {};
  const typ = (art.match(/mlc-itembox__offer-type--(buy_now|bidding|classified)\b/) || [])[1];
  const cena = cenaZl(tekst((art.match(/ml-offer-price__dollars">([\s\S]*?)<\/span>/) || [])[1]));
  const grosze = (art.match(/ml-offer-price__cents">([\s\S]*?)<\/span>/) || [])[1];
  const sprz = tekst((art.match(/(Sprzedający:[^<]*)/) || [])[1]);
  const params = {};
  const reP = /<li class="mlc-itembox__params__param">([\s\S]*?)<\/li>/g;
  let p;
  while ((p = reP.exec(art))) {
    const m = p[1].match(/([^<>]+?):\s*<span class="mlc-itembox__params__param__name">([\s\S]*?)<\/span>/);
    if (m) params[tekst(m[1])] = tekst(m[2]);
  }
  const kon = art.match(/data-mlc-itembox-bidding-remaining-time="([^"]*)"/);
  const koniec = kon ? json(encje(kon[1])) : null;
  const osob = (tekst(art).match(/(\d+)\s+os[óo]b\w*\s+licytuj/) || [])[1];
  const nowyBadge = /ml-badges__badge--new\b/.test(art);
  const kat = (href.match(/[?&]navCategoryId=(\d+)/) || [])[1] || an.category_id || null;
  const img = (art.match(/<img\b[^>]*\ssrc="([^"]+)"/) || [])[1];
  return {
    uuid: an.lokalnie_offer_id || atrybut(art, 'data-card-analytics-click') || null,
    allegro_id: an.offer_id || null,
    slug, url: '/oferta/' + slug,
    tytul: tekst((art.match(/<h3 class="mlc-itembox__title"[^>]*>([\s\S]*?)<\/h3>/) || [])[1]),
    cena: cena != null && grosze ? cena + (cenaZl(tekst(grosze)) || 0) / 100 : cena,
    typ: TYP[typ] || null,
    stan: stany[slug] || (nowyBadge ? 'nowy' : null),
    miasto: tekst((art.match(/<address[^>]*>([\s\S]*?)<\/address>/) || [])[1]) || null,
    firma: /firma/i.test(sprz) ? true : /osoba prywatna/i.test(sprz) ? false : null,
    promowana: /data-mlc-sponsor-modal-button|mlc-itembox__body-header--promoted/.test(art),
    smart: /mlc-itembox__smart-icon/.test(art),
    darmowa_dostawa: /ml-badges__badge--free-delivery/.test(art),
    kategoria: kat ? String(kat) : null,
    parametry: params,
    licytacja: typ === 'bidding' ? { koniec: (koniec && koniec.endingAt) || null, osob: osob ? +osob : null } : null,
    foto: img ? encje(img) : null,
  };
}

// Strona listy -> { karty, strona: {page, has_next_page, pages_count, next_page_url} | null, ofert, blokada }
function parsujListe(html) {
  html = String(html || '');
  const stany = stanyLd(html);
  const karty = [];
  const re = /<article\b[\s\S]*?<\/article>/g;
  let m;
  while ((m = re.exec(html))) { const k = karta(m[0], stany); if (k && (k.uuid || k.slug)) karty.push(k); }
  const pg = html.match(/data-mlc-listing-bottom-pagination="([^"]*)"/);
  const strona = pg ? json(encje(pg[1])) : null;
  const ile = html.match(/mlc-listing__offer-count__number">\s*([\d\s ]+)</);
  return { karty, strona, ofert: ile ? cenaZl(ile[1]) : null, blokada: blokada(html, karty.length) };
}

// Odmowa / captcha / obca strona -> powód (wtedy stop i przerwa), inaczej null. NIC nie obchodzimy.
function blokada(html, nKart) {
  if (/captcha|datadome|cf-chl|challenge-platform|perimeterx|px-captcha/i.test(html) && !nKart) return 'captcha / weryfikacja „czy jesteś człowiekiem”';
  if (!/mlc-listing|mlc-itembox/.test(html)) return 'nieznana strona (to nie lista ofert – captcha albo zmiana serwisu?)';
  return null;
}

// Adres strony listy: tylko Allegro Lokalnie; od najnowszych; strona; przedział ceny [od, do] zł
function adresListy(kat, page, cena, sort) {
  const u = new URL(KATEGORIE[kat] || `/oferty/kategoria-${kat}`, ORIGIN);
  u.searchParams.set('zrodlo', 'lokalnie');
  u.searchParams.set('sort', sort || 'startingTime-desc');
  if (cena) { u.searchParams.set('price_from', String(cena[0])); u.searchParams.set('price_to', String(cena[1])); }
  if (page > 1) u.searchParams.set('page', String(page));
  return u.toString();
}

const klucz = k => k.uuid || k.slug;
// Jedna strona listy: które oferty są nowe (nie widziane) – promowane nie są „nowe” (stoją na górze poza kolejnością)
function nowePozycje(karty, widziane, juz) {
  return (karty || []).filter(k => k && klucz(k) && !widziane.has(klucz(k)) && !juz.has(klucz(k)));
}

// Pełny skan: przedział ceny z liczbą stron ponad limit -> dwie połówki (pełne złote)
function podzielPrzedzial([a, b]) {
  const m = Math.round((a + b) / 2);
  return m <= a || m >= b ? null : [[a, m], [m, b]];
}

if (typeof GM_xmlhttpRequest === 'undefined') {
  if (typeof module !== 'undefined') module.exports = { encje, cenaZl, stanyLd, karta, parsujListe, blokada, adresListy, nowePozycje, podzielPrzedzial, AUTO, DZIALY, KATEGORIE, WERSJA };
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
    const DEFAULTS = { quickEveryMin: AUTO.quickEveryMin, fullEveryHours: AUTO.fullEveryHours, listaMin: 2, listaMax: 4, profiles: [...ALL] };
    const settings = () => ({ ...DEFAULTS, ...get('al_settings', {}) });
    function applySettings() {
      const s = settings();
      AUTO.quickEveryMin = Math.max(15, +s.quickEveryMin || DEFAULTS.quickEveryMin);
      AUTO.fullEveryHours = Math.max(2, +s.fullEveryHours || DEFAULTS.fullEveryHours);
      const lMin = Math.max(2, +s.listaMin || 2), lMax = Math.max(lMin + 0.5, +s.listaMax || 4);
      AUTO.przerwaLista = [lMin * 1000, lMax * 1000];
      AUTO.profiles = (s.profiles || []).filter(p => DZIALY[p]);
    }
    applySettings();

    // ---------- dziennik i stan działów ----------
    function note(msg, kind = '') {
      const j = get('al_journal', []);
      j.push({ t: now(), msg: String(msg).slice(0, 400), kind });
      set('al_journal', j.slice(-400));
      console.log('%c[Allegro Lokalnie]', 'color:#6E9BFF;font-weight:bold', msg);
      if (M) M.render();
    }
    const profState = () => get('al_prof', {});
    function setProf(p, patch) { const s = profState(); s[p] = { ...(s[p] || {}), ...patch }; set('al_prof', s); }
    function pushHist(p, n) { const h = get('al_hist', {}); h[p] = [...(h[p] || []), { t: now(), n }].slice(-24); set('al_hist', h); }

    // ---------- blokada kart (jak bot OLX v3.7: liczy się tylko przy postępie) ----------
    const LOCK_MS = 3 * 60e3, ZAWIS_MS = 10 * 60e3;
    let TAB = null;
    try { TAB = sessionStorage.getItem('al_tab'); } catch (e) { /* bez sessionStorage */ }
    if (!TAB) { TAB = Math.random().toString(36).slice(2) + now().toString(36); try { sessionStorage.setItem('al_tab', TAB); } catch (e) { /* jw. */ } }
    let postep = 0, busy = false, cur = null, pokolenie = 0;
    const coRobi = () => cur ? `${cur.mode === 'full' ? 'pełny skan' : 'tylko nowe'} · ${NAZWY[cur.profil] || ''}` : '';
    const lock = () => get('al_lock', null) || { t: 0 };
    const innaKarta = () => { const l = lock(); return !!l.t && now() - l.t < LOCK_MS && l.tab !== TAB && !(l.postep && now() - l.postep > ZAWIS_MS); };
    const wezLock = () => set('al_lock', { t: now(), tab: TAB, postep: postep || now(), co: coRobi() });
    const puls = () => { if (now() - postep < ZAWIS_MS) wezLock(); };
    const oddajLock = () => { if (lock().tab === TAB) set('al_lock', null); };
    window.addEventListener('pagehide', () => { if (busy) oddajLock(); });

    // ---------- strony listy Allegro Lokalnie (z tej karty, ta sama domena, jak przeglądarka) ----------
    class Odmowa extends Error {}
    async function pobierz(url) {
      for (let proba = 1; ; proba++) {
        if (cur) { cur.requests++; cur.lastAt = now(); }
        const ctl = new AbortController();
        const kill = setTimeout(() => ctl.abort(), 30e3);
        let res = null, blad = null;
        try { res = await fetch(url, { credentials: 'include', signal: ctl.signal, headers: { accept: 'text/html' } }); } catch (e) { blad = e.name === 'AbortError' ? 'brak odpowiedzi w 30 s' : 'sieć: ' + e.message; }
        finally { clearTimeout(kill); }
        postep = now(); wezLock();
        if (cur) cur.lastAt = now();
        if (res && (res.status === 401 || res.status === 403 || res.status === 429)) throw new Odmowa('HTTP ' + res.status);
        if (res && res.ok) {
          const html = await res.text();
          const d = parsujListe(html);
          if (d.blokada) throw new Odmowa(d.blokada);
          return d;
        }
        if (res && res.status === 404) return { karty: [], strona: null, ofert: 0, blokada: null };
        if (proba >= 3) throw new Error(blad || 'HTTP ' + (res && res.status));
        await sleep(15000 * proba);
      }
    }
    const lista = (kat, page, cena) => pobierz(adresListy(kat, page, cena));
    const ileStron = d => +((d && d.strona && d.strona.pages_count) || (d && d.karty && d.karty.length ? 1 : 0));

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
      const nazwa = `dump_allegro_lokalnie_${profil}_${obj.mode}_${now()}_${Math.random().toString(36).slice(2, 8)}.json.gz`;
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
        receiver = { ok: true, at: now(), pelne: j.pelne_al || {}, baza: j.baza_al || {} };
      } else receiver = { ...receiver, ok: false, at: now() };
      return receiver;
    }
    // ostatni pełny skan działu: zespół (chmura) albo ta przeglądarka
    const lastFull = p => Math.max(Date.parse(receiver.pelne[p] || '') || 0, (profState()[p] || {}).lastFull || 0);
    const odmowa = e => { set('al_przerwa_do', now() + AUTO.przerwaPoOdmowieMin * 60e3); note(`Allegro Lokalnie odmówiło (${e.message}) – stop, przerwa ${AUTO.przerwaPoOdmowieMin} min. Niczego nie obchodzimy: jeśli to captcha, rozwiąż ją sam na stronie albo poczekaj.`, 'bad'); };

    // ---------- „Tylko nowe” jednego działu ----------
    async function szybki(profil) {
      const startedAt = new Date(now()).toISOString();
      const widzianeArr = get('al_seen_' + profil, []);
      const widziane = new Set(widzianeArr);
      const pierwszy = widziane.size === 0;
      const zebrane = new Map(), nowe = new Set(), jobs = [];
      let error = null, granicaWszedzie = true;
      try {
        for (const kat of DZIALY[profil]) {
          const job = { name: `${NAZWY[profil]} (kat. ${kat})`, strony: 0, pobrane: 0, swieze: 0, granica: false };
          jobs.push(job);
          const maxStron = pierwszy ? AUTO.pierwszyRazStron : AUTO.maxStronSzybki;
          let bez = 0;
          for (let page = 1; page <= maxStron; page++) {
            if (get('al_paused', false)) throw new Error('wstrzymano');
            cur.etap = `lista, strona ${page}`;
            const d = await lista(kat, page);
            job.strony++; job.pobrane += d.karty.length; cur.strony++;
            // promowane stoją blokiem na górze strony (10.12: 50 z 56 kart na 1. stronie) poza kolejnością „od
            // najnowszych” – nie decydują o końcu i nie dostają daty „teraz”, ale trafiają do paczki i do widzianych
            const zwykle = d.karty.filter(k => !k.promowana);
            const n = nowePozycje(zwykle, widziane, nowe);
            d.karty.forEach(k => zebrane.set(klucz(k), { ...k, kategoria: k.kategoria || String(kat) }));
            n.forEach(k => { nowe.add(klucz(k)); if (!pierwszy) zebrane.get(klucz(k)).nowa = true; });
            job.swieze += n.length; cur.ads = nowe.size;
            if (!d.karty.length || !(d.strona && d.strona.has_next_page) || page >= (ileStron(d) || 1)) { job.granica = true; break; }
            if (zwykle.length) bez = n.length ? 0 : bez + 1;
            if (bez >= AUTO.stronBezNowych) { job.granica = true; break; }
            await sleep(los(AUTO.przerwaLista));
          }
          if (pierwszy) job.granica = true;           // start od zera: „od teraz” liczymy od tych stron
          if (!job.granica) { granicaWszedzie = false; note(`${NAZWY[profil]}: ponad ${AUTO.maxStronSzybki} stron nowych – część mogła umknąć (zrób pełny skan)`, 'warn'); }
        }
      } catch (e) {
        error = e.message;
        if (e instanceof Odmowa) odmowa(e);
      }
      const ads = [...zebrane.values()];
      const out = { zrodlo: 'allegro_lokalnie', wersja: WERSJA, profil, mode: 'quick', complete: false, startedAt,
                    finishedAt: new Date(now()).toISOString(), error, jobs, nAds: ads.length, nNowych: nowe.size, ads,
                    pokrycie: !error && granicaWszedzie ? { od: null, do: startedAt } : null };
      if (!ads.length && error) return { error, out };
      const r = ads.length ? await wyslij(profil, out) : { ok: true };
      if (r.error) return { error: r.error, out };
      if (!error) {                                   // pamiętaj widziane TYLKO po udanym przebiegu
        set('al_seen_' + profil, [...new Set([...widzianeArr, ...zebrane.keys()])].slice(-AUTO.pamiecId));
      }
      return { out, error };
    }

    // ---------- pełny skan jednego działu: wszystkie strony, ponad AUTO.maxStron – podział ceną ----------
    async function pelny(profil) {
      const startedAt = new Date(now()).toISOString();
      const widzianeArr = get('al_seen_' + profil, []);
      const wszystkie = new Map(), jobs = [];
      let error = null, komplet = true;
      try {
        for (const kat of DZIALY[profil]) {
          const job = { name: `${NAZWY[profil]} (kat. ${kat})`, strony: 0, pobrane: 0, przedzialy: 0, ofert: 0, granica: false };
          jobs.push(job);
          const zbierz = d => {
            job.strony++; job.pobrane += d.karty.length; cur.strony++;
            d.karty.forEach(k => wszystkie.set(klucz(k), { ...k, kategoria: k.kategoria || String(kat) }));
            cur.ads = wszystkie.size;
            return d.karty.length;
          };
          cur.etap = 'liczę oferty';
          const caly = await lista(kat, 1, null);
          const stronCaly = ileStron(caly);
          job.ofert = caly.ofert || 0; cur.total = (cur.total || 0) + (caly.ofert || 0);
          let liscie;                                    // [cena, pierwsza strona]
          if (stronCaly <= AUTO.maxStron) liscie = [[null, caly]];
          else {
            // czy serwis przyjmuje filtr ceny? (absurdalnie drogi przedział powinien być prawie pusty)
            await sleep(los(AUTO.przerwaLista));
            const test = await lista(kat, 1, [100000, 10000000]);
            if (ileStron(test) >= Math.min(stronCaly, AUTO.maxStron)) {
              komplet = false;
              note(`${NAZWY[profil]}: filtr ceny nie zadziałał – pełny skan pobierze tylko ${AUTO.maxStron} stron, oferty NIE zostaną wyłączone`, 'bad');
              liscie = [[null, caly]];
            } else {
              liscie = [];
              const stos = [[100000, 10000000, test], [0, 100000, null]];
              while (stos.length) {
                if (get('al_paused', false)) throw new Error('wstrzymano');
                const [a, b, gotowa] = stos.pop();
                let d = gotowa;
                if (!d) { await sleep(los(AUTO.przerwaLista)); cur.etap = `dzielę ceną ${a}–${b} zł`; d = await lista(kat, 1, [a, b]); }
                const n = ileStron(d);
                const pol = n > AUTO.maxStron ? podzielPrzedzial([a, b]) : null;
                if (pol) { stos.push([...pol[1], null], [...pol[0], null]); continue; }
                if (n > AUTO.maxStron) { komplet = false; note(`${NAZWY[profil]}: przedział ${a}–${b} zł ma ponad ${AUTO.maxStron} stron i nie da się go podzielić`, 'warn'); }
                liscie.push([[a, b], d]);
              }
            }
          }
          job.przedzialy = liscie.length;
          for (const [cena, pierwsza] of liscie) {
            if (!zbierz(pierwsza)) continue;
            const stron = Math.min(ileStron(pierwsza) || 1, AUTO.maxStron);
            for (let page = 2; page <= stron; page++) {
              if (get('al_paused', false)) throw new Error('wstrzymano');
              await sleep(los(AUTO.przerwaLista));
              cur.etap = `${cena ? cena[0] + '–' + cena[1] + ' zł, ' : ''}strona ${page}/${stron}`;
              const d = await lista(kat, page, cena);
              if (d.strona && +d.strona.page !== page) {       // serwis oddał inną stronę (limit stron?) – nie komplet
                komplet = false;
                note(`${NAZWY[profil]}: prosiliśmy o stronę ${page}, przyszła ${d.strona.page} – skan NIE jest kompletem`, 'warn');
                break;
              }
              if (!zbierz(d)) break;
              if (d.strona && d.strona.has_next_page === false) break;
            }
          }
          job.granica = true;
        }
      } catch (e) {
        error = e.message;
        if (e instanceof Odmowa) odmowa(e);
      }
      const ads = [...wszystkie.values()];
      const complete = !error && komplet;
      const out = { zrodlo: 'allegro_lokalnie', wersja: WERSJA, profil, mode: 'full', complete, startedAt,
                    finishedAt: new Date(now()).toISOString(), error, jobs, nAds: ads.length, ads,
                    pokrycie: complete ? { od: null, do: startedAt } : null };
      if (!ads.length) return { error: error || 'pusta lista', out };
      cur.etap = 'wysyłam do chmury';
      const r = await wyslij(profil, out);
      if (r.error) return { error: r.error, out };
      if (!error) set('al_seen_' + profil, [...new Set([...widzianeArr, ...wszystkie.keys()])].slice(-AUTO.pamiecId));
      return { out, error };
    }

    // ---------- cykl: kilka działów po kolei ----------
    const quickDue = () => now() - (+get('al_last_quick', 0) || 0) >= AUTO.quickEveryMin * 60e3;
    async function cykl(mode, profile) {
      if (busy) return;
      busy = true;
      if (innaKarta()) { busy = false; note('Inna karta Allegro Lokalnie właśnie pobiera', 'warn'); return; }
      postep = now(); wezLock();
      const moje = ++pokolenie;
      const beat = setInterval(puls, 30e3);
      const podsum = [];
      note(`${mode === 'full' ? 'Pełny skan' : 'Tylko nowe'}: ${profile.map(p => NAZWY[p]).join(', ')}`);
      try {
        for (const p of profile) {
          if (get('al_paused', false)) { podsum.push('wstrzymano'); break; }
          if (now() < (+get('al_przerwa_do', 0) || 0)) { podsum.push('przerwa po odmowie'); break; }
          if (mode === 'full' && p !== profile[0] && quickDue()) { podsum.push('pełny przerwany na „Tylko nowe”'); break; }
          cur = { mode, profil: p, startedAt: now(), lastAt: now(), requests: 0, strony: 0, ads: 0, total: 0, etap: '', kolejka: profile.slice(profile.indexOf(p) + 1).map(x => NAZWY[x]).join(', ') };
          M.render();
          const { out, error } = mode === 'full' ? await pelny(p) : await szybki(p);
          if (moje !== pokolenie) return;
          const n = out ? out.nAds : 0;
          const strony = out ? out.jobs.reduce((s, j) => s + j.strony, 0) : 0;
          if (error) {
            note(`${NAZWY[p]}: ${error}` + (n ? ` · wysłano ${n} ofert` : ''), 'bad');
            podsum.push(`${NAZWY[p]}: błąd`);
            setProf(p, { error, result: null, t: now() });
            if (mode === 'full') set('al_full_retry_' + p, now() + AUTO.ponowPelnyMin * 60e3);
          } else if (mode === 'full') {
            const przedz = out.jobs.reduce((s, j) => s + (j.przedzialy || 0), 0);
            note(`${NAZWY[p]}: pełny skan – ${nf(n)} ofert · ${strony} str. · ${przedz} przedz. ceny` + (out.complete ? '' : ' · NIE komplet'), out.complete ? 'good' : 'warn');
            podsum.push(`${NAZWY[p]}: ${nf(n)}`);
            setProf(p, { error: null, result: `pełny: ${nf(n)} ofert`, t: now(), ...(out.complete ? { lastFull: now() } : {}) });
            set('al_full_retry_' + p, 0);
          } else {
            note(`${NAZWY[p]}: ${out.nNowych} nowych · ${n} ofert z ${strony} str.`, 'good');
            podsum.push(`${NAZWY[p]}: +${out.nNowych}`);
            setProf(p, { error: null, result: `tylko nowe: +${out.nNowych}`, t: now(), lastQuick: now() });
            pushHist(p, out.nNowych);
          }
          if (now() < (+get('al_przerwa_do', 0) || 0)) break;          // odmowa / captcha – koniec cyklu
        }
      } catch (e) {
        note(`Błąd bota: ${e && e.message || e}`, 'bad');
      } finally {
        clearInterval(beat);
        if (moje === pokolenie) {
          if (mode === 'quick') set('al_last_quick', now());
          cur = null; oddajLock(); busy = false;
        }
      }
      if (moje !== pokolenie) return;
      set('al_summary', podsum.join(' | '));
      refreshReceiver().then(() => M.render());
    }

    async function tick() {
      if (busy && postep && now() - postep > 2 * ZAWIS_MS) {
        note(`Bot stał bez postępu ${Math.round((now() - postep) / 60e3)} min (${coRobi()}) – restart cyklu`, 'bad');
        pokolenie++; busy = false; cur = null; oddajLock();
      }
      M.render();
      if (busy || get('al_paused', false)) return;
      if (now() < (+get('al_przerwa_do', 0) || 0)) return;
      if (innaKarta()) return;
      if (!AUTO.profiles.length) return;
      if (quickDue()) return cykl('quick', AUTO.profiles);
      await refreshReceiver();
      const due = AUTO.profiles.filter(p => now() >= (+get('al_full_retry_' + p, 0) || 0) && now() - lastFull(p) >= AUTO.fullEveryHours * 3600e3)
                               .sort((a, b) => lastFull(a) - lastFull(b));
      if (due.length && !busy) return cykl('full', due);
    }

    function start(mode, profile) {
      if (busy) { note('Już trwa pobieranie – poczekaj, aż się skończy', 'warn'); return; }
      if (innaKarta()) { const l = lock(); note(`Inna karta Allegro Lokalnie właśnie pobiera${l.co ? ' (' + l.co + ')' : ''}`, 'warn'); return; }
      set('al_paused', false); set('al_przerwa_do', 0);          // ręczne kliknięcie = świadoma decyzja
      note(`${mode === 'full' ? 'Pełny skan' : 'Tylko nowe'} – uruchomione ręcznie`);
      cykl(mode, profile || AUTO.profiles);
    }

    // =========================================================================
    //  MENU: wspólny panel wtyczek Radaru (deploy/radar_menu.js – ten sam co w bocie OLX), wysuwany z lewej.
    // =========================================================================
/*__RADAR_MENU__*/

    let logFilter = 'all';
    function statusLine() {
      const przerwa = +get('al_przerwa_do', 0) || 0;
      if (get('al_paused', false)) return { dot: C.muted, text: 'Wstrzymany', sub: 'nic nie pobiera – wznowisz w menu' };
      if (cur && now() - (cur.lastAt || now()) > 90e3) return { dot: C.bad, text: 'Brak odpowiedzi Allegro Lokalnie – ponawiam', sub: 'zapytanie zostanie powtórzone' };
      if (cur) return { dot: C.acc, text: `${cur.mode === 'full' ? 'Pełny skan' : 'Tylko nowe'} · ${NAZWY[cur.profil]}`, sub: cur.etap };
      if (now() < przerwa) return { dot: C.bad, text: `Allegro Lokalnie odmówiło – przerwa do ${hhmm(przerwa)}`, sub: 'captcha albo blokada – nic nie obchodzimy' };
      if (innaKarta()) { const l = lock(); return { dot: C.acc, text: 'Pobiera inna karta Allegro Lokalnie', sub: l.co ? `${l.co} · ta karta czeka` : 'ta karta czeka' }; }
      if (receiver.ok === false) return { dot: C.bad, text: 'Brak połączenia z chmurą', sub: 'sprawdź internet – ponawiam' };
      return { dot: C.good, text: 'Czeka na następną aktualizację', sub: get('al_summary', '') };
    }
    const progress = () => (cur && cur.mode === 'full' && cur.total ? Math.min(100, Math.round(cur.ads / cur.total * 100)) : null);
    const lastQuick = () => +get('al_last_quick', 0) || 0;

    function tabStan() {
      const paused = get('al_paused', false);
      let b = '';
      if (cur) {
        const pct = progress();
        const mins = (now() - cur.startedAt) / 60e3;
        const rate = mins > 0.5 ? cur.requests / mins : null;
        const stale = now() - (cur.lastAt || now());
        const kind = cur.mode === 'full' ? 'Pełny skan' : 'Tylko nowe';
        const jedn = cur.mode === 'full' ? 'ofert' : 'nowych ofert';
        b += `<div style="background:${C.chip};border-radius:18px;padding:18px;display:flex;flex-direction:column;gap:14px">${sec('Teraz')}` +
          `<div><div style="font-size:14px;color:${C.soft}">${esc(kind)}: <b style="color:${C.text}">${esc(NAZWY[cur.profil])}</b></div>` +
          `<div style="display:flex;align-items:baseline;gap:8px;margin-top:4px"><span style="font:700 40px/1 ${HEAD};letter-spacing:-.02em">${nf(cur.ads)}</span>` +
          `<span style="font:14px ${MONO};color:${C.muted}">${cur.total ? '/ ' + nf(cur.total) + ' ' : ''}${jedn}</span>` +
          (pct != null ? `<span style="margin-left:auto;font:700 20px ${HEAD};color:${C.acc}">${pct}%</span>` : '') + `</div></div>` +
          (pct != null ? `<div role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100" style="height:8px;border-radius:99px;background:${C.line};overflow:hidden"><div style="height:8px;width:${pct}%;background:${C.acc};border-radius:99px;transition:width .4s"></div></div>` : '') +
          `<div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px">` +
          stat('tempo', rate ? `${rate.toFixed(0)}/min` : '…') + stat('strony', nf(cur.strony)) + stat('zapytań', nf(cur.requests)) + `</div>` +
          `<div style="font:12px ${MONO};color:${C.muted}">od ${hhmm(cur.startedAt)} · ${esc(cur.etap || '…')}` + (cur.kolejka ? ` · potem: ${esc(cur.kolejka)}` : '') + `</div>` +
          `<div style="font-size:12px;color:${stale > 90e3 ? C.bad : C.muted}">ostatnia odpowiedź Allegro Lokalnie: ${ago(cur.lastAt || now())}</div></div>`;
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
      const last = [...get('al_journal', [])].reverse().slice(0, 4);
      if (last.length) b += `<div>${sec('Ostatnie zdarzenia')}` + last.map((e, i) => logRow(e, i === last.length - 1, true)).join('') + `</div>`;
      return b;
    }

    function tabDzialy() {
      const ps = profState(), hist = get('al_hist', {}), baza = receiver.baza || {};
      let b = `<div style="font-size:12px;color:${C.muted}">Działy włączasz w zakładce Ustaw. „Skanuj” robi pełny skan tylko tego działu.</div>`;
      for (const p of ALL) {
        const on = AUTO.profiles.includes(p), s = ps[p] || {}, lf = lastFull(p), working = cur && cur.profil === p;
        const old = lf && now() - lf > 36 * 3600e3;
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
        statOut('ofert Allegro Lokalnie w bazie', nf(tot.a)) + statOut('nowe w 24 h', '+' + nf(tot.n), C.good) + `</div>`;
      b += `<a href="${PANEL_URL}" target="_blank" rel="noopener" style="display:flex;align-items:center;justify-content:center;gap:8px;min-height:46px;border-radius:14px;background:${C.acc};color:${C.ink};font-weight:700;font-size:14px;text-decoration:none">Otwórz panel Radar ${ic('ext', 16, 2.2)}</a>`;
      b += sec('Połączenia');
      b += row(r.ok ? C.good : r.ok === false ? C.bad : C.muted, 'Chmura (baza zespołu)',
        r.ok ? `połączona · stan sprawdzony ${hhmm(r.at)}` : r.ok === false ? 'brak połączenia – sprawdź internet albo klucz w skrypcie' : 'sprawdzam…');
      const lastErr = [...get('al_journal', [])].reverse().find(e => /HTTP|odmówiło|brak odpowiedzi|captcha|nieznana strona/.test(e.msg));
      b += row(lastErr && now() - lastErr.t < 3600e3 ? C.warn : C.good, 'Allegro Lokalnie', lastErr ? `ostatni błąd ${dayTime(lastErr.t)}: ${esc(lastErr.msg)}` : 'odpowiada, bez błędów');
      const ost = Object.entries(r.pelne || {}).sort((a, c) => Date.parse(c[1]) - Date.parse(a[1]))[0];
      if (ost) b += card(`<div style="font-size:12px;color:${C.muted}">Ostatni pełny skan Allegro Lokalnie w zespole</div><div style="font-weight:600;margin-top:2px">${esc(NAZWY[ost[0]] || ost[0])} · ${dayTime(Date.parse(ost[1]))}</div>`);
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
        inp('listaMin', s.listaMin, 2, 0.5, ['Strony listy: przerwa od', 's']) +
        inp('listaMax', s.listaMax, 2.5, 0.5, ['Strony listy: przerwa do', 's']) +
        sec('Działy');
      for (const p of ALL) {
        b += `<label style="display:flex;align-items:center;gap:12px;padding:10px 0;border-bottom:1px solid ${C.line2};cursor:pointer">` +
          `<input data-prof="${p}" type="checkbox" ${(s.profiles || []).includes(p) ? 'checked' : ''} style="width:18px;height:18px;accent-color:${C.acc};margin:0">` +
          `<span style="flex:1">${NAZWY[p]}</span></label>`;
      }
      b += `<div style="display:flex;gap:8px;margin-top:12px">${smallBtn('saveset', 'Zapisz ustawienia', '', 'primary')}${smallBtn('resetset', 'Domyślne')}</div>`;
      b += sec('Porządki') + `<div style="display:flex;gap:8px;flex-wrap:wrap">${smallBtn('clearlog', 'Wyczyść dziennik', '', 'danger')}${smallBtn('unlock', 'Zwolnij blokadę kart', '', 'danger')}${smallBtn('forget', 'Zapomnij widziane', '', 'danger')}</div>` +
        `<div style="font-size:12px;color:${C.muted}">„Zwolnij blokadę” – gdy menu pokazuje „pobiera inna karta”, a żadna inna karta Allegro Lokalnie nie jest otwarta. „Zapomnij widziane” – następne „Tylko nowe” zacznie od zera.</div>`;
      return b;
    }

    M = radarMenu({
      nazwa: 'Radar · Allegro Lokalnie', krotka: 'Lokalnie', prefix: 'al',
      tabs: [['stan', 'Stan'], ['dzialy', 'Działy'], ['baza', 'Chmura'], ['ust', 'Ustaw.'], ['log', 'Dziennik']],
      body: t => t === 'dzialy' ? tabDzialy() : t === 'baza' ? tabBaza() : t === 'ust' ? tabUst()
        : t === 'log' ? tabLogHtml(get('al_journal', []), logFilter) : tabStan(),
      footer: () => {
        const paused = get('al_paused', false);
        return [['quick', 'Tylko nowe', 'primary', 'refresh'], ['full', 'Pełny skan'], ['pause', paused ? 'Wznów' : 'Wstrzymaj', 'ghost', paused ? 'play' : 'pause']];
      },
      status: statusLine, progress,
      uchwyt: () => {
        const pct = progress();
        if (pct != null) return { txt: pct + '%', color: C.acc };
        if (get('al_paused', false)) return { txt: 'stop', color: C.muted };
        if (now() < (+get('al_przerwa_do', 0) || 0)) return { txt: 'przerwa', color: C.bad };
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
          const v = !get('al_paused', false); set('al_paused', v);
          note(v ? 'Wstrzymano (z menu) – pobieranie zatrzyma się po bieżącym zapytaniu' : 'Wznowiono (z menu)', 'warn');
          if (!v) setTimeout(tick, 500);
        } else if (act === 'quick') start('quick');
        else if (act === 'full') start('full');
        else if (act === 'scan1' && p) start('full', [p]);
        else if (act === 'saveset' || act === 'resetset') {
          if (act === 'resetset') set('al_settings', {});
          else {
            const box = t.closest('aside'), v = {};
            box.querySelectorAll('[data-set]').forEach(i => { v[i.dataset.set] = parseFloat(i.value); });
            v.profiles = [...box.querySelectorAll('[data-prof]')].filter(i => i.checked).map(i => i.dataset.prof);
            set('al_settings', v);
          }
          applySettings();
          note(`Ustawienia: tylko nowe co ${AUTO.quickEveryMin} min, pełny co ${AUTO.fullEveryHours} h, działy: ${AUTO.profiles.map(x => NAZWY[x]).join(', ') || 'żaden'}`, 'good');
        } else if (act === 'clearlog') { if (confirm('Wyczyścić dziennik?')) set('al_journal', []); }
        else if (act === 'unlock') { set('al_lock', null); note('Blokada kart zwolniona ręcznie', 'warn'); }
        else if (act === 'forget') {
          if (confirm('Zapomnieć widziane oferty? Następne „Tylko nowe” zacznie od 2 najnowszych stron.')) { ALL.forEach(x => set('al_seen_' + x, [])); note('Zapomniano widziane oferty', 'warn'); }
        } else if (act === 'dl') pobierzTxt(get('al_journal', []), 'allegro_lokalnie_bot_dziennik');
      },
    });

    refreshReceiver().then(() => M.render());
    setTimeout(tick, 5000);
    setInterval(tick, 60e3);
  })();
}
