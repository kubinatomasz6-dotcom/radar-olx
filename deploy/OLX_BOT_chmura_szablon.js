// ==UserScript==
// @name         OLX Bot – automatyczne pobieranie ofert
// @namespace    olx-ssd-bot
// @version      3.0
// @description  Co godzinę pobiera nowe oferty z OLX (profile: dyski, karty, procesory, RAM, komputery) i wysyła je do Radaru OLX w chmurze (GitHub).
// @match        https://www.olx.pl/*
// @noframes
// @run-at       document-idle
// @grant        GM_xmlhttpRequest
// @grant        GM_getValue
// @grant        GM_setValue
// @connect      api.github.com
// @connect      uploads.github.com
// @connect      objects.githubusercontent.com
// ==/UserScript==
// =============================================================================
//  OLX Bot: pobieranie ogłoszeń z OLX w Twojej przeglądarce. Jeden plik, dwa tryby:
//
//  A) AUTOMAT (Tampermonkey) – zainstaluj ten plik w Tampermonkey (instrukcja: pobieranie/INSTRUKCJA.md).
//     Na otwartej karcie olx.pl sam:
//       - co AUTO.quickEveryMin minut: SZYBKA aktualizacja (tylko nowe ogłoszenia, kilka zapytań),
//       - co AUTO.fullEveryHours godzin: PEŁNE skanowanie (wykrywa zniknięte oferty i zmiany cen),
//     i wysyła wynik do odbiornika bota (odbiornik.bat). W rogu strony widać plakietkę ze stanem.
//
//  B) RĘCZNIE (konsola) – wklej cały plik do konsoli (F12 -> Console) na olx.pl: pełne pobranie
//     profilu PROFIL i zapis pliku olx_<profil>_....json (jak dotąd).
//
//  Skrypt robi te same zapytania, co strona OLX przy przeglądaniu wyników, po kolei, z przerwą
//  1,5–3 s. Niczego nie ukrywa ani nie obchodzi. Przy błędzie/blokadzie OLX zatrzymuje się.
// =============================================================================

// ---------------------------------------------------------------------------
//  1. RĘCZNIE: który profil pobrać z konsoli
// ---------------------------------------------------------------------------
const PROFIL = 'dyski';

// ---------------------------------------------------------------------------
//  2. AUTOMAT: ustawienia (Tampermonkey)
// ---------------------------------------------------------------------------
const AUTO = {
  profiles: ['dyski', 'karty_graficzne', 'procesory', 'ram', 'komputery'],   // + 'laptopy' (~27 tys. ofert)
  quickEveryMin: 60,          // szybka aktualizacja (nowe ogłoszenia)
  fullEveryHours: 12,         // pełne skanowanie (zniknięte oferty, zmiany cen)
  quickMaxPages: 8,           // szybka: maks. stron na profil (8 × 40 = 320 nowych ofert)
  receiver: 'chmura (prywatne repo GitHub)',
};

// ---------------------------------------------------------------------------
//  3. PROFILE: każdy profil to lista wyszukiwań { kategoria, fraza? }.
// ---------------------------------------------------------------------------
const PROFILE = {
  dyski: [
    { kategoria: 'dyski' },                          // cała kategoria Dyski
    { kategoria: 'podzespoly', fraza: 'ssd' },       // reszta podzespołów, tylko z "ssd"
  ],
  karty_graficzne: [{ kategoria: 'karty_graficzne' }],
  procesory: [{ kategoria: 'procesory' }],
  ram: [{ kategoria: 'ram' }],
  komputery: [{ kategoria: 'komputery_stacjonarne' }],
  laptopy: [{ kategoria: 'laptopy' }],
};

// ---------------------------------------------------------------------------
//  4. KATEGORIE OLX (id sprawdzone na zrzucie strony z 04.11.2026)
// ---------------------------------------------------------------------------
const KATEGORIE = {
  podzespoly:        { id: 1845, nazwa: 'Podzespoły i części' },
  dyski:             { id: 2182, nazwa: 'Dyski' },
  karty_graficzne:   { id: 2184, nazwa: 'Karty graficzne' },
  napedy:            { id: 2185, nazwa: 'Napędy' },
  obudowy:           { id: 2186, nazwa: 'Obudowy' },
  ram:               { id: 2187, nazwa: 'Pamięci RAM' },
  plyty_glowne:      { id: 2188, nazwa: 'Płyty główne' },
  procesory:         { id: 2189, nazwa: 'Procesory' },
  zasilacze:         { id: 2190, nazwa: 'Zasilacze' },
  pozostale:         { id: 2191, nazwa: 'Pozostałe' },
  chlodzenie:        { id: 3096, nazwa: 'Chłodzenie do komputerów' },
  komputery_stacjonarne: { id: 1197, nazwa: 'Komputery stacjonarne' },
  laptopy:           { id: 1199, nazwa: 'Laptopy' },
};
// Podkategorie: do sprawdzenia, czy OLX naprawdę filtruje po kategorii.
const PODKATEGORIE = {
  1845: [2182, 2184, 2185, 2186, 2187, 2188, 2189, 2190, 2191, 3096, 3097, 3098, 3099],
  1199: [3100, 3101, 3102, 3103, 3104, 3105, 3106, 3107, 3108, 3109, 3110, 3111, 3112, 3113, 3114, 5447],
};

// ---------------------------------------------------------------------------
//  5. USTAWIENIA POBIERANIA (zwykle nie trzeba zmieniać)
// ---------------------------------------------------------------------------
const CFG = {
  pageSize: 40, maxResults: 1000, priceMin: 0, priceMax: 100000,
  delayMs: [1500, 3000], maxRetries: 3, retryWaitMs: 30000, maxRequests: 3000,
};

