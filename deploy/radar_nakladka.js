    // =========================================================================
    //  NAKŁADKA RADARU NA STRONIE OLX (v3.9) – deploy/radar_nakladka.js, wklejana w miejsce __RADAR_NAKLADKA__.
    //  Projekt: Claude Design „Radar na OLX – podgląd ofert i Zaproponuj” (ekrany 1–2). Dane: plik ocen z chmury
    //  (src/oceny.py, szuflada „oceny”) – zarobek i werdykt DOKŁADNIE jak na stronie Radaru (src/werdykt.py).
    //  Lista ofert: oferta z bazy -> „Zsynchronizowane”, ramka w kolorze werdyktu, zarobek, „Cena OLX” i „Allegro Lokalnie”.
    //  Strona ogłoszenia: Opłacalność, Wycena części (komputery), Te same części na OLX.
    //  Do OLX wysyła TYLKO to, co kliknie człowiek: v3.31 „Negocjuj” / dymek na karcie = jedna propozycja ceny albo jedna
    //  wiadomość „Kupuję od ręki” przez stronę OLX (ogłoszenie w karcie w tle, karta się zamyka). Nigdy hurtem.
    //  v3.34: wspólny rejestr negocjacji (negocjacje.json w repo z danymi) – powtórka na tej samej ofercie tylko po „Wyślij mimo to”.
    //  v3.36: negocjacja na KAŻDEJ karcie listy (też spoza bazy – cena z karty OLX) i na stronie ogłoszenia; ukrywanie reklam
    //         OLX (tylko wygląd: CSS + oznaczanie węzłów, żadnych blokad sieci; GM rn_adblock, domyślnie włączone).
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

    // ---------- v3.31: „Negocjuj” i „Kupuję od ręki” na karcie listy ----------
    // Klik = od razu jedna propozycja / jedna wiadomość (bez dodatkowego potwierdzania – kliknięcie JEST decyzją). API OLX
    // wymaga podpisu przeglądarki (x-fingerprint), którego nie podrabiamy – dlatego robi to sama strona OLX: ogłoszenie
    // otwiera się w karcie w tle i wtyczka klika to, co kliknąłby człowiek:
    //   negocjacja: „Negocjuj cenę” -> pole name="price proposal" -> „Zaproponuj cenę” (send-proposal-button)
    //   wiadomość:  „Napisz wiadomość” (jeśli pola nie widać) -> textarea name="message.text" -> „Submit message”
    // GM rn_neg_plan = {typ: 'neg'|'msg', tok, id, kwota, t} (zlecenie dla karty w tle, ważne 2 min, jednorazowe);
    // GM rn_neg / rn_msg = { id: {k?, t, ok: true|false, blad?} } – wynik, pokazywany na karcie (30 dni).
    const RN_NEG = { min: 0.7, waznoscMs: 120e3, limitMs: 60e3, tekst: 'Kupuję od ręki' };
    const rnNegMin = cena => Math.ceil(cena * RN_NEG.min - 1e-9);
    const rnNegKlucz = typ => (typ === 'msg' ? 'rn_msg' : 'rn_neg');
    function rnNegStan(typ = 'neg') {
      const m = get(rnNegKlucz(typ), {}) || {}, T = now(); let zm = false;
      for (const [id, v] of Object.entries(m)) if (!v || T - v.t > 30 * 864e5) { delete m[id]; zm = true; }
      if (zm) set(rnNegKlucz(typ), m);
      return m;
    }
    // v3.34: WSPÓLNY rejestr wysłanych propozycji / wiadomości – plik negocjacje.json w prywatnym repo z danymi (to samo
    // co bot: CHM.repo). Widzą go wszystkie urządzenia i cały zespół: drugi klik na tej samej ofercie (u kogokolwiek)
    // nie wysyła od razu, tylko pokazuje „już negocjowano … · Wyślij mimo to”. Format: {id: [{typ, k, p, kto, u, t}]}.
    // Odczyt co 2 min (1 lekkie zapytanie), zapis po udanej wysyłce (konflikt -> ponów; brak sieci -> kolejka).
    const RN_REJ = { plik: 'negocjacje.json', coMs: 120e3, dni: 90 };
    const rnLos = n => Math.random().toString(36).slice(2, 2 + n);
    const rnUrz = () => { let u = get('rn_urz', ''); if (!u) { u = rnLos(8); set('rn_urz', u); } return u; };
    const rnKto = () => { let k = get('rn_kto', ''); if (!k) { k = 'urządzenie ' + rnUrz().slice(0, 4); set('rn_kto', k); } return k; };
    const rnRej = () => get('rn_rej', {}) || {};
    const rnB64Txt = s => new TextDecoder().decode(unb64(String(s || '').replace(/\s/g, '')));
    const rnTxtB64 = s => b64(new TextEncoder().encode(s));
    const rnRejUrl = () => `${GH_API}/repos/${CHM.repo}/contents/${RN_REJ.plik}`;
    async function rnRejWczytaj(sila) {               // -> {d, sha} albo null (bez sieci: zostaje kopia z pamięci)
      if (!sila && now() - (+get('rn_rej_at', 0) || 0) < RN_REJ.coMs) return { d: rnRej(), sha: null };
      set('rn_rej_at', now());
      const r = await gh('GET', rnRejUrl(), null, null, 15000);
      if (r.status === 404) { set('rn_rej', {}); return { d: {}, sha: null }; }
      if (r.status !== 200) return null;
      try { const j = JSON.parse(r.text); const d = JSON.parse(rnB64Txt(j.content)) || {}; set('rn_rej', d); return { d, sha: j.sha }; }
      catch (e) { return null; }
    }
    async function rnRejZapisz(nowe) {                  // nowe = [{id, wpis}] -> true, gdy w repo
      for (let proba = 0; proba < 4; proba++) {
        const w = await rnRejWczytaj(true);
        if (w) {
          const d = { ...w.d }, T = now();
          for (const [id, l] of Object.entries(d)) { const f = (l || []).filter(x => x && T - x.t < RN_REJ.dni * 864e5); if (f.length) d[id] = f; else delete d[id]; }
          for (const { id, wpis } of nowe) if (!(d[id] || []).some(x => x.u === wpis.u && x.t === wpis.t && x.typ === wpis.typ)) d[id] = [...(d[id] || []), wpis].slice(-10);
          const tresc = JSON.stringify({ message: `Radar: ${nowe.length === 1 ? `${nowe[0].wpis.typ === 'msg' ? 'wiadomość' : 'negocjacja'} ${nowe[0].id}` : `${nowe.length} negocjacji`} (${nowe[0].wpis.kto})`,
                                         content: rnTxtB64(JSON.stringify(d)), ...(w.sha ? { sha: w.sha } : {}) });
          const r = await gh('PUT', rnRejUrl(), tresc, { 'Content-Type': 'application/json' }, 20000);
          if (r.status === 200 || r.status === 201) { set('rn_rej', d); return true; }
          if (r.status === 401 || r.status === 403) break;
        }
        await new Promise(res => setTimeout(res, 800 + Math.random() * 2200));
      }
      return false;
    }
    async function rnRejDodaj(id, typ, v) {             // po udanej wysyłce: do rejestru (a gdy się nie da – do kolejki)
      const wpis = { typ, ...(typ === 'neg' ? { k: v.k, ...(v.p ? { p: v.p } : {}) } : {}), kto: rnKto(), u: rnUrz(), t: v.t || now() };
      const lok = rnRej(); lok[id] = [...(lok[id] || []), wpis]; set('rn_rej', lok);      // od razu widać u nas
      const q = [...(get('rn_rej_kolejka', []) || []), { id, wpis }].slice(-50);
      set('rn_rej_kolejka', q);
      if (await rnRejZapisz(q)) set('rn_rej_kolejka', []);
    }
    let rnRejSyncT = 0;
    async function rnRejSync() {                        // co 2 min: świeży rejestr + dosłanie kolejki
      if (now() - rnRejSyncT < RN_REJ.coMs) return;
      rnRejSyncT = now();
      const q = get('rn_rej_kolejka', []) || [];
      if (q.length) { if (await rnRejZapisz(q)) set('rn_rej_kolejka', []); }
      else await rnRejWczytaj(true);
      rnNegOdswiezKarty();
    }
    // wcześniejsze UDANE wysyłki tej oferty (tego typu): rejestr wspólny + lokalne, jeszcze nie w rejestrze
    function rnNegWczesniej(id, typ) {
      const l = (rnRej()[id] || []).filter(x => x && x.typ === typ);
      const v = rnNegStan(typ)[id];
      if (v && v.ok === true && !l.some(x => x.u === rnUrz() && Math.abs(x.t - v.t) < 5 * 60e3))
        l.push({ typ, k: v.k, p: v.p, kto: rnKto(), u: rnUrz(), t: v.t });
      return l.sort((a, b) => b.t - a.t);
    }
    const rnTemu = t => { const m = Math.max(0, Math.round((now() - t) / 60e3));
      return m < 1 ? 'przed chwilą' : m < 60 ? `${m} min temu` : m < 48 * 60 ? `${Math.round(m / 60)} h temu` : `${Math.round(m / 1440)} dni temu`; };
    const rnKtoOpis = x => (x.u === rnUrz() ? 'to urządzenie' : x.kto || 'ktoś z zespołu');
    const rnWpisOpis = x => `${x.typ === 'msg' ? '„Kupuję od ręki”' : `${zl(x.k)}${x.p ? ` (−${x.p}%)` : ''}`} · ${rnKtoOpis(x)} · ${rnTemu(x.t)}`;

    // v3.33: status krótki (karta nie zmienia kształtu), pełny opis w podpowiedzi po najechaniu
    const rnNegDlugi = (v, typ) => !v ? '' : v.ok === true ? (typ === 'msg' ? 'Wysłano wiadomość „Kupuję od ręki”' : `Zaproponowano ${zl(v.k)}${v.p ? ` (−${v.p}%)` : ''}`)
      : v.ok === false ? `Nie wysłano${typ === 'msg' ? ' wiadomości' : ` ${zl(v.k)}`}: ${v.blad || '?'}${v.krok ? ` (ostatni krok: ${v.krok})` : ''}`
      : `Wysyłam${typ === 'msg' ? ' wiadomość' : ` ${zl(v.k)}`}…${v.krok ? ` (${v.krok})` : ''}`;
    const rnNegKrotki = (v, typ) => !v ? '' : v.ok === true ? (typ === 'msg' ? '✓ 💬' : `✓ ${zl(v.k)}`) : v.ok === false ? (typ === 'msg' ? '✗ 💬' : '✗') : '⏳';
    const rnNegOpis = (v, typ = 'neg') => rnNegKrotki(v, typ);
    // v3.35: na karcie WIDAĆ, kto złożył ofertę i jaką cenę zaproponował („Ania: 400 zł”), a cała karta ma fioletową ramkę
    const RN_NEG_KOLOR = { ring: '#7C3AED', bg: '#EDE9FE', ink: '#4C1D95', glow: '0 0 16px 3px rgba(124,58,237,.40)' };
    const rnNegZrobione = id => rnNegWczesniej(id, 'neg').length + rnNegWczesniej(id, 'msg').length > 0;
    const rnNegOpisy = id => {
      const w = [], tyt = [];
      for (const typ of ['neg', 'msg']) {
        const v = rnNegStan(typ)[id], wcz = rnNegWczesniej(id, typ);
        if (v && v.ok !== true) { w.push(`<span style="white-space:nowrap;font-weight:700;color:${v.ok === false ? C.bad : C.text}">${rnNegKrotki(v, typ)}</span>`); tyt.push(rnNegDlugi(v, typ)); }   // wysyła się / błąd
        if (wcz.length && !(v && v.ok == null)) {                                                                  // już wysłane (gdziekolwiek)
          const x = wcz[0], kto = esc(x.kto || 'ktoś z zespołu');
          w.push(`<span style="display:inline-flex;align-items:center;gap:4px;white-space:nowrap;background:${RN_NEG_KOLOR.bg};color:${RN_NEG_KOLOR.ink};` +
            `border-radius:4px;padding:4px 9px;font:700 13px ${FONT}">${typ === 'msg' ? `💬 ${kto}: od ręki` : `🤝 ${kto}: ${zl(x.k)}${x.p ? ` <span style="font-weight:400">(−${x.p}%)</span>` : ''}`}` +
            `${wcz.length > 1 ? ` <span style="font-weight:400">+${wcz.length - 1}</span>` : ''}</span>`);
          tyt.push(`${typ === 'msg' ? 'Napisano „Kupuję od ręki”' : 'Zaproponowano'}: ` + wcz.map(rnWpisOpis).join('; '));
        }
      }
      if (!w.length) return '';
      return `<span title="${esc(tyt.join(' · '))}" style="display:inline-flex;flex-wrap:wrap;align-items:center;gap:6px">${w.join('')}</span>`;
    };
    function rnNegRamka(karta, id) {                     // ramka karty: fioletowa = już negocjowana, inaczej kolor werdyktu
      if (!karta) return;
      if (karta.dataset.rnramka == null) karta.dataset.rnramka = karta.style.boxShadow || '';
      karta.style.boxShadow = rnNegZrobione(id) ? `0 0 0 4px ${RN_NEG_KOLOR.ring}, ${RN_NEG_KOLOR.glow}` : karta.dataset.rnramka;
    }
    // v3.34: oferta już negocjowana / napisana -> zamiast wysyłać: okienko z historią i „Wyślij mimo to” (nad kartą)
    function rnNegPytaj(box, typ, proc, wcz) {
      for (const p of document.querySelectorAll('[data-rnnegpyt]')) p.remove();
      const pop = document.createElement('span');
      pop.dataset.rnnegpyt = '1';
      let poz = 'position:absolute;left:0;bottom:calc(100% + 6px)';
      try { const r = box.getBoundingClientRect(); if (r && r.width) poz = `position:fixed;left:${Math.max(8, Math.round(r.left))}px;` +
        (r.top > 190 ? `bottom:${Math.round(window.innerHeight - r.top + 6)}px` : `top:${Math.round(r.bottom + 6)}px`); } catch (e) { /* jak wyżej */ }
      pop.style.cssText = `${poz};z-index:2147483640;display:flex;flex-direction:column;gap:8px;width:330px;max-width:90vw;box-sizing:border-box;` +
        `background:#fff;color:${C.text};border:2px solid ${C.text};border-radius:6px;padding:10px 12px;box-shadow:0 6px 18px ${C.shadow};font:400 13px/1.4 ${FONT};white-space:normal;cursor:default`;
      const k = typ === 'msg' ? null : rnNegKwota(RN_NEG_DANE[box.dataset.rnneg].o.cena, proc);
      const naglowek = typ === 'msg' ? 'Już pisaliśmy „Kupuję od ręki” do tego sprzedającego:' : 'Ta oferta była już negocjowana:';
      const el = (rodzic, tag, css, txt) => { const x = document.createElement(tag); x.style.cssText = css; if (txt) x.textContent = txt; rodzic.appendChild(x); return x; };
      el(pop, 'b', `font:700 13.5px ${FONT}`, naglowek);
      for (const x of wcz.slice(0, 4)) el(pop, 'span', '', '• ' + rnWpisOpis(x));
      const rzad = el(pop, 'span', 'display:flex;gap:8px;flex-wrap:wrap;margin-top:2px');
      const mimo = el(rzad, 'button', `font:700 13.5px ${FONT};color:#fff;background:${C.text};border:0;border-radius:4px;padding:8px 12px;cursor:pointer`,
        `Wyślij mimo to${typ === 'msg' ? '' : ` ${zl(k)} (−${proc}%)`}`);
      mimo.setAttribute('type', 'button'); mimo.dataset.rnmimo = typ === 'msg' ? 'msg' : 'neg:' + proc;
      const nie = el(rzad, 'button', `font:700 13.5px ${FONT};color:${C.text};background:#fff;border:2px solid ${C.text};border-radius:4px;padding:6px 12px;cursor:pointer`, 'Anuluj');
      nie.setAttribute('type', 'button'); nie.dataset.rnanuluj = '1';
      for (const b of [mimo, nie]) b.addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); rnNegKlik(b); });
      box.appendChild(pop);
      setTimeout(() => { try { pop.remove(); } catch (e) { /* już zamknięte */ } }, 20e3);
      return pop;
    }
    const RN_IKONA_DYMEK = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round" aria-hidden="true">' +
      '<path d="M4 4h16v12H9l-5 4z"/></svg>';
    // v3.32: 5 przycisków −10…−30% zamiast pola kwoty. OLX łapie kliknięcie w całą kartę (link rozciągnięty na kartę)
    // i od razu wchodził w ogłoszenie – dlatego blok leży NAD kartą (z-index) i kliknięcia przejmujemy jako pierwsi
    // (window, faza przechwytywania), zanim dostanie je OLX.
    const RN_NEG_PROC = [10, 15, 20, 25, 30];
    const rnNegKwota = (cena, p) => Math.max(rnNegMin(cena), Math.ceil(cena * (100 - p) / 100 - 1e-9));   // zawsze w górę do pełnych zł
    const RN_NEG_DANE = {};                             // id -> {o, href} dla przechwytywania kliknięć
    function rnNegKlik(cel) {                            // przycisk z bloku -> akcja; true = nasz przycisk
      const b = cel && cel.closest && cel.closest('[data-rnnegp],[data-rnmsg],[data-rnmimo],[data-rnanuluj]');
      const box = b && b.closest('[data-rnneg]');
      if (!box) return false;
      const id = box.dataset.rnneg, d = RN_NEG_DANE[id];
      if (!d) return true;
      const pyt = b.closest('[data-rnnegpyt]');
      if (b.dataset.rnanuluj) { if (pyt) pyt.remove(); return true; }
      const mimo = b.dataset.rnmimo || '';                // „Wyślij mimo to” z okienka
      const typ = mimo ? (mimo === 'msg' ? 'msg' : 'neg') : b.dataset.rnmsg ? 'msg' : 'neg';
      const proc = typ === 'msg' ? null : +(mimo ? mimo.split(':')[1] : b.dataset.rnnegp);
      if (pyt) pyt.remove();
      const v = rnNegStan(typ)[id];
      if (v && v.ok == null && now() - v.t < RN_NEG.limitMs) return true;      // już się wysyła – drugi klik nic nie robi
      const wcz = mimo ? [] : rnNegWczesniej(id, typ);
      if (wcz.length) { rnNegPytaj(box, typ, proc, wcz); return true; }        // v3.34: już było (tu / inne urządzenie / zespół)
      rnNegWyslij(typ, id, d.href, typ === 'msg' ? null : rnNegKwota(d.o.cena, proc), proc);
      const st = box.querySelector('[data-rnnegs]'); if (st) st.innerHTML = rnNegOpisy(id);
      rnNegOdswiezKarty();
      return true;
    }
    let rnNegSluchacz = false;
    function rnNegSluchaj() {
      if (rnNegSluchacz || typeof window === 'undefined' || !window.addEventListener) return;
      rnNegSluchacz = true;
      const zlap = e => {
        const al = e.target && e.target.closest && e.target.closest('[data-rnal]');
        if (al) {                                       // v3.36: link do Allegro Lokalnie na karcie OLX – nowa karta, nie ogłoszenie OLX
          e.preventDefault(); e.stopPropagation(); if (e.stopImmediatePropagation) e.stopImmediatePropagation();
          if (e.type === 'click' && typeof window.open === 'function') window.open(al.dataset.rnal, '_blank', 'noopener');
          return;
        }
        const nasz = e.target && e.target.closest && e.target.closest('[data-rnneg]');
        if (!nasz) return;
        e.preventDefault(); e.stopPropagation(); if (e.stopImmediatePropagation) e.stopImmediatePropagation();
        if (e.type === 'click') rnNegKlik(e.target);
      };
      for (const t of ['click', 'pointerdown', 'mousedown', 'pointerup', 'mouseup', 'auxclick']) window.addEventListener(t, zlap, true);
      window.addEventListener('scroll', () => { for (const p of document.querySelectorAll('[data-rnnegpyt]')) p.remove(); }, { passive: true });   // okienko „mimo to” nie wisi w powietrzu
    }
    // v3.36: cena tej pozycji na Allegro Lokalnie (oceny.json.gz → "al": {klucz: [mediana, najtaniej, url, n]})
    function rnAl(k) {
      const a = k && RD && RD.al && RD.al[k];
      return a && a[0] && /^https:\/\/allegrolokalnie\.pl\//.test(a[2] || '') ? { med: a[0], min: a[1], url: a[2], n: a[3] || 0 } : null;
    }
    const rnAlJest = () => !!(RD && RD.al && Object.keys(RD.al).length);   // plik ocen ma ceny AL (inaczej nie pokazujemy „–”)
    function rnAlPill(k) {                              // v3.37: osobna kategoria ceny obok „Cena OLX” – zawsze widoczna, gdy są dane AL
      const a = rnAl(k);
      if (!a) return rnAlJest() ? `<span title="Brak ofert tej pozycji na Allegro Lokalnie" style="white-space:nowrap">Allegro Lokalnie <b>–</b></span>` : '';
      rnNegSluchaj();
      const tip = `Allegro Lokalnie: mediana ${zl(a.med)} z ${nf(a.n)} ofert${a.min ? ` · najtaniej ${zl(a.min)}` : ''}${a.n < 3 ? ' (mało danych)' : ''} – kliknij, żeby otworzyć reprezentatywne ogłoszenie`;
      return `<span data-rnal="${esc(a.url)}" title="${esc(tip)}" style="cursor:pointer;border:1px solid #FF5A00;color:#B33F00;border-radius:4px;padding:1px 6px;white-space:nowrap">` +
        `Allegro Lokalnie <b>~${zl(a.med)}</b>${a.n < 3 ? '?' : ''} ↗</span>`;
    }
    function rnNegBlok(id, o, href) {
      rnNegSluchaj();
      RN_NEG_DANE[id] = { o, href };
      const box = document.createElement('span');
      box.dataset.rnneg = id;
      box.style.cssText = `position:relative;z-index:5;display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap;cursor:default;margin:2px 0`;
      const el = (tag, css, txt) => { const x = document.createElement(tag); x.style.cssText = css; if (txt) x.textContent = txt; box.appendChild(x); return x; };
      for (const p of (o.cena > 0 ? RN_NEG_PROC : [])) {   // v3.36: bez ceny (zamiana, za darmo, brak) – tylko dymek
        const k = rnNegKwota(o.cena, p);
        const b = el('button', `font:700 14px ${FONT};color:#fff;background:${C.text};border:0;border-radius:4px;padding:8px 14px;min-height:36px;cursor:pointer`, `−${p}%`);
        b.setAttribute('type', 'button'); b.dataset.rnnegp = String(p);
        b.setAttribute('title', `Zaproponuj od razu ${nf(k)} zł (−${p}% z ${nf(Math.round(o.cena))} zł)`);
        b.addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); rnNegKlik(b); });
      }
      const dym = el('button', `display:inline-flex;align-items:center;justify-content:center;width:42px;height:36px;margin-left:4px;color:${C.text};background:#fff;border:2px solid ${C.text};border-radius:4px;padding:0;cursor:pointer`);
      dym.setAttribute('type', 'button'); dym.dataset.rnmsg = '1';
      dym.setAttribute('title', `Napisz sprzedającemu „${RN_NEG.tekst}” (od razu)`); dym.setAttribute('aria-label', `Napisz „${RN_NEG.tekst}”`);
      dym.innerHTML = RN_IKONA_DYMEK;
      dym.addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); rnNegKlik(dym); });
      const st = el('span', 'font-size:13px;margin-left:2px;display:inline-flex;min-width:64px');
      st.dataset.rnnegs = '1';
      st.innerHTML = rnNegOpisy(id);
      return box;
    }
    function rnNegWyslij(typ, id, href, k, proc) {
      const m = rnNegStan(typ); m[id] = { k, t: now(), ...(proc ? { p: proc } : {}) }; set(rnNegKlucz(typ), m);
      set('rn_neg_plan', { typ, tok: tokenZ(href), id, kwota: k, t: now() });
      let tab = null;
      try { tab = typeof GM_openInTab === 'function' ? GM_openInTab(href, { active: false, loadInBackground: true, insert: true, setParent: true }) : window.open(href, '_blank'); }
      catch (e) { tab = null; }
      const start = now();
      const iv = setInterval(() => {                    // czekamy na wynik z karty w tle i ją zamykamy
        const v = rnNegStan(typ)[id];
        const koniec = v && v.ok != null;
        if (!koniec && now() - start < RN_NEG.limitMs) return;
        clearInterval(iv);
        if (!koniec) { const mm = rnNegStan(typ); mm[id] = { ...(mm[id] || {}), k, t: now(), ...(proc ? { p: proc } : {}), ok: false, blad: (mm[id] && mm[id].krok) ? 'utknęło po 60 s' : 'karta ogłoszenia nic nie zrobiła w 60 s (skrypt nie ruszył w karcie w tle?)' }; set(rnNegKlucz(typ), mm); }
        try { if (tab && tab.close) tab.close(); } catch (e) { /* karta już zamknięta */ }
        if (koniec && v.ok === true) rnRejDodaj(id, typ, v).then(rnNegOdswiezKarty, () => {});   // v3.34: wspólny rejestr
        rnNegOdswiezKarty();
      }, 1000);
    }
    function rnNegOdswiezKarty() {
      for (const b of document.querySelectorAll('[data-rnneg]')) { const s = b.querySelector('[data-rnnegs]'); if (s) s.innerHTML = rnNegOpisy(b.dataset.rnneg);
        rnNegRamka(b.closest('[data-cy="l-card"],[data-testid="l-card"]'), b.dataset.rnneg); }
    }
    const rnCzekajNa = (fn, ms) => new Promise(res => {
      const t0 = Date.now();
      const krok = () => { let v = null; try { v = fn(); } catch (e) { v = null; }
        if (v) res(v); else if (Date.now() - t0 > ms) res(null); else setTimeout(krok, 250); };
      krok();
    });
    const rnWpisz = (pole, tekst) => {                  // React: wartość przez natywny setter + zdarzenia
      const proto = pole.tagName === 'TEXTAREA' || pole.tag === 'textarea' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto, 'value').set.call(pole, String(tekst));
      pole.dispatchEvent(new Event('input', { bubbles: true }));
      pole.dispatchEvent(new Event('change', { bubbles: true }));
    };
    const rnPrzyciskTekst = re => [...document.querySelectorAll('button, a[role="button"]')].find(b => re.test((b.textContent || '').trim()));
    let RN_NEG_TRWA = false;
    // strona ogłoszenia (karta w tle): wykonaj zlecenie z listy – raz
    async function rnNegWykonaj() {
      const plan = get('rn_neg_plan', null);
      if (RN_NEG_TRWA || !plan || now() - plan.t > RN_NEG.waznoscMs || !plan.tok || tokenZ(location.href) !== plan.tok) return;
      RN_NEG_TRWA = true;
      set('rn_neg_plan', null);                          // jednorazowe: F5 / druga karta nie wyśle drugi raz
      const typ = plan.typ === 'msg' ? 'msg' : 'neg';
      const krok = txt => { const m = rnNegStan(typ); m[plan.id] = { ...(m[plan.id] || { k: plan.kwota, t: now() }), krok: txt }; set(rnNegKlucz(typ), m); };
      const wynik = (ok, blad) => { const m = rnNegStan(typ); m[plan.id] = { ...(m[plan.id] || {}), k: plan.kwota, t: now(), ok, ...(blad ? { blad } : {}) }; set(rnNegKlucz(typ), m);
        note(ok ? (typ === 'msg' ? `Radar: napisano „${RN_NEG.tekst}”` : `Radar: zaproponowano ${zl(plan.kwota)}`)
                : `Radar: ${typ === 'msg' ? 'wiadomość' : 'negocjacja'} nie wysłana – ${blad}`, ok ? 'good' : 'bad'); };
      const tekstOkna = el => ((el && el.closest && (el.closest('[role="dialog"]') || el.closest('form')) || {}).textContent || '').replace(/\s+/g, ' ').trim();
      krok('karta ogłoszenia otwarta');
      try {
        if (typ === 'msg') {
          const POLE = 'textarea[name="message.text"]';
          let pole = document.querySelector(POLE);
          if (!pole) {
            const otworz = await rnCzekajNa(() => document.querySelector('[data-testid="ad-contact-message-button"],[data-cy="ad-contact-message-button"],[data-testid="chat-button"]') ||   // sprawdzone na OLX 07.12
                                                  rnPrzyciskTekst(/^(napisz|wyślij) wiadomość$/i), 20e3);
            if (!otworz) return wynik(false, 'nie znalazłem „Wyślij wiadomość” (ogłoszenie nieaktywne?)');
            krok('klik „Wyślij wiadomość”');
            otworz.click();
            pole = await rnCzekajNa(() => document.querySelector(POLE), 15e3);
            if (!pole) return wynik(false, 'nie otworzyło się pole wiadomości OLX (zalogowany?)');
          }
          krok('wpisuję tekst');
          rnWpisz(pole, RN_NEG.tekst);
          const form = pole.closest('form');
          const wyslij = await rnCzekajNa(() => { const b = (form || document).querySelector('button[aria-label="Submit message"]');
            return b && !b.disabled ? b : null; }, 8e3);
          if (!wyslij) return wynik(false, 'przycisk wysyłania OLX został nieaktywny');
          krok('klik „wyślij”');
          wyslij.click();
          const poszlo = await rnCzekajNa(() => { const p = document.querySelector(POLE); return !p || !p.value; }, 15e3);
          return poszlo ? wynik(true) : wynik(false, tekstOkna(pole).slice(0, 120) || 'wiadomość nie wyszła');
        }
        const otworz = await rnCzekajNa(() => document.querySelector('[data-testid="negotiate-price-button"]'), 20e3);
        if (!otworz) return wynik(false, 'to ogłoszenie nie ma „Negocjuj cenę” (albo już nieaktywne)');
        krok('klik „Negocjuj cenę”');
        otworz.click();
        const pole = await rnCzekajNa(() => document.querySelector('input[name="price proposal"]'), 15e3);
        if (!pole) return wynik(false, 'nie otworzyło się okienko negocjacji OLX');
        krok('wpisuję kwotę');
        rnWpisz(pole, plan.kwota);
        const wyslij = await rnCzekajNa(() => { const b = document.querySelector('[data-testid="send-proposal-button"]');
          return b && !b.disabled && b.getAttribute('data-button-disabled') !== 'true' ? b : null; }, 8e3);
        if (!wyslij) {
          const m = tekstOkna(pole).match(/(co najmniej|minimum|at least)[^.]*/i);
          return wynik(false, m ? m[0].trim() : 'OLX nie przyjął kwoty');
        }
        krok('klik „Zaproponuj cenę”');
        wyslij.click();
        const poszlo = await rnCzekajNa(() => !document.querySelector('input[name="price proposal"]'), 15e3);
        if (!poszlo) return wynik(false, tekstOkna(document.querySelector('input[name="price proposal"]')).slice(0, 120) || 'okienko OLX nie zamknęło się');
        wynik(true);
      } catch (e) { wynik(false, 'błąd wtyczki: ' + (e && e.message || e)); }
      finally { RN_NEG_TRWA = false; }
    }
    // v3.33: zlecenie wykonuje się NIEZALEŻNIE od reszty nakładki (wcześniej szło po rnKarty/rnStrona – błąd w nich
    // na stronie ogłoszenia = nic się nie działo) i od razu po starcie, co 1 s przez 3 min
    function rnNegWykonawca() {
      let n = 0;
      const iv = setInterval(() => { if (++n > 180) clearInterval(iv); try { rnNegWykonaj(); } catch (e) { /* następna próba za 1 s */ } }, 1000);
      try { rnNegWykonaj(); } catch (e) { /* jw. */ }
    }

    // ---------- lista ofert ----------
    // v3.15: wiersz Radaru W ŚRODKU karty – przed „miasto · data” (puste miejsce pod „Używane”); nie pod kartą (nachodził na następną)
    function rnWstawRzad(karta, rzad) {
      const loc = karta.querySelector('[data-testid="location-date"]');
      if (loc && loc.parentElement) { loc.parentElement.insertBefore(rzad, loc); return; }
      karta.appendChild(rzad);
    }
    // v3.36: negocjacja na KAŻDEJ karcie – oferty spoza bazy (nieskanowane, nieśledzone) biorą cenę z karty OLX
    const rnCenaTekst = t => {                          // „1 200 zł”, „350,50 zł do negocjacji” -> liczba; „Za darmo” -> 0; „Zamienię” / brak -> null
      const x = String(t || '').replace(/[  ]/g, ' ');
      if (/za darmo/i.test(x)) return 0;
      const m = x.match(/(\d[\d ]*(?:[.,]\d{1,2})?)\s*zł/i);
      const v = m ? parseFloat(m[1].replace(/ /g, '').replace(',', '.')) : NaN;
      return isFinite(v) ? v : null;
    };
    const RN_CENA_KARTY = '[data-testid="ad-price"]';
    const rnCenaKarty = karta => { const p = karta && karta.querySelector(RN_CENA_KARTY); return p ? rnCenaTekst(p.textContent) : null; };
    const rnIdKarty = (karta, a) => (/^\d+$/.test(karta.id || '') ? karta.id : tokenZ(a && a.href) || karta.id || '');   // to samo id co w Radarze / rejestrze
    function rnNegNaKarcie(karta, a, id, oBaza, rzad) {  // blok −10…−30% + dymek; rzad = wiersz Radaru (albo nowy, tylko z negocjacją)
      if (!id || !a || !a.href || (oBaza && oBaza.s === 'v')) return;
      const zKarty = rnCenaKarty(karta);
      const cena = zKarty > 0 ? zKarty : oBaza && oBaza.cena > 0 ? oBaza.cena : 0;   // cena z karty = aktualna na OLX
      if (!rzad) {
        rzad = document.createElement('div');
        rzad.dataset.rn = 'rzad';
        rzad.style.cssText = `display:flex;flex-wrap:wrap;align-items:center;gap:6px 8px;margin:6px 0;max-width:100%;min-width:0;box-sizing:border-box;overflow:hidden;font:12px/1.35 ${FONT};color:${C.muted}`;
        rnWstawRzad(karta, rzad);
      }
      if (getComputedStyle(karta).position === 'static') karta.style.position = 'relative';
      rzad.appendChild(rnNegBlok(id, { ...(oBaza || {}), cena }, a.href));
      rnNegRamka(karta, id);
    }
    let rnKartyOplTrwa = false, RN_BEZ_RD = false;
    function rnKarty() {
      if (RD && RN_BEZ_RD) { RN_BEZ_RD = false; rnPrzebuduj(); }   // oceny doszły: karty z samą negocjacją od nowa, już z ocenami
      for (const a of document.querySelectorAll('a[href*="/d/oferta/"]')) {
        const karta = a.closest('[data-cy="l-card"],[data-testid="l-card"]');
        if (!karta || karta.dataset.rn) continue;
        if (!RD) { RN_BEZ_RD = true; karta.dataset.rn = '-'; rnNegNaKarcie(karta, a, rnIdKarty(karta, a)); continue; }
        const f = ocena(karta.id && RD.o[karta.id] ? karta : a);
        const cz = !f && rnCzekaId(karta, a);
        const pz = !f && !cz && rnPozaId(karta, a);
        karta.dataset.rn = f ? f[0] : cz ? 'c' + cz : '-';
        if (pz) { rnKartaPoza(karta, a, pz); continue; }
        karta.dataset.rnpoza = '';
        if (cz) { rnKartaCzeka(karta, a, cz); continue; }
        if (!f) { rnNegNaKarcie(karta, a, rnIdKarty(karta, a)); continue; }
        const o = f[1], w = RN_W[o.w] || RN_W.p;
        if (getComputedStyle(karta).position === 'static') karta.style.position = 'relative';
        delete karta.dataset.rnramka;
        karta.style.boxShadow = `0 0 0 ${o.w === 'p' ? 2 : 3}px ${w.ring}` + (w.glow ? `, ${w.glow}` : '');   // v3.17: grubsza ramka
        karta.style.borderRadius = '4px';
        karta.insertAdjacentHTML('beforeend', rnZnaczek());
        const rzad = document.createElement('div');
        rzad.dataset.rn = 'rzad';
        rzad.style.cssText = `display:flex;flex-wrap:wrap;align-items:center;gap:6px 8px;margin:6px 0;max-width:100%;overflow:hidden;font:12px/1.35 ${FONT};color:${C.muted}`;
        rzad.innerHTML = skin(rnWerdykt(o) + rnZysk(o) +
          `<span title="Za ile sprzedamy na OLX (wycena Radaru)">Cena OLX <b style="color:${C.text}">~${zl(o.v)}</b>${czemu(o) ? ' · ' + esc(czemu(o)) : ''}</span>` + rnAlPill(o.k));
        rnWstawRzad(karta, rzad);
        rnNegNaKarcie(karta, a, f[0], o, rzad);        // v3.35: już negocjowana -> fioletowa ramka; v3.36: cena z karty, gdy jest
      }
      if (!RD) { rnPasek(0); return; }
      rnIle = document.querySelectorAll('[data-rn]:not([data-rn="-"]):not([data-rn="rzad"])').length;
      if (rnOplAktywne() && !rnKartyOplTrwa) { rnKartyOplTrwa = true; try { rnOplPokaz(); } finally { rnKartyOplTrwa = false; } }
      rnFiltruj();
      rnPasek(rnIle);
      if (rnPokaz() === 'sledzone') rnDzialyStrony();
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
        const ukryj = opl ? k.dataset.rnopl !== '1' : k.dataset.rnopl === '1' || (tryb === 'sledzone' && k.dataset.rnpoza === '1') || (tryb === 'oplacalne' && !rnKupuj(k));
        const v = ukryj ? 'none' : '';
        if (k.style.display !== v) k.style.display = v;
      }
    }
    function rnKartaPoza(karta, a, id) {
      karta.dataset.rnpoza = '1';
      const rzad = document.createElement('div');
      rzad.dataset.rn = 'rzad';
      rzad.style.cssText = `display:flex;flex-wrap:wrap;align-items:center;gap:6px 8px;margin:6px 0;max-width:100%;min-width:0;box-sizing:border-box;overflow:hidden;font:12px/1.35 ${FONT};color:${C.muted}`;
      rzad.innerHTML = '<span style="flex:1 1 100%">Radar: dział, którego nie śledzimy (np. chłodzenie, obudowy, napędy) – bez oceny</span>';
      rnWstawRzad(karta, rzad);
      rnNegNaKarcie(karta, a, id || rnIdKarty(karta, a), null, rzad);   // v3.36: negocjować można każdą ofertę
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
    function rnKartaCzeka(karta, a, id) {
      if (getComputedStyle(karta).position === 'static') karta.style.position = 'relative';
      delete karta.dataset.rnramka;
      karta.style.boxShadow = `0 0 0 2px ${C.hi}`; karta.style.borderRadius = '4px';
      karta.insertAdjacentHTML('beforeend', rnZnaczek());
      const rzad = document.createElement('div');
      rzad.dataset.rn = 'rzad';
      rzad.style.cssText = `display:flex;flex-wrap:wrap;align-items:center;gap:6px 8px;margin:6px 0;max-width:100%;min-width:0;box-sizing:border-box;overflow:hidden;font:12px/1.35 ${FONT};color:${C.muted}`;
      rzad.innerHTML = skin(`<span style="width:12px;height:12px;border-radius:50%;box-sizing:border-box;border:2px solid ${C.line};border-top-color:${C.text};animation:rnKrec .9s linear infinite"></span>` +
        `<span>w Radarze · <b style="color:${C.text}">ocena za chwilę</b> (chmura liczy zysk)</span>`);
      rnWstawRzad(karta, rzad);
      rnNegNaKarcie(karta, a, id || rnIdKarty(karta, a), null, rzad);   // v3.36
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
        if (w === 'czeka') {                                // v3.29: trwający skan bota ustępuje – start za kilka sekund
          RN_PO = null;
          if (!RN_CZEKA_START) RN_CZEKA_START = now();
          if (now() - RN_CZEKA_START > 3 * 60e3) { RN_CZEKA_START = 0; RN_OPL_PO_SKANIE = null; rnMsg('Bot nie oddał kolejki w 3 min – spróbuj jeszcze raz'); return; }
          rnMsg('Wstrzymuję trwający skan bota – Twoja lista ma pierwszeństwo, start za chwilę');
          setTimeout(rnStart, 3000);
        } else if (w === 'zajety') {
          RN_PO = null;
          if (!RN_CZEKA_START) RN_CZEKA_START = now();
          if (now() - RN_CZEKA_START > 10 * 60e3) { RN_CZEKA_START = 0; rnMsg('Bot cały czas pobiera – spróbuj za kilka minut'); return; }
          rnMsg('Bot właśnie pobiera nowe oferty – synchronizacja ruszy sama, gdy skończy');
          setTimeout(rnStart, 20e3);
        } else if (typeof w === 'string') { RN_PO = null; RN_CZEKA_START = 0; RN_OPL_PO_SKANIE = null; rnMsg('Nie da się teraz: ' + w); }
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
    const RN_SKAN_MAX_MIN = 60;                         // „opłacalne” tylko ze skanu z ostatniej godziny – starsze oferty bywają już zdjęte z OLX
    const rnSkanSwiezy = () => { const sk = rnSkan(); return !!sk && now() - sk.t < RN_SKAN_MAX_MIN * 60e3; };
    let RN_OPL_PO_SKANIE = null;                        // klucz listy: po synchronizacji i ocenach od razu „Pokaż tylko opłacalne”
    function rnOplOdswiez() {                           // stary albo brak skanu: najpierw synchronizacja (z pierwszeństwem), potem opłacalne
      if (!RN_OPC.sync.mozna()) { rnMsg('Synchronizacja działa na liście kategorii OLX'); return; }
      RN_OPL_PO_SKANIE = rnOplKlucz();
      rnMsg('Odświeżam tę listę (25 stron) – opłacalne pokażę, gdy dojdą oceny');
      const st = RN_OPC.sync.stan(); if (!(st && !st.koniec)) rnStart();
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
      if (!st.wyslane) {                                   // nic nowego do oceny – oceny już są, opłacalne od razu
        if (!RN_PO.zapisane) { RN_PO.zapisane = true; rnZapiszSkan(st); rnDodajPoza(st.poza); rnPrzebuduj(); rnKarty();
          if (RN_OPL_PO_SKANIE && RN_OPL_PO_SKANIE === rnOplKlucz() && rnSkanSwiezy()) { RN_OPL_PO_SKANIE = null; rnOplWlacz(); } }
        return;
      }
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
          if (RN_OPL_PO_SKANIE && RN_OPL_PO_SKANIE === rnOplKlucz() && rnSkanSwiezy()) { RN_OPL_PO_SKANIE = null; rnOplWlacz(); }
        }
      } finally { RN_PO.trwa = false; }
    }
    // ---------- karta Radaru (projekt: Claude Design, tablica „4 · Pasek Radaru”) ----------
    const RN_ZIEL = '#4ADE80';
    function rnSekcje(ile, karty, k, mozna) {
      // kafelki liczą tylko to, co widać na ekranie (bez schowanych kart)
      const widac = [...document.querySelectorAll(RN_KARTY)].filter(k => k.style.display !== 'none');
      const wRadarze = widac.filter(k => k.dataset.rn && k.dataset.rn !== '-').length;
      const kupuj = widac.filter(rnKupuj).length, czeka = widac.filter(k => /^c/.test(k.dataset.rn || '')).length, tryb = rnPokaz();
      const at = RD ? Date.parse(RD.t || '') || 0 : 0;
      const plus = RN_PO && ile - RN_PO.przed > 0 ? ` <span style="color:${C.hi};font-size:12px">+${ile - RN_PO.przed}</span>` : '';
      const hd = `<span style="width:20px;height:20px;border-radius:4px;background:${C.hi};color:${C.text};display:flex;align-items:center;justify-content:center;flex:none">${ic('check', 13, 3)}</span>` +
        `<b style="font-size:14px;flex:1">Radar na tej stronie</b><small style="color:${C.ink}99;font-size:11.5px">${RD ? `oceny sprzed ${at ? age(at) : '?'}` : 'wczytuję oceny…'}</small>`;
      const kaf = (t, v, kol) => `<div style="background:${C.ink}14;border-radius:4px;padding:7px 9px;min-width:0"><span style="display:block;font-size:11px;color:${C.ink}99">${t}</span>` +
        `<b style="font:700 15px ${FONT};font-variant-numeric:tabular-nums;color:${kol || C.ink}">${v}</b></div>`;
      const ts = (kaf('w Radarze (widoczne)', RD ? `${wRadarze} z ${widac.length}${plus}` : '…') + kaf('opłacalne', RD ? kupuj : '…', RN_ZIEL) + kaf('czeka na ocenę', czeka));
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
            (rnSkanSwiezy() ? `Pokaż tylko opłacalne <span style="font-weight:500;opacity:.85">· ${nOpl} ${rnSkan().dokladny ? 'w skanie tej listy' : 'w skanie kategorii + filtry OLX'} (${age(rnSkan().t)} temu)</span></button>`
              : RN_OPL_PO_SKANIE ? `Odświeżam listę… <span style="font-weight:500;opacity:.85">· opłacalne pokażę same</span></button>`
              : `Odśwież listę i pokaż opłacalne <span style="font-weight:500;opacity:.85">· ${rnSkan() ? `skan sprzed ${age(rnSkan().t)} jest za stary` : 'brak skanu tej listy'}</span></button>`));
      const btn = (co, t, jasny, szer) => `<button type="button" data-rnsync="${co}" style="${szer ? 'width:100%;height:38px;' : 'height:30px;'}padding:0 12px;border-radius:4px;cursor:pointer;white-space:nowrap;` +
        `background:${jasny ? C.hi : 'transparent'};color:${jasny ? C.text : C.ink};font:700 ${szer ? 13 : 12}px ${FONT};border:${jasny ? '0' : `1px solid ${C.ink}66`}">${t}</button>`;
      const msg = RN_MSG ? `<div style="margin-top:8px;padding:7px 10px;border-radius:4px;background:${C.hi}24;color:${C.hi};font-weight:600;display:flex;gap:6px;align-items:center">${ic('check', 13, 2.6)}${esc(RN_MSG.t)}</div>` : '';
      if (!k) {
        const ak = (mozna ? btn('start', `Synchronizuj tę kategorię <span style="font-weight:500;opacity:.75">· do 25 stron</span>`, true, true)
                          : `<div style="color:${C.ink}99;padding:9px 0">Synchronizacja działa na liście kategorii OLX</div>`) +
          msg;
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
        msg;
      return { hd, ts, sg, akSig: `${k.krok}|${k.ton || ''}|${k.pct == null}|${k.tytul}|${k.stop}|${k.znowu}|${RN_MSG ? RN_MSG.t : ''}`, ak, pct: k.pct, opis: k.opis };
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
      rnFiltruj();
      if (tryb === 'sledzone') setTimeout(rnDzialyStrony, 50);
      const wsz = document.querySelectorAll(RN_KARTY).length, nPoza = rnKartyPoza().length;
      const kup = [...document.querySelectorAll(RN_KARTY)].filter(rnKupuj).length, st2 = RN_OPC.sync.stan();
      if (tryb === 'wszystkie') rnMsg('Widać wszystkie oferty');
      else if (tryb === 'oplacalne') rnMsg(kup ? `Widać tylko ${kup} opłacalne („kupuj”) – ${wsz - kup} schowanych` : 'Na tej stronie nie ma opłacalnych ofert – przejdź dalej albo zsynchronizuj');
      else if (nPoza) rnMsg(`Schowano ${nPoza} ofert z działów, których nie śledzimy`);
      else if (RN_OPC.olx) rnMsg('Sprawdzam działy ofert na tej stronie – nieśledzone zaraz się schowają');
      else if (RN_OPC.sync.mozna() && !(st2 && !st2.koniec)) { rnMsg('Rozpoznaję działy ofert – synchronizuję tę listę, nieśledzone schowają się same'); rnStart(); }
      else rnMsg('Nieśledzone schowają się, gdy tylko ich dział będzie znany');
    }
    function rnPrzebuduj() {                              // nowe oceny: karty od nowa
      RN_CZ = null; RN_PZ = null; rnCzekajace();                      // ocenione przez chmurę -> już nie „czeka”
      document.querySelectorAll('#radar-moduly,[data-rn="rzad"],[data-rnz]').forEach(e => e.remove());
      document.querySelectorAll('[data-rn]').forEach(e => { delete e.dataset.rn; delete e.dataset.rnramka; e.style.boxShadow = ''; });
    }

    // ---------- „Śledzone”: działy ofert z bieżącej strony – jedno zapytanie (to samo co strona OLX), bez dociągania dalszych stron ----------
    // (dopełnianie strony z dalszych stron, v3.20–3.27, usunięte 06.12 – więcej kłopotu niż pożytku)
    // ochrona OLX: wspólny limit 20 zapytań / 10 min, każdy błąd OLX = 30 min przerwy, odpowiedzi pamiętane 10 min
    const RN_NA_STRONE = 40, RN_LIMIT = 20, RN_LIMIT_MIN = 10, RN_CACHE_MIN = 10;
    function rnLimitOk() {
      const T = now(), l = (get('rn_uz_zap', []) || []).filter(t => T - t < RN_LIMIT_MIN * 60e3);
      if (l.length >= RN_LIMIT) { set('rn_uz_zap', l); return false; }
      l.push(T); set('rn_uz_zap', l); return true;
    }
    let RN_DZ = null;                                   // { klucz, blad } – ostatnio sprawdzona strona
    async function rnDzialyStrony() {
      if (rnPokaz() !== 'sledzone' || !RN_OPC.olx || !RD || rnOplAktywne()) return;
      const L = rnLista(); if (!L) return;
      const kl = L.klucz + '#' + L.strona; if (RN_DZ && RN_DZ.klucz === kl) return;
      RN_DZ = { klucz: kl, blad: '' };
      const r = await rnApi(L.api, (L.strona - 1) * RN_NA_STRONE);
      if (!r) { if (RN_DZ.zajety) RN_DZ = null; else if (RN_DZ.blad) rnMsg('Działy ofert: ' + RN_DZ.blad); return; }   // bot pobiera: spróbuje przy następnej zmianie listy
      rnDodajPoza(r.ads.filter(a => !RN_OPC.olx.sledzony(a)).map(a => [String(a.id), a.url || '']));
      rnPrzebuduj(); rnKarty();
    }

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
    async function rnApi(api, offset) {
      const u = new URL('/api/v1/offers/', location.origin);
      for (const [k, v] of api) u.searchParams.append(k, v);
      u.searchParams.set('offset', offset); u.searchParams.set('limit', RN_NA_STRONE);
      const ck = 'rn_api:' + u.search;
      try { const c = JSON.parse(sessionStorage.getItem(ck) || 'null'); if (c && now() - c.t < RN_CACHE_MIN * 60e3) { return c; } } catch (e) { /* brak pamięci */ }
      if (RN_OPC.olx.przerwa()) { RN_DZ.blad = 'przerwa po odmowie OLX – wtyczka odczeka 30 min'; return null; }
      if (RN_OPC.olx.zajety()) { RN_DZ.blad = ''; RN_DZ.zajety = true; return null; }
      if (!rnLimitOk()) { RN_DZ.blad = `limit ${RN_LIMIT} zapytań na ${RN_LIMIT_MIN} min – oszczędzamy OLX`; return null; }
      let res;
      try { res = await fetch(u, { credentials: 'include', headers: { Accept: 'application/json' } }); } catch (e) { RN_DZ.blad = 'brak sieci'; return null; }
      if (!res.ok) { RN_OPC.olx.odmowa(); RN_DZ.blad = `OLX odpowiedział błędem (HTTP ${res.status}) – przerwa 30 min`; return null; }
      let j; try { j = await res.json(); } catch (e) { RN_DZ.blad = 'zła odpowiedź OLX'; return null; }
      const ads = ((j && (j.data || j.ads)) || []).map(a => ({ id: a.id, title: a.title, url: a.url, category: a.category && { id: a.category.id },
        params: (a.params || []).filter(x => x.key === 'price' || x.key === 'state'), location: a.location, created_time: a.created_time,
        last_refresh_time: a.last_refresh_time, photos: (a.photos || []).slice(0, 1) }));
      const md = (j && j.metadata) || {};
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
      delete k.dataset.rn; delete k.dataset.rnpoza; delete k.dataset.rnopl;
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
    // ---------- v3.22: „Pokaż tylko opłacalne” – z bazy Radaru (już ocenione), cała lista tej kategorii naraz ----------
    // Bez przeglądania podstron OLX: oferty „kupuj” z pliku ocen pasujące do oglądanej listy (dział, fraza, cena od–do),
    // najnowsze najpierw, wszystkie na 1. stronie. Włączone: sessionStorage rn_opl = klucz listy.
    function rnOplKlucz() {
      const L = rnLista(); if (!L) return null;
      return L.klucz.replace(/\|[^|]*$/, '');
    }
    const rnOplAktywne = () => { const k = rnOplKlucz(); try { return !!k && sessionStorage.getItem('rn_opl') === k; } catch (e) { return false; } };
    function rnOplLista() {                             // -> [[id, ocena]] oferty „kupuj” tej listy, najnowsze najpierw
      const job = RN_OPC.olx && RN_OPC.olx.lista && RN_OPC.olx.lista(), sk = rnSkan(); if (!job || !RD || !sk || !rnSkanSwiezy()) return [];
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
    const KAT_PROFIL = { 2182: ['dyski'], 2184: ['karty_graficzne'], 2189: ['procesory'], 2187: ['ram'], 1197: ['komputery'], 1199: ['laptopy'], 2188: ['plyty_glowne'] };
    function rnOplWlacz() {
      const k = rnOplKlucz(); if (!k) { rnMsg('Opłacalne działają na liście kategorii OLX'); return; }
      if (!rnSkanSwiezy()) { rnOplOdswiez(); return; }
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
      const natyw = [...document.querySelectorAll(RN_KARTY)].filter(k => k.dataset.rnopl !== '1');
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
    const kafelAl = k => { const a = rnAl(k);          // v3.37: cena Allegro Lokalnie obok ceny OLX (osobna kategoria)
      return a ? `<a href="${esc(a.url)}" target="_blank" rel="noopener" title="Mediana z ${nf(a.n)} ofert${a.min ? ` · najtaniej ${zl(a.min)}` : ''} – otwórz reprezentatywne ogłoszenie" style="text-decoration:none;display:contents">${kafel('Allegro Lokalnie ↗', '~' + zl(a.med) + (a.n < 3 ? '?' : ''), '#B33F00')}</a>`
        : rnAlJest() ? kafel('Allegro Lokalnie', '–', C.muted) : ''; };
    const KLUCZ_CZ = { procesor: pc => pc.cpu_key && 'procesory|model|' + pc.cpu_key, karta: pc => pc.gpu_key && 'karty_graficzne|model|' + pc.gpu_key };
    const alCzesc = (k, pc) => { const a = KLUCZ_CZ[k] && rnAl(KLUCZ_CZ[k](pc));
      return a ? `<a href="${esc(a.url)}" target="_blank" rel="noopener" title="Allegro Lokalnie: mediana z ${nf(a.n)} ofert" style="color:#B33F00;font-size:12px;white-space:nowrap;text-decoration:none">AL ~${zl(a.med)}${a.n < 3 ? '?' : ''} ↗</a>`
        : `<span style="color:${C.muted};font-size:12px">${KLUCZ_CZ[k] && rnAlJest() ? 'AL –' : ''}</span>`; };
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
        `<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(110px,1fr));gap:8px">${kafel('Zysk', zlz(o.z), o.z > 0 ? C.good : o.z < 0 ? C.bad : C.text)}${kafel('Cena OLX', '~' + zl(o.v))}${kafelAl(o.k)}${kafel('Vs rynek', o.vs == null ? '–' : `${o.vs > 0 ? '+' : ''}${o.vs}%`)}</div>` +
        `<div style="font-size:12.5px;color:${C.soft};line-height:1.55">Koszt z dostawą ${zl(o.c || o.cena)}${o.d != null ? ` · podobne sprzedają się średnio w <b>${nf(Math.round(o.d))} dni</b>` : ''}` +
        `${fl.length ? `<br>Uwaga: ${fl.map(esc).join(', ')}` : ''}</div>`);
      // moduł 3: wycena części (komputery)
      if (o.pc && o.pc.czesci) {
        const cz = Object.entries(o.pc.czesci);
        h += modul('Wycena części zestawu', 3,
          `<div><div style="display:grid;grid-template-columns:96px minmax(0,1fr) auto auto;gap:10px;font-size:11px;color:${C.muted}"><span></span><span></span><span>Cena OLX</span><span>Allegro Lokalnie</span></div>` +
          `${cz.map(([k, v]) => `<div style="display:grid;grid-template-columns:96px minmax(0,1fr) auto auto;gap:10px;align-items:baseline;padding:7px 0;border-top:1px solid ${C.line2};font-size:13px">` +
            `<span style="color:${C.muted};font-size:12px">${esc(NAZWA_CZ[k] || k)}</span><span>${esc(opisCzesci(k, o.pc))}</span><b>${zl(v)}</b>${alCzesc(k, o.pc)}</div>`).join('')}` +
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
      const alW = [[o.p === 'komputery' ? 'Cały zestaw' : 'Ta pozycja', o.k]];
      if (o.pc && o.pc.cpu_key) alW.push([o.pc.cpu, 'procesory|model|' + o.pc.cpu_key]);
      if (o.pc && o.pc.gpu_key) alW.push([o.pc.gpu, 'karty_graficzne|model|' + o.pc.gpu_key]);
      const alR = alW.map(([t, k]) => [t, rnAl(k)]).filter(x => x[1]);
      if (alR.length) m1 += `<div style="font:700 12.5px ${FONT};margin-top:4px">Na Allegro Lokalnie</div>` +
        alR.map(([t, a]) => `<div style="display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 10px;padding:6px 0;border-top:1px solid ${C.line2};font-size:12.5px">` +
          `<span>${esc(t)} · mediana z ${nf(a.n)} ofert${a.n < 3 ? ' (mało danych)' : ''}</span><b>${zl(a.med)}</b>` +
          `<span style="font-size:11.5px;color:${C.muted}">${a.min ? `najtaniej ${zl(a.min)} · ` : ''}<a href="${esc(a.url)}" target="_blank" rel="noopener" style="color:#B33F00">ogłoszenie reprezentujące cenę ↗</a></span><span></span></div>`).join('');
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

    // v3.36: negocjacja także na stronie ogłoszenia (każdego – z bazy i spoza): cena ze strony, ten sam blok i rejestr co na liście
    const RN_CENA_STRONY = '[data-testid="ad-price-container"]';
    function rnIdStrony(tok) {                          // id ogłoszenia jak na liście (karta OLX ma id = numer ogłoszenia)
      const f = RD && ocena(location.href); if (f) return f[0];
      const stopka = document.querySelector('[data-testid="ad-footer-bar-section"],[data-cy="ad-footer-bar-section"]');
      const m = stopka && String(stopka.textContent || '').match(/\bID:?\s*(\d{5,})/);
      return m ? m[1] : tok;
    }
    function rnStronaNeg() {
      const tok = /\/d\/oferta\//.test(location.href) ? tokenZ(location.href) : null;
      const stary = document.getElementById('radar-neg-strona');
      if (!tok) { if (stary) stary.remove(); return; }
      const cenaEl = document.querySelector(RN_CENA_STRONY);
      const id = rnIdStrony(tok), f = RD && ocena(location.href);
      const zeStrony = cenaEl ? rnCenaTekst(cenaEl.textContent) : null;
      const cena = zeStrony > 0 ? zeStrony : f && f[1].cena > 0 ? f[1].cena : 0;
      if (stary && stary.dataset.tok === tok && stary.dataset.id === id && +stary.dataset.cena === cena) return;
      if (stary) stary.remove();
      const box = document.createElement('div');
      box.id = 'radar-neg-strona'; box.dataset.tok = tok; box.dataset.id = id; box.dataset.cena = String(cena);
      box.style.cssText = `display:flex;flex-direction:column;gap:8px;margin:12px 0;padding:12px 14px;box-sizing:border-box;max-width:100%;background:${C.bg};color:${C.text};` +
        `border-radius:4px;box-shadow:inset 0 3px 0 ${C.hi},0 1px 3px ${C.shadow};font:13px/1.45 ${FONT}`;
      const nagl = document.createElement('b');
      nagl.style.cssText = `font:700 14px ${FONT}`;
      nagl.textContent = cena > 0 ? `Radar: negocjuj (od ${nf(Math.round(cena))} zł)` : 'Radar: napisz do sprzedającego';
      box.appendChild(nagl);
      box.appendChild(rnNegBlok(id, { ...(f ? f[1] : {}), cena }, location.href.split('#')[0]));
      const cel = cenaEl && cenaEl.parentElement ? cenaEl : null;
      if (cel) cel.parentElement.insertBefore(box, cel.nextSibling || null);
      else {
        const opis = document.querySelector('[data-cy="ad_description"],[data-testid="ad_description"]');
        if (opis && opis.parentElement) opis.parentElement.insertBefore(box, opis);
        else { box.style.cssText += ';position:fixed;left:72px;bottom:16px;z-index:2147483644;width:460px;max-width:calc(100vw - 96px)'; document.body.appendChild(box); }
      }
    }

    // ---------- v3.36: ukrywanie reklam na stronach OLX ----------
    // Tylko wygląd strony u użytkownika: CSS (raz) + oznaczanie węzłów data-rnad (MutationObserver). Żadnych blokad sieci.
    // Na OLX „ad” = OGŁOSZENIE (ad-price, ad-card-title, ad_description) – dlatego NIE ma tu selektorów w stylu *="ad-".
    // Nigdy nie ukrywamy: kart ofert (też wyróżnionych), linków do ofert, cen, kontaktu, formularzy, okienek ani nakładki Radaru.
    const RN_AD = {
      css: [                                            // pewne: ramki i sloty sieci reklamowych (nie mogą zawierać ofert)
        'iframe[src*="doubleclick.net"]', 'iframe[src*="googlesyndication.com"]', 'iframe[src*="googleadservices.com"]',
        'iframe[src*="adform.net"]', 'iframe[src*="criteo."]', 'iframe[src*="adnxs.com"]', 'iframe[src*="amazon-adsystem.com"]',
        'iframe[src*="smartadserver.com"]', 'iframe[src*="rubiconproject.com"]', 'iframe[src*="pubmatic.com"]', 'iframe[src*="teads.tv"]',
        'iframe[src*="taboola.com"]', 'iframe[src*="outbrain.com"]', 'iframe[src*="adocean.pl"]', 'iframe[src*="gemius.pl"]',
        'iframe[id^="google_ads_iframe"]', 'div[id^="google_ads_iframe"]', 'div[id^="div-gpt-ad"]', 'ins.adsbygoogle',
        'div[id^="adocean"]', 'div[id^="criteo"]'],
      sel: [                                            // OLX: kontenery reklam – ukrywane w JS, dopiero po sprawdzeniu, że nie ma w nich ofert
        '[id^="baxter-"]', '[class*="baxter-"]', '[data-testid*="baxter"]',
        '[data-testid*="advert-slot"]', '[data-cy*="advert-slot"]', '[data-testid*="advertisement"]', '[data-cy*="advertisement"]',
        '[id*="advertisement"]', '[class*="advertisement"]', '[data-testid*="ad-slot"]', '[data-cy*="ad-slot"]', '[id*="adslot"]', '[id*="ad-slot"]',
        '[data-testid*="adv-banner"]', '[data-testid*="ad-banner"]', '[id*="ad-banner"]', '[class*="ad-banner"]', '[id^="adv-"]', '[class*="adv-slot"]',
        '[data-testid*="baner"]', '[id*="baner"]', '[class*="baner"]', '[data-testid*="sponsored-ad"]'],
      etykieta: /^(reklama|reklamy|advertisement)$/i,   // napis nad reklamą: ukrywamy jej (bez tekstu) pudełko
      chron: '[data-cy="l-card"],[data-testid="l-card"],a[href*="/d/oferta/"],[data-testid="ad-price"],[data-testid="ad-price-container"],' +
        '[data-rn],[data-rnneg],#radar-pasek,#radar-moduly,#radar-neg-strona,[data-testid*="contact"],[data-cy*="contact"],' +
        '[data-testid="negotiate-price-button"],[data-testid="chat-button"],[data-cy="ad_description"],[data-testid="ad_description"],' +
        'textarea,input,form,[role="dialog"],header,nav,main,h1,aside',
      wewnatrz: '[data-cy="l-card"],[data-testid="l-card"],[data-rnneg],[data-rn="rzad"],#radar-pasek,#radar-moduly,#radar-neg-strona,' +
        '[data-cy="ad_description"],[data-testid="ad_description"],[role="dialog"],form' };
    let RN_AD_ON = false, RN_AD_MO = null;
    const rnTag = el => String((el && (el.tagName || el.tag)) || '').toLowerCase();
    const rnAdTekst = el => String((el && (el.innerText != null ? el.innerText : el.textContent)) || '').replace(/\s+/g, ' ').trim();
    function rnAdChroniony(el) {                        // true = tego nie ruszamy
      if (!el || el === document.body || el === document.documentElement || /^(html|body)$/.test(rnTag(el))) return true;
      try { return !!(el.matches(RN_AD.chron) || el.querySelector(RN_AD.chron) || (el.parentElement && el.parentElement.closest(RN_AD.wewnatrz))); }
      catch (e) { return true; }
    }
    const rnAdUkryte = el => el.getAttribute('data-rnad') != null;
    function rnAdUkryj(el) {
      if (!el || rnAdUkryte(el) || rnAdChroniony(el)) return false;
      el.setAttribute('data-rnad', '1');
      rnAdPuste(el.parentElement);
      return true;
    }
    function rnAdPuste(p) {                             // puste pudełko po reklamie (same ukryte dzieci, bez tekstu) – też chowamy (≤ 3 poziomy)
      for (let i = 0; i < 3 && p; i++, p = p.parentElement) {
        const dzieci = [...(p.children || [])];
        if (!dzieci.length || rnAdUkryte(p) || rnAdChroniony(p)) return;
        if (!dzieci.every(c => rnAdUkryte(c) || /^(script|style|noscript|link)$/.test(rnTag(c)))) return;
        const t = rnAdTekst(p); if (t && !RN_AD.etykieta.test(t)) return;
        p.setAttribute('data-rnad', '1');
      }
    }
    function rnAdSkan() {                               // -> ile nowych ukrytych
      if (!RN_AD_ON || !document.querySelectorAll) return 0;
      let n = 0;
      for (const s of [...RN_AD.css, ...RN_AD.sel]) {
        let l = []; try { l = document.querySelectorAll(s); } catch (e) { continue; }
        for (const el of l) if (rnAdUkryj(el)) n++;
      }
      for (const el of document.querySelectorAll('span,p,small,div,label,strong')) {   // napis „Reklama” -> jego pudełko bez innego tekstu
        if ((el.children || []).length || rnAdUkryte(el)) continue;
        const t = String(el.textContent || ''); if (t.length > 20 || !RN_AD.etykieta.test(t.trim())) continue;
        let cel = el;
        for (let i = 0, x = el.parentElement; i < 4 && x && !rnAdChroniony(x); i++, x = x.parentElement) {
          if (!RN_AD.etykieta.test(rnAdTekst(x))) break;
          cel = x;
        }
        if (rnAdUkryj(cel)) n++;
      }
      return n;
    }
    // włącz / wyłącz (z ustawień wtyczki: GM rn_adblock, domyślnie włączone); wyłączenie od razu przywraca wszystko
    function rnAdblock(wl) {
      const on = wl == null ? get('rn_adblock', true) !== false : !!wl;
      RN_AD_ON = on;
      let st = document.getElementById('radar-adblock-css');
      if (!on) {
        if (st) st.remove();
        if (RN_AD_MO) { try { RN_AD_MO.disconnect(); } catch (e) { /* już odłączony */ } RN_AD_MO = null; }
        for (const el of document.querySelectorAll('[data-rnad]')) el.removeAttribute('data-rnad');
        return false;
      }
      if (!st) {
        st = document.createElement('style'); st.id = 'radar-adblock-css';
        st.textContent = [...RN_AD.css, '[data-rnad]'].map(s => `${s}{display:none!important}`).join('\n');   // osobne reguły: zły selektor nie psuje reszty
        (document.head || document.documentElement || document.body).appendChild(st);
      }
      rnAdSkan();
      if (!RN_AD_MO && typeof MutationObserver !== 'undefined') {
        let t = null;
        RN_AD_MO = new MutationObserver(() => { if (t) return; t = setTimeout(() => { t = null; try { rnAdSkan(); } catch (e) { /* strona OLX zmieniła układ */ } }, 250); });
        RN_AD_MO.observe(document.documentElement || document.body, { childList: true, subtree: true });
      }
      return true;
    }

    let rnCzeka = false;
    function rnOdswiez() {
      if (rnCzeka) return;
      rnCzeka = true;
      setTimeout(() => { rnCzeka = false; try { rnKarty(); rnStrona(); } catch (e) { /* strona OLX zmieniła układ – nic nie psujemy */ }
        try { rnStronaNeg(); } catch (e) { /* jw. */ } }, 400);
    }
    async function radarNakladka(opc) {                 // błąd nakładki NIGDY nie zatrzymuje bota (pobieranie ofert)
      RN_OPC = opc || {};
      try { await radarNakladkaStart(); } catch (e) { note(`Radar na OLX: ${e && e.message || e}`, 'warn'); }
    }
    async function radarNakladkaStart() {
      try { rnAdblock(); } catch (e) { /* v3.36: reklamy – nigdy nie blokuje reszty */ }
      if (get('rn_neg_plan', null)) rnNegWykonawca();   // karta w tle z „Negocjuj” / „Kupuję od ręki” – najpierw to
      if (get('rn_wylaczona', false) || typeof MutationObserver === 'undefined' || typeof DecompressionStream === 'undefined') return;
      rnOdswiez();                                     // pasek z przyciskiem od razu, oceny dojdą
      try { if (typeof GM_registerMenuCommand === 'function') GM_registerMenuCommand('Radar: mój podpis przy negocjacjach', () => {
        const n = prompt('Jak podpisywać Twoje negocjacje (widzi to zespół)?', get('rn_kto', '') || '');
        if (n != null && n.trim()) { set('rn_kto', n.trim().slice(0, 30)); note(`Radar: podpis „${n.trim().slice(0, 30)}”`, 'good'); } }); } catch (e) { /* bez menu */ }
      await wczytajOceny();
      rnOdswiez();
      rnRejSync().catch(() => {});                     // v3.34: kto już negocjował (wszystkie urządzenia, zespół)
      setInterval(() => { rnRejSync().catch(() => {}); }, 30e3);
      setInterval(() => { if (RN_PO) { rnPoSync(); rnPasek(rnIle); } else if (RN_MSG) rnPasek(rnIle); }, 1000);   // karta postępu / komunikat
      new MutationObserver(rnOdswiez).observe(document.body, { childList: true, subtree: true });
      setInterval(async () => { const przed = RD && RD.t; await wczytajOceny(); if (RD && RD.t !== przed) {
        rnPrzebuduj(); rnOdswiez(); } }, 60e3);
    }
