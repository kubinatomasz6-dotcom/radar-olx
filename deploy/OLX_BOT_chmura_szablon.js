// ==UserScript==
// @name         OLX Bot – automatyczne pobieranie ofert
// @namespace    olx-ssd-bot
// @version      3.37
// @description  Co godzinę pobiera nowe oferty z OLX (profile: dyski, karty, procesory, RAM, komputery, płyty główne) i wysyła je do Radaru OLX w chmurze (GitHub). Na stronach OLX pokazuje oceny Radaru (Zsynchronizowane, zysk, moduły na stronie ogłoszenia) i jednym przyciskiem synchronizuje oglądaną kategorię (do 25 stron).
// @match        https://www.olx.pl/*
// @noframes
// @run-at       document-idle
// @grant        GM_xmlhttpRequest
// @grant        GM_getValue
// @grant        GM_setValue
// @grant        GM_openInTab
// @grant        GM_registerMenuCommand
// @connect      api.github.com
// @connect      uploads.github.com
// @connect      objects.githubusercontent.com
// @connect      githubusercontent.com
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
  profiles: ['dyski', 'karty_graficzne', 'procesory', 'ram', 'komputery', 'plyty_glowne'],   // + 'laptopy' (~27 tys. ofert)
  quickEveryMin: 60,          // szybka aktualizacja (nowe ogłoszenia)
  fullEveryHours: 24,         // pełny skan raz na dobę (zniknięte oferty, zmiany cen)
  quickMaxPages: 8,           // „Tylko nowe” bez znanej daty ostatniego skanu: maks. stron na profil (8 × 40 = 320)
  newMaxPages: 25,            // „Tylko nowe” od ostatniego skanu zespołu: do 25 stron (1000 ofert = limit OLX)
  newMarginMin: 20,           // zapas przy dacie ostatniego skanu (przestawki w kolejności OLX, opóźnienie indeksu, zegar komputera)
  kontrolaH: 24,              // v3.30 kontrola zniknięć: „Tylko nowe” czyta listę dalej, aż obejmie oferty z ostatnich tylu godzin…
  kontrolaMaxPages: 12,       // …ale najwyżej tyle stron na wyszukiwanie (12 × 40 = 480 ofert; ~kilkanaście zapytań na godzinę)
  przerwaPoOdmowieMin: 30,    // OLX odmówił (403/429): żadnych zapytań przez tyle minut – nie dobijamy się co minutę
  ponowPelnyMin: 15,          // pełny skan przerwany błędem: następna próba najwcześniej po tylu minutach
  receiver: 'chmura (prywatne repo GitHub)',
};

// ---------------------------------------------------------------------------
//  3. PROFILE: każdy profil to lista wyszukiwań { kategoria, fraza? }.
// ---------------------------------------------------------------------------
const WERSJA = '3.37';