// =============================================================================
//  Silnik: wspólny dla obu trybów.
// =============================================================================
const OLX = (() => {
  const logHooks = [];                     // menu bota (zębatka) zbiera te wpisy do dziennika
  const log = (...a) => {
    console.log('%c[OLX]', 'color:#3d3591;font-weight:bold', ...a);
    const msg = a.map(x => (typeof x === 'string' ? x : JSON.stringify(x))).join(' ');
    logHooks.forEach(h => { try { h(msg); } catch (e) { /* menu nie może zepsuć pobierania */ } });
  };
  // Przerwy liczone w osobnym wątku (Web Worker): Chrome mocno spowalnia zwykłe liczniki w kartach w tle
  // (budzi je raz na minutę), wątku – nie. Dla pewności działa też zwykły licznik: wygrywa szybszy.
  const timerWorker = (() => {
    try {
      const src = 'onmessage=e=>setTimeout(()=>postMessage(e.data.id),e.data.ms)';
      const w = new Worker(URL.createObjectURL(new Blob([src], { type: 'text/javascript' })));
      const waiting = new Map();
      let n = 0, alive = true;
      w.onmessage = e => { const r = waiting.get(e.data); if (r) { waiting.delete(e.data); r(); } };
      w.onerror = () => { alive = false; };
      return { ok: () => alive, wait: (ms, r) => { if (!alive) return; const id = ++n; waiting.set(id, r); w.postMessage({ id, ms }); } };
    } catch (e) { return null; }
  })();
  const sleep = ms => new Promise(r => { setTimeout(r, ms); if (timerWorker) timerWorker.wait(ms, r); });
  const pause = () => sleep(CFG.delayMs[0] + Math.random() * (CFG.delayMs[1] - CFG.delayMs[0]));
  const r2 = v => Math.round(v * 100) / 100;

  function jobsFor(profil) {
    if (!PROFILE[profil]) throw new Error(`Nie ma profilu "${profil}". Dostępne: ${Object.keys(PROFILE).join(', ')}`);
    return PROFILE[profil].map(w => {
      const k = KATEGORIE[w.kategoria];
      if (!k) throw new Error(`Nieznana kategoria "${w.kategoria}" w profilu "${profil}"`);
      return { name: k.nazwa + (w.fraza ? `, fraza "${w.fraza}"` : ' (cała kategoria)'), key: `${profil}:${k.id}:${w.fraza || ''}`,
               categoryId: k.id, query: w.fraza || null, allowedCats: [k.id, ...(PODKATEGORIE[k.id] || [])] };
    });
  }

  // Jedno uruchomienie = jeden profil, tryb 'full' albo 'quick'. Zwraca obiekt gotowy do wysłania/zapisu.
  // Opcjonalnie (automat, pełny skan) zapis na bieżąco:
  //   opts.flush(ads)        – wyślij paczkę ofert do odbiornika (zapis na dysk); zwraca {zapisane} albo {error}
  //   opts.resume            – stan przerwanego skanu {done: [klucze przedziałów], jobs, sent, requests}
  //   opts.onCheckpoint(st)  – zapamiętaj stan po każdej zapisanej paczce (wznowienie po F5 / zawieszeniu)
  async function run(profil, mode = 'full', opts = {}) {
    const JOBS = jobsFor(profil);
    const R = opts.resume || {};
    const S = {
      profil, mode, startedAt: R.startedAt || new Date().toISOString(), requests: 0, stopped: false, warnings: [],
      jobs: R.jobs && R.jobs.length === JOBS.length ? R.jobs
        : JOBS.map(j => ({ name: j.name, categoryId: j.categoryId, query: j.query, total: null, ranges: [], done: false })),
      ads: new Map(), done: new Set(R.done || []), sent: R.sent || 0, base: R.sent || 0, prevRequests: R.requests || 0,
      lastRange: null, lastAt: Date.now(),
    };
    const progress = opts.onProgress || (() => {});
    const shouldStop = opts.shouldStop || (() => false);
    const FLUSH = opts.flush ? 1500 : Infinity;
    let pendAds = [], pendKeys = [];

    async function flush(force) {
      if (!opts.flush || (!pendKeys.length && !pendAds.length)) return;
      if (!force && pendAds.length < FLUSH) return;
      const r = await opts.flush(pendAds);
      if (!r || r.error) throw new Error('zapis do odbiornika: ' + ((r && r.error) || 'brak odpowiedzi'));
      S.sent = r.zapisane ?? (S.sent + pendAds.length);
      pendKeys.forEach(k => S.done.add(k));
      pendAds = []; pendKeys = [];
      if (opts.onCheckpoint) opts.onCheckpoint({ startedAt: S.startedAt, done: [...S.done], jobs: S.jobs, sent: S.sent,
                                                 requests: S.prevRequests + S.requests });
      progress(S);
    }

    async function query(job, from, to, offset) {
      const u = new URL('/api/v1/offers/', location.origin);
      u.searchParams.set('offset', offset);
      u.searchParams.set('limit', CFG.pageSize);
      u.searchParams.set('category_id', job.categoryId);
      if (job.query) u.searchParams.set('query', job.query);
      u.searchParams.set('sort_by', 'created_at:desc');
      if (from != null) u.searchParams.set('filter_float_price:from', from);
      if (to != null) u.searchParams.set('filter_float_price:to', to);
      for (let attempt = 1; ; attempt++) {
        if (S.stopped || shouldStop()) { S.stopped = true; throw new Error('STOP'); }
        if (S.requests >= CFG.maxRequests) throw new Error(`osiągnięto limit ${CFG.maxRequests} zapytań`);
        S.requests++;
        let res;
        // limit 30 s: bez niego jedno zawieszone zapytanie (sieć, uśpienie komputera) blokowało skan na zawsze
        const ctl = new AbortController();
        const killer = setTimeout(() => ctl.abort(), 30e3);
        let j = null;
        try {
          res = await fetch(u, { credentials: 'include', headers: { Accept: 'application/json' }, signal: ctl.signal });
          if (res.ok) j = await res.json();
        } catch (e) { res = { ok: false, status: e.name === 'AbortError' ? 'brak odpowiedzi OLX w 30 s' : 'sieć: ' + e.message }; }
        finally { clearTimeout(killer); }
        if (res.ok && j) {
          const md = j.metadata || {};
          const count = md.visible_total_count ?? md.total_elements ?? md.totalElements ?? null;
          S.lastAt = Date.now();
          await pause();
          progress(S);
          return { ads: j.data || j.ads || [], count, next: !!(j.links && j.links.next) };
        }
        log(`Błąd HTTP ${res.status} (próba ${attempt}/${CFG.maxRetries})`);
        if (attempt >= CFG.maxRetries || res.status === 403) throw new Error('HTTP ' + res.status);
        await sleep(CFG.retryWaitMs);
      }
    }

    function keep(job, ad) {
      const prev = S.ads.get(ad.id);
      const zrodla = prev ? prev._zrodla : [];
      if (!zrodla.includes(job.name)) zrodla.push(job.name);
      const v = { ...ad, _zrodla: zrodla };
      S.ads.set(ad.id, opts.flush ? { _zrodla: zrodla } : v);     // przy zapisie na bieżąco pamiętamy tylko id
      return v;
    }

    async function fetchRange(job, from, to, firstPage, key) {
      let got = 0, offset = 0, page = firstPage;
      const mine = [];
      S.lastRange = from == null ? 'wszystkie ceny' : `${from}–${to} zł`;
      while (true) {
        page.ads.forEach(ad => mine.push(keep(job, ad)));
        got += page.ads.length;
        offset += CFG.pageSize;
        if (!page.ads.length || offset >= CFG.maxResults || (page.count != null && offset >= page.count) || (page.count == null && !page.next)) break;
        page = await query(job, from, to, offset);
      }
      if (opts.flush) { pendAds.push(...mine); pendKeys.push(key); await flush(false); }
      return got;
    }

    async function crawl(job, jl) {
      const stack = [[CFG.priceMin, CFG.priceMax]];
      while (stack.length) {
        const [from, to] = stack.pop();
        const key = `${job.key}|${from}|${to}`;
        if (S.done.has(key)) continue;                              // ten przedział jest już zapisany (wznowienie)
        const first = await query(job, from, to, 0);
        const c = first.count;
        // skala logarytmiczna: ceny skupiają się nisko
        let mid = r2(Math.sqrt(Math.max(from, 1) * to));
        if (!(mid >= from && mid < to)) mid = r2((from + to) / 2);
        const canSplit = mid >= from && mid < to;
        if (c != null && c >= CFG.maxResults && canSplit) {
          stack.push([r2(mid + 0.01), to], [from, mid]);
          continue;
        }
        if (c != null && c >= CFG.maxResults) S.warnings.push(`${job.name}: przedział ${from}–${to} zł ma ${c} ofert, pobrano tylko 1000`);
        const got = await fetchRange(job, from, to, first, key);
        jl.ranges.push({ from, to, count: c, fetched: got });
        log(`  ${profil}: ${from}–${to} zł: ${c ?? '?'} ofert, pobrano ${got} · razem: ${S.base + S.ads.size} · zapytań: ${S.prevRequests + S.requests}`);
      }
    }

    // Czy OLX naprawdę filtruje po kategorii. Pojedyncze ogłoszenie z innej kategorii (np. przeniesione
    // przez sprzedawcę w trakcie pobierania) to nie awaria – tylko ostrzeżenie. Błąd dopiero, gdy obcych
    // jest dużo (filtr nie działa i pobieralibyśmy cały OLX).
    function checkCategory(job, page) {
      if (!page.ads.length) return;
      const bad = page.ads.filter(a => !job.allowedCats.includes(a.category && a.category.id));
      if (!bad.length) return;
      const cats = [...new Set(bad.map(a => a.category && a.category.id))];
      if (bad.length > Math.max(2, page.ads.length * 0.3))
        throw new Error(`filtr kategorii nie działa (${bad.length}/${page.ads.length} ofert z kategorii: ${cats.join(', ')}). Wyślij ten log Claude'owi`);
      S.warnings.push(`${job.name}: ${bad.length} ogłosz. z innej kategorii (${cats.join(', ')}) – pominięte w kontroli`);
    }

    async function runFull(job, jl) {
      const all = await query(job, null, null, 0);
      jl.total = all.count;
      checkCategory(job, all);
      if (all.count != null && all.count >= CFG.maxResults && !S.done.has(`${job.key}|test`)) {
        const narrow = await query(job, 0, 1, 0);
        if (narrow.count != null && narrow.count >= all.count) throw new Error(`filtr ceny nie działa (0–1 zł: ${narrow.count} = całość)`);
        S.done.add(`${job.key}|test`);
      }
      if (all.count == null) S.warnings.push(`${job.name}: OLX nie podał liczby ofert – pobrano maks. 1000`);
      if (!S.done.has(`${job.key}|all`)) await fetchRange(job, null, null, all, `${job.key}|all`);
      if (all.count != null && all.count > CFG.maxResults) await crawl(job, jl);
    }

    // Szybka: od najnowszych, do strony, na której wszystkie oferty są starsze niż poprzednia aktualizacja.
    async function runQuick(job, jl) {
      const since = opts.since ? new Date(opts.since).getTime() - 2 * 3600e3 : 0;   // 2 h zapasu
      for (let p = 0; p < AUTO.quickMaxPages; p++) {
        const page = await query(job, null, null, p * CFG.pageSize);
        if (p === 0) { jl.total = page.count; checkCategory(job, page); }
        page.ads.forEach(ad => keep(job, ad));
        const created = page.ads.map(a => Date.parse(a.created_time || a.createdTime || '') || 0).filter(Boolean);
        if (!page.ads.length || (since && created.length && Math.max(...created) < since)) break;
      }
    }

    try {
      for (let i = 0; i < JOBS.length; i++) {
        if (S.jobs[i].done) { log(`=== ${profil}: ${JOBS[i].name} – już pobrane wcześniej, pomijam ===`); continue; }
        log(`=== ${profil} / ${mode === 'quick' ? 'szybka' : 'pełna'}: ${JOBS[i].name}${S.done.size ? ' (wznowienie)' : ''} ===`);
        if (mode === 'quick') await runQuick(JOBS[i], S.jobs[i]); else await runFull(JOBS[i], S.jobs[i]);
        S.jobs[i].done = true;
        if (opts.flush) { pendKeys.push(`${JOBS[i].key}|job`); await flush(true); }
      }
    } catch (e) {
      S.stopped = true;
      S.error = e.message;
      log(`Przerwano (${e.message}).`);
      // przedziały pobrane w całości przed błędem – zapisz, żeby po wznowieniu ich nie powtarzać
      if (opts.flush && !/zapis do odbiornika/.test(e.message)) { try { await flush(true); } catch (e2) { /* spróbujemy przy wznowieniu */ } }
    }
    return {
      profil, mode, startedAt: S.startedAt, finishedAt: new Date().toISOString(), requests: S.prevRequests + S.requests,
      complete: mode === 'full' && !S.stopped && S.jobs.every(j => j.done), error: S.error || null,
      warnings: S.warnings, jobs: S.jobs, nAds: S.base + S.ads.size,
      ads: opts.flush ? [] : [...S.ads.values()],
    };
  }

  function saveFile(out) {
    const d = new Date(), p = n => String(n).padStart(2, '0');
    const name = `olx_${out.profil}_${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}_${p(d.getHours())}${p(d.getMinutes())}.json`;
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([JSON.stringify(out)], { type: 'application/json' }));
    a.download = name; document.body.appendChild(a); a.click(); a.remove();
    log(`Zapisano ${out.nAds} ogłoszeń do pliku ${name}`);
  }

  return { run, saveFile, log, pause, timerWorker, onLog: f => logHooks.push(f) };
})();

