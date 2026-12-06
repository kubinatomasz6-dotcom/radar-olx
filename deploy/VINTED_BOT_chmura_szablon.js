// ==UserScript==
// @name         Radar – Vinted Bot (tylko nowe)
// @namespace    olx-ssd-bot
// @version      1.0
// @description  Co godzinę zbiera NOWE oferty z Vinted (dyski, karty, procesory, RAM) i wysyła je do Radaru w chmurze (GitHub).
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
//  Vinted Bot (Etap 2 planu, rozpoznanie: docs/vinted_rekon.md).
//  Na otwartej karcie vinted.pl co AUTO.coIleMin minut:
//    1. lista działu „od najnowszych” (to samo zapytanie co strona Vinted, z tej karty),
//    2. NOWA oferta = id, którego ta przeglądarka jeszcze nie widziała (Vinted nie podaje daty na liście,
//       a kolejność mieszają podbicia i oferty wystawione ze starych szkiców – dlatego nie „id większe niż”),
//       koniec po AUTO.stronBezNowych stronach z rzędu bez nowych albo po AUTO.maxStron,
//    3. wejście w KAŻDĄ nową ofertę (opis, „Dodane …”, wysyłka, rezerwacja) – po kolei, z przerwami,
//    4. paczka do chmury (ta sama skrzynka co bot OLX, zrodlo: "vinted").
//  Zapytania po kolei, z przerwą 2–6 s, jak człowiek. Niczego nie ukrywa ani nie obchodzi; przy odmowie (403/429)
//  robi przerwę AUTO.przerwaPoOdmowieMin.
// =============================================================================
'use strict';