const PROFILE = {
  dyski: [
    { kategoria: 'dyski' },                          // cała kategoria Dyski
    { kategoria: 'podzespoly', fraza: 'ssd' },       // reszta podzespołów, tylko z "ssd"
  ],
  karty_graficzne: [{ kategoria: 'karty_graficzne' }],
  procesory: [{ kategoria: 'procesory' }],
  ram: [{ kategoria: 'ram' }],
  komputery: [{ kategoria: 'komputery_stacjonarne' }],
  plyty_glowne: [{ kategoria: 'plyty_glowne' }],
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
    const JOBS = opts.jobs || jobsFor(profil);         // v3.10: opts.jobs – wyszukiwanie z oglądanej strony
    const R = opts.resume || {};
    const S = {
      profil, mode, startedAt: R.startedAt || new Date().toISOString(), requests: 0, stopped: false, warnings: [],
      jobs: R.jobs && R.jobs.length === JOBS.length ? R.jobs
        : JOBS.map(j => ({ name: j.name, categoryId: j.categoryId, query: j.query, total: null, ranges: [], done: false })),
      kontrola: JOBS.map(() => null),                  // v3.30: {od, ids} na wyszukiwanie – co „Tylko nowe” przejrzało na liście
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
      u.searchParams.set('sort_by', job.sort || 'created_at:desc');
      for (const [k, v] of job.api || []) u.searchParams.append(k, v);   // filtry OLX z oglądanej listy (synchronizacja z wtyczki)
      if (from != null) u.searchParams.set('filter_float_price:from', from);
      if (to != null) u.searchParams.set('filter_float_price:to', to);
      if (from == null && job.from != null) u.searchParams.set('filter_float_price:from', job.from);   // filtr ceny ze strony
      if (to == null && job.to != null) u.searchParams.set('filter_float_price:to', job.to);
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

    // „Tylko nowe” (v3.5): od najnowszych, oferty DODANE albo ODŚWIEŻONE po ostatnim skanie działu w całym zespole
    // (opts.since, z małym zapasem). Uwaga (sprawdzone 30.11 na danych): lista OLX „od najnowszych” jest ułożona po
    // dacie ODŚWIEŻENIA (last_refresh_time), nie dodania – stare ogłoszenia po odświeżeniu wracają na górę, a wyróżnione
    // wiszą na każdej stronie. Dlatego: liczymy datę odświeżenia i kończymy dopiero na stronie, na której NIE MA ani
    // jednej świeżej oferty (v3.2–3.4 kończyło na pierwszej starszej i gubiło nowe oferty dalej na liście).
    async function runQuick(job, jl) {
      const since = opts.since ? new Date(opts.since).getTime() - AUTO.newMarginMin * 60e3 : 0;
      const maxPages = opts.maxPages || (since ? AUTO.newMaxPages : AUTO.quickMaxPages);
      const swiezosc = a => Math.max(Date.parse(a.last_refresh_time || a.lastRefreshTime || '') || 0,
                                     Date.parse(a.created_time || a.createdTime || '') || 0);
      // v3.30 kontrola zniknięć: czytamy dalej (do AUTO.kontrolaH wstecz, maks. AUTO.kontrolaMaxPages stron) i zapisujemy
      // id WSZYSTKICH ofert z przejrzanych stron. Chmura: aktywna oferta działu odświeżona w tym oknie, której tu nie ma
      // (dwa razy z rzędu) -> zniknęła z OLX. Dolna granica okna = mediana dat ostatniej strony (wyróżnione ze starą datą
      // wiszą na każdej stronie – mediana ich nie łapie).
      const kGranica = Date.now() - AUTO.kontrolaH * 3600e3;
      const kIds = new Set(), kPromo = new Set();
      let p = 0, granica = false, pobrane = 0, swieze = 0, kOd = null, koniecListy = false;
      for (; p < Math.max(maxPages, AUTO.kontrolaMaxPages); p++) {
        const page = await query(job, null, null, p * CFG.pageSize);
        if (p === 0) { jl.total = page.count; checkCategory(job, page); }
        const nowe = since ? page.ads.filter(a => !swiezosc(a) || swiezosc(a) >= since) : page.ads;
        if (!granica && p < maxPages) { nowe.forEach(ad => keep(job, ad)); swieze += nowe.length; }
        pobrane += page.ads.length;
        page.ads.forEach(a => { kIds.add(+a.id); if (a.promotion && a.promotion.top_ad) kPromo.add(+a.id); });
        const daty = page.ads.filter(a => !(a.promotion && a.promotion.top_ad)).map(swiezosc).filter(Boolean).sort((a, b) => a - b);
        if (daty.length) kOd = daty[Math.floor(daty.length / 2)];
        if (!page.ads.length || (page.ads.length < CFG.pageSize && !page.next)) { granica = true; koniecListy = true; p++; break; }
        if (since && !nowe.length) granica = true;                     // cała strona sprzed ostatniego skanu – nowe zebrane
        const nowePelne = since ? granica : p + 1 >= maxPages;
        if (nowePelne && ((kOd != null && kOd <= kGranica) || p + 1 >= AUTO.kontrolaMaxPages)) { p++; break; }
      }
      S.kontrola[JOBS.indexOf(job)] = koniecListy ? { od: null, ids: [...kIds], promo: [...kPromo] }
        : kOd ? { od: new Date(kOd).toISOString(), ids: [...kIds], promo: [...kPromo] } : null;   // brak dat – bez kontroli
      // pomiar (v3.6): ile stron, ile ofert, czy doszliśmy do granicy – idzie w paczce do chmury i do dziennika
      Object.assign(jl, { nowe: swieze, strony: p, pobrane, swieze, granica });
      log(`  ${profil}: ${p} str., ${pobrane} ofert na listach, ${swieze} świeżych${granica ? '' : ' · BEZ granicy'}`);
      if (since && !granica && p >= maxPages)
        S.warnings.push(`${job.name}: ponad ${maxPages * CFG.pageSize} nowych ofert od ostatniego skanu – zrób pełny skan, żeby dociągnąć resztę`);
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
      wersja: WERSJA, since: opts.since || null,
      profil, mode, startedAt: S.startedAt, finishedAt: new Date().toISOString(), requests: S.prevRequests + S.requests,
      complete: mode === 'full' && !S.stopped && S.jobs.every(j => j.done), error: S.error || null,
      warnings: S.warnings, jobs: S.jobs, nAds: S.base + S.ads.size,
      // kontrola zniknięć: tylko gdy przejrzano KAŻDE wyszukiwanie działu; okno = część wspólna (najpóźniejsze „od”)
      ...(mode === 'quick' && !S.stopped && S.kontrola.every(Boolean) ? { kontrola: {
        od: S.kontrola.map(k => k.od).reduce((a, b) => (a == null ? b : b == null ? a : (a > b ? a : b)), null),
        pelna_lista: S.kontrola.every(k => k.od == null), do: S.startedAt,
        ids: [...new Set(S.kontrola.flatMap(k => k.ids))], promo: [...new Set(S.kontrola.flatMap(k => k.promo))] } } : {}),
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
    const ALL_PROFILES = ['dyski', 'karty_graficzne', 'procesory', 'ram', 'komputery', 'plyty_glowne', 'laptopy'];
    const NAMES = { dyski: 'Dyski', karty_graficzne: 'Karty graficzne', procesory: 'Procesory', ram: 'RAM', komputery: 'Komputery', laptopy: 'Laptopy', plyty_glowne: 'Płyty główne', strona: 'Ta kategoria' };
    const PANEL_URL = '__PANEL_URL__';

    // ---------- ustawienia z menu (Ustaw.), zapisane w Tampermonkey ----------
    const DEFAULTS = { quickEveryMin: AUTO.quickEveryMin, fullEveryHours: AUTO.fullEveryHours,
                       delayMin: CFG.delayMs[0] / 1000, delayMax: CFG.delayMs[1] / 1000, profiles: [...AUTO.profiles] };
    function settings() { return { ...DEFAULTS, ...(get('olx_settings', {}) || {}) }; }
    function applySettings() {
      const zap = get('olx_settings', null);
      if (zap && Array.isArray(zap.profiles) && !zap.plyty336) {     // v3.36: dział Płyty główne dochodzi do automatu raz, potem decyduje użytkownik
        set('olx_settings', { ...zap, profiles: [...new Set([...zap.profiles, 'plyty_glowne'])], plyty336: true });
      }
      const s = settings();
      AUTO.quickEveryMin = Math.max(5, +s.quickEveryMin || DEFAULTS.quickEveryMin);   // „Tylko nowe”: od 5 min, do woli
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
    // v3.7: blokada pamięta też OSTATNI POSTĘP karty (zapytanie do OLX / wysłana paczka). Karta, której cykl się zawiesił,
    // dalej „pulsuje” – ale bez postępu od ZAWIS_MS jej blokada się nie liczy (v3.6 i starsze: wisiała w nieskończoność).
    const ZAWIS_MS = 10 * 60e3;
    let ostatniPostep = 0;
    const postep = () => { ostatniPostep = now(); };
    const lockedByOther = () => {
      const l = lockInfo();
      if (!l.t || now() - l.t >= LOCK_MS || l.tab === TAB_ID) return false;
      return !(l.postep && now() - l.postep > ZAWIS_MS);
    };
    const takeLock = () => set('olx_lock', { t: now(), tab: TAB_ID, postep: ostatniPostep || now(), co: cur ? `${cur.mode === 'quick' ? 'tylko nowe' : cur.mode === 'check' ? 'aktualność' : 'pełny skan'} · ${NAMES[cur.profil] || cur.profil}` : '' });
    const puls = () => { if (now() - ostatniPostep < ZAWIS_MS) takeLock(); };     // bez postępu nie odnawiamy
    const releaseLock = () => { if (lockInfo().tab === TAB_ID) set('olx_lock', 0); };
    // Kilka kart OLX może sprawdzić blokadę w tej samej sekundzie. Zapisz swoją, odczekaj 1,5–3,5 s,
    // sprawdź, czy nadal jest TWOJA – jeśli nie, ustąp.
    async function claimLock() {
      if (lockedByOther()) return false;
      postep(); takeLock();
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
        postep(); takeLock();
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
    // v3.7: ktoś kliknął „Tylko nowe” w innej karcie – pełny skan tu robi przerwę (prośba ważna 3 min)
    const prosbaSzybki = () => now() - (+get('olx_prosba_szybki', 0) || 0) < 3 * 60e3;
    // v3.29: „Synchronizuj tę kategorię” z wtyczki ma pierwszeństwo – trwający skan (w każdej karcie) robi przerwę
    // przy najbliższym zapytaniu (pełny zapisuje postęp i potem wznawia), synchronizacja rusza od razu (prośba ważna 2 min)
    const prosbaSync = () => now() - (+get('olx_prosba_sync', 0) || 0) < 2 * 60e3;
    const quickDue = () => now() - (Date.parse(get('olx_last_quick', '') || 0) || 0) >= AUTO.quickEveryMin * 60e3;
    async function fullScan(profil, onProgress, ustap) {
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
        // v3.6: pełny skan ustępuje „Tylko nowe” – gdy minął ich czas, zapisuje postęp i oddaje kolejkę; dokończy potem
        shouldStop: () => get('olx_paused', false) || ((prosbaSync() || quickDue() || prosbaSzybki()) && (ustap.teraz = true)),
        onProgress,
        flush: async ads => { postep(); takeLock(); return post('/scan-chunk', { scan_id: cp.scanId, profil, ads }, 3 * 60e3); },
        onCheckpoint: st => { cp = { ...cp, ...st }; set(cpKey(profil), cp); },
      });
      if (!out.complete) return { out, res: { error: out.error || 'przerwano', resumable: true } };
      // pokrycie: komplet widział wszystkie oferty z chwili STARTU skanu (nowsze mogły się prześlizgnąć w trakcie)
      out.pokrycie = { od: null, do: out.startedAt };
      const res = await finishScan(cp, { ...out, ads: [] });
      if (!res.error) set(cpKey(profil), null);
      return { out, res };
    }

    // ---------- jeden cykl: kilka działów po kolei ----------
    // „Od kiedy” dla „Tylko nowe” (v3.6) = POKRYCIE: chwila, do której mamy pewność, że widzieliśmy wszystkie oferty działu.
    // Przesuwa się TYLKO po udanym skanie: „Tylko nowe” doszło do granicy na każdej liście (od = poprzednie pokrycie,
    // do = START tego skanu) albo pełny skan skończył się kompletem (do = START pełnego skanu). Błąd, limit stron,
    // przerwany skan – pokrycie stoi i następny skan pobierze ten kawałek jeszcze raz (v3.5 przesuwało datę mimo to).
    // Zespół: chmura podaje najnowsze pokrycie z paczek wszystkich osób (stan.json → ostatnia).
    let pokolenie = 0;                      // v3.7: zawieszony cykl porzucony przez strażnika nie psuje stanu, gdy kiedyś „ożyje”
    async function cycle(mode, profiles = AUTO.profiles) {
      busy = true;
      if (!(await claimLock())) { busy = false; show('inna karta OLX właśnie pobiera...'); return; }
      const moje = ++pokolenie;
      if (mode === 'quick') set('olx_prosba_szybki', 0);
      const beat = setInterval(puls, 30e3);
      const summary = [];
      let przerwanySzybki = false;
      try {
        let team = {};
        try { team = (await refreshReceiver()).ostatnia || {}; } catch (e) { team = {}; }
        const sinceOf = p => {
          const t = Math.max(Date.parse(team[p] || '') || 0, Date.parse((profState()[p] || {}).pokrycie || '') || 0);
          return t ? new Date(t).toISOString() : null;
        };
        note(`${mode === 'quick' ? 'Tylko nowe' : 'Pełny skan'}: ${profiles.map(p => NAMES[p] || p).join(', ')}`);
        for (let i = 0; i < profiles.length; i++) {
          const profil = profiles[i];
          if (get('olx_paused', false)) { summary.push('wstrzymano'); break; }
          const cp = mode === 'full' ? checkpoint(profil) : null;
          cur = { profil, mode, ads: cp ? cp.sent : 0, requests: cp ? cp.requests : 0, total: null, startedAt: now(),
                  lastAt: now(), range: null, resumed: !!cp, reqStart: cp ? cp.requests : 0,
                  queue: profiles.slice(i + 1).map(p => NAMES[p] || p).join(', ') };
          show(`${mode === 'quick' ? 'tylko nowe' : 'pełny skan'}: ${NAMES[profil] || profil}...`);
          const onProgress = s => {
            postep(); takeLock();
            cur.total = (s.jobs || []).reduce((a, j) => a + (j.total || 0), 0) || null;
            // po wznowieniu część ofert jest liczona podwójnie (zapisane + pobrane ponownie) – nie więcej niż całość
            cur.ads = Math.min((s.base || 0) + s.ads.size, cur.total || Infinity); cur.requests = (s.prevRequests || 0) + s.requests;
            cur.lastAt = s.lastAt || now(); cur.range = s.lastRange;
            show(`${NAMES[profil] || profil}: ${cur.ads} ofert, ${cur.requests} zapytań`);
          };
          const ustap = { teraz: false };
          let out, res;
          if (mode === 'full') ({ out, res } = await fullScan(profil, onProgress, ustap));
          else {
            const since = sinceOf(profil);
            note(`${NAMES[profil] || profil}: ` + (since ? `tylko nowe od ${new Date(since).toLocaleString('pl-PL')}`
                                                        : `brak daty ostatniego skanu – biorę ${AUTO.quickMaxPages} najnowszych stron`));
            out = await OLX.run(profil, mode, { since, shouldStop: () => get('olx_paused', false) || (prosbaSync() && (ustap.teraz = true)), onProgress });
            if (!out.error && since && out.jobs.every(j => j.granica)) out.pokrycie = { od: since, do: out.startedAt };
            res = out.error && out.nAds === 0 ? { error: out.error } : await send(out);
          }
          (out.warnings || []).forEach(w => note(w, 'warn'));
          if (res.ofert_w_pliku != null) out.nAds = res.ofert_w_pliku;      // dokładna liczba bez duplikatów (z odbiornika)
          if (res.error) {
            const hard = /HTTP 403|HTTP 429|filtr/.test(res.error);
            const stop = /^STOP$/.test(res.error);
            if (stop && ustap.teraz) {
              const naCo = prosbaSync() ? 'synchronizację listy z wtyczki' : '„Tylko nowe”';
              if (mode === 'quick') przerwanySzybki = true;
              summary.push(`${profil}: przerwa na ${naCo}`);
              note(`${NAMES[profil] || profil}: ${mode === 'full' ? 'pełny skan' : 'tylko nowe'} – przerwa na ${naCo}, dokończę potem`);
              break;
            }
            summary.push(`${profil}: ${stop ? 'wstrzymano' : res.error}`);
            if (!stop) {
              setProf(profil, { error: res.error + (res.resumable ? ' – wznowię od tego miejsca' : ''), at: new Date(now()).toISOString() });
              note(`${NAMES[profil] || profil}: ${res.error}` + (res.resumable ? ` · zapisane ${out.nAds} ofert, następna próba wznowi skan` : ''), 'bad');
              if (hard) {
                set('olx_przerwa_do', now() + AUTO.przerwaPoOdmowieMin * 60e3);
                note(`OLX odmówił – żadnych zapytań przez ${AUTO.przerwaPoOdmowieMin} min`, 'bad');
              } else if (mode === 'full') set('olx_full_retry_' + profil, now() + AUTO.ponowPelnyMin * 60e3);
              rx('POST', '/zdarzenie', { poziom: hard ? '🛑' : '⚠️',
                                         tekst: `Skrypt OLX: ${NAMES[profil] || profil} – ${res.error}` + (hard ? ' · aktualizacje wstrzymane do następnej próby' : res.resumable ? ' · skan zostanie wznowiony' : '') });
            }
            if (hard || stop) break;
            continue;
          }
          // chmura nie liczy nowych od ręki (przelicza automat za kilka minut) – pokazujemy, ile wysłano
          const wynik = res.nowe != null ? `+${res.nowe} nowych, −${res.zniknely} znikło, ↓${res.obnizki} taniej`
                                         : `wysłano ${out.nAds} ofert`;
          summary.push(`${profil}: ${wynik}`);
          if (mode === 'quick') pushHist(profil, res.nowe ?? out.nAds ?? 0);
          const iso = new Date(now()).toISOString();
          const ps = profState()[profil] || {};
          const pokr = out.pokrycie && (Date.parse(out.pokrycie.do) > (Date.parse(ps.pokrycie || '') || 0)) ? { pokrycie: out.pokrycie.do } : {};
          setProf(profil, { error: null, result: wynik, nAds: out.nAds, ...(mode === 'full' && out.complete ? { lastFull: iso } : {}), lastQuick: iso, ...pokr });
          note(`${NAMES[profil] || profil}: ${wynik}` + (mode === 'full' ? (out.complete ? ' · komplet' : ' · NIEPEŁNY')
               : out.pokrycie ? '' : ' · bez granicy – ten kawałek pobiorę jeszcze raz'), out.complete || out.pokrycie ? 'good' : 'warn');
          if (mode === 'full' && out.complete) { set('olx_last_full_' + profil, iso); lastFullCache[profil] = now(); set('olx_full_retry_' + profil, 0); }
        }
      } catch (e) {
        note(`Błąd bota: ${e && e.message || e} – spróbuję w następnym cyklu`, 'bad');   // nigdy nie zostawiaj bota „zajętego”
      } finally {
        clearInterval(beat);
        if (moje === pokolenie) {
          cur = null;
          if (mode === 'quick' && !przerwanySzybki) set('olx_last_quick', new Date(now()).toISOString());   // przerwane – powtórzy zaraz po synchronizacji
          releaseLock();
          busy = false;
        }
      }
      if (moje !== pokolenie) return;
      set('olx_last_summary', summary.join(' | '));
      OLX.log('Aktualizacja:', summary.join(' | '));
      refreshReceiver().then(render);
    }

    // ---------- v3.10: „Synchronizuj tę kategorię” – oglądana lista OLX (kategoria, fraza, cena), wszystkie strony ----------
    // Te same zapytania co „Tylko nowe” (lista OLX, przerwa 1,5–3 s), do 25 stron (1000 ofert = tyle, ile pokazuje OLX).
    // Oferty z naszych działów idą do chmury jak „Tylko nowe” (bez znikania – to nie jest pełny skan); reszta pominięta.
    const SLUG_KAT = { 'podzespoly-i-czesci': 1845, 'dyski': 2182, 'karty-graficzne': 2184, 'napedy': 2185, 'obudowy': 2186,
                       'pamieci-ram': 2187, 'plyty-glowne': 2188, 'procesory': 2189, 'zasilacze': 2190, 'pozostale': 2191,
                       'chlodzenie-do-komputerow': 3096, 'komputery-stacjonarne': 1197, 'laptopy': 1199 };
    const KAT_DZIAL = { 2182: 'dyski', 2184: 'karty_graficzne', 2189: 'procesory', 2187: 'ram', 1197: 'komputery', 1199: 'laptopy', 2188: 'plyty_glowne' };
    (PODKATEGORIE[1199] || []).forEach(k => { KAT_DZIAL[k] = 'laptopy'; });
    function kategoriaStrony() {
      if (/\/d\/oferta\//.test(location.pathname)) return null;
      const seg = location.pathname.split('/').filter(Boolean);
      const slug = [...seg].reverse().find(x => SLUG_KAT[x]);
      if (!slug) return null;
      const q = seg.find(x => x.startsWith('q-'));
      const lok = seg.slice(seg.lastIndexOf(slug) + 1).find(x => !x.startsWith('q-')) || null;   // np. /warszawa/ – filtr lokalizacji OLX
      const sp = new URLSearchParams(location.search);
      const num = k => { const v = parseFloat(sp.get(k)); return isFinite(v) ? v : null; };
      const id = SLUG_KAT[slug];
      const nazwa = (Object.values(KATEGORIE).find(k => k.id === id) || {}).nazwa || slug;
      const query = q ? decodeURIComponent(q.slice(2)).replace(/-/g, ' ') : null;
      const from = num('search[filter_float_price:from]'), to = num('search[filter_float_price:to]');
      // pozostałe filtry OLX (przesyłka, stan, sortowanie, lokalizacja…) – osobny klucz: każda lista ma swój skan 25 stron
      const filtry = [...sp].filter(([k]) => k !== 'page' && !/filter_float_price/.test(k)).map(x => x.join('=')).sort().join('&');
      const keyBase = `strona:${id}:${query || ''}:${from ?? ''}:${to ?? ''}`;
      return { name: nazwa + (query ? `, fraza "${query}"` : '') + (from != null || to != null ? `, ${from ?? 0}–${to ?? '∞'} zł` : ''),
               key: lok || filtry ? `${keyBase}|${lok || ''}|${filtry}` : keyBase, keyBase, categoryId: id, query, from, to, lok,
               allowedCats: [id, ...(PODKATEGORIE[id] || [])] };
    }
    let syncStan = null;                                   // { strona, ofert, z, koniec, wynik } – do paska na stronie
    async function syncStrona(opc) {                     // opc (z wtyczki): { api: [[k, v]], sort } – te same filtry co lista OLX
      const job = kategoriaStrony();
      if (job && opc && opc.api) { job.api = opc.api; job.sort = opc.sort || null; }
      if (!job) { note('Synchronizacja: ta strona nie jest listą kategorii, którą śledzi Radar', 'warn'); return 'to nie jest lista kategorii Radaru'; }
      if (busy || cur) { set('olx_prosba_sync', now()); return 'czeka'; }     // trwający skan zaraz ustąpi (prosbaSync)
      if (now() < (+get('olx_przerwa_do', 0) || 0)) { note('Synchronizacja: przerwa po odmowie OLX – spróbuj później', 'warn'); return 'przerwa po odmowie OLX – spróbuj później'; }
      busy = true;
      if (!(await claimLock())) { busy = false; set('olx_prosba_sync', now()); return 'czeka'; }   // skan w innej karcie – też ustąpi
      set('olx_prosba_sync', 0);
      note(`Synchronizacja listy ma pierwszeństwo – długie skany poczekają do końca`);
      const beat = setInterval(puls, 30e3);
      syncStan = { nazwa: job.name, klucz: job.key, start: now(), faza: 'pobieram', strona: 0, ofert: 0, z: 25, koniec: false, wynik: '', wyslane: 0, nowe: 0, blad: '' };
      cur = { profil: 'strona', mode: 'quick', ads: 0, requests: 0, total: null, startedAt: now(), lastAt: now(), queue: '' };
      note(`Synchronizacja kategorii z tej strony: ${job.name} (do 25 stron)`);
      try {
        const out = await OLX.run('strona', 'quick', { jobs: [job], maxPages: 25, shouldStop: () => get('olx_paused', false) || (syncStan && syncStan.stop),
          onProgress: st => { postep(); takeLock(); cur.ads = st.ads.size; cur.requests = st.requests;
            cur.total = Math.min(1000, (st.jobs[0] && st.jobs[0].total) || 1000);
            syncStan.ofert = st.ads.size; syncStan.strona = st.requests; syncStan.z = Math.max(1, Math.ceil(cur.total / CFG.pageSize));
            show(`synchronizacja: strona ${syncStan.strona}/${syncStan.z} · ${syncStan.ofert} ofert`); } });
        syncStan.faza = 'wysylam';
        const grupy = {};
        for (const ad of out.ads) {
          const d = KAT_DZIAL[ad.category && ad.category.id] || (job.categoryId === 1845 && /\bssd\b/i.test(ad.title || '') ? 'dyski' : null);
          if (d) (grupy[d] = grupy[d] || []).push(ad);
        }
        const znane = id => typeof RD !== 'undefined' && RD && RD.o && RD.o[String(id)];
        let wyslane = 0, nowe = 0, bledy = [], oferty = [];
        for (const [d, ads] of Object.entries(grupy)) {
          const r = await send({ ...out, profil: d, mode: 'quick', since: null, ads, nAds: ads.length, zrodlo_strony: job.name, jobs: out.jobs });
          if (r && r.error) bledy.push(`${NAMES[d]}: ${r.error}`); else { wyslane += ads.length; nowe += ads.filter(a => !znane(a.id)).length; ads.forEach(a => oferty.push([String(a.id), a.url || ''])); }
        }
        const wGrupach = new Set(Object.values(grupy).flat().map(a => a.id));
        const poza = out.ads.filter(a => !wGrupach.has(a.id)).map(a => [String(a.id), a.url || '']);   // działy, których nie śledzimy
        syncStan.poza = poza;
        const pominiete = poza.length;
        syncStan.skan = out.ads.map(a => String(a.id));   // cała lista w kolejności OLX (do „Pokaż tylko opłacalne”)
        Object.assign(syncStan, { wyslane, nowe, oferty, przerwano: !!syncStan.stop, blad: out.error && !out.ads.length ? out.error : bledy.join('; ') });
        syncStan.wynik = out.error && !out.ads.length ? `błąd: ${out.error}` :
          `wysłano ${wyslane} ofert (${nowe} spoza Radaru)` + (pominiete ? ` · ${pominiete} z działów, których nie śledzimy` : '') + (bledy.length ? ` · ${bledy.join('; ')}` : '');
        note(`Synchronizacja ${job.name}: ${syncStan.wynik}${out.error ? ` · przerwano: ${out.error}` : ''}`, bledy.length || out.error ? 'warn' : 'good');
        if (/HTTP 403|HTTP 429/.test(out.error || '')) set('olx_przerwa_do', now() + AUTO.przerwaPoOdmowieMin * 60e3);
        if (wyslane) setTimeout(() => set('rn_oceny_spr', 0), 4 * 60e3);   // chmura przelicza ~3–5 min – potem nowe oceny
      } catch (e) {
        syncStan.blad = String(e && e.message || e); syncStan.wynik = `błąd: ${syncStan.blad}`;
        note(`Synchronizacja: ${syncStan.wynik}`, 'bad');
      } finally {
        clearInterval(beat);
        cur = null; busy = false; syncStan.koniec = true; syncStan.koniecAt = now();
        releaseLock();
        show(`synchronizacja: ${syncStan.wynik}`);
      }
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
      const beat = setInterval(puls, 30e3);
      const total = q.w_kolejce;
      let done = 0, gone = 0, stopped = false, batch = q;
      note(`Sprawdzenie aktualności: ${total} ogłoszeń (${batch.source || 'panel'})`);
      cur = { profil: 'aktualnosc', mode: 'check', ads: 0, requests: 0, total, startedAt: now(), lastAt: now(), queue: '', reqStart: 0 };
      while (batch && batch.ids && batch.ids.length && !stopped) {
        let results = [];
        for (const id of batch.ids) {
          if (get('olx_paused', false) || prosbaSync()) { stopped = true; break; }
          const r = await checkOne(id);
          await OLX.pause();
          done++; if (r.status === 'gone') gone++;
          cur.ads = done; cur.requests = done; cur.lastAt = now(); postep();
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
    // v3.6: „Tylko nowe” mają pierwszeństwo – pełny skan nie może ich zablokować (ustępuje i wznawia się potem).
    // Odmowa OLX (403/429) = przerwa na AUTO.przerwaPoOdmowieMin; pełny skan z błędem – ponowienie po AUTO.ponowPelnyMin.
    async function tick() {
      if (busy && cur && ostatniPostep && now() - ostatniPostep > 2 * ZAWIS_MS) {
        // strażnik: cykl stoi bez postępu ponad 20 min (zawieszone zapytanie / wysyłka) – porzuć go i działaj dalej
        note(`Bot stał bez postępu ${Math.round((now() - ostatniPostep) / 60e3)} min (${cur.mode} · ${NAMES[cur.profil] || cur.profil}) – restart cyklu`, 'bad');
        pokolenie++; cur = null; busy = false; releaseLock();
      }
      if (busy) return;
      if (get('olx_paused', false)) { show('wstrzymany – wznowisz w menu'); return; }
      if (prosbaSync()) { show('przerwa – najpierw synchronizacja listy z wtyczki'); return; }
      const przerwa = +get('olx_przerwa_do', 0) || 0;
      if (now() < przerwa) { show(`OLX odmówił – przerwa do ${new Date(przerwa).toLocaleTimeString('pl-PL', { hour: '2-digit', minute: '2-digit' })}`); return; }
      busy = true;                          // na czas pytania odbiornika o stan
      if (lockedByOther()) {
        const left = Math.max(1, Math.ceil((LOCK_MS - (now() - lockInfo().t)) / 60e3));
        busy = false; show(`inna karta OLX właśnie pobiera (sprawdzę znów za ≤${left} min)`); return;
      }
      const lastQ = Date.parse(get('olx_last_quick', '') || 0) || 0;
      let lastF;
      try { lastF = await lastFullByProfile(); } finally { busy = false; }
      if (now() - lastQ >= AUTO.quickEveryMin * 60e3) return cycle('quick');
      // potem przerwane pełne skany, potem działy, którym minął czas pełnego skanu
      const odlozony = p => now() < (+get('olx_full_retry_' + p, 0) || 0);
      const resumable = AUTO.profiles.filter(p => checkpoint(p) && !odlozony(p));
      const due = AUTO.profiles.filter(p => !checkpoint(p) && !odlozony(p) && now() - lastF[p] >= AUTO.fullEveryHours * 3600e3);
      if ((resumable.length || due.length) && !prosbaSzybki()) return cycle('full', [...resumable, ...due]);
      if (await checkCycle()) return;          // kolejka "sprawdź aktualność" z panelu / obserwowane
      const mins = Math.max(0, Math.round((lastQ + AUTO.quickEveryMin * 60e3 - now()) / 60e3));
      show(`następna aktualizacja za ${mins} min · ${get('olx_last_summary', '')}`);
    }

    // =========================================================================
    //  MENU (v3.8, paleta OLX od v3.9): wspólny panel wtyczek Radaru (deploy/radar_menu.js – ten sam w bocie OLX i we wtyczce Vinted),
    //  wysuwany z lewej. Tu tylko treść zakładek i akcje bota OLX.
    // =========================================================================
    const RADAR_MOTYW = 'olx';                         // v3.9: cała wtyczka w palecie OLX
/*__RADAR_MENU__*/
/*__RADAR_NAKLADKA__*/

    let badgeText = '', logFilter = 'all';
    const show = t => { badgeText = t; paintBar(); };

    function statusLine() {
      const paused = get('olx_paused', false);
      if (paused) return { dot: C.muted, text: 'Wstrzymany', sub: 'nic nie pobiera – wznowisz w menu' };
      if (cur && now() - (cur.lastAt || now()) > 90e3) return { dot: C.bad, text: 'Brak odpowiedzi OLX – ponawiam', sub: 'zapytanie zostanie powtórzone' };
      if (cur) return { dot: C.acc, text: cur.mode === 'check' ? 'Sprawdza aktualność ogłoszeń' : `${cur.mode === 'quick' ? 'Szybka aktualizacja' : 'Pełny skan'} · ${NAMES[cur.profil] || cur.profil}` };
      if (lockedByOther()) { const l = lockInfo(); return { dot: C.acc, text: 'Pobiera inna karta OLX', sub: l.co ? `${l.co} · ta karta czeka` : 'ta karta czeka' }; }
      if (receiver.ok === false) return { dot: C.bad, text: 'Brak połączenia z chmurą', sub: 'sprawdź internet – ponawiam' };
      return { dot: C.good, text: 'Czeka na następną aktualizację' };
    }

    function progress() {
      if (!cur || !cur.total) return null;
      return Math.min(100, Math.round(cur.ads / cur.total * 100));
    }

    function tabStan() {
      const paused = get('olx_paused', false);
      const lastQ = Date.parse(get('olx_last_quick', '') || 0) || 0;
      let b = '';
      if (cur) {
        const pct = progress();
        const mins = (now() - cur.startedAt) / 60e3;
        const rate = mins > 0.5 ? (cur.requests - (cur.reqStart || 0)) / mins : null;          // zapytań / min w tej sesji
        const left = cur.total && rate ? Math.max(0, (cur.total - cur.ads) / CFG.pageSize) / rate * 60e3 : null;
        const stale = now() - (cur.lastAt || now());
        const kind = cur.mode === 'check' ? 'Sprawdzanie aktualności' : cur.mode === 'quick' ? 'Szybka aktualizacja' : 'Pełny skan';
        b += `<div style="background:${C.chip};border-radius:18px;padding:18px;display:flex;flex-direction:column;gap:14px">` +
          `<div style="display:flex;align-items:center;justify-content:space-between">${sec('Teraz')}` +
          (cur.resumed ? `<span style="font-size:11.5px;font-weight:600;color:${C.good};border:1px solid ${C.goodLine};border-radius:99px;padding:2px 9px">wznowiony</span>` : '') + `</div>` +
          `<div><div style="font-size:14px;color:${C.soft}">${esc(kind)}${cur.profil ? `: <b style="color:${C.text}">${esc(NAMES[cur.profil] || cur.profil)}</b>` : ''}</div>` +
          `<div style="display:flex;align-items:baseline;gap:8px;margin-top:4px"><span style="font:700 40px/1 ${HEAD};letter-spacing:-.02em">${nf(cur.ads)}</span>` +
          (cur.total ? `<span style="font:14px ${MONO};color:${C.muted}">/ ${nf(cur.total)} ofert</span>` : `<span style="font:14px ${MONO};color:${C.muted}">${cur.mode === 'check' ? 'sprawdzonych' : 'ofert'}</span>`) +
          (pct != null ? `<span style="margin-left:auto;font:700 20px ${HEAD};color:${C.acc}">${pct}%</span>` : '') + `</div></div>` +
          (pct != null ? `<div role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100" style="height:8px;border-radius:99px;background:${C.line};overflow:hidden"><div style="height:8px;width:${pct}%;background:${C.acc};border-radius:99px;transition:width .4s"></div></div>` : '') +
          `<div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px">` +
          stat('tempo', rate ? `${rate.toFixed(0)}/min` : '…') + stat('do końca', left != null ? `~${dur(left)}` : '…') + stat('zapytań', nf(cur.requests)) + `</div>` +
          `<div style="font:12px ${MONO};color:${C.muted}">od ${hhmm(cur.startedAt)}` + (cur.range ? ` · przedział ${esc(cur.range)}` : '') + (cur.queue ? ` · potem: ${esc(cur.queue)}` : '') + `</div>` +
          `<div style="font-size:12px;color:${stale > 90e3 ? C.bad : C.muted}">ostatnia odpowiedź OLX: ${ago(cur.lastAt || now())}` +
          (stale > 90e3 ? ' – zapytanie zostanie przerwane i ponowione (limit 30 s)' : '') + `</div>` +
          (cur.mode === 'full' ? `<div style="display:flex;gap:8px;align-items:flex-start;font-size:12.5px;color:${C.muted};line-height:1.45">${ic('save', 16, 1.8)}Postęp zapisuje się w chmurze na bieżąco – po zamknięciu karty skan ruszy od tego miejsca.</div>` : '') +
          `</div>`;
      } else {
        const st = statusLine();
        b += `<div style="background:${C.chip};border-radius:18px;padding:18px;display:flex;flex-direction:column;gap:8px">${sec('Teraz')}` +
          `<div style="display:flex;align-items:center;gap:10px"><span style="width:10px;height:10px;border-radius:50%;background:${st.dot};box-shadow:0 0 0 4px ${st.dot}2e;flex:none"></span>` +
          `<div style="font:700 18px ${HEAD}">${esc(paused ? 'Wstrzymany – nic nie pobiera' : lockedByOther() ? 'Pobiera inna karta OLX' : st.text)}</div></div>` +
          `<div style="font-size:12.5px;color:${C.muted}">${esc(badgeText)}</div></div>`;
      }
      const resum = ALL_PROFILES.filter(p => checkpoint(p));
      if (resum.length && !(cur && resum.length === 1 && resum[0] === cur.profil)) {
        b += card(`<div style="font-weight:600;color:${C.warnTxt}">Niedokończone skany</div>` +
          resum.map(p => { const c = checkpoint(p); return `<div style="font-size:12px;color:${C.muted}">${NAMES[p]}: ${nf(c.sent)} ofert zapisanych · od ${dayTime(c.created)} – bot dokończy je sam</div>`; }).join(''));
      }
      if (!timerWorkerOk() && document.hidden && cur) {
        b += card(`<div style="font-size:12px;color:${C.warnTxt}">Karta jest w tle, a przeglądarka nie pozwoliła na liczniki w osobnym wątku – pobieranie może zwolnić. Zostaw tę kartę widoczną.</div>`);
      }
      b += `<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px">` +
        card(`<div style="font-size:12px;color:${C.muted}">Tylko nowe</div><div style="font:700 18px ${HEAD};margin-top:4px">${paused ? 'wstrzymana' : inMin(lastQ + AUTO.quickEveryMin * 60e3)}</div>` +
             `<div style="font-size:12px;color:${C.muted};margin-top:2px">co ${AUTO.quickEveryMin} min · ostatnia ${dayTime(lastQ)}</div>`) +
        card(`<div style="font-size:12px;color:${C.muted}">Pełny skan</div><div style="font:700 18px ${HEAD};margin-top:4px">co ${AUTO.fullEveryHours} h</div>` +
             `<div style="font-size:12px;color:${C.muted};margin-top:2px">zespół dzieli się działami</div>`) + `</div>`;
      const last = [...get('olx_journal', [])].reverse().slice(0, 4);
      if (last.length) b += `<div>${sec('Ostatnie zdarzenia')}` + last.map((e, i) => `<div style="display:flex;gap:12px;padding:7px 0;${i < last.length - 1 ? `border-bottom:1px solid ${C.line2};` : ''}font-size:12.5px">` +
        `<span style="font-family:${MONO};color:${C.muted};flex:none">${dayTime(e.t)}</span><span style="width:6px;height:6px;border-radius:50%;background:${evDot(e.kind)};flex:none;margin-top:7px"></span>` +
        `<span style="word-break:break-word">${esc(e.msg)}</span></div>`).join('') + `</div>`;
      return b;
    }

    function tabDzialy() {
      const ps = profState(), hist = get('olx_hist', {}), baza = receiver.baza || {};
      let b = '';
      const lfOf = p => lastFullCache[p] || Date.parse((ps[p] || {}).lastFull || '') || 0;
      const stary = AUTO.profiles.filter(p => !(cur && cur.profil === p) && lfOf(p) && now() - lfOf(p) > 24 * 3600e3)
                                 .sort((a, c) => lfOf(a) - lfOf(c));
      if (stary.length) {
        const p = stary[0];
        b += `<div style="display:flex;gap:10px;align-items:center;background:${C.warnBg};border:1px solid ${C.warnLine};border-radius:16px;padding:12px 14px">` +
          `<span style="color:${C.warnTxt};display:flex">${ic('clock', 20, 2)}</span>` +
          `<div style="flex:1;font-size:13px;line-height:1.4"><b>${esc(NAMES[p])}</b> ma${stary.length > 1 ? ` (i ${stary.length - 1} inne)` : ''} dane sprzed ${age(lfOf(p))}.<br><span style="color:${C.soft}">Zrób pełny skan tego działu.</span></div>` +
          smallBtn('scan1', 'Skanuj teraz', `data-p="${p}"`, 'warn') + `</div>`;
      } else {
        b += `<div style="font-size:12px;color:${C.muted}">Działy włączasz w zakładce Ustawienia. „Skanuj” robi pełny skan tylko tego działu.</div>`;
      }
      for (const p of ALL_PROFILES) {
        const on = AUTO.profiles.includes(p);
        const s = ps[p] || {};
        const lf = lfOf(p);
        const working = cur && cur.profil === p;
        const cp = checkpoint(p);
        const old = lf && now() - lf > 24 * 3600e3;
        const dot = !on ? C.line : working ? C.acc : s.error ? C.bad : cp || old ? C.warn : lf ? C.good : C.muted;
        const bz = baza[p] || {};
        const when = !on ? 'wyłączony' : working ? 'skanuje teraz' : `pełny ${dayTime(lf)}` +
                     (cp ? ` · przerwany (${nf(cp.sent)} zapisanych)` : old ? ` · dane sprzed ${age(lf)}` : lf ? ` · następny ${inMin(lf + AUTO.fullEveryHours * 3600e3)}` : ' · czeka na pierwszy pełny skan');
        b += `<div style="display:flex;flex-direction:column;gap:10px;padding:12px 14px;border:1px solid ${C.line};border-radius:16px;opacity:${on ? 1 : .5}">` +
          `<div style="display:flex;align-items:center;gap:12px"><span style="width:10px;height:10px;border-radius:50%;background:${dot};flex:none"></span>` +
          `<div style="flex:1;min-width:0"><div style="font-weight:600;font-size:14.5px">${esc(NAMES[p])}</div><div style="font-size:12px;color:${C.muted};margin-top:1px">${esc(when)}</div></div>` +
          spark(hist[p]) + `</div>` +
          `<div style="display:flex;align-items:center;gap:14px;flex-wrap:wrap">` +
          `<span style="font:12px ${MONO};color:${C.muted}">w bazie <b style="color:${C.text}">${nf(bz.aktywne)}</b></span>` +
          `<span style="font:12px ${MONO};color:${C.muted}">nowe 24 h <b style="color:${C.good}">${bz.nowe_24h != null ? '+' + nf(bz.nowe_24h) : '–'}</b></span>` +
          `<span style="flex:1"></span>` +
          (on && !working ? smallBtn('scan1', 'Skanuj', `data-p="${p}"`) : '') +
          (cp && !working ? smallBtn('dropcp', 'Od nowa', `data-p="${p}"`, 'danger') : '') + `</div>` +
          (s.result ? `<div style="font-size:11.5px;color:${C.muted}">ostatnio: ${esc(s.result)}</div>` : '') +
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
        statOut('ofert w bazie', nf(tot.a)) + statOut('nowe w 24 h', '+' + nf(tot.n), C.good) + `</div>`;
      b += `<a href="${PANEL_URL}" target="_blank" rel="noopener" style="display:flex;align-items:center;justify-content:center;gap:8px;min-height:46px;border-radius:14px;background:${C.acc};color:${C.ink};font-weight:700;font-size:14px;text-decoration:none">Otwórz panel Radar OLX ${ic('ext', 16, 2.2)}</a>`;
      b += sec('Połączenia');
      b += row(r.ok ? C.good : r.ok === false ? C.bad : C.muted, 'Chmura (baza zespołu)',
        r.ok ? `połączona · stan sprawdzony ${hhmm(r.at)}` : r.ok === false ? 'brak połączenia – sprawdź internet albo klucz w skrypcie' : 'sprawdzam…');
      const lastErr = [...get('olx_journal', [])].reverse().find(e => /Błąd HTTP|403|brak odpowiedzi OLX/.test(e.msg));
      b += row(lastErr && now() - lastErr.t < 3600e3 ? C.warn : C.good, 'OLX', lastErr ? `ostatni błąd ${dayTime(lastErr.t)}: ${esc(lastErr.msg)}` : 'odpowiada, bez błędów');
      b += row(timerWorkerOk() ? C.good : C.warn, 'Praca w tle', timerWorkerOk() ? 'karta może być w tle' : 'trzymaj kartę OLX na wierzchu');
      const pel = r.pelne || {};
      const ost = Object.entries(pel).sort((a, c) => Date.parse(c[1]) - Date.parse(a[1]))[0];
      if (ost) b += card(`<div style="font-size:12px;color:${C.muted}">Ostatni pełny skan w zespole</div><div style="font-weight:600;margin-top:2px">${esc(NAMES[ost[0]] || ost[0])} · ${dayTime(Date.parse(ost[1]))}</div>`);
      return b;
    }

    function tabUst() {
      const s = settings();
      const inp = (id, val, min, step, suffix) => `<label style="display:flex;align-items:center;gap:8px;justify-content:space-between;padding:10px 0;border-bottom:1px solid ${C.line2}">` +
        `<span>${suffix[0]}</span><span style="display:flex;align-items:center;gap:6px"><input data-set="${id}" type="number" min="${min}" step="${step}" value="${val}" ` +
        `style="width:84px;min-height:36px;box-sizing:border-box;border-radius:10px;border:1px solid ${C.line};background:${C.chip};color:${C.text};font:500 13px ${MONO};padding:0 10px;text-align:right">` +
        `<span style="color:${C.muted};font-size:12px;width:30px">${suffix[1]}</span></span></label>`;
      let b = sec('Harmonogram') +
        inp('quickEveryMin', s.quickEveryMin, 5, 1, ['Tylko nowe co (np. 10, 30, 60)', 'min']) +
        inp('fullEveryHours', s.fullEveryHours, 2, 1, ['Pełny skan co', 'h']) +
        `<div style="font-size:12px;color:${C.muted};padding-top:6px">„Tylko nowe” pobiera tylko ogłoszenia dodane od ostatniego skanu zespołu – co 10 min to kilka zapytań do OLX. Najczęściej co 5 min.</div>` +
        sec('Tempo (nie szybciej niż 1,5 s)') +
        inp('delayMin', s.delayMin, 1.5, 0.5, ['Przerwa od', 's']) +
        inp('delayMax', s.delayMax, 2, 0.5, ['Przerwa do', 's']) +
        sec('Działy');
      for (const p of ALL_PROFILES) {
        b += `<label style="display:flex;align-items:center;gap:12px;padding:10px 0;border-bottom:1px solid ${C.line2};cursor:pointer">` +
          `<input data-prof="${p}" type="checkbox" ${(s.profiles || []).includes(p) ? 'checked' : ''} style="width:18px;height:18px;accent-color:${C.acc};margin:0">` +
          `<span style="flex:1">${NAMES[p]}</span>${p === 'laptopy' ? `<span style="font-size:11.5px;color:${C.muted}">~27 tys. ofert</span>` : ''}</label>`;
      }
      b += `<div style="display:flex;gap:8px;margin-top:12px">${smallBtn('saveset', 'Zapisz ustawienia', '', 'primary')}${smallBtn('resetset', 'Domyślne')}</div>`;
      const rnOff = get('rn_wylaczona', false);          // v3.9: nakładka Radaru na stronach OLX
      b += sec('Radar na stronach OLX') + `<div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">` +
        smallBtn('rnprzelacz', rnOff ? 'Włącz oceny na stronach OLX' : 'Wyłącz oceny na stronach OLX', '', rnOff ? 'primary' : '') + `</div>` +
        `<div style="font-size:12px;color:${C.muted}">„Zsynchronizowane”, zysk i werdykt na liście ofert oraz moduły na stronie ogłoszenia (z bazy zespołu). Zmiana działa po odświeżeniu strony (F5).</div>`;
      const adOn = get('rn_adblock', true) !== false;   // v3.36: ukrywanie reklam OLX (tylko wygląd strony)
      b += sec('Reklamy na OLX') + `<div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">` +
        smallBtn('rnadblock', adOn ? 'Pokazuj reklamy na OLX' : 'Ukrywaj reklamy na OLX', '', adOn ? '' : 'primary') + `</div>` +
        `<div style="font-size:12px;color:${C.muted}">${adOn ? 'Włączone' : 'Wyłączone'}: bannery i boksy reklamowe OLX są schowane (tylko u Ciebie, nic nie jest blokowane w sieci). Oferty wyróżnione zostają – to prawdziwe ogłoszenia.</div>`;
      b += sec('Porządki') + `<div style="display:flex;gap:8px;flex-wrap:wrap">${smallBtn('clearlog', 'Wyczyść dziennik', '', 'danger')}${smallBtn('unlock', 'Zwolnij blokadę kart', '', 'danger')}</div>` +
        `<div style="font-size:12px;color:${C.muted}">„Zwolnij blokadę” – gdy menu pokazuje „pobiera inna karta”, a żadna inna karta OLX nie jest otwarta.</div>`;
      return b;
    }

    const timerWorkerOk = () => !!(OLX.timerWorker && OLX.timerWorker.ok());

    function startCycle(mode, profiles) {
      if (busy || cur) {
        if (mode === 'quick' && cur && cur.mode === 'full') { set('olx_prosba_szybki', now()); note('Pełny skan zrobi przerwę po bieżącym zapytaniu, potem „Tylko nowe”'); return; }
        note('Już trwa aktualizacja – poczekaj, aż się skończy', 'warn'); return;
      }
      if (lockedByOther()) {
        const l = lockInfo();
        if (mode !== 'quick') { note(`Inna karta OLX właśnie pobiera${l.co ? ' (' + l.co + ')' : ''}`, 'warn'); return; }
        // v3.7: poproś tamtą kartę o przerwę i ruszaj, jak tylko odda blokadę (najdłużej ~2 min)
        set('olx_prosba_szybki', now());
        note(`Inna karta pobiera${l.co ? ' (' + l.co + ')' : ''} – poprosiłem ją o przerwę, „Tylko nowe” ruszy za chwilę`);
        let n = 0;
        const czekaj = setInterval(() => {
          if (busy || cur) { clearInterval(czekaj); return; }
          if (!lockedByOther()) { clearInterval(czekaj); set('olx_paused', false); set('olx_przerwa_do', 0); cycle('quick'); return; }
          if (++n >= 24) {
            clearInterval(czekaj);
            note('Inna karta nie oddała blokady. Zamknij albo odśwież (F5) pozostałe karty OLX – mogą mieć starą wersję skryptu. W ostateczności: menu → Ustaw. → „Zwolnij blokadę kart”.', 'bad');
          }
        }, 5000);
        return;
      }
      set('olx_paused', false);
      set('olx_przerwa_do', 0);                       // ręczne kliknięcie = świadoma decyzja, przerwa po odmowie OLX znika
      note(mode === 'full' ? `Pełny skan uruchomiony ręcznie${profiles ? ': ' + profiles.map(p => NAMES[p]).join(', ') : ''}` : 'Tylko nowe oferty (od ostatniego skanu zespołu) – uruchomione ręcznie');
      cycle(mode, profiles || AUTO.profiles);
    }

    const M = radarMenu({
      nazwa: 'Radar · OLX', krotka: 'OLX', prefix: 'olx',
      tabs: [['stan', 'Stan'], ['dzialy', 'Działy'], ['baza', 'Chmura'], ['ust', 'Ustaw.'], ['log', 'Dziennik']],
      body: t => t === 'dzialy' ? tabDzialy() : t === 'baza' ? tabBaza() : t === 'ust' ? tabUst()
        : t === 'log' ? tabLogHtml(get('olx_journal', []), logFilter) : tabStan(),
      footer: () => {
        const paused = get('olx_paused', false);
        return [['quick', 'Tylko nowe', 'primary', 'refresh'], ['full', 'Pełny skan'], ['pause', paused ? 'Wznów' : 'Wstrzymaj', 'ghost', paused ? 'play' : 'pause']];
      },
      status: statusLine, progress,
      uchwyt: () => {
        const pct = progress();
        if (pct != null) return { txt: pct + '%', color: C.acc };
        if (get('olx_paused', false)) return { txt: 'stop', color: C.muted };
        if (now() < (+get('olx_przerwa_do', 0) || 0)) return { txt: 'przerwa', color: C.bad };
        if (cur) return { txt: 'teraz', color: C.acc };
        const lastQ = Date.parse(get('olx_last_quick', '') || 0) || 0;
        return { txt: Math.max(0, Math.round((lastQ + AUTO.quickEveryMin * 60e3 - now()) / 60e3)) + ' min', color: C.muted };
      },
      onOpen: () => refreshReceiver().then(render),
      onTab: t => { if (t === 'baza' || t === 'dzialy') refreshReceiver().then(render); },
      zywy: t => t !== 'ust',
      onAction: (t, act) => {
      if (t.dataset.logf) { logFilter = t.dataset.logf; return; }
      const p = t.dataset.p;
      if (act === 'pause') {
        const v = !get('olx_paused', false); set('olx_paused', v);
        note(v ? 'Wstrzymano bota (z menu) – skan zatrzyma się po bieżącym zapytaniu, postęp zostaje' : 'Wznowiono bota (z menu)', 'warn');
        if (!v) setTimeout(tick, 500); else show('wstrzymany – wznowisz w menu');
      } else if (act === 'quick') startCycle('quick');
      else if (act === 'full') startCycle('full');
      else if (act === 'scan1' && p) startCycle('full', [p]);
      else if (act === 'dropcp' && p) {
        if (confirm(`Porzucić niedokończony skan działu ${NAMES[p]}? Następny skan zacznie się od zera.`)) { set(cpKey(p), null); note(`${NAMES[p]}: porzucono niedokończony skan`, 'warn'); }
      } else if (act === 'saveset' || act === 'resetset') {
        if (act === 'resetset') set('olx_settings', {});
        else {
          const v = {};
          t.closest('aside').querySelectorAll('[data-set]').forEach(i => { v[i.dataset.set] = parseFloat(i.value); });
          v.profiles = [...t.closest('aside').querySelectorAll('[data-prof]')].filter(i => i.checked).map(i => i.dataset.prof);
          set('olx_settings', v);
        }
        applySettings();
        note(`Ustawienia: tylko nowe co ${AUTO.quickEveryMin} min, pełny co ${AUTO.fullEveryHours} h, przerwa ${CFG.delayMs[0] / 1000}–${CFG.delayMs[1] / 1000} s, działy: ${AUTO.profiles.map(x => NAMES[x]).join(', ')}`, 'good');
      } else if (act === 'clearlog') { if (confirm('Wyczyścić dziennik?')) set('olx_journal', []); }
      else if (act === 'unlock') { set('olx_lock', 0); note('Blokada kart zwolniona ręcznie', 'warn'); }
      else if (act === 'rnprzelacz') { const v = !get('rn_wylaczona', false); set('rn_wylaczona', v); note(v ? 'Oceny Radaru na stronach OLX wyłączone (od następnego odświeżenia)' : 'Oceny Radaru na stronach OLX włączone – odśwież stronę (F5)', 'warn'); }
      else if (act === 'rnadblock') { const v = get('rn_adblock', true) === false; set('rn_adblock', v); try { rnAdblock(v); } catch (e) { /* bez strony */ } note(v ? 'Reklamy na OLX ukryte' : 'Reklamy na OLX znów widoczne', 'good'); }
      else if (act === 'dl') pobierzTxt(get('olx_journal', []), 'olx_bot_dziennik');
      },
    });
    function render() { M.render(); }
    function paintBar() { M.paintBar(); }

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
    radarNakladka({ sync: { start: syncStrona, stan: () => syncStan, mozna: () => !!kategoriaStrony(), stop: () => { if (syncStan) syncStan.stop = true; } },
                    // v3.20: uzupełnianie strony przy filtrze – dział oferty (śledzony?), przerwy jak przy pobieraniu, przerwa po odmowie OLX
                    olx: { lista: kategoriaStrony, sledzony: ad => !!(KAT_DZIAL[ad.category && ad.category.id] || (ad.category && ad.category.id === 1845 && /ssd/i.test(ad.title || ''))),
                           pauza: () => OLX.pause(), przerwa: () => now() < (+get('olx_przerwa_do', 0) || 0),
                           odmowa: () => set('olx_przerwa_do', now() + AUTO.przerwaPoOdmowieMin * 60e3), zajety: () => !!(busy || cur) } });   // v3.9 nakładka, v3.10 synchronizacja
  })();
}