// =============================================================================
//  Tryb B: ręcznie z konsoli (brak Tampermonkey).
// =============================================================================
if (typeof GM_xmlhttpRequest === 'undefined') {
  (async () => {
    let stop = false;
    window.olxStop = () => { stop = true; OLX.log('Zatrzymuję po bieżącym zapytaniu...'); };
    OLX.log(`Start, profil "${PROFIL}". Nie zamykaj tej karty. olxStop() zatrzymuje.`);
    const out = await OLX.run(PROFIL, 'full', { shouldStop: () => stop });
    if (out.error) OLX.log(`PRZERWANO: ${out.error}. Zapisuję to, co pobrano (${out.nAds} ogłoszeń).`);
    else OLX.log(`GOTOWE. Unikalnych ogłoszeń: ${out.nAds}, zapytań: ${out.requests}.`);
    OLX.saveFile(out);
  })();
} else {
// =============================================================================
//  Tryb A: automat w Tampermonkey.
// =============================================================================
  (() => {
    const now = () => Date.now();
    const get = (k, d) => GM_getValue(k, d), set = (k, v) => GM_setValue(k, v);
    const ALL_PROFILES = ['dyski', 'karty_graficzne', 'procesory', 'ram', 'komputery', 'laptopy'];
    const NAMES = { dyski: 'Dyski', karty_graficzne: 'Karty graficzne', procesory: 'Procesory', ram: 'RAM', komputery: 'Komputery', laptopy: 'Laptopy' };
    const PANEL_URL = 'http://localhost:8501';

    // ---------- ustawienia z menu (⚙ → Ustawienia), zapisane w Tampermonkey ----------
    const DEFAULTS = { quickEveryMin: AUTO.quickEveryMin, fullEveryHours: AUTO.fullEveryHours,
                       delayMin: CFG.delayMs[0] / 1000, delayMax: CFG.delayMs[1] / 1000, profiles: [...AUTO.profiles] };
    function settings() { return { ...DEFAULTS, ...(get('olx_settings', {}) || {}) }; }
    function applySettings() {
      const s = settings();
      AUTO.quickEveryMin = Math.max(15, +s.quickEveryMin || DEFAULTS.quickEveryMin);
      AUTO.fullEveryHours = Math.max(2, +s.fullEveryHours || DEFAULTS.fullEveryHours);
      const lo = Math.max(1.5, +s.delayMin || 1.5);                 // nie szybciej niż zwykły użytkownik
      CFG.delayMs = [lo * 1000, Math.max(lo + 0.5, +s.delayMax || 3) * 1000];
      AUTO.profiles = ALL_PROFILES.filter(p => (s.profiles || []).includes(p));
    }
    applySettings();

    const LOCK_MS = 3 * 60e3;               // blokada: tylko jedna karta naraz pobiera; odświeżana co 30 s,
                                            // więc po zamknięciu karty wygasa po ~3 min
    // Blokada pamięta, KTÓRA karta pobiera. Id karty żyje w sessionStorage, więc przetrwa odświeżenie (F5).
    let TAB_ID = null;
    try { TAB_ID = sessionStorage.getItem('olx_bot_tab'); } catch (e) { /* bez sessionStorage – zwykłe wygasanie */ }
    if (!TAB_ID) {
      TAB_ID = Math.random().toString(36).slice(2) + Date.now().toString(36);
      try { sessionStorage.setItem('olx_bot_tab', TAB_ID); } catch (e) { /* jw. */ }
    }
    const lockInfo = () => { const l = get('olx_lock', 0); return typeof l === 'number' ? { t: l, tab: null } : (l || { t: 0, tab: null }); };
    const lockedByOther = () => { const l = lockInfo(); return !!l.t && now() - l.t < LOCK_MS && l.tab !== TAB_ID; };
    const takeLock = () => set('olx_lock', { t: now(), tab: TAB_ID });
    const releaseLock = () => { if (lockInfo().tab === TAB_ID) set('olx_lock', 0); };
    // Kilka kart OLX może sprawdzić blokadę w tej samej sekundzie. Zapisz swoją, odczekaj 1,5–3,5 s,
    // sprawdź, czy nadal jest TWOJA – jeśli nie, ustąp.
    async function claimLock() {
      if (lockedByOther()) return false;
      takeLock();
      await new Promise(r => setTimeout(r, 1500 + Math.random() * 2000));
      if (lockInfo().tab !== TAB_ID) return false;
      takeLock();
      return true;
    }
    window.addEventListener('pagehide', () => { if (busy || cur) releaseLock(); });

    let busy = false;
    let cur = null;                         // co ta karta robi teraz (do menu)
    let lastFullCache = {};                 // dział -> ms ostatniego pełnego skanu
    let receiver = { ok: null, at: 0, discord: null, publish: null, baza: {}, w_toku: [], aktualnosc: {} };

    // ---------- dziennik (wspólny dla kart, w pamięci Tampermonkey) ----------
    const JOURNAL_MAX = 500;
    function note(msg, kind = '') {
      const j = get('olx_journal', []);
      j.push({ t: now(), msg: String(msg).slice(0, 400), kind });
      set('olx_journal', j.slice(-JOURNAL_MAX));
    }
    OLX.onLog(m => {
      const kind = /Przerwano|BŁĄD|Błąd HTTP|filtr .* nie działa/.test(m) ? 'bad' : /ogłosz\. z innej kategorii|tylko 1000/.test(m) ? 'warn' : '';
      note(m, kind);
    });
    const profState = () => get('olx_prof', {});
    function setProf(p, patch) { const s = profState(); s[p] = { ...(s[p] || {}), ...patch }; set('olx_prof', s); }
    // historia wyników (do mini-wykresu „nowe oferty” w zakładce Działy)
    function pushHist(p, nowe) { const h = get('olx_hist', {}); h[p] = [...(h[p] || []), { t: now(), n: nowe }].slice(-24); set('olx_hist', h); }

    // ---------- komunikacja z CHMURĄ (v3.0): prywatne repo GitHub zamiast odbiornika na tym komputerze ----------
    const CHM = { repo: '__REPO_DANE__', kod: '__REPO_KOD__', token: '__TOKEN__' };
    const GH_API = 'https://api.github.com', GH_UP = 'https://uploads.github.com';
    let relId = null;
    function gh(method, url, data, headers, timeoutMs) {
      return new Promise(resolve => {
        try {
          GM_xmlhttpRequest({
            method, url, data, timeout: timeoutMs || 120000,
            headers: { 'Authorization': 'Bearer ' + CHM.token, 'Accept': 'application/vnd.github+json',
                       'X-GitHub-Api-Version': '2022-11-28', ...(headers || {}) },
            onload: r => resolve({ status: r.status, text: r.responseText }),
            onerror: () => resolve({ status: 0, text: '' }), ontimeout: () => resolve({ status: 0, text: '' }),
          });
        } catch (e) { resolve({ status: 0, text: String(e) }); }
      });
    }
    async function skrzynka() {
      if (relId) return relId;
      let r = await gh('GET', `${GH_API}/repos/${CHM.repo}/releases/tags/skrzynka`);
      if (r.status === 404) r = await gh('POST', `${GH_API}/repos/${CHM.repo}/releases`,
        JSON.stringify({ tag_name: 'skrzynka', name: 'Skrzynka (paczki od skryptów)', body: 'Przetwarza automat.' }),
        { 'Content-Type': 'application/json' });
      try { relId = JSON.parse(r.text).id; } catch (e) { relId = null; }
      return relId;
    }
    async function wyslijPaczke(nazwa, obj) {
      const id = await skrzynka();
      if (!id) return { error: 'chmura: brak dostępu do repozytorium (zły klucz w skrypcie?)' };
      const blob = await new Response(new Blob([JSON.stringify(obj)]).stream().pipeThrough(new CompressionStream('gzip'))).blob();
      for (let proba = 1; proba <= 3; proba++) {
        const r = await gh('POST', `${GH_UP}/repos/${CHM.repo}/releases/${id}/assets?name=${encodeURIComponent(nazwa)}`, blob,
                           { 'Content-Type': 'application/gzip' }, 15 * 60e3);
        if (r.status === 201) return { ok: true };
        if (r.status === 401 || r.status === 403 || r.status === 404) return { error: `chmura: odmowa dostępu (HTTP ${r.status}) – sprawdź klucz` };
        await sleep(5000 * proba);
      }
      return { error: 'chmura: nie udało się wysłać paczki (internet?)' };
    }
    function obudzAutomat() {         // automat przeliczy bazę od razu (inaczej najpóźniej po pół godzinie)
      gh('POST', `${GH_API}/repos/${CHM.kod}/actions/workflows/chmura.yml/dispatches`, JSON.stringify({ ref: 'main' }),
         { 'Content-Type': 'application/json' });
    }
    const losowe = () => Math.random().toString(36).slice(2, 8);
    const CZESCI = {};
    async function post(path, body) {
      if (path === '/import-part') {                    // szybka aktualizacja (w częściach) -> jedna paczka
        const st = CZESCI[body.id] || (CZESCI[body.id] = { meta: null, ads: {} });
        if (body.meta) st.meta = body.meta;
        st.ads[body.part] = body.ads || [];
        if (Object.keys(st.ads).length < body.parts || !st.meta) return { ok: true };
        delete CZESCI[body.id];
        const ads = [].concat(...Array.from({ length: body.parts }, (_, i) => st.ads[i]));
        const r = await wyslijPaczke(`dump_${st.meta.profil}_${st.meta.mode}_${Date.now()}_${losowe()}.json.gz`, { ...st.meta, ads });
        if (r.ok) obudzAutomat();
        return r.ok ? { ok: true, przyjeto: true, ofert_w_pliku: ads.length } : r;
      }
      if (path === '/scan-chunk') {                     // kawałek pełnego skanu
        if (!(body.ads || []).length) return { ok: true };
        return wyslijPaczke(`skan_${body.scan_id}_cz${Date.now()}_${losowe()}.json.gz`, { ads: body.ads });
      }
      if (path === '/scan-finish') {                    // koniec skanu: automat składa kawałki
        const r = await wyslijPaczke(`skan_${body.scan_id}_koniec.json.gz`, { meta: body.meta });
        if (r.ok) obudzAutomat();
        return r.ok ? { ok: true, przyjeto: true } : r;
      }
      return { ok: true };
    }
    function rx(method, path) {
      if (path.startsWith('/scan-info')) return Promise.resolve({ ok: true, zapisane: 1 });   // kawałki są w chmurze
      if (path.startsWith('/check-queue')) return Promise.resolve({ ids: [], w_kolejce: 0 });
      if (path.startsWith('/oferta')) return Promise.resolve({ id: null });
      return Promise.resolve({ ok: true });
    }
    async function refreshReceiver() {
      const r = await gh('GET', `${GH_API}/repos/${CHM.repo}/contents/stan.json`, null,
                         { 'Accept': 'application/vnd.github.raw+json' }, 15000);
      if (r.status === 200 || r.status === 404) {
        let j = {};
        try { j = r.status === 200 ? JSON.parse(r.text) : {}; } catch (e) { j = {}; }
        receiver = { ok: true, at: now(), discord: null, publish: true, pelne: j.pelne || {}, baza: j.baza || {},
                     w_toku: [], aktualnosc: {}, ostatnia: j.ostatnia || {} };
      } else receiver = { ...receiver, ok: false, at: now() };
      return receiver;
    }
    async function lastFullByProfile() {
      const fromDb = (await refreshReceiver()).pelne || {};
      const out = {};
      for (const p of ALL_PROFILES) {
        out[p] = Math.max(Date.parse(fromDb[p] || '') || 0, Date.parse(get('olx_last_full_' + p, '') || '') || 0);
      }
      lastFullCache = out;
      return out;
    }

    // Szybka aktualizacja: mało ofert – wysyłka w częściach po 1500 na końcu.
    const CHUNK = 1500;
    async function send(out) {
      const ads = out.ads || [];
      const parts = Math.max(1, Math.ceil(ads.length / CHUNK));
      const id = `${out.profil}_${Date.now()}`;
      const meta = { ...out, ads: [] };
      let res = null;
      for (let i = 0; i < parts; i++) {
        show(`${NAMES[out.profil] || out.profil}: wysyłam do odbiornika ${i + 1}/${parts}…`);
        takeLock();
        const last = i === parts - 1;
        res = await post('/import-part', { id, part: i, parts, meta: i === 0 ? meta : null, ads: ads.slice(i * CHUNK, (i + 1) * CHUNK) },
                         last ? 20 * 60e3 : 3 * 60e3);
        if (res.error) return res;
      }
      return res;
    }

    // ---------- pełny skan z zapisem na bieżąco i wznawianiem ----------
    // Co ~1500 ofert paczka idzie do odbiornika i ląduje na dysku. Po F5, zawieszeniu czy restarcie komputera
    // skan rusza od przedziału cen, na którym stanął – nic nie trzeba pobierać drugi raz.
    const cpKey = p => 'olx_scan_' + p;
    const checkpoint = p => get(cpKey(p), null);
    async function finishScan(cp, meta) {
      show(`${NAMES[cp.profil] || cp.profil}: import do bazy (klasyfikacja, model)…`);
      return post('/scan-finish', { scan_id: cp.scanId, meta }, 25 * 60e3);
    }
    async function fullScan(profil, onProgress) {
      let cp = checkpoint(profil);
      if (cp && now() - cp.created > AUTO.fullEveryHours * 3600e3) {
        // stary, niedokończony skan: wczytaj to, co jest (jako NIEPEŁNY), i zacznij od nowa
        note(`${NAMES[profil]}: niedokończony skan z ${new Date(cp.created).toLocaleString('pl-PL')} – zapisuję ${cp.sent} ofert jako niepełny i zaczynam od nowa`, 'warn');
        await finishScan(cp, { profil, mode: 'full', startedAt: cp.startedAt, finishedAt: new Date().toISOString(), complete: false,
                               error: 'skan przerwany', warnings: [], jobs: cp.jobs || [], requests: cp.requests || 0 });
        cp = null;
      }
      if (cp) {
        const info = await rx('GET', `/scan-info?id=${encodeURIComponent(cp.scanId)}`);
        if (!info || (cp.sent > 0 && !info.zapisane)) { note(`${NAMES[profil]}: odbiornik nie ma paczek poprzedniego skanu – zaczynam od nowa`, 'warn'); cp = null; }
        else note(`${NAMES[profil]}: wznawiam skan – ${info.zapisane} ofert już zapisanych, ${cp.done.length} przedziałów cen gotowych`, 'good');
      }
      if (!cp) cp = { scanId: `${profil}_${now()}`, profil, created: now(), startedAt: null, done: [], jobs: null, sent: 0, requests: 0 };
      set(cpKey(profil), cp);
      const out = await OLX.run(profil, 'full', {
        resume: cp,
        shouldStop: () => get('olx_paused', false),
        onProgress,
        flush: async ads => { takeLock(); return post('/scan-chunk', { scan_id: cp.scanId, profil, ads }, 3 * 60e3); },
        onCheckpoint: st => { cp = { ...cp, ...st }; set(cpKey(profil), cp); },
      });
      if (!out.complete) return { out, res: { error: out.error || 'przerwano', resumable: true } };
      const res = await finishScan(cp, { ...out, ads: [] });
      if (!res.error) set(cpKey(profil), null);
      return { out, res };
    }

    // ---------- jeden cykl: kilka działów po kolei ----------
    async function cycle(mode, profiles = AUTO.profiles) {
      busy = true;
      if (!(await claimLock())) { busy = false; show('inna karta OLX właśnie pobiera...'); return; }
      const beat = setInterval(takeLock, 30e3);
      const since = get('olx_last_quick', null);
      const summary = [];
      note(`${mode === 'quick' ? 'Szybka aktualizacja' : 'Pełny skan'}: ${profiles.map(p => NAMES[p] || p).join(', ')}`);
      for (let i = 0; i < profiles.length; i++) {
        const profil = profiles[i];
        if (get('olx_paused', false)) { summary.push('wstrzymano'); break; }
        const cp = mode === 'full' ? checkpoint(profil) : null;
        cur = { profil, mode, ads: cp ? cp.sent : 0, requests: cp ? cp.requests : 0, total: null, startedAt: now(),
                lastAt: now(), range: null, resumed: !!cp, reqStart: cp ? cp.requests : 0,
                queue: profiles.slice(i + 1).map(p => NAMES[p] || p).join(', ') };
        show(`${mode === 'quick' ? 'szybka' : 'pełna'} aktualizacja: ${NAMES[profil] || profil}...`);
        const onProgress = s => {
          takeLock();
          cur.total = (s.jobs || []).reduce((a, j) => a + (j.total || 0), 0) || null;
          // po wznowieniu część ofert jest liczona podwójnie (zapisane + pobrane ponownie) – nie więcej niż całość
          cur.ads = Math.min((s.base || 0) + s.ads.size, cur.total || Infinity); cur.requests = (s.prevRequests || 0) + s.requests;
          cur.lastAt = s.lastAt || now(); cur.range = s.lastRange;
          show(`${NAMES[profil] || profil}: ${cur.ads} ofert, ${cur.requests} zapytań`);
        };
        let out, res;
        if (mode === 'full') ({ out, res } = await fullScan(profil, onProgress));
        else {
          out = await OLX.run(profil, mode, { since, shouldStop: () => get('olx_paused', false), onProgress });
          res = out.error && out.nAds === 0 ? { error: out.error } : await send(out);
        }
        (out.warnings || []).forEach(w => note(w, 'warn'));
        if (res.ofert_w_pliku != null) out.nAds = res.ofert_w_pliku;      // dokładna liczba bez duplikatów (z odbiornika)
        if (res.error) {
          const hard = /HTTP 403|filtr/.test(res.error);
          const stop = /^STOP$/.test(res.error);
          summary.push(`${profil}: ${stop ? 'wstrzymano' : res.error}`);
          if (!stop) {
            setProf(profil, { error: res.error + (res.resumable ? ' – wznowię od tego miejsca' : ''), at: new Date(now()).toISOString() });
            note(`${NAMES[profil] || profil}: ${res.error}` + (res.resumable ? ` · zapisane ${out.nAds} ofert, następna próba wznowi skan` : ''), 'bad');
            rx('POST', '/zdarzenie', { poziom: hard ? '🛑' : '⚠️',
                                       tekst: `Skrypt OLX: ${NAMES[profil] || profil} – ${res.error}` + (hard ? ' · aktualizacje wstrzymane do następnej próby' : res.resumable ? ' · skan zostanie wznowiony' : '') });
          }
          if (hard || stop) break;
          continue;
        }
        const result = `+${res.nowe} −${res.zniknely} ↓${res.obnizki}`;
        summary.push(`${profil}: +${res.nowe} nowych, -${res.zniknely} znikło, ↓${res.obnizki} taniej`);
        pushHist(profil, res.nowe || 0);
        const iso = new Date(now()).toISOString();
        setProf(profil, { error: null, result, nAds: out.nAds, ...(mode === 'full' && out.complete ? { lastFull: iso } : {}), lastQuick: iso });
        note(`${NAMES[profil] || profil}: ${out.nAds} ofert · +${res.nowe} nowych, −${res.zniknely} znikło, ↓${res.obnizki} taniej`
             + (mode === 'full' ? (out.complete ? ' · komplet' : ' · NIEPEŁNY') : ''), out.complete || mode === 'quick' ? 'good' : 'warn');
        if (mode === 'full' && out.complete) { set('olx_last_full_' + profil, iso); lastFullCache[profil] = now(); }
      }
      cur = null;
      clearInterval(beat);
      set('olx_last_quick', new Date(now()).toISOString());
      releaseLock();
      set('olx_last_summary', summary.join(' | '));
      OLX.log('Aktualizacja:', summary.join(' | '));
      busy = false;
      refreshReceiver().then(render);
    }

    // ---------- sprawdzenie aktualności (kolejka z panelu + obserwowane) ----------
    async function checkOne(id) {
      let res;
      const ctl = new AbortController();
      const killer = setTimeout(() => ctl.abort(), 30e3);
      try { res = await fetch(new URL(`/api/v1/offers/${id}/`, location.origin), { credentials: 'include', headers: { Accept: 'application/json' }, signal: ctl.signal }); }
      catch (e) { clearTimeout(killer); return { id, status: 'unknown', why: 'sieć' }; }
      clearTimeout(killer);
      if (res.status === 404 || res.status === 410) return { id, status: 'gone' };
      if (res.status === 403 || res.status === 429) return { id, status: 'unknown', stop: true, why: 'HTTP ' + res.status };
      if (!res.ok) return { id, status: 'unknown', why: 'HTTP ' + res.status };
      let j; try { j = await res.json(); } catch (e) { return { id, status: 'unknown', why: 'zła odpowiedź' }; }
      const d = (j && (j.data || j)) || {};
      if (!d.id) return { id, status: 'gone' };
      if (d.status && !/^active$/i.test(d.status)) return { id, status: 'gone', why: d.status };
      const pr = (d.params || []).find(x => x.key === 'price');
      const price = pr && pr.value && typeof pr.value === 'object' ? pr.value.value : null;
      return { id, status: 'active', price: price ?? null };
    }

    async function checkCycle() {
      const q = await rx('GET', '/check-queue');
      if (!q || !q.ids || !q.ids.length) return false;
      busy = true;
      if (!(await claimLock())) { busy = false; return false; }
      const beat = setInterval(takeLock, 30e3);
      const total = q.w_kolejce;
      let done = 0, gone = 0, stopped = false, batch = q;
      note(`Sprawdzenie aktualności: ${total} ogłoszeń (${batch.source || 'panel'})`);
      cur = { profil: 'aktualnosc', mode: 'check', ads: 0, requests: 0, total, startedAt: now(), lastAt: now(), queue: '', reqStart: 0 };
      while (batch && batch.ids && batch.ids.length && !stopped) {
        let results = [];
        for (const id of batch.ids) {
          if (get('olx_paused', false)) { stopped = true; break; }
          const r = await checkOne(id);
          await OLX.pause();
          done++; if (r.status === 'gone') gone++;
          cur.ads = done; cur.requests = done; cur.lastAt = now();
          show(`sprawdzanie aktualności: ${done}/${total} · zniknęło ${gone}`);
          takeLock();
          if (r.stop) { note(`OLX odmówił (${r.why}) – przerywam sprawdzanie`, 'bad'); rx('POST', '/zdarzenie', { poziom: '🛑', tekst: `Sprawdzanie aktualności przerwane: OLX odmówił (${r.why})` }); stopped = true; break; }
          results.push(r);
          if (results.length >= 10) { await rx('POST', '/check-results', { results, source: batch.source }); results = []; }
        }
        if (results.length) await rx('POST', '/check-results', { results, source: batch.source });
        if (!stopped) batch = await rx('GET', '/check-queue');
      }
      clearInterval(beat);
      cur = null; busy = false; releaseLock();
      note(`Sprawdzenie aktualności: sprawdzono ${done}, zniknęło ${gone}` + (stopped ? ' (przerwane)' : ''), stopped ? 'warn' : 'good');
      set('olx_last_summary', `aktualność: ${done} sprawdzonych, ${gone} zniknęło`);
      render();
      return true;
    }

    // ---------- harmonogram ----------
    async function tick() {
      if (busy) return;
      if (get('olx_paused', false)) { show('wstrzymany – wznowisz w menu ⚙'); return; }
      busy = true;                          // na czas pytania odbiornika o stan
      if (lockedByOther()) {
        const left = Math.max(1, Math.ceil((LOCK_MS - (now() - lockInfo().t)) / 60e3));
        busy = false; show(`inna karta OLX właśnie pobiera (sprawdzę znów za ≤${left} min)`); return;
      }
      const lastQ = Date.parse(get('olx_last_quick', '') || 0) || 0;
      const lastF = await lastFullByProfile();
      busy = false;
      // najpierw dokończ przerwane skany, potem działy, którym minął czas pełnego skanu
      const resumable = AUTO.profiles.filter(p => checkpoint(p));
      const due = AUTO.profiles.filter(p => !resumable.includes(p) && now() - lastF[p] >= AUTO.fullEveryHours * 3600e3);
      if (resumable.length || due.length) return cycle('full', [...resumable, ...due]);
      if (now() - lastQ >= AUTO.quickEveryMin * 60e3) return cycle('quick');
      if (await checkCycle()) return;          // kolejka "sprawdź aktualność" z panelu / obserwowane
      const mins = Math.max(0, Math.round((lastQ + AUTO.quickEveryMin * 60e3 - now()) / 60e3));
      show(`następna aktualizacja za ${mins} min · ${get('olx_last_summary', '')}`);
    }

    // =========================================================================
    //  MENU (zębatka): Stan · Działy · Baza · Ustawienia · Dziennik
    // =========================================================================
    const esc = s => String(s ?? '').replace(/[&<>"]/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[ch]));
    const C = { bg: '#151A21', chip: '#1E252E', line: '#262E39', text: '#E8ECF1', muted: '#9AA5B4', amber: '#F5A524',
                good: '#3DD68C', bad: '#FF7A7A', warn: '#FFB86B', blue: '#7AB8FF' };
    const root = document.createElement('div');
    root.style.cssText = 'position:fixed;right:12px;bottom:12px;z-index:2147483647;font:13px/1.4 system-ui,Segoe UI,sans-serif;' +
      'display:flex;flex-direction:column;align-items:flex-end;gap:8px';
    const panel = document.createElement('div');
    panel.style.cssText = `display:none;width:440px;max-width:calc(100vw - 24px);height:min(780px,calc(100vh - 80px));` +
      `background:${C.bg};color:${C.text};border:1px solid ${C.line};border-radius:18px;box-shadow:0 12px 40px rgba(0,0,0,.45);` +
      'flex-direction:column;overflow:hidden';
    const bar = document.createElement('div');
    bar.style.cssText = `display:flex;align-items:center;gap:8px;background:${C.bg};color:${C.text};border:1px solid ${C.line};` +
      'border-radius:12px;padding:4px 4px 4px 10px;max-width:440px;box-shadow:0 4px 16px rgba(0,0,0,.3)';
    const dotEl = document.createElement('span');
    dotEl.style.cssText = 'width:8px;height:8px;border-radius:50%;flex:none';
    const badge = document.createElement('span');
    badge.style.cssText = 'flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:12px';
    const gear = document.createElement('button');
    gear.type = 'button';
    gear.title = 'Menu bota: stan, działy, baza, ustawienia, dziennik';
    gear.setAttribute('aria-label', 'Menu bota');
    gear.style.cssText = `width:34px;height:34px;border-radius:9px;border:1px solid ${C.line};background:${C.chip};color:${C.text};` +
      'cursor:pointer;display:flex;align-items:center;justify-content:center;padding:0;flex:none';
    gear.innerHTML = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>';
    bar.append(dotEl, badge, gear);
    root.append(panel, bar);
    document.body.appendChild(root);
    let badgeText = '';
    const show = t => { badgeText = t; badge.textContent = '🤖 ' + t; badge.title = t; dotEl.style.background = statusLine().dot; };

    let open = false, tab = get('olx_menu_tab', 'stan'), timer = null, logFilter = 'all';
    gear.onclick = () => {
      open = !open;
      panel.style.display = open ? 'flex' : 'none';
      clearInterval(timer);
      if (open) {
        refreshReceiver().then(render); render();
        let n = 0;
        timer = setInterval(() => { if (++n % 8 === 0) refreshReceiver(); if (tab !== 'ust') render(); }, 2000);
      }
    };

    const hhmm = ms => ms ? new Date(ms).toLocaleTimeString('pl-PL', { hour: '2-digit', minute: '2-digit' }) : '–';
    const dayTime = ms => {
      if (!ms) return '–';
      const d = new Date(ms), today = new Date();
      return d.toDateString() === today.toDateString() ? hhmm(ms) : d.toLocaleString('pl-PL', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
    };
    const inMin = ms => { const m = Math.round((ms - now()) / 60e3); return m <= 0 ? 'teraz' : m < 60 ? `za ${m} min` : `za ${Math.floor(m / 60)} h ${m % 60} min`; };
    const dur = ms => { const m = Math.max(0, Math.round(ms / 60e3)); return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`; };
    const ago = ms => { const s = Math.round((now() - ms) / 1000); return s < 60 ? `${s} s temu` : `${Math.round(s / 60)} min temu`; };
    const nf = n => (n == null ? '–' : Number(n).toLocaleString('pl-PL'));

    function statusLine() {
      const paused = get('olx_paused', false);
      if (paused) return { dot: C.muted, text: 'wstrzymany' };
      if (cur && now() - (cur.lastAt || now()) > 90e3) return { dot: C.bad, text: 'brak odpowiedzi OLX – ponawiam' };
      if (cur) return { dot: C.amber, text: cur.mode === 'check' ? 'sprawdza aktualność ogłoszeń' : `pobiera · ${cur.mode === 'quick' ? 'szybka' : 'pełny skan'}` };
      if (lockedByOther()) return { dot: C.amber, text: 'pobiera w innej karcie OLX' };
      if (receiver.ok === false) return { dot: C.bad, text: 'odbiornik nie odpowiada' };
      return { dot: C.good, text: 'czeka na następną aktualizację' };
    }

    // drobne elementy
    const sec = t => `<div style="font-size:11px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:${C.muted};margin:6px 0 2px">${t}</div>`;
    const card = (inner, extra = '') => `<div style="border:1px solid ${C.line};border-radius:12px;padding:10px 12px;${extra}">${inner}</div>`;
    const stat = (label, value, color = C.text) => `<div style="background:${C.chip};border-radius:10px;padding:8px 10px;min-width:0">` +
      `<div style="font-size:11px;color:${C.muted}">${label}</div><div style="font:800 15px ui-monospace,Consolas,monospace;color:${color};white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${value}</div></div>`;
    const smallBtn = (act, label, data = '', kind = '') => `<button type="button" data-act="${act}" ${data} style="min-height:30px;padding:0 10px;border-radius:8px;font:inherit;font-size:12px;font-weight:700;cursor:pointer;` +
      (kind === 'primary' ? `border:0;background:${C.amber};color:#1A1204` : kind === 'danger' ? `border:1px solid rgba(255,122,122,.4);background:none;color:${C.bad}` : `border:1px solid ${C.line};background:${C.chip};color:${C.text}`) + `">${label}</button>`;
    const spark = arr => {
      if (!arr || arr.length < 2) return '';
      const max = Math.max(1, ...arr.map(x => x.n));
      return `<span title="nowe oferty w ostatnich aktualizacjach" style="display:inline-flex;align-items:flex-end;gap:2px;height:18px">` +
        arr.slice(-16).map(x => `<span style="width:4px;height:${Math.max(2, Math.round(x.n / max * 18))}px;background:${C.blue};border-radius:1px;opacity:.85"></span>`).join('') + `</span>`;
    };

    function tabStan() {
      const paused = get('olx_paused', false);
      const lastQ = Date.parse(get('olx_last_quick', '') || 0) || 0;
      let b = '';
      if (cur) {
        const pct = cur.total ? Math.min(100, Math.round(cur.ads / cur.total * 100)) : null;
        const mins = (now() - cur.startedAt) / 60e3;
        const rate = mins > 0.5 ? (cur.requests - (cur.reqStart || 0)) / mins : null;          // zapytań / min w tej sesji
        const left = cur.total && rate ? Math.max(0, (cur.total - cur.ads) / CFG.pageSize) / rate * 60e3 : null;
        const stale = now() - (cur.lastAt || now());
        const title = cur.mode === 'check' ? `Sprawdzanie aktualności` : `${cur.mode === 'quick' ? 'Szybka aktualizacja' : 'Pełny skan'}: ${NAMES[cur.profil] || cur.profil}`;
        b += `<div style="background:${C.chip};border-radius:14px;padding:14px;display:flex;flex-direction:column;gap:8px">${sec('Teraz')}` +
          `<div style="display:flex;align-items:baseline;gap:8px"><div style="font-weight:800;font-size:16px;flex:1">${esc(title)}</div>` +
          (cur.resumed ? `<span style="font-size:11px;font-weight:700;color:${C.good};border:1px solid rgba(61,214,140,.4);border-radius:99px;padding:1px 8px">wznowiony</span>` : '') + `</div>` +
          (pct != null ? `<div style="height:8px;border-radius:9px;background:${C.line};overflow:hidden"><div style="height:8px;width:${pct}%;background:${C.amber};transition:width .4s"></div></div>` : '') +
          `<div style="display:grid;grid-template-columns:repeat(3,1fr);gap:6px">` +
          stat(cur.mode === 'check' ? 'sprawdzone' : 'ofert', `${nf(cur.ads)}${cur.total ? `<span style="color:${C.muted};font-weight:600"> / ${nf(cur.total)}</span>` : ''}`) +
          stat('tempo', rate ? `${rate.toFixed(0)}/min` : '…') +
          stat('do końca', left != null ? `~${dur(left)}` : '…') + `</div>` +
          `<div style="font:12px ui-monospace,Consolas,monospace;color:${C.muted}">${nf(cur.requests)} zapytań · od ${hhmm(cur.startedAt)}` +
          (cur.range ? ` · przedział ${esc(cur.range)}` : '') + (cur.queue ? ` · potem: ${esc(cur.queue)}` : '') + `</div>` +
          `<div style="font-size:12px;color:${stale > 90e3 ? C.bad : C.muted}">ostatnia odpowiedź OLX: ${ago(cur.lastAt || now())}` +
          (stale > 90e3 ? ' – zapytanie zostanie przerwane i ponowione (limit 30 s)' : '') + `</div>` +
          (cur.mode === 'full' ? `<div style="font-size:12px;color:${C.muted}">💾 Postęp zapisuje się na bieżąco – po F5 albo zamknięciu karty skan ruszy od tego miejsca.</div>` : '') +
          `</div>`;
      } else {
        b += `<div style="background:${C.chip};border-radius:14px;padding:14px;display:flex;flex-direction:column;gap:6px">${sec('Teraz')}` +
          `<div style="font-weight:800;font-size:15px">${esc(paused ? 'Wstrzymany – nic nie pobiera' : lockedByOther() ? 'Pobiera inna karta OLX' : 'Czeka')}</div>` +
          `<div style="font-size:12px;color:${C.muted}">${esc(badgeText)}</div></div>`;
      }
      const resum = ALL_PROFILES.filter(p => checkpoint(p));
      if (resum.length && !(cur && resum.length === 1 && resum[0] === cur.profil)) {
        b += card(`<div style="font-weight:700;color:${C.warn}">Niedokończone skany</div>` +
          resum.map(p => { const c = checkpoint(p); return `<div style="font-size:12px;color:${C.muted}">${NAMES[p]}: ${nf(c.sent)} ofert zapisanych · od ${dayTime(c.created)} – bot dokończy je sam</div>`; }).join(''));
      }
      if (!timerWorkerOk() && document.hidden && cur) {
        b += card(`<div style="font-size:12px;color:${C.warn}">Karta jest w tle, a przeglądarka nie pozwoliła na liczniki w osobnym wątku – pobieranie może zwolnić. Zostaw tę kartę widoczną.</div>`);
      }
      b += sec('Harmonogram') + `<div style="display:grid;grid-template-columns:1fr 1fr;gap:8px">` +
        card(`<div style="font-size:11.5px;color:${C.muted}">Szybka aktualizacja</div><div style="font-weight:800">${paused ? 'wstrzymana' : inMin(lastQ + AUTO.quickEveryMin * 60e3)}</div>` +
             `<div style="font-size:11.5px;color:${C.muted}">co ${AUTO.quickEveryMin} min · ostatnia ${dayTime(lastQ)}</div>`) +
        card(`<div style="font-size:11.5px;color:${C.muted}">Pełny skan</div><div style="font-weight:800">co ${AUTO.fullEveryHours} h</div>` +
             `<div style="font-size:11.5px;color:${C.muted}">każdy dział osobno · wznawialny</div>`) + `</div>`;
      const last = [...get('olx_journal', [])].reverse().slice(0, 4);
      if (last.length) b += sec('Ostatnie zdarzenia') + last.map(e => `<div style="display:flex;gap:8px;font:11.5px/1.45 ui-monospace,Consolas,monospace"><span style="color:${C.muted};flex:none">${dayTime(e.t)}</span>` +
        `<span style="color:${e.kind === 'bad' ? C.bad : e.kind === 'warn' ? C.warn : e.kind === 'good' ? C.good : C.text};word-break:break-word">${esc(e.msg)}</span></div>`).join('');
      return b;
    }

    function tabDzialy() {
      const ps = profState(), hist = get('olx_hist', {}), baza = receiver.baza || {};
      let b = `<div style="font-size:12px;color:${C.muted}">Włącz/wyłącz działy w zakładce Ustawienia. „Skanuj” robi pełny skan tylko tego działu.</div>`;
      for (const p of ALL_PROFILES) {
        const on = AUTO.profiles.includes(p);
        const s = ps[p] || {};
        const lf = lastFullCache[p] || Date.parse(s.lastFull || '') || 0;
        const working = cur && cur.profil === p;
        const cp = checkpoint(p);
        const dot = !on ? C.line : working ? C.amber : s.error ? C.bad : cp ? C.warn : lf ? C.good : C.muted;
        const bz = baza[p] || {};
        const when = !on ? 'wyłączony' : `pełny ${dayTime(lf)}${s.lastQuick ? ` · szybka ${dayTime(Date.parse(s.lastQuick))}` : ''}` +
                     (cp && !working ? ` · przerwany (${nf(cp.sent)} zapisanych)` : lf ? ` · następny ${inMin(lf + AUTO.fullEveryHours * 3600e3)}` : ' · czeka na pierwszy pełny skan');
        b += `<div style="display:flex;flex-direction:column;gap:6px;padding:10px 12px;border:1px solid ${C.line};border-radius:12px;opacity:${on ? 1 : .55}">` +
          `<div style="display:flex;align-items:center;gap:10px"><span style="width:9px;height:9px;border-radius:50%;background:${dot};flex:none"></span>` +
          `<div style="flex:1;min-width:0"><div style="font-weight:800">${esc(NAMES[p])}</div><div style="font-size:11.5px;color:${C.muted}">${esc(when)}</div></div>` +
          spark(hist[p]) + `</div>` +
          `<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">` +
          `<span style="font:12px ui-monospace,Consolas,monospace;color:${C.muted}">w bazie: <b style="color:${C.text}">${nf(bz.aktywne)}</b> · nowe 24 h: <b style="color:${C.text}">${nf(bz.nowe_24h)}</b>` +
          (s.result ? ` · ostatnio ${esc(s.result)}` : '') + `</span><span style="flex:1"></span>` +
          (on && !working ? smallBtn('scan1', 'Skanuj', `data-p="${p}"`) : '') +
          (cp && !working ? smallBtn('dropcp', 'Od nowa', `data-p="${p}"`, 'danger') : '') + `</div>` +
          (s.error ? `<div style="font-size:11.5px;color:${C.bad}">${esc(s.error)}</div>` : '') + `</div>`;
      }
      return b;
    }

    function tabBaza() {
      const r = receiver, akt = r.aktualnosc || {};
      const row = (dot, name, detail) => `<div style="display:flex;gap:10px;align-items:center;padding:10px;border:1px solid ${C.line};border-radius:10px">` +
        `<span style="width:9px;height:9px;border-radius:50%;background:${dot};flex:none"></span><div style="min-width:0"><div style="font-weight:700">${name}</div>` +
        `<div style="font-size:11.5px;color:${C.muted}">${detail}</div></div></div>`;
      const tot = Object.values(r.baza || {}).reduce((a, x) => ({ a: a.a + (x.aktywne || 0), n: a.n + (x.nowe_24h || 0) }), { a: 0, n: 0 });
      let b = `<div style="display:grid;grid-template-columns:repeat(3,1fr);gap:6px">` +
        stat('aktywne w bazie', nf(tot.a)) + stat('nowe 24 h', nf(tot.n), C.good) + stat('do sprawdzenia', nf(akt.w_kolejce ?? 0), C.blue) + `</div>`;
      b += `<a href="${PANEL_URL}" target="_blank" rel="noopener" style="display:flex;align-items:center;justify-content:center;min-height:40px;border-radius:10px;background:${C.amber};color:#1A1204;font-weight:800;text-decoration:none">Otwórz panel Radar OLX ↗</a>`;
      b += sec('Połączenia');
      b += row(r.ok ? C.good : r.ok === false ? C.bad : C.muted, 'Odbiornik (baza na komputerze)',
        r.ok ? `połączony · ${esc(AUTO.receiver)} · sprawdzony ${hhmm(r.at)}` : r.ok === false ? 'brak połączenia z chmurą – sprawdź internet' : 'sprawdzam...');
      const lastErr = [...get('olx_journal', [])].reverse().find(e => /Błąd HTTP|403|brak odpowiedzi OLX/.test(e.msg));
      b += row(lastErr && now() - lastErr.t < 3600e3 ? C.warn : C.good, 'OLX', lastErr ? `ostatni błąd ${dayTime(lastErr.t)}: ${esc(lastErr.msg)}` : 'odpowiada, bez błędów');
      b += row(r.discord ? C.good : C.warn, 'Discord', r.discord ? 'powiadomienia włączone' : r.discord === false ? 'nie ustawione (.env)' : '–');
      b += row(r.publish ? C.good : C.muted, 'Strona online', r.publish ? 'włączona' : 'wyłączona (config.yaml: publish.enabled)');
      b += row(timerWorkerOk() ? C.good : C.warn, 'Praca w tle', timerWorkerOk() ? 'liczniki w osobnym wątku – karta może być w tle' : 'zwykłe liczniki – trzymaj kartę na wierzchu');
      if ((r.w_toku || []).length) {
        b += sec('Skany zapisywane na dysku');
        b += (r.w_toku || []).map(w => card(`<div style="font:12px ui-monospace,Consolas,monospace">${esc(w.scan_id)}</div><div style="font-size:11.5px;color:${C.muted}">${nf(w.zapisane)} ofert · ostatni zapis ${esc((w.zmieniony || '').replace('T', ' '))}</div>`)).join('');
      }
      if (r.ostatnia && r.ostatnia.summary) {
        const s = r.ostatnia.summary;
        b += sec('Ostatni import do bazy') + card(`<div style="font-weight:700">${esc(NAMES[s.profil] || s.profil)} · ${s.pelna ? 'pełny' : 'szybki'}</div>` +
          `<div style="font-size:12px;color:${C.muted}">${nf(s.ofert_w_pliku)} ofert · +${s.nowe} nowych · −${s.zniknely} znikło · ↓${s.obnizki} taniej · ${dayTime(Date.parse(r.ostatnia.at))}</div>`);
      }
      return b;
    }

    function tabUst() {
      const s = settings();
      const inp = (id, val, min, step, suffix) => `<label style="display:flex;align-items:center;gap:8px;justify-content:space-between;padding:8px 0;border-bottom:1px solid ${C.line}">` +
        `<span>${suffix[0]}</span><span style="display:flex;align-items:center;gap:6px"><input data-set="${id}" type="number" min="${min}" step="${step}" value="${val}" ` +
        `style="width:80px;min-height:32px;border-radius:8px;border:1px solid ${C.line};background:${C.chip};color:${C.text};font:inherit;padding:0 8px;text-align:right">` +
        `<span style="color:${C.muted};font-size:12px;width:30px">${suffix[1]}</span></span></label>`;
      let b = sec('Harmonogram') +
        inp('quickEveryMin', s.quickEveryMin, 15, 5, ['Szybka aktualizacja co', 'min']) +
        inp('fullEveryHours', s.fullEveryHours, 2, 1, ['Pełny skan co', 'h']) +
        sec('Tempo (nie szybciej niż 1,5 s)') +
        inp('delayMin', s.delayMin, 1.5, 0.5, ['Przerwa od', 's']) +
        inp('delayMax', s.delayMax, 2, 0.5, ['Przerwa do', 's']) +
        sec('Działy');
      for (const p of ALL_PROFILES) {
        b += `<label style="display:flex;align-items:center;gap:10px;padding:8px 0;border-bottom:1px solid ${C.line};cursor:pointer">` +
          `<input data-prof="${p}" type="checkbox" ${(s.profiles || []).includes(p) ? 'checked' : ''} style="width:18px;height:18px;accent-color:${C.amber}">` +
          `<span style="flex:1">${NAMES[p]}</span>${p === 'laptopy' ? `<span style="font-size:11.5px;color:${C.muted}">~27 tys. ofert</span>` : ''}</label>`;
      }
      b += `<div style="display:flex;gap:8px;margin-top:10px">${smallBtn('saveset', 'Zapisz ustawienia', '', 'primary')}${smallBtn('resetset', 'Domyślne')}</div>`;
      b += sec('Porządki') + `<div style="display:flex;gap:8px;flex-wrap:wrap">${smallBtn('clearlog', 'Wyczyść dziennik', '', 'danger')}${smallBtn('unlock', 'Zwolnij blokadę kart', '', 'danger')}</div>` +
        `<div style="font-size:11.5px;color:${C.muted}">„Zwolnij blokadę” – gdy menu pokazuje „pobiera inna karta”, a żadna inna karta OLX nie jest otwarta.</div>`;
      return b;
    }

    function tabLog() {
      const all = get('olx_journal', []);
      const j = all.filter(e => logFilter === 'all' || (logFilter === 'bad' ? e.kind === 'bad' || e.kind === 'warn' : e.kind === 'good')).slice(-200).reverse();
      const f = (id, label) => `<button type="button" data-logf="${id}" style="min-height:28px;padding:0 10px;border-radius:99px;font:inherit;font-size:12px;font-weight:700;cursor:pointer;` +
        (logFilter === id ? `border:0;background:${C.text};color:${C.bg}` : `border:1px solid ${C.line};background:none;color:${C.muted}`) + `">${label}</button>`;
      return `<div style="display:flex;gap:6px">${f('all', 'Wszystko')}${f('bad', 'Problemy')}${f('good', 'Wyniki')}<span style="flex:1"></span>${smallBtn('dl', 'Pobierz .txt')}</div>` +
        (j.length ? j.map(e => `<div style="display:flex;gap:8px;padding:4px 6px;border-radius:6px;background:${e.kind === 'bad' ? 'rgba(255,122,122,.10)' : e.kind === 'warn' ? 'rgba(255,184,107,.10)' : e.kind === 'good' ? 'rgba(61,214,140,.08)' : 'transparent'};font:11.5px/1.45 ui-monospace,Consolas,monospace">` +
          `<span style="color:${C.muted};flex:none">${dayTime(e.t)}</span><span style="color:${e.kind === 'bad' ? C.bad : e.kind === 'warn' ? C.warn : e.kind === 'good' ? C.good : C.text};word-break:break-word">${esc(e.msg)}</span></div>`).join('')
          : `<div style="color:${C.muted}">Brak wpisów.</div>`);
    }

    const timerWorkerOk = () => !!(OLX.timerWorker && OLX.timerWorker.ok());

    function render() {
      dotEl.style.background = statusLine().dot;
      if (!open) return;
      const st = statusLine();
      const paused = get('olx_paused', false);
      const TABS = [['stan', 'Stan'], ['dzialy', 'Działy'], ['baza', 'Baza'], ['ust', 'Ustawienia'], ['log', 'Dziennik']];
      const tabBtn = ([id, label]) => `<button type="button" data-tab="${id}" style="min-height:40px;padding:0 9px;border:0;background:none;color:${tab === id ? C.text : C.muted};font:inherit;font-weight:700;cursor:pointer;border-bottom:2px solid ${tab === id ? C.amber : 'transparent'}">${label}</button>`;
      const body = tab === 'dzialy' ? tabDzialy() : tab === 'baza' ? tabBaza() : tab === 'ust' ? tabUst() : tab === 'log' ? tabLog() : tabStan();
      const btn = (act, label, primary) => `<button type="button" data-act="${act}" style="min-height:42px;border-radius:10px;font:inherit;font-weight:${primary ? 800 : 700};cursor:pointer;` +
        (primary ? `border:0;background:${C.amber};color:#1A1204` : `border:1px solid ${C.line};background:${C.chip};color:${C.text}`) + `">${label}</button>`;
      const scroll = panel.querySelector('[data-scroll]');
      const keepTop = scroll && tab === panel.dataset.tab ? scroll.scrollTop : 0;
      panel.dataset.tab = tab;
      panel.innerHTML =
        `<div style="display:flex;align-items:center;gap:10px;padding:14px 14px 10px 16px;border-bottom:1px solid ${C.line}">` +
        `<div style="flex:1"><div style="font-weight:800;font-size:15px">Bot OLX <span style="font-weight:600;color:${C.muted};font-size:12px">v${esc(typeof GM_info !== 'undefined' && GM_info.script ? GM_info.script.version : '')}</span></div>` +
        `<div style="font-size:12px;color:${C.muted};display:flex;align-items:center;gap:6px"><span style="width:8px;height:8px;border-radius:50%;background:${st.dot}"></span>${esc(st.text)}</div></div>` +
        `<button type="button" data-act="close" aria-label="Zamknij" style="width:36px;height:36px;border:0;background:none;color:${C.muted};font-size:20px;cursor:pointer">×</button></div>` +
        `<div style="display:flex;gap:0;padding:0 8px;border-bottom:1px solid ${C.line};overflow-x:auto">${TABS.map(tabBtn).join('')}</div>` +
        `<div data-scroll style="flex:1;overflow:auto;padding:12px 14px;display:flex;flex-direction:column;gap:8px">${body}</div>` +
        `<div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px;padding:12px 14px;border-top:1px solid ${C.line}">` +
        btn('quick', 'Aktualizuj', true) + btn('full', 'Pełny skan') + btn('pause', paused ? 'Wznów' : 'Wstrzymaj') + `</div>`;
      const sc = panel.querySelector('[data-scroll]'); if (sc) sc.scrollTop = keepTop;
    }

    function startCycle(mode, profiles) {
      if (busy || cur) { note('Już trwa aktualizacja – poczekaj, aż się skończy', 'warn'); return; }
      if (lockedByOther()) { note('Inna karta OLX właśnie pobiera', 'warn'); return; }
      set('olx_paused', false);
      note(mode === 'full' ? `Pełny skan uruchomiony ręcznie${profiles ? ': ' + profiles.map(p => NAMES[p]).join(', ') : ''}` : 'Aktualizacja uruchomiona ręcznie');
      cycle(mode, profiles || AUTO.profiles);
    }

    panel.addEventListener('click', e => {
      const t = e.target.closest('button'); if (!t) return;
      if (t.dataset.tab) { tab = t.dataset.tab; set('olx_menu_tab', tab); if (tab === 'baza' || tab === 'dzialy') refreshReceiver().then(render); return render(); }
      if (t.dataset.logf) { logFilter = t.dataset.logf; return render(); }
      const act = t.dataset.act, p = t.dataset.p;
      if (act === 'close') return gear.onclick();
      if (act === 'pause') {
        const v = !get('olx_paused', false); set('olx_paused', v);
        note(v ? 'Wstrzymano bota (z menu) – skan zatrzyma się po bieżącym zapytaniu, postęp zostaje' : 'Wznowiono bota (z menu)', 'warn');
        if (!v) setTimeout(tick, 500); else show('wstrzymany – wznowisz w menu ⚙');
      } else if (act === 'quick') startCycle('quick');
      else if (act === 'full') startCycle('full');
      else if (act === 'scan1' && p) startCycle('full', [p]);
      else if (act === 'dropcp' && p) {
        if (confirm(`Porzucić niedokończony skan działu ${NAMES[p]}? Następny skan zacznie się od zera.`)) { set(cpKey(p), null); note(`${NAMES[p]}: porzucono niedokończony skan`, 'warn'); }
      } else if (act === 'saveset' || act === 'resetset') {
        if (act === 'resetset') set('olx_settings', {});
        else {
          const v = {};
          panel.querySelectorAll('[data-set]').forEach(i => { v[i.dataset.set] = parseFloat(i.value); });
          v.profiles = [...panel.querySelectorAll('[data-prof]')].filter(i => i.checked).map(i => i.dataset.prof);
          set('olx_settings', v);
        }
        applySettings();
        note(`Ustawienia: szybka co ${AUTO.quickEveryMin} min, pełny co ${AUTO.fullEveryHours} h, przerwa ${CFG.delayMs[0] / 1000}–${CFG.delayMs[1] / 1000} s, działy: ${AUTO.profiles.map(x => NAMES[x]).join(', ')}`, 'good');
      } else if (act === 'clearlog') { if (confirm('Wyczyścić dziennik?')) set('olx_journal', []); }
      else if (act === 'unlock') { set('olx_lock', 0); note('Blokada kart zwolniona ręcznie', 'warn'); }
      else if (act === 'dl') {
        const txt = get('olx_journal', []).map(x => `${new Date(x.t).toISOString()} ${x.kind ? '[' + x.kind + '] ' : ''}${x.msg}`).join('\n');
        const a = document.createElement('a');
        a.href = URL.createObjectURL(new Blob([txt], { type: 'text/plain' }));
        a.download = `olx_bot_dziennik_${new Date().toISOString().slice(0, 16).replace(/[:T]/g, '-')}.txt`;
        document.body.appendChild(a); a.click(); a.remove();
      }
      render();
    });

    // ---------- wejście na ogłoszenie: od razu sprawdź, czy jeszcze jest (v2.3) ----------
    // Tylko oferty z bazy bota. JEDNO zapytanie o tę ofertę (to samo co przy sprawdzaniu aktualności) – zniknęła ->
    // bot oznacza ją jako nieaktywną (zdarzenie "zniknela", rejestr sprzedaży), zmiana ceny -> zdarzenie. Bez Discorda.
    async function visitCheck() {
      const m = location.pathname.match(/-ID([A-Za-z0-9]+)\.html/);
      if (!m || get('olx_paused', false)) return;
      const known = await rx('GET', '/oferta?token=' + encodeURIComponent(m[1]));
      if (!known || !known.id) return;
      const r = await checkOne(known.id);
      if (r.status === 'unknown') { if (r.stop) note(`Sprawdzenie ogłoszenia: OLX odmówił (${r.why})`, 'bad'); return; }
      const out = await rx('POST', '/odwiedzone', { results: [r] });
      if (out && out.zmiana) { note('Ogłoszenie: ' + out.zmiana, r.status === 'gone' ? 'warn' : 'good'); show('radar: ' + out.zmiana.slice(0, 90)); }
    }

    visitCheck();
    let lastPath = location.pathname;                       // OLX zmienia stronę bez przeładowania (klik w inne ogłoszenie)
    setInterval(() => { if (location.pathname !== lastPath) { lastPath = location.pathname; visitCheck(); } }, 2000);
    tick();
    setInterval(tick, 60e3);
  })();
}