const WERSJA = 'v1.0';
const DZIALY = {                         // dział Radaru -> kategorie Vinted (Elektronika → Komputery → Części)
  dyski: [3607],                         // Wewnętrzne dyski twarde
  karty_graficzne: [3602],               // Karty graficzne
  procesory: [3599],                     // Procesory
  ram: [3603],                           // Pamięci RAM
};
const NAZWY = { dyski: 'Dyski', karty_graficzne: 'Karty graficzne', procesory: 'Procesory', ram: 'RAM' };
const AUTO = {
  coIleMin: 60,                 // „Tylko nowe” co tyle minut
  perPage: 96,                  // tyle pokazuje strona Vinted
  maxStron: 10,                 // limit Vinted: 960 ofert na wyszukiwanie
  pierwszyRazStron: 2,          // pierwsze uruchomienie (nic jeszcze nie widziano): tylko 2 najnowsze strony
  stronBezNowych: 2,            // koniec po tylu stronach z rzędu bez nowych ofert
  przerwaLista: [2000, 4000],   // ms między stronami listy
  przerwaOgloszenie: [3000, 6000],   // ms między wejściami w ogłoszenia
  maxSzczegolow: 250,           // najwyżej tyle wejść w ogłoszenia na dział w jednym przebiegu (reszta bez opisu)
  pamiecId: 20000,              // tyle ostatnio widzianych id na dział pamięta przeglądarka
  przerwaPoOdmowieMin: 30,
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

if (typeof GM_xmlhttpRequest === 'undefined') {
  if (typeof module !== 'undefined') module.exports = { wzgledna, rscTekst, szczegoly, tokeny, nowePozycje, AUTO, DZIALY };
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

    // ---------- dziennik ----------
    function note(msg, kind = '') {
      const j = get('vt_journal', []);
      j.push({ t: now(), msg: String(msg).slice(0, 300), kind });
      set('vt_journal', j.slice(-300));
      console.log('%c[Vinted]', 'color:#09827b;font-weight:bold', msg);
      paint();
    }

    // ---------- blokada kart (jak bot OLX v3.7: liczy się tylko przy postępie) ----------
    const LOCK_MS = 3 * 60e3, ZAWIS_MS = 10 * 60e3;
    let TAB = null;
    try { TAB = sessionStorage.getItem('vt_tab'); } catch (e) { /* bez sessionStorage */ }
    if (!TAB) { TAB = Math.random().toString(36).slice(2) + now().toString(36); try { sessionStorage.setItem('vt_tab', TAB); } catch (e) { /* jw. */ } }
    let postep = 0, busy = false, cur = '', pokolenie = 0;
    const lock = () => get('vt_lock', null) || { t: 0 };
    const innaKarta = () => { const l = lock(); return !!l.t && now() - l.t < LOCK_MS && l.tab !== TAB && !(l.postep && now() - l.postep > ZAWIS_MS); };
    const wezLock = () => set('vt_lock', { t: now(), tab: TAB, postep: postep || now(), co: cur });
    const puls = () => { if (now() - postep < ZAWIS_MS) wezLock(); };
    const oddajLock = () => { if (lock().tab === TAB) set('vt_lock', null); };
    window.addEventListener('pagehide', () => { if (busy) oddajLock(); });

    // ---------- zapytania do Vinted ----------
    class Odmowa extends Error {}
    async function pobierz(url, opts, jak) {
      for (let proba = 1; ; proba++) {
        const ctl = new AbortController();
        const kill = setTimeout(() => ctl.abort(), 30e3);
        let res = null, blad = null;
        try { res = await fetch(url, { credentials: 'include', signal: ctl.signal, ...opts }); } catch (e) { blad = e.name === 'AbortError' ? 'brak odpowiedzi w 30 s' : 'sieć: ' + e.message; }
        finally { clearTimeout(kill); }
        postep = now(); wezLock();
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
    async function lista(catId, page) {
      const t = await tk();
      const u = new URL('https://api.vinted.pl/svc-catalogue/items');
      const p = { page, per_page: AUTO.perPage, search_text: '', order: 'newest_first', 'attribute_ids[catalog]': catId,
                  'attribute_ids[brand]': '', 'attribute_ids[status]': '', 'attribute_ids[color]': '' };
      Object.entries(p).forEach(([k, v]) => u.searchParams.set(k, v));
      return pobierz(u, { headers: { accept: 'application/json, text/plain, */*', 'x-csrf-token': t.csrf, 'x-anon-id': t.anon,
                                     'x-next-app': 'marketplace-web', platform: 'web', locale: 'pl-PL' } }, 'json');
    }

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
      const nazwa = `dump_vinted_${profil}_quick_${now()}_${Math.random().toString(36).slice(2, 8)}.json.gz`;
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

    // ---------- „Tylko nowe” jednego działu ----------
    async function dzial(profil) {
      const startedAt = new Date(now()).toISOString();
      const widzianeArr = get('vt_seen_' + profil, []);
      const widziane = new Set(widzianeArr);
      const pierwszy = widziane.size === 0;
      const nowe = new Map(), zobaczone = [], jobs = [];
      let error = null, granicaWszedzie = true, wejscia = 0;
      try {
        for (const cat of DZIALY[profil]) {
          const job = { name: `${NAZWY[profil]} (kat. ${cat})`, strony: 0, pobrane: 0, swieze: 0, granica: false };
          jobs.push(job);
          const maxStron = pierwszy ? AUTO.pierwszyRazStron : AUTO.maxStron;
          let bez = 0;
          for (let page = 1; page <= maxStron; page++) {
            cur = `${NAZWY[profil]}: strona ${page}`; paint();
            const j = await lista(cat, page);
            const items = (j && j.items) || [];
            job.strony++; job.pobrane += items.length;
            items.forEach(i => zobaczone.push(+i.id));
            const n = nowePozycje(items, widziane, nowe);
            n.forEach(i => nowe.set(+i.id, { ...i, catalog_id: String(cat) }));
            job.swieze += n.length;
            const ostatnia = !items.length || page >= ((j.pagination && j.pagination.total_pages) || 1);
            if (ostatnia) { job.granica = true; break; }
            bez = n.length ? 0 : bez + 1;
            if (bez >= AUTO.stronBezNowych) { job.granica = true; break; }
            await sleep(los(AUTO.przerwaLista));
          }
          if (pierwszy) job.granica = true;           // start od zera: „od teraz” liczymy od tych stron
          if (!job.granica) { granicaWszedzie = false; note(`${NAZWY[profil]}: ponad ${AUTO.maxStron} stron nowych – część mogła umknąć`, 'warn'); }
        }
        // szczegóły: wejście w każdą nową ofertę (najnowsze pierwsze)
        const lista_ = [...nowe.values()].sort((a, b) => b.id - a.id);
        for (const it of lista_) {
          if (wejscia >= AUTO.maxSzczegolow) break;
          if (get('vt_paused', false)) throw new Error('STOP');
          cur = `${NAZWY[profil]}: ogłoszenie ${wejscia + 1}/${Math.min(lista_.length, AUTO.maxSzczegolow)}`; paint();
          await sleep(los(AUTO.przerwaOgloszenie));
          const url = it.url && it.url.startsWith('http') ? it.url : location.origin + (it.url || `/items/${it.id}`);
          const html = await pobierz(url, { headers: { accept: 'text/html' } }, 'text');
          wejscia++;
          if (html) it.szczegoly = szczegoly(html, now());
          else it.zniknela = true;                    // 404 – już jej nie ma
        }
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

    async function cykl() {
      if (busy) return;
      busy = true;
      if (innaKarta()) { busy = false; note('Inna karta Vinted właśnie pobiera', 'warn'); return; }
      postep = now(); wezLock();
      const moje = ++pokolenie;
      const beat = setInterval(puls, 30e3);
      const podsum = [];
      note(`Tylko nowe: ${Object.keys(DZIALY).map(p => NAZWY[p]).join(', ')}`);
      try {
        for (const p of Object.keys(DZIALY)) {
          if (get('vt_paused', false)) { podsum.push('wstrzymano'); break; }
          const { out, error } = await dzial(p);
          const n = out ? out.nAds : 0;
          const wejsc = out ? out.ads.filter(a => a.szczegoly).length : 0;
          if (error) { note(`${NAZWY[p]}: ${error}` + (n ? ` · wysłano ${n} ofert` : ''), 'bad'); podsum.push(`${p}: ${error}`); }
          else { note(`${NAZWY[p]}: ${n} nowych · ${wejsc} z opisem · ${out.jobs.map(j => j.strony + ' str.').join(', ')}`, 'good'); podsum.push(`${p}: +${n}`); }
          if (error && /HTTP 40[13]|HTTP 429/.test(error)) break;
        }
      } catch (e) {
        note(`Błąd bota: ${e && e.message || e}`, 'bad');
      } finally {
        clearInterval(beat);
        if (moje === pokolenie) { set('vt_last', now()); cur = ''; oddajLock(); busy = false; }
      }
      set('vt_summary', podsum.join(' | '));
      paint();
    }

    function tick() {
      if (busy && postep && now() - postep > 2 * ZAWIS_MS) { note('Bot stał bez postępu ponad 20 min – restart', 'bad'); pokolenie++; busy = false; cur = ''; oddajLock(); }
      if (busy || get('vt_paused', false)) return paint();
      if (now() < (+get('vt_przerwa_do', 0) || 0)) return paint();
      if (innaKarta()) return paint();
      if (now() - (+get('vt_last', 0) || 0) >= AUTO.coIleMin * 60e3) cykl();
      paint();
    }

    // ---------- małe menu (lewy dolny róg) ----------
    const box = document.createElement('div');
    box.style.cssText = 'position:fixed;left:16px;bottom:16px;z-index:2147483647;font:13px/1.4 Inter,Segoe UI,system-ui,sans-serif;' +
      'background:#12161D;color:#EEF1F5;border:1px solid #262C37;border-radius:16px;padding:10px 12px;width:300px;box-shadow:0 10px 30px rgba(0,0,0,.35)';
    const tytul = document.createElement('div'); tytul.style.cssText = 'font-weight:700;margin-bottom:2px';
    const stan = document.createElement('div'); stan.style.cssText = 'color:#98A2B3;font-size:12px;margin-bottom:8px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis';
    const rzad = document.createElement('div'); rzad.style.cssText = 'display:flex;gap:6px;flex-wrap:wrap';
    const dz = document.createElement('div'); dz.style.cssText = 'display:none;max-height:220px;overflow:auto;margin-top:8px;font-size:11.5px;color:#C9D0DA';
    const przycisk = (txt, fn, glowny) => {
      const b = document.createElement('button'); b.type = 'button'; b.textContent = txt;
      b.style.cssText = `border:1px solid #262C37;border-radius:999px;padding:5px 10px;cursor:pointer;font:600 12px inherit;` +
        (glowny ? 'background:#09827b;color:#fff;border-color:#09827b' : 'background:#1A1F28;color:#EEF1F5');
      b.onclick = fn; rzad.append(b); return b;
    };
    przycisk('Tylko nowe', () => { set('vt_paused', false); set('vt_przerwa_do', 0); note('Tylko nowe – uruchomione ręcznie'); cykl(); }, true);
    const bPauza = przycisk('Wstrzymaj', () => { const v = !get('vt_paused', false); set('vt_paused', v); note(v ? 'Wstrzymano' : 'Wznowiono', 'warn'); if (!v) tick(); });
    przycisk('Dziennik', () => { dz.style.display = dz.style.display === 'none' ? 'block' : 'none'; paint(); });
    przycisk('Zwolnij blokadę', () => { set('vt_lock', null); note('Blokada kart zwolniona ręcznie', 'warn'); });
    box.append(tytul, stan, rzad, dz);
    document.body.appendChild(box);
    function paint() {
      const hh = ms => new Date(ms).toLocaleTimeString('pl-PL', { hour: '2-digit', minute: '2-digit' });
      tytul.textContent = `Radar · Vinted ${WERSJA}`;
      const last = +get('vt_last', 0) || 0, przerwa = +get('vt_przerwa_do', 0) || 0;
      stan.textContent = get('vt_paused', false) ? 'Wstrzymany' : busy ? `Pobiera – ${cur}` : now() < przerwa ? `Vinted odmówił – przerwa do ${hh(przerwa)}`
        : innaKarta() ? 'Pobiera inna karta Vinted' : last ? `Ostatnio ${hh(last)} · następne ${hh(last + AUTO.coIleMin * 60e3)} · ${get('vt_summary', '')}` : 'Pierwsze pobranie za chwilę';
      bPauza.textContent = get('vt_paused', false) ? 'Wznów' : 'Wstrzymaj';
      if (dz.style.display !== 'none') {
        dz.textContent = '';
        get('vt_journal', []).slice(-40).reverse().forEach(x => {
          const d = document.createElement('div');
          d.style.color = x.kind === 'bad' ? '#F87171' : x.kind === 'warn' ? '#FBBF24' : x.kind === 'good' ? '#34D399' : '#C9D0DA';
          d.textContent = `${hh(x.t)} ${x.msg}`; dz.append(d);
        });
      }
    }
    paint();
    setTimeout(tick, 5000);
    setInterval(tick, 60e3);
  })();
}
