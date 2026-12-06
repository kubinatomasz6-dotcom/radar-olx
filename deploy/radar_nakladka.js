    // =========================================================================
    //  NAKŁADKA RADARU NA STRONIE OLX (v3.9) – deploy/radar_nakladka.js, wklejana w miejsce __RADAR_NAKLADKA__.
    //  Projekt: Claude Design „Radar na OLX – podgląd ofert i Zaproponuj” (ekrany 1–2). Dane: plik ocen z chmury
    //  (src/oceny.py, szuflada „oceny”) – zarobek i werdykt DOKŁADNIE jak na stronie Radaru (src/werdykt.py).
    //  Lista ofert: oferta z bazy -> „Zsynchronizowane”, ramka w kolorze werdyktu, zarobek, „sprzedamy za”.
    //  Strona ogłoszenia: Opłacalność, Wycena części (komputery), Te same części na OLX.
    //  Niczego nie wysyła do OLX – tylko czyta to, co już jest na stronie, i plik ocen z prywatnego repo.
    //  Wymaga w zasięgu: C, esc, skin, nf, ic, FONT, gh, GH_API, CHM, get, set, now, note, PANEL_URL.
    // =========================================================================
    const RN = { tag: 'oceny', asset: 'oceny.json.gz', coMin: 3, czekaH: 3 };   // v3.12: co 3 min (było 10); „czeka na ocenę” do 3 h
    const RN_W = {                                    // werdykt (src/werdykt.KOD) -> wygląd; kolory z motywu
      k: { t: 'kupuj', bg: '#DCFCE7', ink: '#14532D', ring: '#16A34A', z: '#15803D',      // v3.17: opłacalne świecą na zielono
           glow: '0 0 18px 4px rgba(22,163,74,.45)' },
      na: { t: 'negocjuj (AI)', bg: C.vNegBg, ink: C.vNegInk, ring: C.vNeg, z: C.vNeg },
      n: { t: 'negocjuj', bg: C.vNegBg, ink: C.vNegInk, ring: C.vNeg, z: C.vNeg },
      x: { t: 'AI odradza', bg: C.vOdrBg, ink: C.bad, ring: C.bad, z: C.bad },
      p: { t: 'pomiń · cena rynkowa', bg: C.chip, ink: C.muted, ring: C.muted, z: C.ink } };
    const zl = v => v == null ? '–' : `${nf(Math.round(v))} zł`;
    const zlz = v => v == null ? '–' : `${v > 0 ? '+' : v < 0 ? '−' : ''}${nf(Math.abs(Math.round(v)))} zł`;
    const tokenZ = u => { const m = String(u || '').match(/-ID([A-Za-z0-9]+)\.html/); return m ? m[1] : null; };
    let RD = null, RD_TOK = null, RD_KL = null;       // dane, token linku -> id, klucz -> [id]
    let rnIle = 0;

    function ghBin(url) {
      return new Promise(resolve => {
        try {
          GM_xmlhttpRequest({ method: 'GET', url, responseType: 'arraybuffer', timeout: 120000,
            headers: { 'Authorization': 'Bearer ' + CHM.token, 'Accept': 'application/octet-stream', 'X-GitHub-Api-Version': '2022-11-28' },
            onload: r => resolve(r.status === 200 ? r.response : null), onerror: () => resolve(null), ontimeout: () => resolve(null) });
        } catch (e) { resolve(null); }
      });
    }
    const b64 = buf => { let s = ''; const a = new Uint8Array(buf); for (let i = 0; i < a.length; i += 0x8000) s += String.fromCharCode.apply(null, a.subarray(i, i + 0x8000)); return btoa(s); };
    const unb64 = s => Uint8Array.from(atob(s), ch => ch.charCodeAt(0));
    const gunzip = async bytes => JSON.parse(await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).text());

    function indeksuj(d) {
      RD = d; RD_TOK = {}; RD_KL = {};
      for (const [id, o] of Object.entries(d.o || {})) {
        const t = tokenZ(o.u); if (t) RD_TOK[t] = id;
        if (o.k) (RD_KL[o.k] = RD_KL[o.k] || []).push(id);
      }
    }
    // plik ocen: z pamięci Tampermonkey od razu, z chmury co RN.coMin minut (pobiera tylko, gdy w chmurze jest nowszy)
    async function wczytajOceny() {
      if (!RD) {
        const gz = get('rn_oceny_gz', '');
        if (gz) { try { indeksuj(await gunzip(unb64(gz))); } catch (e) { set('rn_oceny_gz', ''); } }
      }
      if (now() - (+get('rn_oceny_spr', 0) || 0) < RN.coMin * 60e3 && RD) return RD;
      set('rn_oceny_spr', now());
      const r = await gh('GET', `${GH_API}/repos/${CHM.repo}/releases/tags/${RN.tag}`, null, null, 20000);
      if (r.status !== 200) return RD;
      let a = null; try { a = (JSON.parse(r.text).assets || []).find(x => x.name === RN.asset); } catch (e) { a = null; }
      if (!a || (a.updated_at === get('rn_oceny_at', '') && RD)) return RD;
      const bin = await ghBin(`${GH_API}/repos/${CHM.repo}/releases/assets/${a.id}`);
      if (!bin) return RD;
      try {
        indeksuj(await gunzip(new Uint8Array(bin)));
        set('rn_oceny_gz', b64(bin)); set('rn_oceny_at', a.updated_at);
        note(`Radar na OLX: nowe oceny (${nf(Object.keys(RD.o).length)} ofert)`, 'good');
      } catch (e) { note('Radar na OLX: nie udało się odczytać pliku ocen', 'bad'); }
      return RD;
    }
    const ocena = el => {                                 // karta / strona -> [id, ocena] albo null
      if (!RD) return null;
      const id = (el && el.id && RD.o[el.id]) ? el.id : RD_TOK[tokenZ(el && el.href ? el.href : el)];
      return id && RD.o[id] ? [id, RD.o[id]] : null;
    };

    // ---------- wspólne kawałki wyglądu (kolory z motywu – na OLX paleta OLX) ----------
    const rnZnaczek = () => `<span data-rnz style="position:absolute;top:-10px;right:14px;z-index:3;display:inline-flex;align-items:center;gap:5px;` +
      `background:${C.hi};color:${C.text};font:700 11px ${FONT};letter-spacing:.02em;border-radius:4px;padding:4px 10px;box-shadow:0 2px 6px ${C.shadow}">` +
      `${ic('check', 12, 2.8)}Zsynchronizowane</span>`;
    const rnWerdykt = o => { const w = RN_W[o.w] || RN_W.p;
      return `<span style="display:inline-flex;align-items:center;gap:6px;background:${w.bg};color:${w.ink};font:700 12.5px ${FONT};border-radius:4px;padding:5px 11px">● ${w.t}</span>`; };
    const rnZysk = o => { const w = RN_W[o.w] || RN_W.p;
      return `<span style="display:inline-flex;align-items:baseline;gap:6px;background:${C.acc};color:${C.ink};font:400 12.5px ${FONT};border-radius:4px;padding:5px 12px">zysk <b style="font:700 14px ${FONT};color:${w.z}">${zlz(o.z)}</b></span>`; };
    const czemu = o => o.pc && o.pc.wartosc_czesci ? 'suma części' : o.n ? `${nf(o.n)} sprzedanych` : o.pw ? `pewność ${o.pw === 'srednia' ? 'średnia' : o.pw}` : '';

    // ---------- lista ofert ----------
    // v3.15: wiersz Radaru W ŚRODKU karty – przed „miasto · data” (puste miejsce pod „Używane”); nie pod kartą (nachodził na następną)
    function rnWstawRzad(karta, rzad) {
      const loc = karta.querySelector('[data-testid="location-date"]');
      if (loc && loc.parentElement) { loc.parentElement.insertBefore(rzad, loc); return; }
      karta.appendChild(rzad);
    }
    let rnKartyOplTrwa = false;
    function rnKarty() {
      if (!RD) { rnPasek(0); return; }
      for (const a of document.querySelectorAll('a[href*="/d/oferta/"]')) {
        const karta = a.closest('[data-cy="l-card"],[data-testid="l-card"]');
        if (!karta || karta.dataset.rn) continue;
        const f = ocena(karta.id && RD.o[karta.id] ? karta : a);
        const cz = !f && rnCzekaId(karta, a);
        const pz = !f && !cz && rnPozaId(karta, a);
        karta.dataset.rn = f ? f[0] : cz ? 'c' + cz : '-';
        if (pz) { rnKartaPoza(karta); continue; }
        karta.dataset.rnpoza = '';
        if (cz) { rnKartaCzeka(karta, a); continue; }
        if (!f) continue;
        const o = f[1], w = RN_W[o.w] || RN_W.p;
        if (getComputedStyle(karta).position === 'static') karta.style.position = 'relative';
        karta.style.boxShadow = `0 0 0 ${o.w === 'p' ? 2 : 3}px ${w.ring}` + (w.glow ? `, ${w.glow}` : '');   // v3.17: grubsza ramka
        karta.style.borderRadius = '4px';
        karta.insertAdjacentHTML('beforeend', rnZnaczek());
        const rzad = document.createElement('div');
        rzad.dataset.rn = 'rzad';
        rzad.style.cssText = `display:flex;flex-wrap:wrap;align-items:center;gap:6px 8px;margin:6px 0;max-width:100%;overflow:hidden;font:12px/1.35 ${FONT};color:${C.muted}`;
        const zDalej = karta.dataset.rnfill === '1' ? `<span style="padding:2px 8px;border-radius:4px;background:${C.chip};color:${C.text};font-weight:600">z dalszych stron</span>` : '';
        rzad.innerHTML = skin(zDalej + rnWerdykt(o) + rnZysk(o) +
          `<span>sprzedamy za <b style="color:${C.text}">~${zl(o.v)}</b>${czemu(o) ? ' · ' + esc(czemu(o)) : ''}</span>`);
        rnWstawRzad(karta, rzad);
      }
      rnIle = document.querySelectorAll('[data-rn]:not([data-rn="-"]):not([data-rn="rzad"])').length;
      if (rnOplAktywne() && !rnKartyOplTrwa) { rnKartyOplTrwa = true; try { rnOplPokaz(); } finally { rnKartyOplTrwa = false; } }
      rnFiltruj();
      rnPasek(rnIle);
      if (rnPokaz() !== 'wszystkie' && !(RN_UZ && RN_UZ.trwa)) rnUzupelnij();
    }
    // v3.12: oferty wysłane „Synchronizuj tę kategorię” – od razu „Zsynchronizowane · ocena za chwilę” (też po F5),
    // aż chmura je oceni (plik ocen) albo minie RN.czekaH. GM: rn_czeka = { id: [czas, token linku] }.
    function rnCzekajace() {
      const m = get('rn_czeka', {}) || {}, T = now(); let zm = false;
      for (const [id, [t]] of Object.entries(m)) if (T - t > RN.czekaH * 3600e3 || (RD && RD.o[id])) { delete m[id]; zm = true; }
      if (zm) set('rn_czeka', m);
      return m;
    }
    let RN_CZ = null, RN_CZ_TOK = null;
    const rnIleCzeka = () => [...document.querySelectorAll('[data-cy="l-card"],[data-testid="l-card"]')].filter(k => /^c/.test(k.dataset.rn || '')).length;
    function rnCzekaId(karta, a) {
      if (!RN_CZ) { RN_CZ = rnCzekajace(); RN_CZ_TOK = {}; for (const [id, [, t]] of Object.entries(RN_CZ)) if (t) RN_CZ_TOK[t] = id; }
      if (karta.id && RN_CZ[karta.id]) return karta.id;
      return RN_CZ_TOK[tokenZ(a && a.href)] || null;
    }
    let RN_PZ = null, RN_PZ_TOK = null;                 // { id: [czas, token] } – z synchronizacji, działy poza Radarem (7 dni)
    function rnPozaId(karta, a) {
      if (!RN_PZ) {
        RN_PZ = get('rn_poza', {}) || {}; RN_PZ_TOK = {}; const T = now();
        for (const [id, [t, tok]] of Object.entries(RN_PZ)) { if (T - t > 7 * 864e5) delete RN_PZ[id]; else if (tok) RN_PZ_TOK[tok] = id; }
      }
      if (karta.id && RN_PZ[karta.id]) return karta.id;
      return RN_PZ_TOK[tokenZ(a && a.href)] || null;
    }
    // v3.19: „Pokaż: Wszystkie · Śledzone · Opłacalne” (GM rn_pokaz) – śledzone chowa działy spoza Radaru,
    // opłacalne zostawia tylko zielone „kupuj”. Dawne „Ukryj nieśledzone” (rn_ukryj_poza) = „Śledzone”.
    const RN_KARTY = '[data-cy="l-card"],[data-testid="l-card"]';
    const rnKartyPoza = () => [...document.querySelectorAll(RN_KARTY)].filter(k => k.dataset.rnpoza === '1');
    const rnKupuj = k => !!(RD && k.dataset.rn && RD.o[k.dataset.rn] && RD.o[k.dataset.rn].w === 'k');
    const rnPokaz = () => { const v = get('rn_pokaz', ''); return v === 'sledzone' || (!v && get('rn_ukryj_poza', false)) ? 'sledzone' : 'wszystkie'; };   // v3.22: „Opłacalne” osobno
    function rnFiltruj() {
      const tryb = rnPokaz(), opl = rnOplAktywne();
      for (const k of document.querySelectorAll(RN_KARTY)) {
        const ukryj = opl ? k.dataset.rnopl !== '1' : k.dataset.rnopl === '1' || (tryb !== 'wszystkie' && k.dataset.rnbylo === '1') || (tryb === 'sledzone' && k.dataset.rnpoza === '1') || (tryb === 'oplacalne' && !rnKupuj(k));
        const v = ukryj ? 'none' : '';
        if (k.style.display !== v) k.style.display = v;
      }
    }
    function rnKartaPoza(karta) {
      karta.dataset.rnpoza = '1';
      const rzad = document.createElement('div');
      rzad.dataset.rn = 'rzad';
      rzad.style.cssText = `margin:6px 0;font:12px/1.35 ${FONT};color:${C.muted}`;
      rzad.innerHTML = 'Radar: dział, którego nie śledzimy (np. chłodzenie, obudowy, napędy) – bez oceny';
      rnWstawRzad(karta, rzad);
    }
    function rnDodajPoza(oferty) {
      const m = get('rn_poza', {}) || {}, T = now();
      for (const [id, url] of oferty || []) m[id] = [T, tokenZ(url) || ''];
      const ids = Object.keys(m); if (ids.length > 5000) ids.sort((x, y) => m[x][0] - m[y][0]).slice(0, ids.length - 5000).forEach(k => delete m[k]);
      set('rn_poza', m); RN_PZ = null;
    }
    function rnDodajCzekajace(oferty) {
      const m = rnCzekajace(), T = now();
      for (const [id, url] of oferty || []) if (!(RD && RD.o[id])) m[id] = [T, tokenZ(url) || ''];
      set('rn_czeka', m); RN_CZ = null;
    }
    function rnKartaCzeka(karta, a) {
      if (getComputedStyle(karta).position === 'static') karta.style.position = 'relative';
      karta.style.boxShadow = `0 0 0 2px ${C.hi}`; karta.style.borderRadius = '4px';
      karta.insertAdjacentHTML('beforeend', rnZnaczek());
      const rzad = document.createElement('div');
      rzad.dataset.rn = 'rzad';
      rzad.style.cssText = `display:flex;align-items:center;gap:8px;margin:6px 0;font:12px/1.35 ${FONT};color:${C.muted}`;
      rzad.innerHTML = skin(`<span style="width:12px;height:12px;border-radius:50%;box-sizing:border-box;border:2px solid ${C.line};border-top-color:${C.text};animation:rnKrec .9s linear infinite"></span>` +
        `<span>w Radarze · <b style="color:${C.text}">ocena za chwilę</b> (chmura liczy zysk)</span>`);
      rnWstawRzad(karta, rzad);
      rnCss();
    }

    let RN_OPC = {};                                      // opcje z bota: sync {start, stan, mozna, stop}
    // Pasek na liście: podsumowanie + „Synchronizuj tę kategorię”; po kliknięciu karta postępu w 3 krokach
    // (pobieranie z OLX → wysyłka do Radaru → przeliczenie ocen w chmurze), na koniec stan strony przed/po.
    let RN_PO = null;                                     // po kliknięciu: { przed, ostatnio, gotowe, timeout, teraz }
    let RN_MSG = null, RN_CZEKA_START = 0;                // komunikat na pasku { t, at }; ponawianie, gdy bot zajęty
    const rnMsg = t => { RN_MSG = { t, at: now() }; rnPasek(rnIle); };
    function rnStart() {                                  // synchronizacja z karty (przycisk albo „Pokaż: Śledzone”)
      const karty = document.querySelectorAll('[data-cy="l-card"],[data-testid="l-card"]').length;
      RN_PO = { przed: rnIle, karty };
      Promise.resolve(RN_OPC.sync.start(rnSyncFiltry())).then(w => {
        if (w === 'zajety') {
          RN_PO = null;
          if (!RN_CZEKA_START) RN_CZEKA_START = now();
          if (now() - RN_CZEKA_START > 10 * 60e3) { RN_CZEKA_START = 0; rnMsg('Bot cały czas pobiera – spróbuj za kilka minut'); return; }
          rnMsg('Bot właśnie pobiera nowe oferty – synchronizacja ruszy sama, gdy skończy');
          setTimeout(rnStart, 20e3);
        } else if (typeof w === 'string') { RN_PO = null; RN_CZEKA_START = 0; rnMsg('Nie da się teraz: ' + w); }
        else RN_CZEKA_START = 0;
      }).catch(e => { RN_PO = null; rnMsg('Błąd synchronizacji: ' + (e && e.message || e)); });
      setTimeout(() => rnPasek(rnIle), 300);
    }
    const RN_KROKI = ['Pobieranie z OLX', 'Wysyłka do Radaru', 'Przeliczenie ocen'];
    const czas = ms => { const s = Math.max(0, Math.round(ms / 1000)); return s < 60 ? `${s} s` : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')} min`; };
    function rnCss() {
      if (document.getElementById('radar-pasek-css')) return;
      const st = document.createElement('style'); st.id = 'radar-pasek-css';
      st.textContent = '@keyframes rnPasy{from{background-position:0 0}to{background-position:28px 0}}' +
        '@keyframes rnFala{0%{transform:translateX(-100%)}100%{transform:translateX(250%)}}' +
        '@keyframes rnPuls{0%,100%{box-shadow:0 0 0 0 rgba(35,229,219,.55)}50%{box-shadow:0 0 0 5px rgba(35,229,219,0)}}' +
        '@keyframes rnKrec{to{transform:rotate(360deg)}}#radar-pasek [data-rnpb]{transition:width .6s ease}';
      (document.head || document.body).appendChild(st);
    }
    function rnStanSync() {                               // -> {krok 0..3, pct|null, tytul, opis, ton, stop, znowu} albo null
      const sync = RN_OPC.sync, st = sync && sync.stan();
      if (!st || !RN_PO) return null;
      const T = now();
      if (!st.koniec) {
        if (st.faza === 'wysylam') return { krok: 1, pct: null, tytul: `Wysyłam ${nf(st.ofert)} ofert do Radaru…`, opis: esc(st.nazwa || '') };
        const pct = st.strona ? Math.min(100, Math.round(100 * st.strona / Math.max(1, st.z))) : null;
        const zost = st.strona && st.start ? (T - st.start) / st.strona * Math.max(0, st.z - st.strona) : null;
        return { krok: 0, pct, tytul: `Synchronizuję: ${st.nazwa || 'ta kategoria'}`, stop: true,
                 opis: st.strona ? `strona <b>${st.strona}</b> z ${st.z} · <b>${nf(st.ofert)}</b> ofert` + (zost != null ? ` · zostało ~${czas(zost)}` : '') : 'łączę z OLX…' };
      }
      if (st.blad && !st.wyslane) return { krok: 0, pct: 0, ton: 'bad', tytul: 'Synchronizacja nie powiodła się', opis: esc(st.blad), znowu: true };
      const wynik = `wysłano <b>${nf(st.wyslane)}</b> ofert · <b>${nf(st.nowe)}</b> nowych w Radarze` + (st.przerwano ? ' · zatrzymano' : '') +
        (st.blad ? ` · <span style="color:${C.warn}">${esc(st.blad)}</span>` : '');
      if (!st.wyslane) return { krok: 3, pct: 100, ton: 'warn', tytul: st.przerwano ? 'Zatrzymano – nic nie wysłano' : 'Brak ofert z naszych działów', opis: wynik, znowu: true };
      if (RN_PO.gotowe) return { krok: 3, pct: 100, ton: 'good', tytul: 'Gotowe – oceny zaktualizowane', opis: wynik, znowu: true };
      if (RN_PO.timeout) return { krok: 3, pct: 100, ton: 'warn', tytul: 'Wysłano – oceny jeszcze się liczą', znowu: true,
                                  opis: `${wynik}<br>pojawią się same (sprawdzam co 3 min)` };
      return { krok: 2, pct: null, tytul: 'Wysłano – chmura liczy zysk…', opis: `${wynik}<br>zwykle 1–5 min · minęło ${czas(T - (st.koniecAt || T))}` };
    }
    // skan listy (25 stron): które oferty były na niej przy ostatniej synchronizacji – „Pokaż tylko opłacalne” bierze tylko je
    function rnSyncFiltry() {                           // filtry OLX tej listy -> zapytania synchronizacji (kategoria, fraza i cena: bot sam)
      const L = rnLista(); if (!L) return undefined;
      const api = [...L.api].filter(([k]) => !/^(category_id|query|sort_by|filter_float_price:(from|to))$/.test(k));
      return { api, sort: L.api.get('sort_by') };
    }
    function rnZapiszSkan(st) {
      const ids = st.skan || (st.oferty || []).map(x => String(x[0]));
      if (!st.klucz || !ids.length) return;
      const S = get('rn_skan', {}) || {};
      S[st.klucz] = { t: st.koniecAt || now(), ids };
      Object.keys(S).sort((a, b) => S[b].t - S[a].t).slice(8).forEach(k => delete S[k]);   // 8 ostatnich list
      set('rn_skan', S);
    }
    const rnSkan = () => {                              // skan dokładnie tej listy, a jak go nie ma – skan samej kategorii (+ filtry OLX na nim)
      const job = RN_OPC.olx && RN_OPC.olx.lista && RN_OPC.olx.lista(); if (!job || !job.key) return null;
      const S = get('rn_skan', {}) || {}, kl = rnKluczNorm(job.key), baza = job.keyBase && rnKluczNorm(job.keyBase);
      const pasuje = k => Object.keys(S).filter(x => rnKluczNorm(x) === k).sort((x, y) => S[y].t - S[x].t)[0];
      const d = pasuje(kl); if (d) return { ...S[d], dokladny: true };
      const b = baza && pasuje(baza); return b ? { ...S[b], dokladny: false } : null;
    };
    // klucz listy bez szumu adresu: OLX sam dokleja/usuwa domyślne sortowanie i parametry, które nie są filtrami
    function rnKluczNorm(k) {
      const [baza, lok = '', filtry = ''] = String(k || '').split('|');
      const f = filtry.split('&').filter(Boolean).map(x => { try { return decodeURIComponent(x.replace(/\+/g, ' ')); } catch (e) { return x; } })
        .filter(x => (/^search\[/.test(x) || /^(courier|photos|delivery|olx_delivery)=/.test(x)) && x !== 'search[order]=created_at:desc')
        .sort().join('&');
      return lok || f ? `${baza}|${lok}|${f}` : baza;
    }
    async function rnPoSync() {                           // po wysłaniu: od razu „czeka na ocenę”, co 30 s nowe oceny, potem stan przed/po
      const st = RN_OPC.sync && RN_OPC.sync.stan();
      if (!st || !st.koniec || !RN_PO) return;
      if (!st.wyslane) { if (!RN_PO.zapisane) { RN_PO.zapisane = true; rnZapiszSkan(st); rnDodajPoza(st.poza); rnPrzebuduj(); rnKarty(); } return; }
      if (!RN_PO.zapisane) { RN_PO.zapisane = true; rnZapiszSkan(st); rnDodajCzekajace(st.oferty); rnDodajPoza(st.poza); rnPrzebuduj(); rnKarty(); }
      if (RN_PO.gotowe || RN_PO.timeout || RN_PO.trwa) return;
      const T = now(), od = st.koniecAt || T;
      if (T - od > 30 * 60e3) { RN_PO.timeout = true; return; }
      if (T - od < 30e3 || T - (RN_PO.ostatnio || 0) < 30e3) return;
      RN_PO.ostatnio = T; RN_PO.trwa = true;
      try {
        const przed = RD && RD.t;
        set('rn_oceny_spr', 0);
        await wczytajOceny();
        if (RD && RD.t !== przed) {
          rnPrzebuduj(); rnKarty();
          RN_PO.teraz = rnIle - rnIleCzeka(); RN_PO.karty = document.querySelectorAll('[data-cy="l-card"],[data-testid="l-card"]').length; RN_PO.gotowe = true;
        }
      } finally { RN_PO.trwa = false; }
    }
    // ---------- karta Radaru (projekt: Claude Design, tablica „4 · Pasek Radaru”) ----------
    const RN_ZIEL = '#4ADE80';
    let RN_TS_OST = '';
    function rnSekcje(ile, karty, k, mozna) {
      // kafelki liczą tylko to, co widać na ekranie (bez schowanych kart) – i stoją w miejscu, póki trwa dopełnianie strony
      const widac = [...document.querySelectorAll(RN_KARTY)].filter(k => k.style.display !== 'none');
      const wRadarze = widac.filter(k => k.dataset.rn && k.dataset.rn !== '-').length;
      const kupuj = widac.filter(rnKupuj).length, czeka = widac.filter(k => /^c/.test(k.dataset.rn || '')).length, tryb = rnPokaz();
      const at = RD ? Date.parse(RD.t || '') || 0 : 0;
      const plus = RN_PO && ile - RN_PO.przed > 0 ? ` <span style="color:${C.hi};font-size:12px">+${ile - RN_PO.przed}</span>` : '';
      const hd = `<span style="width:20px;height:20px;border-radius:4px;background:${C.hi};color:${C.text};display:flex;align-items:center;justify-content:center;flex:none">${ic('check', 13, 3)}</span>` +
        `<b style="font-size:14px;flex:1">Radar na tej stronie</b><small style="color:${C.ink}99;font-size:11.5px">${RD ? `oceny sprzed ${at ? age(at) : '?'}` : 'wczytuję oceny…'}</small>`;
      const kaf = (t, v, kol) => `<div style="background:${C.ink}14;border-radius:4px;padding:7px 9px;min-width:0"><span style="display:block;font-size:11px;color:${C.ink}99">${t}</span>` +
        `<b style="font:700 15px ${FONT};font-variant-numeric:tabular-nums;color:${kol || C.ink}">${v}</b></div>`;
      const ts = RN_UZ && RN_UZ.trwa && RN_TS_OST ? RN_TS_OST
        : (RN_TS_OST = kaf('w Radarze (widoczne)', RD ? `${wRadarze} z ${widac.length}${plus}` : '…') + kaf('opłacalne', RD ? kupuj : '…', RN_ZIEL) + kaf('czeka na ocenę', czeka));
      const opl = rnOplAktywne(), nOpl = RD && rnLista() ? rnOplLista().length : null;
      const seg = (t, kod) => { const on = !opl && tryb === kod;
        return `<button type="button" data-rnsync="pokaz:${kod}" style="flex:1;min-width:0;height:28px;border:0;border-radius:3px;cursor:pointer;white-space:nowrap;` +
          `background:${on ? C.hi : 'transparent'};color:${on ? C.text : C.ink};font:600 12px ${FONT}">${t}</button>`; };
      const sg = `<div style="display:flex;align-items:center;gap:8px"><span style="font-size:11.5px;color:${C.ink}99">Pokaż</span>` +
        `<div style="flex:1;display:flex;gap:3px;padding:3px;border-radius:4px;background:${C.ink}14">${seg('Wszystkie', 'wszystkie')}${seg('Śledzone', 'sledzone')}</div></div>` +
        (nOpl == null ? '' : opl
          ? `<div style="margin-top:8px;display:flex;align-items:center;gap:8px;padding:6px 6px 6px 10px;border-radius:4px;background:#22C55E;color:#052E16;font-weight:700">` +
            `<span style="flex:1">Tylko opłacalne: ${nOpl} ze skanu ${rnSkan() && rnSkan().dokladny ? 'tej listy' : 'kategorii'} (25 stron)${(d => d ? `<span style="display:block;font-weight:500;font-size:11px">${d}</span>` : '')(rnSkan() && rnSkan().dokladny ? '' : rnFiltryOpis(rnFiltryOlx()))}</span><button type="button" data-rnsync="opl-wyjdz" style="height:26px;padding:0 10px;border:0;border-radius:4px;cursor:pointer;background:#052E16;color:#FFFFFF;font:700 12px ${FONT}">Wróć do listy</button></div>`
          : `<button type="button" data-rnsync="opl" style="margin-top:8px;width:100%;height:32px;border-radius:4px;cursor:pointer;background:transparent;border:1px solid #22C55E;color:${RN_ZIEL};font:700 12.5px ${FONT}">` +
            (rnSkan() ? `Pokaż tylko opłacalne <span style="font-weight:500;opacity:.85">· ${nOpl} ${rnSkan().dokladny ? 'w skanie tej listy' : 'w skanie kategorii + filtry OLX'} (${age(rnSkan().t)} temu)</span></button>`
                      : `Pokaż tylko opłacalne <span style="font-weight:500;opacity:.85">· najpierw zsynchronizuj tę listę</span></button>`));
      const btn = (co, t, jasny, szer) => `<button type="button" data-rnsync="${co}" style="${szer ? 'width:100%;height:38px;' : 'height:30px;'}padding:0 12px;border-radius:4px;cursor:pointer;white-space:nowrap;` +
        `background:${jasny ? C.hi : 'transparent'};color:${jasny ? C.text : C.ink};font:700 ${szer ? 13 : 12}px ${FONT};border:${jasny ? '0' : `1px solid ${C.ink}66`}">${t}</button>`;
      const msg = RN_MSG ? `<div style="margin-top:8px;padding:7px 10px;border-radius:4px;background:${C.hi}24;color:${C.hi};font-weight:600;display:flex;gap:6px;align-items:center">${ic('check', 13, 2.6)}${esc(RN_MSG.t)}</div>` : '';
      if (!k) {
        const uz = rnUzOpis();
        const ak = (mozna ? btn('start', `Synchronizuj tę kategorię <span style="font-weight:500;opacity:.75">· do 25 stron</span>`, true, true)
                          : `<div style="color:${C.ink}99;padding:9px 0">Synchronizacja działa na liście kategorii OLX</div>`) +
          (uz ? `<div style="margin-top:8px;display:flex;align-items:center;gap:8px;color:${C.ink}cc">` +
                (RN_UZ && RN_UZ.trwa ? `<span style="width:12px;height:12px;border-radius:50%;box-sizing:border-box;border:2px solid ${C.ink}4d;border-top-color:${C.hi};animation:rnKrec .9s linear infinite;flex:none"></span>` : '') +
                `<span>${uz}</span></div>` : '') + msg;
        return { hd, ts, sg, akSig: 'idle|' + ak, ak };
      }
      const kol = k.ton === 'bad' ? C.bad : k.ton === 'warn' ? C.warn : k.ton === 'good' ? '#22C55E' : C.hi;
      const kroki = ['Pobieranie z OLX', 'Wysyłka', 'Oceny'].map((t, i) => {
        const zrob = i < k.krok || (k.krok === 3 && k.ton === 'good'), teraz = i === k.krok;
        return `<span style="display:inline-flex;align-items:center;gap:5px;${teraz ? `color:${C.ink};font-weight:700` : ''}"><i style="width:7px;height:7px;border-radius:50%;` +
          `background:${zrob ? C.hi : teraz ? C.ink : C.ink + '4d'};${teraz ? `box-shadow:0 0 0 3px ${C.hi}59;animation:rnPuls 1.6s infinite` : ''}"></i>${t}</span>`;
      }).join('');
      const pasy = `background-image:linear-gradient(45deg,rgba(255,255,255,.25) 25%,transparent 25%,transparent 50%,rgba(255,255,255,.25) 50%,rgba(255,255,255,.25) 75%,transparent 75%);background-size:20px 20px;animation:rnPasy 1s linear infinite`;
      const pasek = k.pct == null
        ? `<div style="position:relative;height:8px;margin:8px 0;border-radius:4px;background:${C.ink}2e;overflow:hidden"><div style="position:absolute;inset:0 auto 0 0;width:40%;border-radius:4px;background:${kol};animation:rnFala 1.3s ease-in-out infinite"></div></div>`
        : `<div style="height:8px;margin:8px 0;border-radius:4px;background:${C.ink}2e;overflow:hidden"><div data-rnpb style="height:100%;width:${k.pct}%;border-radius:4px;background-color:${kol};${k.krok < 3 ? pasy : ''}"></div></div>`;
      const ak = `<div style="display:flex;gap:12px;font-size:11px;color:${C.ink}99">${kroki}</div>` + pasek +
        `<div style="display:flex;align-items:center;gap:10px"><span style="flex:1;min-width:0;line-height:1.4"><b style="display:block;font-size:13px">${esc(k.tytul)}</b>` +
        `<span data-rnopis style="color:${C.ink}cc">${k.opis}</span></span>` +
        (k.pct != null && k.krok < 3 ? `<b data-rnpct style="color:${kol};font:700 14px ${MONO}">${k.pct}%</b>` : '') +
        (k.stop ? btn('stop', 'Zatrzymaj') : '') + (k.znowu ? btn('start', 'Synchronizuj ponownie') + btn('zamknij', '✕') : '') + `</div>` +
        (rnUzOpis() ? `<div style="margin-top:8px;color:${C.ink}cc">${rnUzOpis()}</div>` : '') + msg;
      return { hd, ts, sg, akSig: `${k.krok}|${k.ton || ''}|${k.pct == null}|${k.tytul}|${k.stop}|${k.znowu}|${RN_MSG ? RN_MSG.t : ''}|${rnUzOpis()}`, ak, pct: k.pct, opis: k.opis };
    }
    function rnPasek(ile) {
      let p = document.getElementById('radar-pasek');
      const karty = document.querySelectorAll(RN_KARTY).length;
      const sync = RN_OPC.sync, mozna = sync && sync.mozna();
      const k = rnStanSync();
      if (!karty && !k) { if (p) p.remove(); return; }
      if (RN_MSG && now() - RN_MSG.at > 10e3) RN_MSG = null;
      if (!p) {
        rnCss();
        p = document.createElement('div'); p.id = 'radar-pasek';
        p.addEventListener('click', e => {
          const b = e.target.closest && e.target.closest('button'); if (!b || !RN_OPC.sync) return;
          const co = b.dataset.rnsync || '';
          if (co === 'start') rnStart();
          else if (co === 'stop') RN_OPC.sync.stop();
          else if (co === 'zamknij') RN_PO = null;
          else if (co === 'zwin' || co === 'rozwin') { set('rn_pasek_zwiniety', co === 'zwin'); p._sek = null; rnPasek(rnIle); return; }
          else if (co.startsWith('pokaz:')) rnUstawPokaz(co.slice(6));
          else if (co === 'dalej') rnUzupelnij(true);
          else if (co === 'opl') rnOplWlacz();
          else if (co === 'opl-wyjdz') rnOplWylacz();
          setTimeout(() => rnPasek(rnIle), 300);
        });
        document.body.appendChild(p);
      }
      if (get('rn_pasek_zwiniety', false)) {              // zwinięta do zakładki (strzałka w lewym dolnym rogu karty)
        p.style.cssText = `position:fixed;right:16px;bottom:16px;z-index:2147483646;border-radius:4px;box-shadow:0 6px 24px ${C.shadow}`;
        p._sek = null;
        const kup = [...document.querySelectorAll(RN_KARTY)].filter(rnKupuj).length;
        const co = k && k.krok < 3 ? (k.pct != null ? ` · synchronizuję ${k.pct}%` : ' · synchronizuję…') : ` · ${ile}/${karty}` + (kup ? ` · <span style="color:${RN_ZIEL}">${kup} opłacalne</span>` : '');
        const h = skin(`<button type="button" data-rnsync="rozwin" title="Pokaż kartę Radaru" style="display:flex;align-items:center;gap:8px;height:34px;padding:0 12px 0 8px;border:0;border-radius:4px;cursor:pointer;` +
          `background:${C.acc};color:${C.ink};font:700 12.5px ${FONT}"><span style="font-size:15px;line-height:1">‹</span>` +
          `<span style="width:20px;height:20px;border-radius:4px;background:${C.hi};color:${C.text};display:flex;align-items:center;justify-content:center">${ic('check', 13, 3)}</span>Radar${co}</button>`);
        if (p._rnHtml !== h) { p._rnHtml = h; p.innerHTML = h; }
        return;
      }
      p.style.cssText = `position:fixed;right:16px;bottom:16px;z-index:2147483646;width:400px;max-width:calc(100vw - 32px);box-sizing:border-box;padding:14px 16px;` +
        `background:${C.acc};color:${C.ink};border-radius:4px;font:12.5px/1.4 ${FONT};box-shadow:0 6px 24px ${C.shadow}`;
      const S = rnSekcje(ile, karty, k, mozna);
      const el = n => p.querySelector(`[data-rnsek="${n}"]`);
      if (p._sek && el('ak')) {                           // ta sama karta: podmieniamy tylko zmienione sekcje (animacje lecą dalej)
        for (const n of ['hd', 'ts', 'sg']) if (p._sek[n] !== S[n]) { el(n).innerHTML = skin(S[n]); p._sek[n] = S[n]; }
        if (p._sek.akSig !== S.akSig) { el('ak').innerHTML = skin(S.ak); p._sek.akSig = S.akSig; }
        else if (k) {
          const f = p.querySelector('[data-rnpb]'); if (f && S.pct != null) f.style.width = S.pct + '%';
          const pc = p.querySelector('[data-rnpct]'); if (pc && S.pct != null) pc.textContent = S.pct + '%';
          const op = p.querySelector('[data-rnopis]'); if (op && op.innerHTML !== S.opis) op.innerHTML = S.opis;
        }
        return;
      }
      p._rnHtml = '';
      p._sek = { hd: S.hd, ts: S.ts, sg: S.sg, akSig: S.akSig };
      p.innerHTML = `<div data-rnsek="hd" style="display:flex;align-items:center;gap:8px;margin-bottom:12px">${skin(S.hd)}</div>` +
        `<div data-rnsek="ts" style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;margin-bottom:12px">${skin(S.ts)}</div>` +
        `<div data-rnsek="sg" style="margin-bottom:12px">${skin(S.sg)}</div>` +
        `<div data-rnsek="ak" style="min-height:62px;border-top:1px solid ${C.ink}24;padding-top:12px">${skin(S.ak)}</div>` +
        `<button type="button" data-rnsync="zwin" title="Schowaj kartę" style="position:absolute;left:-11px;bottom:-11px;width:24px;height:24px;padding:0;` +
        `border-radius:50%;border:2px solid ${C.ink};background:${C.acc};color:${C.ink};cursor:pointer;display:flex;align-items:center;justify-content:center;` +
        `font:700 15px/1 ${FONT};box-shadow:0 2px 6px ${C.shadow}">›</button>`;
    }
    function rnUstawPokaz(tryb) {
      if (rnOplAktywne()) { try { sessionStorage.removeItem('rn_opl'); } catch (e) { /* bez sessionStorage */ } document.querySelectorAll(RN_KARTY).forEach(k => { if (k.dataset.rnopl === '1') k.remove(); }); }
      set('rn_pokaz', tryb); set('rn_ukryj_poza', false);
      if (RN_UZ) RN_UZ.stop = true;
      RN_UZ = null;
      if (tryb === 'wszystkie') rnUsunDopelnienie();
      rnFiltruj();
      if (tryb !== 'wszystkie') setTimeout(rnUzupelnij, 50);
      const wsz = document.querySelectorAll(RN_KARTY).length, nPoza = rnKartyPoza().length;
      const kup = [...document.querySelectorAll(RN_KARTY)].filter(rnKupuj).length, st2 = RN_OPC.sync.stan();
      if (tryb === 'wszystkie') rnMsg('Widać wszystkie oferty');
      else if (tryb === 'oplacalne') rnMsg(kup ? `Widać tylko ${kup} opłacalne („kupuj”) – ${wsz - kup} schowanych` : 'Na tej stronie nie ma opłacalnych ofert – przejdź dalej albo zsynchronizuj');
      else if (nPoza) rnMsg(`Schowano ${nPoza} ofert z działów, których nie śledzimy – dopełniam stronę z dalszych stron`);
      else if (RN_OPC.olx) rnMsg('Sprawdzam działy ofert i dopełniam stronę śledzonymi z dalszych stron');
      else if (RN_OPC.sync.mozna() && !(st2 && !st2.koniec)) { rnMsg('Rozpoznaję działy ofert – synchronizuję tę listę, nieśledzone schowają się same'); rnStart(); }
      else rnMsg('Nieśledzone schowają się, gdy tylko ich dział będzie znany');
    }
    function rnPrzebuduj() {                              // nowe oceny: karty od nowa
      RN_CZ = null; RN_PZ = null; rnCzekajace();                      // ocenione przez chmurę -> już nie „czeka”
      document.querySelectorAll('#radar-moduly,[data-rn="rzad"],[data-rnz]').forEach(e => e.remove());
      document.querySelectorAll('[data-rn]').forEach(e => { delete e.dataset.rn; e.style.boxShadow = ''; });
    }

    // ---------- v3.20: przy filtrze „Śledzone” / „Opłacalne” strona dopełnia się do 40 ofert z dalszych stron ----------
    // Te same zapytania co strona OLX (/api/v1/offers/, te same filtry i sortowanie), przerwy 1,5–3 s, stop po odmowie OLX.
    // Dział każdej oferty przychodzi z OLX – „Śledzone” działa bez synchronizacji. Następna podstrona zaczyna tam, gdzie
    // skończyła poprzednia (sessionStorage rn_wirt), więc pasujących ofert starcza na mniej podstron.
    const RN_NA_STRONE = 40, RN_MAX_OFFSET = 1000;
    // v3.21 (OLX zgłosił przeciążenie): ostrożnie – automatycznie najwyżej 2 dalsze strony na wejście, przerwy 4–7 s,
    // wspólny limit 20 zapytań / 10 min (wszystkie karty), każdy błąd OLX = 30 min przerwy, odpowiedzi pamiętane 10 min.
    const RN_UZ_AUTO = 2, RN_UZ_RECZNIE = 3, RN_LIMIT = 20, RN_LIMIT_MIN = 10, RN_CACHE_MIN = 10;
    const rnPauzaUz = () => new Promise(r => setTimeout(r, 4000 + Math.random() * 3000));
    function rnLimitOk() {
      const T = now(), l = (get('rn_uz_zap', []) || []).filter(t => T - t < RN_LIMIT_MIN * 60e3);
      if (l.length >= RN_LIMIT) { set('rn_uz_zap', l); return false; }
      l.push(T); set('rn_uz_zap', l); return true;
    }
    let RN_UZ = null;                                   // { klucz, strona, trwa, sprawdzone, dodane, koniec, blad, stop }
    const RN_TOK_ID = {};                               // token linku -> id (z odpowiedzi OLX)
    const rnIdKarty = k => (k.id && /^\d+$/.test(k.id) ? k.id : null) ||
      (() => { const a = k.querySelector('a[href*="/d/oferta/"]') || k.querySelector('a[href]'); const t = tokenZ(a && (a.getAttribute ? a.getAttribute('href') : a.href)); return t && (RN_TOK_ID[t] || (RD_TOK && RD_TOK[t])) || null; })();
    // ---------- v3.22: filtry OLX z adresu listy – Radar filtruje niezależne cechy, OLX-owe działają jak zawsze ----------
    const RN_STAN = { used: 'Używane', new: 'Nowe', damaged: 'Uszkodzone' };
    const RN_FILTRY_GOLE = ['courier', 'photos', 'delivery', 'olx_delivery'];
    function rnFiltryOlx() {                            // -> { lok, dist, stan[], firma 0|1|null, foto, dostawa, sort, inne[] }
      const job = RN_OPC.olx && RN_OPC.olx.lista && RN_OPC.olx.lista(); if (!job) return null;
      const f = { lok: job.lok || null, dist: 0, stan: [], firma: null, foto: false, dostawa: false, sort: 'created_at:desc', inne: [] };
      for (const [k, v] of new URL(location.href).searchParams) {
        const m = k.match(/^search\[([^\]]+)\]/);
        if (!m && !RN_FILTRY_GOLE.includes(k)) continue;  // OLX: „Tylko z przesyłką” = courier=1 (bez search[…])
        const n = m ? m[1] : k;
        if (n === 'order') f.sort = v;
        else if (/^filter_float_price:(from|to)$/.test(n)) { /* cena od–do: już w job.from / job.to */ }
        else if (n === 'filter_enum_state') { if (RN_STAN[v]) f.stan.push(RN_STAN[v]); }
        else if (n === 'private_business') f.firma = v === 'business' ? 1 : v === 'private' ? 0 : null;
        else if (n === 'photos') f.foto = v === '1' || v === 'true';
        else if (/^(courier|delivery|olx_delivery)$/.test(n)) f.dostawa = v === '1' || v === 'true';
        else if (n === 'dist') f.dist = +v || 0;
        else if (!f.inne.includes(n)) f.inne.push(n);
      }
      return f;
    }
    function rnLokId(slug) {                            // lokalizacja z adresu (/warszawa/) -> ['city'|'region', id] z danych strony OLX
      const ck = 'rn_lok:' + slug;
      try { const c = JSON.parse(sessionStorage.getItem(ck) || 'null'); if (c) return c; } catch (e) { /* brak pamięci */ }
      let wyn = null;
      for (const sc of document.querySelectorAll('script')) {
        const t = (sc.textContent || '').replace(/\\"/g, '"'); if (!t.includes(slug)) continue;
        const res = [/"(city|region)Id":(\d+),"(?:city|region)NormalizedName":"([a-z0-9-]+)"/g,
                     /"(city|region)":\{"id":(\d+),"name":"[^"]*","normalized_name":"([a-z0-9-]+)"/g];
        for (const re of res) for (const m of t.matchAll(re)) if (m[3] === slug) { wyn = [m[1], m[2]]; break; }
        if (wyn) break;
      }
      if (wyn) try { sessionStorage.setItem(ck, JSON.stringify(wyn)); } catch (e) { /* pełny sessionStorage */ }
      return wyn;
    }
    function rnFiltryOpis(f) {                          // krótko: które filtry OLX uwzględniono, których Radar nie zna
      if (!f) return '';
      const job = RN_OPC.olx.lista(), cz = [];
      if (f.lok) cz.push(f.lok.replace(/-/g, ' ') + (f.dist ? ` (bez promienia ${f.dist} km)` : ''));
      if (job && (job.from != null || job.to != null)) cz.push(`${job.from ?? 0}–${job.to ?? '∞'} zł`);
      cz.push(...f.stan);
      if (f.firma != null) cz.push(f.firma ? 'firmowe' : 'prywatne');
      if (f.foto) cz.push('ze zdjęciem'); if (f.dostawa) cz.push('z przesyłką OLX');
      if (/price:asc/.test(f.sort)) cz.push('od najtańszych'); else if (/price:desc/.test(f.sort)) cz.push('od najdroższych');
      return (cz.length ? 'Filtry OLX: ' + esc(cz.join(' · ')) : '') + (f.inne.length ? (cz.length ? ' · ' : '') + 'pominięte: ' + esc(f.inne.join(', ')) : '');
    }
    function rnLista() {                                // -> { klucz, strona, api } albo null (to nie lista kategorii)
      const job = RN_OPC.olx && RN_OPC.olx.lista && RN_OPC.olx.lista(); if (!job) return null;
      const u = new URL(location.href), sp = u.searchParams, api = new URLSearchParams();
      api.set('category_id', job.categoryId); if (job.query) api.set('query', job.query);
      let sort = 'created_at:desc';
      for (const [k, v] of sp) { const m = k.match(/^search\[([^\]]+)\](.*)$/); if (!m) continue; if (m[1] === 'order') sort = v; else api.append(m[1] + m[2], v); }
      api.set('sort_by', sort);
      for (const k of RN_FILTRY_GOLE) if (sp.has(k)) api.set(k, sp.get(k));
      if (sp.has('search[dist]')) api.set('distance', sp.get('search[dist]'));
      if (sp.has('search[private_business]')) api.set('owner_type', sp.get('search[private_business]'));
      if (job.lok) { const l = rnLokId(job.lok); if (l) api.set(l[0] + '_id', l[1]); }
      const strona = Math.max(1, parseInt(sp.get('page') || '1', 10) || 1);
      sp.delete('page');
      return { klucz: u.pathname + '?' + [...sp].map(x => x.join('=')).sort().join('&') + '|' + rnPokaz(), strona, api };
    }
    const rnWirt = () => { try { return JSON.parse(sessionStorage.getItem('rn_wirt') || '{}'); } catch (e) { return {}; } };
    const rnWirtZapisz = w => { try { sessionStorage.setItem('rn_wirt', JSON.stringify(w)); } catch (e) { /* pełny sessionStorage – bez pamięci podstron */ } };
    async function rnApi(api, offset) {
      const u = new URL('/api/v1/offers/', location.origin);
      for (const [k, v] of api) u.searchParams.append(k, v);
      u.searchParams.set('offset', offset); u.searchParams.set('limit', RN_NA_STRONE);
      const ck = 'rn_api:' + u.search;
      try { const c = JSON.parse(sessionStorage.getItem(ck) || 'null'); if (c && now() - c.t < RN_CACHE_MIN * 60e3) { c.ads.forEach(ad => { const t = tokenZ(ad.url); if (t) RN_TOK_ID[t] = String(ad.id); }); return c; } } catch (e) { /* brak pamięci */ }
      if (RN_OPC.olx.przerwa()) { RN_UZ.blad = 'przerwa po odmowie OLX – wtyczka odczeka 30 min'; return null; }
      if (RN_OPC.olx.zajety()) { RN_UZ.blad = 'bot właśnie pobiera – dopełnię później'; return null; }
      if (!rnLimitOk()) { RN_UZ.blad = `limit ${RN_LIMIT} zapytań na ${RN_LIMIT_MIN} min – oszczędzamy OLX`; return null; }
      let res;
      try { res = await fetch(u, { credentials: 'include', headers: { Accept: 'application/json' } }); } catch (e) { RN_UZ.blad = 'brak sieci'; return null; }
      if (!res.ok) { RN_OPC.olx.odmowa(); RN_UZ.blad = `OLX odpowiedział błędem (HTTP ${res.status}) – przerwa 30 min`; return null; }
      let j; try { j = await res.json(); } catch (e) { RN_UZ.blad = 'zła odpowiedź OLX'; return null; }
      const ads = ((j && (j.data || j.ads)) || []).map(a => ({ id: a.id, title: a.title, url: a.url, category: a.category && { id: a.category.id },
        params: (a.params || []).filter(x => x.key === 'price' || x.key === 'state'), location: a.location, created_time: a.created_time,
        last_refresh_time: a.last_refresh_time, photos: (a.photos || []).slice(0, 1) }));
      const md = (j && j.metadata) || {};
      for (const ad of ads) { const t = tokenZ(ad.url); if (t) RN_TOK_ID[t] = String(ad.id); }
      const out = { ads, total: md.visible_total_count ?? md.total_elements ?? null, t: now() };
      try { sessionStorage.setItem(ck, JSON.stringify(out)); } catch (e) { /* pełny sessionStorage */ }
      return out;
    }
    const rnTytulKarty = k => { const h = k.querySelector('h6,h4,h5,h3') || k.querySelector('[data-cy="ad-card-title"]'); return ((h && h.textContent) || '').trim(); };
    const rnLiscie = (k, test, wiecej = '') => [...k.querySelectorAll(wiecej + 'span,p,div,a,small,strong')].filter(e => test(e.textContent || '') && ![...(e.children || [])].some(c => test(c.textContent || '')));
    // karta OLX z danymi oferty: kopia prawdziwej karty (wzor) – d = { id, tytul, url, cena, neg, miasto, kiedy, foto, stan }
    function rnKlonD(wzor, d, znacznik) {
      const tytWz = rnTytulKarty(wzor);                  // tytuł karty-wzoru: podmieniamy go wszędzie, gdzie jest w kopii
      const k = wzor.cloneNode(true);
      k.querySelectorAll('[data-rn="rzad"],[data-rnz]').forEach(e => e.remove());
      delete k.dataset.rn; delete k.dataset.rnpoza; delete k.dataset.rnbylo; delete k.dataset.rnfill; delete k.dataset.rnopl;
      k.style.boxShadow = ''; k.style.display = '';
      k.id = String(d.id); k.dataset[znacznik] = '1';
      k.querySelectorAll('a[href]').forEach(a => a.setAttribute('href', d.url));
      const zTyt = tytWz ? rnLiscie(k, t => t.trim() === tytWz, 'h3,h4,h5,h6,') : [];
      if (zTyt.length) zTyt.forEach(e => { e.textContent = d.tytul || ''; });
      else { const h = k.querySelector('h6,h4,h5,h3') || k.querySelector('[data-cy="ad-card-title"]'); if (h) h.textContent = d.tytul || ''; }
      k.querySelectorAll('a[href]').forEach(a => { if (a.getAttribute('title')) a.setAttribute('title', d.tytul || ''); });
      const prEl = k.querySelector('[data-testid="ad-price"]');
      if (prEl) prEl.textContent = (d.cena || '') + (d.neg ? ' · do negocjacji' : '');
      const dt = d.kiedy ? new Date(d.kiedy) : null, dzis = new Date(now());
      const kiedy = !dt || isNaN(dt) ? '' : dt.toDateString() === dzis.toDateString() ? `Dzisiaj o ${String(dt.getHours()).padStart(2, '0')}:${String(dt.getMinutes()).padStart(2, '0')}`
        : dt.toLocaleDateString('pl-PL', { day: '2-digit', month: 'long', year: 'numeric' });
      const ld = k.querySelector('[data-testid="location-date"]'); if (ld) ld.textContent = [d.miasto, kiedy].filter(Boolean).join(' - ');
      const img = k.querySelector('img');
      k.querySelectorAll('source').forEach(e => e.remove());   // <picture><source srcset> nadpisałby zdjęcie wzoru
      if (img) { img.removeAttribute('srcset'); img.removeAttribute('data-src'); img.removeAttribute('sizes'); if (d.foto) img.setAttribute('src', d.foto.replace('{width}', '400').replace('{height}', '300')); img.setAttribute('alt', d.tytul || ''); }
      rnLiscie(k, t => /Pakietem Ochronnym|Wyróżnione|Dostawa gratis/.test(t)).forEach(e => e.remove());
      rnLiscie(k, t => /^\s*(Używane|Nowe|Uszkodzone)\s*$/.test(t)).forEach(e => { if (d.stan) e.textContent = d.stan; else e.remove(); });
      return k;
    }
    function rnKlon(wzor, ad) {                         // z odpowiedzi OLX (dopełnianie „Śledzone”)
      const par = key => (ad.params || []).find(x => x.key === key), pr = par('price'), stan = par('state'), loc = ad.location || {};
      return rnKlonD(wzor, { id: ad.id, tytul: ad.title, url: ad.url,
        cena: pr && pr.value ? (pr.value.label || (pr.value.value != null ? `${nf(pr.value.value)} zł` : '')) : '', neg: !!(pr && pr.value && pr.value.negotiable),
        miasto: [loc.city && loc.city.name, loc.district && loc.district.name].filter(Boolean).join(', '),
        kiedy: ad.last_refresh_time || ad.created_time, foto: ((ad.photos || [])[0] || {}).link, stan: stan && stan.value && stan.value.label }, 'rnfill');
    }

    // ---------- v3.22: „Pokaż tylko opłacalne” – z bazy Radaru (już ocenione), cała lista tej kategorii naraz ----------
    // Bez przeglądania podstron OLX: oferty „kupuj” z pliku ocen pasujące do oglądanej listy (dział, fraza, cena od–do),
    // najnowsze najpierw, wszystkie na 1. stronie. Włączone: sessionStorage rn_opl = klucz listy.
    function rnOplKlucz() {
      const L = rnLista(); if (!L) return null;
      return L.klucz.replace(/\|[^|]*$/, '');
    }
    const rnOplAktywne = () => { const k = rnOplKlucz(); try { return !!k && sessionStorage.getItem('rn_opl') === k; } catch (e) { return false; } };
    function rnOplLista() {                             // -> [[id, ocena]] oferty „kupuj” tej listy, najnowsze najpierw
      const job = RN_OPC.olx && RN_OPC.olx.lista && RN_OPC.olx.lista(), sk = rnSkan(); if (!job || !RD || !sk) return [];
      const zeSkanu = new Set(sk.ids), poz = new Map(sk.ids.map((id, i) => [id, i]));
      const kat = new Set(job.allowedCats || [job.categoryId]);
      const slowa = (job.query || '').toLowerCase().split(/\s+/).filter(Boolean), f = rnFiltryOlx();
      return Object.entries(RD.o).filter(([id, o]) => zeSkanu.has(id) && o.w === 'k' && o.s !== 'v' && (o.kat == null || kat.has(o.kat))
          && (o.kat != null || job.categoryId === 1845 || (KAT_PROFIL[job.categoryId] || []).includes(o.p))
          && slowa.every(w => (o.t || '').toLowerCase().includes(w))
          && (job.from == null || (o.cena ?? 0) >= job.from) && (job.to == null || (o.cena ?? 0) <= job.to)
          && (sk.dokladny || rnPasujeFiltrom(o, f)))
        .sort(sk.dokladny ? (a, b) => poz.get(a[0]) - poz.get(b[0])          // kolejność jak na liście OLX
            : /price:asc/.test(f.sort) ? (a, b) => (a[1].cena ?? 0) - (b[1].cena ?? 0)
            : /price:desc/.test(f.sort) ? (a, b) => (b[1].cena ?? 0) - (a[1].cena ?? 0)
            : (a, b) => String(b[1].ts || '').localeCompare(String(a[1].ts || '')))
        .filter(((byly) => x => { const kl = rnDupKlucz(x[1]); return !byly.has(kl) && byly.add(kl); })(new Set()));   // ta sama oferta wystawiona kilka razy
    }
    const rnDupKlucz = o => [(o.t || '').toLowerCase().replace(/\s+/g, ' ').trim(), o.cena, o.m].join('|');
    function rnPasujeFiltrom(o, f) {                    // filtry OLX z adresu na rekordzie z pliku ocen
      if (f.lok && o.lm !== f.lok && o.lw !== f.lok) return false;
      if (f.stan.length && !f.stan.includes(o.st)) return false;
      if (f.firma != null && (o.b ?? 0) !== f.firma) return false;
      if (f.foto && !o.f) return false;
      if (f.dostawa && o.dl !== 1) return false;
      return true;
    }
    const KAT_PROFIL = { 2182: ['dyski'], 2184: ['karty_graficzne'], 2189: ['procesory'], 2187: ['ram'], 1197: ['komputery'], 1199: ['laptopy'] };
    function rnOplWlacz() {
      const k = rnOplKlucz(); if (!k) { rnMsg('Opłacalne działają na liście kategorii OLX'); return; }
      if (!rnSkan()) { rnMsg('Najpierw „Synchronizuj tę kategorię” – opłacalne pokażę z jej 25 stron'); return; }
      try { sessionStorage.setItem('rn_opl', k); } catch (e) { /* bez sessionStorage */ }
      const u = new URL(location.href);
      if (u.searchParams.has('page') && u.searchParams.get('page') !== '1') { u.searchParams.delete('page'); location.href = u.toString(); return; }
      rnOplPokaz();
    }
    function rnOplWylacz() {
      try { sessionStorage.removeItem('rn_opl'); } catch (e) { /* bez sessionStorage */ }
      document.querySelectorAll(RN_KARTY).forEach(k => { if (k.dataset.rnopl === '1') k.remove(); });
      rnFiltruj(); rnPasek(rnIle);
    }
    function rnOplPokaz() {                             // karty „kupuj” z całej listy na górze strony, reszta schowana
      const L = rnLista(); if (!L) return;
      if (L.strona !== 1) { rnOplWylacz(); return; }   // przeszedł na inną podstronę – zwykła lista
      const natyw = [...document.querySelectorAll(RN_KARTY)].filter(k => k.dataset.rnopl !== '1' && k.dataset.rnfill !== '1');
      const wzor = natyw[0]; if (!wzor || !wzor.parentElement) return;
      const jest = new Set([...document.querySelectorAll(RN_KARTY)].filter(k => k.dataset.rnopl === '1').map(k => k.id));
      const lista = rnOplLista();
      if (jest.size === lista.length && lista.every(([id]) => jest.has(id))) { rnFiltruj(); return; }
      document.querySelectorAll(RN_KARTY).forEach(k => { if (k.dataset.rnopl === '1') k.remove(); });
      for (const [id, o] of lista) {
        const k = rnKlonD(wzor, { id, tytul: o.t, url: 'https://www.olx.pl' + (o.u || ''), cena: o.cena != null ? `${nf(o.cena)} zł` : '',
                                   miasto: o.m, kiedy: o.ts, foto: o.f, stan: o.st }, 'rnopl');
        wzor.parentElement.insertBefore(k, wzor);       // przed pierwszą kartą OLX, w kolejności listy
      }
      rnKarty();
    }

    function rnZgodna(teraz) {                          // ≥ połowa kart OLX z tej strony jest w odpowiedzi API (wyróżnione bywają spoza)
      const nat = [...document.querySelectorAll(RN_KARTY)].filter(k => k.dataset.rnfill !== '1' && k.dataset.rnopl !== '1')
        .map(k => k.id).filter(id => /^\d+$/.test(id || ''));
      if (nat.length < 6) return true;
      const api = new Set(teraz.ads.map(a => String(a.id)));
      return nat.filter(id => api.has(id)).length * 2 >= nat.length;
    }
    function rnUsunDopelnienie() {
      document.querySelectorAll(RN_KARTY).forEach(k => { if (k.dataset.rnfill === '1') k.remove(); else if (k.dataset.rnbylo) { delete k.dataset.rnbylo; } });
    }
    async function rnUzupelnij(dalej) {                 // dalej = ręczne „Szukaj dalej” (kolejne 3 strony od miejsca, gdzie skończyło)
      const tryb = rnPokaz(); if (tryb === 'wszystkie' || !RN_OPC.olx || !RD || rnOplAktywne()) return;
      const L = rnLista(); if (!L) return;
      if (!dalej && RN_UZ && RN_UZ.klucz === L.klucz && RN_UZ.strona === L.strona) return;           // ta strona już (albo właśnie) dopełniana
      if (dalej && RN_UZ && RN_UZ.trwa) return;
      if (RN_OPC.olx.zajety() && !(RN_UZ && RN_UZ.czekaBot)) { RN_UZ = { klucz: '', strona: 0, czekaBot: true }; setTimeout(() => { RN_UZ = null; rnUzupelnij(); }, 20e3); return; }
      const poprzUZ = dalej && RN_UZ && RN_UZ.klucz === L.klucz && RN_UZ.strona === L.strona ? RN_UZ : null;
      if (!poprzUZ) rnUsunDopelnienie();
      const karty = [...document.querySelectorAll(RN_KARTY)].filter(k => k.dataset.rnfill !== '1');
      const wzor = karty[karty.length - 1]; if (!wzor || !wzor.parentElement) return;
      const lista = wzor.parentElement;
      const W = rnWirt(), M = W[L.klucz] || {};
      for (const k of Object.keys(W)) if (k !== L.klucz) delete W[k];
      W[L.klucz] = M;
      const UZ = RN_UZ = { klucz: L.klucz, strona: L.strona, trwa: true, sprawdzone: 0, dodane: poprzUZ ? poprzUZ.dodane : 0, koniec: false, blad: '', limit: false };
      const budzet = dalej ? RN_UZ_RECZNIE : RN_UZ_AUTO;
      const widoczne = () => [...document.querySelectorAll(RN_KARTY)].filter(k => k.style.display !== 'none').length;
      try {
        const teraz = poprzUZ ? { ads: [] } : await rnApi(L.api, (L.strona - 1) * RN_NA_STRONE);   // bieżąca strona: działy ofert (śledzone bez synchronizacji)
        if (RN_UZ !== UZ) return;
        if (teraz) { rnDodajPoza(teraz.ads.filter(a => !RN_OPC.olx.sledzony(a)).map(a => [String(a.id), a.url || ''])); rnPrzebuduj(); rnKarty(); }
        if (teraz && !poprzUZ && !rnZgodna(teraz)) {   // filtr OLX, którego zapytanie nie odtworzyło – nie dokładamy cudzych ofert
          UZ.niezgodna = true; UZ.blad = 'te filtry OLX nie dają się odtworzyć – dopełnianie wyłączone, pokazuję tylko tę stronę'; return;
        }
        const wczesniej = new Set();
        for (const [n, x] of Object.entries(M)) if (+n < L.strona) (x.ids || []).forEach(i => wczesniej.add(i));
        for (const k of document.querySelectorAll(RN_KARTY)) { const id = rnIdKarty(k); if (id && wczesniej.has(id)) k.dataset.rnbylo = '1'; }
        rnFiltruj();
        const juz = new Set([...document.querySelectorAll(RN_KARTY)].map(rnIdKarty).filter(Boolean));
        const poprz = M[L.strona - 1];
        let offset = poprzUZ ? poprzUZ.offset : Math.max((poprz && poprz.koniec) || 0, L.strona * RN_NA_STRONE), koniecPoz = null;
        let stop = !teraz;
        while (!stop && widoczne() < RN_NA_STRONE && offset < RN_MAX_OFFSET && !UZ.stop && rnPokaz() === tryb) {
          if (UZ.sprawdzone >= budzet) { UZ.limit = true; break; }
          await rnPauzaUz();
          if (RN_UZ !== UZ) return;
          const r = await rnApi(L.api, offset);
          if (!r) break;
          UZ.sprawdzone++;
          rnDodajPoza(r.ads.filter(a => !RN_OPC.olx.sledzony(a)).map(a => [String(a.id), a.url || '']));
          let i = 0;
          for (; i < r.ads.length; i++) {
            if (widoczne() >= RN_NA_STRONE) { koniecPoz = offset + i; break; }
            const ad = r.ads[i], id = String(ad.id);
            if (juz.has(id) || wczesniej.has(id)) continue;
            const pasuje = tryb === 'oplacalne' ? !!(RD.o[id] && RD.o[id].w === 'k') : RN_OPC.olx.sledzony(ad);
            if (!pasuje) continue;
            const k = rnKlon(wzor, ad);
            lista.appendChild(k); juz.add(id); UZ.dodane++;
          }
          rnKarty();
          if (koniecPoz != null) break;
          offset += r.ads.length;
          if (r.ads.length < RN_NA_STRONE || (r.total != null && offset >= r.total)) { UZ.koniec = true; break; }
          rnPasek(rnIle);
        }
        if (offset >= RN_MAX_OFFSET) UZ.koniec = true;
        UZ.offset = koniecPoz ?? offset;
        M[L.strona] = { ids: [...document.querySelectorAll(RN_KARTY)].filter(k => k.style.display !== 'none').map(rnIdKarty).filter(Boolean), koniec: koniecPoz ?? offset };
        rnWirtZapisz(W);
      } catch (e) { UZ.blad = String(e && e.message || e); }
      finally { UZ.trwa = false; UZ.at = now(); rnPasek(rnIle); }
    }
    function rnUzOpis() {                               // linia w strefie akcji karty Radaru
      if (!RN_UZ || !RN_UZ.strona || rnPokaz() === 'wszystkie') return '';
      const n = [...document.querySelectorAll(RN_KARTY)].filter(k => k.style.display !== 'none').length;
      if (RN_UZ.trwa) return `Uzupełniam stronę: <b>${n}</b>/${RN_NA_STRONE} · sprawdzone dalsze strony OLX: <b>${RN_UZ.sprawdzone}</b>`;
      if (RN_UZ.niezgodna) return esc(RN_UZ.blad);
      if (RN_UZ.blad) return `Uzupełniono <b>${RN_UZ.dodane}</b> ofert z dalszych stron · ${esc(RN_UZ.blad)}`;
      if (RN_UZ.limit && n < RN_NA_STRONE) return `<b>${n}</b>/${RN_NA_STRONE} na stronie (sprawdzono 2 dalsze strony OLX, żeby nie przeciążać) ` +
        `<button type="button" data-rnsync="dalej" style="margin-left:4px;height:24px;padding:0 10px;border-radius:4px;cursor:pointer;background:transparent;color:${C.ink};font:700 11.5px ${FONT};border:1px solid ${C.ink}66">Szukaj dalej</button>`;
      if (RN_UZ.koniec && n < RN_NA_STRONE) return `To wszystkie pasujące oferty z tej listy (<b>${n}</b>)` + (RN_UZ.dodane ? ` · ${RN_UZ.dodane} z dalszych stron` : '');
      return RN_UZ.dodane ? `Strona pełna: <b>${n}</b> ofert · <b>${RN_UZ.dodane}</b> z dalszych stron` : '';
    }

    // ---------- strona ogłoszenia ----------
    const NAZWA_CZ = { procesor: 'Procesor', karta: 'Karta', RAM: 'RAM', dyski: 'Dysk', plyta: 'Płyta', zasilacz: 'Zasilacz', obudowa: 'Obudowa', reszta: 'Reszta (płyta, zasilacz, obudowa)' };
    function opisCzesci(k, pc) {
      if (k === 'procesor') return pc.cpu || '';
      if (k === 'karta') return pc.gpu || '';
      if (k === 'RAM') return pc.ram_gb ? `${pc.ram_gb} GB ${pc.ddr || ''}`.trim() : '';
      if (k === 'dyski') return (pc.dyski || []).map(d => `${d.typ || ''} ${d.gb >= 1000 ? d.gb / 1000 + ' TB' : d.gb + ' GB'}`.trim()).join(' + ');
      return '';
    }
    const modul = (tytul, nr, inner) => `<section style="background:${C.bg};border-radius:4px;box-shadow:inset 0 3px 0 ${C.hi},0 1px 3px ${C.shadow};padding:16px 18px;display:flex;flex-direction:column;gap:12px;color:${C.text}">` +
      `<div style="display:flex;align-items:center;justify-content:space-between;gap:8px"><h2 style="margin:0;font:700 16px ${FONT};color:${C.text}">${tytul}</h2>` +
      `<span style="font:600 10.5px ${FONT};color:${C.muted};background:${C.chip};border-radius:4px;padding:2px 6px">Radar · moduł ${nr}</span></div>${inner}</section>`;
    const kafel = (l, v, kol) => `<div style="display:flex;flex-direction:column;gap:2px;background:${C.chip};border-radius:4px;padding:10px 12px;min-width:0">` +
      `<span style="font-size:11.5px;color:${C.muted}">${l}</span><b style="font:700 18px ${FONT};color:${kol || C.text};white-space:nowrap">${v}</b></div>`;
    const wiersz = (id, o) => { const w = RN_W[o.w] || RN_W.p;
      return `<div style="display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 10px;padding:8px 0;border-top:1px solid ${C.line2}">` +
        `<a href="https://www.olx.pl${esc(o.u)}" style="font-size:13px;color:${C.text};text-decoration:none;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(o.t)}">${o.s === 'v' ? 'V · ' : ''}${esc(o.t)}</a>` +
        `<b style="font:700 13px ${FONT};text-align:right">${zl(o.cena)}</b>` +
        `<span style="font-size:11.5px;color:${C.muted}">${esc(o.m || '')}</span>` +
        `<span style="font-size:11.5px;text-align:right;color:${o.z > 0 ? (o.w === 'k' ? C.good : C.warnTxt) : C.muted}">zysk ${zlz(o.z)}</span></div>`; };

    function rnStrona() {
      const f = RD && ocena(location.href);
      const stary = document.getElementById('radar-moduly');
      if (!f) { if (stary) stary.remove(); return; }
      if (stary && stary.dataset.id === f[0]) return;
      if (stary) stary.remove();
      const [id, o] = f;
      // moduł 2: opłacalność
      const fl = (o.fl || []).map(x => (RD.fl || {})[x] || x);
      let h = modul('Opłacalność', 2,
        `<div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">${rnWerdykt(o)}<span style="font-size:12.5px;color:${C.muted}">pewność wyceny: <b style="color:${C.text}">${o.pc ? 'z części' : o.pw === 'srednia' ? 'średnia' : (o.pw || '–')}</b>${o.n ? ` · ${nf(o.n)} sprzedaży` : ''}</span></div>` +
        `<div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px">${kafel('Zysk', zlz(o.z), o.z > 0 ? C.good : o.z < 0 ? C.bad : C.text)}${kafel('Sprzedamy za', '~' + zl(o.v))}${kafel('Vs rynek', o.vs == null ? '–' : `${o.vs > 0 ? '+' : ''}${o.vs}%`)}</div>` +
        `<div style="font-size:12.5px;color:${C.soft};line-height:1.55">Koszt z dostawą ${zl(o.c || o.cena)}${o.d != null ? ` · podobne sprzedają się średnio w <b>${nf(Math.round(o.d))} dni</b>` : ''}` +
        `${fl.length ? `<br>Uwaga: ${fl.map(esc).join(', ')}` : ''}</div>`);
      // moduł 3: wycena części (komputery)
      if (o.pc && o.pc.czesci) {
        const cz = Object.entries(o.pc.czesci);
        h += modul('Wycena części zestawu', 3,
          `<div>${cz.map(([k, v]) => `<div style="display:grid;grid-template-columns:96px minmax(0,1fr) auto;gap:10px;padding:7px 0;border-top:1px solid ${C.line2};font-size:13px">` +
            `<span style="color:${C.muted};font-size:12px">${esc(NAZWA_CZ[k] || k)}</span><span>${esc(opisCzesci(k, o.pc))}</span><b>${zl(v)}</b></div>`).join('')}` +
          `<div style="display:grid;grid-template-columns:minmax(0,1fr) auto;padding:10px 0 0;border-top:2px solid ${C.text};font-size:13.5px"><b>Suma części osobno</b><b>${zl(o.pc.wartosc_czesci)}</b></div></div>` +
          `<div style="font-size:12.5px;background:${C.chip};border-radius:4px;padding:9px 12px;line-height:1.5">Koszt ${zl(o.c || o.cena)} → zysk z części <b style="color:${o.z > 0 ? C.good : C.bad}">${zlz(o.z)}</b>` +
          `${(o.pc.brakuje || []).length ? ` · brakuje: ${esc(o.pc.brakuje.join(', '))}` : ''}</div>`);
      }
      // moduł 1: te same części na OLX
      const grupy = [];
      const inne = ids => (ids || []).filter(x => x !== id && RD.o[x]).sort((a, b) => (RD.o[a].cena || 0) - (RD.o[b].cena || 0));
      if (o.k) grupy.push([o.p === 'komputery' ? 'Cały zestaw' : 'Ten sam model', inne(RD_KL[o.k])]);
      if (o.pc && o.pc.cpu_key) grupy.push([o.pc.cpu, inne(RD_KL['procesory|model|' + o.pc.cpu_key])]);
      if (o.pc && o.pc.gpu_key) grupy.push([o.pc.gpu, inne(RD_KL['karty_graficzne|model|' + o.pc.gpu_key])]);
      const sp = (RD.sp || {})[o.k] || [];
      const g = grupy.filter(x => x[1].length);
      let m1 = g.length ? g.map(([t, ids]) => `<div style="font:700 12.5px ${FONT};margin-top:4px">${esc(t)} · ${ids.length}</div>` +
        ids.slice(0, 5).map(x => wiersz(x, RD.o[x])).join('')).join('') : `<div style="font-size:12.5px;color:${C.muted}">Brak innych aktywnych ofert tej pozycji.</div>`;
      if (sp.length) m1 += `<div style="font:700 12.5px ${FONT};margin-top:4px">Ostatnio sprzedane</div>` +
        sp.map(([n, c, d, dni]) => `<div style="display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 10px;padding:6px 0;border-top:1px solid ${C.line2};font-size:12.5px">` +
          `<span>${esc(n)}</span><b>${zl(c)}</b><span style="font-size:11.5px;color:${C.muted}">${esc(d)}${dni != null ? ` · zeszło po ${nf(dni)} dniach` : ''}</span><span></span></div>`).join('');
      h += modul('Te same części na OLX', 1, m1 + `<a href="${PANEL_URL}/oferta?id=${encodeURIComponent(id)}" target="_blank" rel="noopener" style="font:700 12.5px ${FONT};color:${C.text}">Otwórz w Radarze ↗</a>`);

      const box = document.createElement('div');
      box.id = 'radar-moduly'; box.dataset.id = id;
      box.style.cssText = `display:flex;flex-direction:column;gap:14px;margin:16px 0;font:13px/1.45 ${FONT};position:relative`;
      box.innerHTML = skin(rnZnaczek().replace('top:-10px;right:14px', 'top:-12px;right:14px') + h);
      const cel = document.querySelector('[data-cy="ad_description"],[data-testid="ad_description"]');
      if (cel && cel.parentElement) cel.parentElement.insertBefore(box, cel);
      else {                                            // nie znalazł miejsca w treści: pływające okno z prawej
        box.style.cssText += `;position:fixed;right:16px;top:90px;bottom:16px;width:400px;overflow:auto;z-index:2147483645;margin:0;padding:12px 4px 12px 0`;
        document.body.appendChild(box);
      }
    }

    let rnCzeka = false;
    function rnOdswiez() {
      if (rnCzeka) return;
      rnCzeka = true;
      setTimeout(() => { rnCzeka = false; try { rnKarty(); rnStrona(); } catch (e) { /* strona OLX zmieniła układ – nic nie psujemy */ } }, 400);
    }
    async function radarNakladka(opc) {                 // błąd nakładki NIGDY nie zatrzymuje bota (pobieranie ofert)
      RN_OPC = opc || {};
      try { await radarNakladkaStart(); } catch (e) { note(`Radar na OLX: ${e && e.message || e}`, 'warn'); }
    }
    async function radarNakladkaStart() {
      if (get('rn_wylaczona', false) || typeof MutationObserver === 'undefined' || typeof DecompressionStream === 'undefined') return;
      rnOdswiez();                                     // pasek z przyciskiem od razu, oceny dojdą
      await wczytajOceny();
      rnOdswiez();
      setInterval(() => { if (RN_PO) { rnPoSync(); rnPasek(rnIle); } else if (RN_MSG || (RN_UZ && RN_UZ.trwa)) rnPasek(rnIle); }, 1000);   // karta postępu / komunikat
      new MutationObserver(rnOdswiez).observe(document.body, { childList: true, subtree: true });
      setInterval(async () => { const przed = RD && RD.t; await wczytajOceny(); if (RD && RD.t !== przed) {
        rnPrzebuduj(); rnOdswiez(); } }, 60e3);
    }
