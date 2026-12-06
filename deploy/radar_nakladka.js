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
        rzad.innerHTML = skin(rnWerdykt(o) + rnZysk(o) +
          `<span>sprzedamy za <b style="color:${C.text}">~${zl(o.v)}</b>${czemu(o) ? ' · ' + esc(czemu(o)) : ''}</span>`);
        rnWstawRzad(karta, rzad);
      }
      rnIle = document.querySelectorAll('[data-rn]:not([data-rn="-"]):not([data-rn="rzad"])').length;
      rnPasek(rnIle);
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
    const rnUkryj = () => !!get('rn_ukryj_poza', false);
    const rnKartyPoza = () => [...document.querySelectorAll('[data-cy="l-card"],[data-testid="l-card"]')].filter(k => k.dataset.rnpoza === '1');
    function rnUkryjPoza(ukryj) {                         // jedno kliknięcie: chowa / pokazuje oferty z działów spoza Radaru
      set('rn_ukryj_poza', !!ukryj);
      for (const k of rnKartyPoza()) k.style.display = ukryj ? 'none' : '';
    }
    function rnKartaPoza(karta) {
      karta.dataset.rnpoza = '1';
      if (rnUkryj()) karta.style.display = 'none';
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
    function rnStart() {                                  // synchronizacja z paska (przycisk albo „Ukryj nieśledzone”)
      const karty = document.querySelectorAll('[data-cy="l-card"],[data-testid="l-card"]').length;
      RN_PO = { przed: rnIle, karty };
      Promise.resolve(RN_OPC.sync.start()).then(w => {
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
    function rnStanSync() {                               // -> {krok 0..3, pct|null, tytul, opis, ton} albo null
      const sync = RN_OPC.sync, st = sync && sync.stan();
      if (!st || !RN_PO) return null;
      const T = now();
      if (!st.koniec) {
        if (st.faza === 'wysylam') return { krok: 1, pct: null, tytul: `Wysyłam ${nf(st.ofert)} ofert do Radaru…`, opis: st.nazwa || '' };
        const pct = st.strona ? Math.min(100, Math.round(100 * st.strona / Math.max(1, st.z))) : null;
        const zost = st.strona && st.start ? (T - st.start) / st.strona * Math.max(0, st.z - st.strona) : null;
        return { krok: 0, pct, tytul: `Synchronizuję: ${st.nazwa || 'ta kategoria'}`, stop: true,
                 opis: st.strona ? `strona <b>${st.strona}</b> z ${st.z} · <b>${nf(st.ofert)}</b> ofert` + (zost != null ? ` · zostało ~${czas(zost)}` : '') : 'łączę z OLX…' };
      }
      if (st.blad && !st.wyslane) return { krok: 0, pct: 0, ton: 'bad', tytul: 'Synchronizacja nie powiodła się', opis: esc(st.blad), znowu: true };
      const wynik = `wysłano <b>${nf(st.wyslane)}</b> ofert · <b>${nf(st.nowe)}</b> nowych w Radarze` + (st.przerwano ? ' · zatrzymano' : '') +
        (st.blad ? ` · <span style="color:${C.warn}">${esc(st.blad)}</span>` : '');
      if (!st.wyslane) return { krok: 3, pct: 100, ton: 'warn', tytul: st.przerwano ? 'Zatrzymano – nic nie wysłano' : 'Brak ofert z naszych działów', opis: wynik, znowu: true };
      const naStronie = (teraz, karty) => { const plus = teraz - RN_PO.przed;
        return `na tej stronie teraz <b style="color:${C.hi}">${teraz} z ${karty}</b> w Radarze` + (plus > 0 ? ` <b style="color:${C.hi}">(+${plus})</b>` : '') + ` · było ${RN_PO.przed}`; };
      if (RN_PO.gotowe) {
        return { krok: 3, pct: 100, ton: 'good', tytul: 'Gotowe – oceny zaktualizowane', znowu: true,
                 opis: `${wynik}<br>${naStronie(RN_PO.teraz, RN_PO.karty)}` };
      }
      if (RN_PO.timeout) return { krok: 3, pct: 100, ton: 'warn', tytul: 'Wysłano – oceny jeszcze się liczą', znowu: true,
                                  opis: `${wynik}<br>${naStronie(rnIle, RN_PO.karty)}<br>chmura nie skończyła w 30 min; oceny pojawią się same (sprawdzam co 3 min)` };
      return { krok: 2, pct: null, tytul: 'Zsynchronizowano – chmura liczy zysk…', opis: `${wynik}<br>${naStronie(rnIle, RN_PO.karty)}<br>` +
               `oceny zwykle w 2–10 min (kolejka w chmurze) · minęło ${czas(T - (st.koniecAt || T))}` };
    }
    async function rnPoSync() {                           // po wysłaniu: od razu „czeka na ocenę”, co 30 s nowe oceny, potem stan przed/po
      const st = RN_OPC.sync && RN_OPC.sync.stan();
      if (!st || !st.koniec || !RN_PO) return;
      if (!st.wyslane) { if (!RN_PO.zapisane) { RN_PO.zapisane = true; rnDodajPoza(st.poza); rnPrzebuduj(); rnKarty(); } return; }
      if (!RN_PO.zapisane) { RN_PO.zapisane = true; rnDodajCzekajace(st.oferty); rnDodajPoza(st.poza); rnPrzebuduj(); rnKarty(); }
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
    function rnKarta(k) {                                 // karta postępu (HTML)
      const kol = k.ton === 'bad' ? C.bad : k.ton === 'warn' ? C.warn : C.hi;
      const kroki = RN_KROKI.map((t, i) => {
        const zrob = i < k.krok || (k.krok === 3 && k.ton === 'good'), teraz = i === k.krok;
        const kropka = zrob ? `<span style="width:16px;height:16px;border-radius:50%;background:${C.hi};color:${C.text};display:inline-flex;align-items:center;justify-content:center">${ic('check', 10, 3)}</span>`
          : `<span style="width:16px;height:16px;border-radius:50%;box-sizing:border-box;border:2px solid ${teraz ? kol : C.ink + '55'};${teraz ? 'animation:rnPuls 1.6s infinite' : ''}"></span>`;
        return `<span style="display:inline-flex;align-items:center;gap:6px;opacity:${zrob || teraz ? 1 : .55};font-weight:${teraz ? 700 : 400}">${kropka}${t}</span>` +
          (i < 2 ? `<span style="flex:1;height:1px;min-width:12px;background:${i < k.krok ? C.hi : C.ink + '40'}"></span>` : '');
      }).join('');
      const pasy = `background-image:linear-gradient(45deg,rgba(255,255,255,.22) 25%,transparent 25%,transparent 50%,rgba(255,255,255,.22) 50%,rgba(255,255,255,.22) 75%,transparent 75%);background-size:28px 28px;animation:rnPasy 1s linear infinite`;
      const pasek = k.pct == null
        ? `<div style="position:relative;height:8px;border-radius:4px;background:${C.ink}2e;overflow:hidden"><div style="position:absolute;inset:0 auto 0 0;width:40%;border-radius:4px;background:${kol};animation:rnFala 1.3s ease-in-out infinite"></div></div>`
        : `<div style="height:8px;border-radius:4px;background:${C.ink}2e;overflow:hidden"><div data-rnpb style="height:100%;width:${k.pct}%;border-radius:4px;background-color:${kol};${k.krok < 3 ? pasy : ''}"></div></div>`;
      const btn = (co, t, jasny) => `<button type="button" data-rnsync="${co}" style="height:28px;padding:0 12px;border-radius:4px;cursor:pointer;white-space:nowrap;` +
        `background:${jasny ? C.hi : 'transparent'};color:${jasny ? C.text : C.ink};font:700 12px ${FONT};border:${jasny ? '0' : `1px solid ${C.ink}66`}">${t}</button>`;
      return `<div style="display:flex;flex-direction:column;gap:10px;width:100%">` +
        `<div style="display:flex;align-items:center;gap:8px;font-size:11.5px">${kroki}</div>` +
        `<div style="display:flex;align-items:center;gap:10px"><b style="font-size:14px;flex:1">${esc(k.tytul)}</b>` +
          (k.pct != null && k.krok < 3 ? `<b data-rnpct style="color:${kol};font:700 14px ${MONO}">${k.pct}%</b>` : '') + `</div>` +
        pasek +
        `<div style="display:flex;align-items:flex-end;gap:10px"><span data-rnopis style="flex:1;opacity:.9;line-height:1.45">${k.opis}</span>` +
          (k.stop ? btn('stop', 'Zatrzymaj') : '') + (k.znowu ? btn('start', 'Synchronizuj ponownie', true) + btn('zamknij', '✕') : '') + `</div></div>`;
    }
    function rnPasek(ile) {
      let p = document.getElementById('radar-pasek');
      const karty = document.querySelectorAll('[data-cy="l-card"],[data-testid="l-card"]').length;
      const sync = RN_OPC.sync, st = sync && sync.stan(), mozna = sync && sync.mozna();
      const k = rnStanSync();
      if (!karty && !k) { if (p) p.remove(); return; }
      if (!p) {
        rnCss();
        p = document.createElement('div'); p.id = 'radar-pasek';
        p.addEventListener('click', e => {
          const b = e.target.closest && e.target.closest('button'); if (!b || !RN_OPC.sync) return;
          const co = b.dataset.rnsync;
          if (co === 'start') rnStart();
          else if (co === 'stop') RN_OPC.sync.stop();
          else if (co === 'zamknij') RN_PO = null;
          else if (co === 'zwin' || co === 'rozwin') { set('rn_pasek_zwiniety', co === 'zwin'); p._rnHtml = ''; p.dataset.rnsig = ''; rnPasek(rnIle); return; }
          else if (co === 'ukryj') {
            const ukryj = !rnUkryj(); rnUkryjPoza(ukryj);
            const n = rnKartyPoza().length, st2 = RN_OPC.sync.stan();
            if (!ukryj) rnMsg(n ? `Pokazano ${n} ofert z działów, których nie śledzimy` : 'Nieśledzone będą widoczne');
            else if (n) rnMsg(`Schowano ${n} ofert z działów, których nie śledzimy (zasilacze, wentylatory itd.)`);
            else if (RN_OPC.sync.mozna() && !(st2 && !st2.koniec)) { rnMsg('Rozpoznaję działy ofert – synchronizuję tę listę, nieśledzone schowają się same'); rnStart(); }
            else rnMsg('Nieśledzone schowają się, gdy tylko ich dział będzie znany');
          }
          setTimeout(() => rnPasek(rnIle), 300);
        });
        document.body.appendChild(p);
      }
      if (get('rn_pasek_zwiniety', false)) {              // v3.18: zwinięty do małej zakładki (strzałka w lewym dolnym rogu paska)
        p.style.cssText = `position:fixed;right:16px;bottom:16px;z-index:2147483646;border-radius:4px;box-shadow:0 4px 16px ${C.shadow}`;
        p.dataset.rnsig = '';
        const kup = RD ? [...document.querySelectorAll('[data-cy="l-card"],[data-testid="l-card"]')]
          .filter(x => x.dataset.rn && RD.o[x.dataset.rn] && RD.o[x.dataset.rn].w === 'k').length : 0;
        const co = k && k.pct != null && k.krok < 3 ? ` · ${k.pct}%` : k && k.krok < 3 ? ' · synchronizuję…' : ` · ${ile}/${karty}` + (kup ? ` · <b style="color:#4ADE80">${kup} kupuj</b>` : '');
        const h = `<button type="button" data-rnsync="rozwin" title="Pokaż pasek Radaru" style="display:flex;align-items:center;gap:6px;height:32px;padding:0 12px 0 8px;border:0;border-radius:4px;cursor:pointer;` +
          `background:${C.acc};color:${C.ink};font:700 12.5px ${FONT}"><span style="font-size:15px;line-height:1">‹</span><span style="color:${C.hi};display:flex">${ic('check', 14, 2.6)}</span>Radar${co}</button>`;
        if (p._rnHtml !== h) { p._rnHtml = h; p.innerHTML = skin(h); }
        return;
      }
      const RN_ZWIN = `<button type="button" data-rnsync="zwin" title="Schowaj pasek" style="position:absolute;left:-11px;bottom:-11px;width:24px;height:24px;padding:0;` +
        `border-radius:50%;border:2px solid ${C.ink};background:${C.acc};color:${C.ink};cursor:pointer;display:flex;align-items:center;justify-content:center;` +
        `font:700 15px/1 ${FONT};box-shadow:0 2px 6px ${C.shadow}">›</button>`;
      p.style.cssText = `position:fixed;right:16px;bottom:16px;z-index:2147483646;display:flex;align-items:center;flex-wrap:wrap;gap:10px;` +
        `max-width:calc(100vw - 120px);${k ? 'width:440px;box-sizing:border-box;padding:14px 16px;' : 'padding:8px 10px 8px 14px;'}` +
        `background:${C.acc};color:${C.ink};border-radius:4px;font:12.5px ${FONT};box-shadow:0 4px 16px ${C.shadow}`;
      if (k) {                                            // ten sam krok: tylko pasek i opis (płynne przesuwanie)
        const sig = `${k.krok}|${k.ton || ''}|${k.pct == null}|${k.tytul}`;
        const opisEl = p.dataset.rnsig === sig && p.querySelector('[data-rnopis]');
        if (opisEl) {
          const fill = p.querySelector('[data-rnpb]'); if (fill && k.pct != null) fill.style.width = k.pct + '%';
          const pc = p.querySelector('[data-rnpct]'); if (pc) pc.textContent = k.pct + '%';
          if (opisEl.innerHTML !== k.opis) opisEl.innerHTML = k.opis;
          return;
        }
        p.dataset.rnsig = sig; p._rnHtml = '';
        p.innerHTML = skin(rnKarta(k)) + RN_ZWIN;
        return;
      }
      p.dataset.rnsig = '';
      if (RN_MSG && now() - RN_MSG.at > 10e3) RN_MSG = null;
      const kupuj = RD ? [...document.querySelectorAll('[data-cy="l-card"],[data-testid="l-card"]')]
        .filter(x => x.dataset.rn && RD.o[x.dataset.rn] && RD.o[x.dataset.rn].w === 'k').length : 0;
      const at = RD ? Date.parse(RD.t || '') || 0 : 0;
      let h = `<span style="color:${C.hi};display:flex">${ic('check', 16, 2.4)}</span>` +
        (RD ? `<span>Radar na tej stronie: <b style="color:${C.hi}">${ile} z ${karty}</b> w bazie` + (rnIleCzeka() ? ` (<b>${rnIleCzeka()}</b> czeka na ocenę)` : '') +
              ` · <b>${kupuj}</b> do kupienia · oceny sprzed <b>${at ? age(at) : '?'}</b></span>`
            : `<span>Radar: wczytuję oceny…</span>`);
      const nPoza = rnKartyPoza().length;
      if (nPoza || mozna) h += `<button type="button" data-rnsync="ukryj" style="height:30px;padding:0 12px;border-radius:4px;cursor:pointer;background:transparent;color:${C.ink};` +
        `font:700 12.5px ${FONT};border:1px solid ${C.ink}66">${rnUkryj() ? `Pokaż nieśledzone${nPoza ? ` (${nPoza})` : ''}` : `Ukryj nieśledzone${nPoza ? ` (${nPoza})` : ''}`}</button>`;
      if (mozna && !(st && !st.koniec)) h += `<button type="button" data-rnsync="start" style="height:30px;padding:0 12px;border:0;border-radius:4px;cursor:pointer;` +
        `background:${C.hi};color:${C.text};font:700 12.5px ${FONT}">Synchronizuj tę kategorię (do 25 stron)</button>`;
      if (RN_MSG) h += `<span style="flex-basis:100%;display:flex;align-items:center;gap:6px;padding-top:6px;border-top:1px solid ${C.ink}33;color:${C.hi};font-weight:700">` +
        `${ic('check', 14, 2.6)}${esc(RN_MSG.t)}</span>`;
      h = skin(h) + RN_ZWIN;
      if (p._rnHtml !== h) { p._rnHtml = h; p.innerHTML = h; }
    }
    function rnPrzebuduj() {                              // nowe oceny: karty od nowa
      RN_CZ = null; RN_PZ = null; rnCzekajace();                      // ocenione przez chmurę -> już nie „czeka”
      document.querySelectorAll('#radar-moduly,[data-rn="rzad"],[data-rnz]').forEach(e => e.remove());
      document.querySelectorAll('[data-rn]').forEach(e => { delete e.dataset.rn; e.style.boxShadow = ''; });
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
      setInterval(() => { if (RN_PO) { rnPoSync(); rnPasek(rnIle); } else if (RN_MSG) rnPasek(rnIle); }, 1000);   // karta postępu / komunikat
      new MutationObserver(rnOdswiez).observe(document.body, { childList: true, subtree: true });
      setInterval(async () => { const przed = RD && RD.t; await wczytajOceny(); if (RD && RD.t !== przed) {
        rnPrzebuduj(); rnOdswiez(); } }, 60e3);
    }
