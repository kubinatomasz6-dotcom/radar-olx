    // =========================================================================
    //  NAKŁADKA RADARU NA STRONIE OLX (v3.9) – deploy/radar_nakladka.js, wklejana w miejsce __RADAR_NAKLADKA__.
    //  Projekt: Claude Design „Radar na OLX – podgląd ofert i Zaproponuj” (ekrany 1–2). Dane: plik ocen z chmury
    //  (src/oceny.py, szuflada „oceny”) – zarobek i werdykt DOKŁADNIE jak na stronie Radaru (src/werdykt.py).
    //  Lista ofert: oferta z bazy -> „Zsynchronizowane”, ramka w kolorze werdyktu, zarobek, „sprzedamy za”.
    //  Strona ogłoszenia: Opłacalność, Wycena części (komputery), Te same części na OLX.
    //  Niczego nie wysyła do OLX – tylko czyta to, co już jest na stronie, i plik ocen z prywatnego repo.
    //  Wymaga w zasięgu: C, esc, skin, nf, ic, FONT, gh, GH_API, CHM, get, set, now, note, PANEL_URL.
    // =========================================================================
    const RN = { tag: 'oceny', asset: 'oceny.json.gz', coMin: 10 };
    const RN_W = {                                    // werdykt (src/werdykt.KOD) -> wygląd; kolory z motywu
      k: { t: 'kupuj', bg: C.vKupBg, ink: C.vKupInk, ring: C.vKup, z: C.vKup },
      na: { t: 'negocjuj (AI)', bg: C.vNegBg, ink: C.vNegInk, ring: C.vNeg, z: C.vNeg },
      n: { t: 'negocjuj', bg: C.vNegBg, ink: C.vNegInk, ring: C.vNeg, z: C.vNeg },
      x: { t: 'AI odradza', bg: C.vOdrBg, ink: C.bad, ring: C.bad, z: C.bad },
      p: { t: 'pomiń · cena rynkowa', bg: C.chip, ink: C.muted, ring: C.line, z: C.ink } };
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
    function rnKarty() {
      if (!RD) { rnPasek(0); return; }
      for (const a of document.querySelectorAll('a[href*="/d/oferta/"]')) {
        const karta = a.closest('[data-cy="l-card"],[data-testid="l-card"]');
        if (!karta || karta.dataset.rn) continue;
        const f = ocena(karta.id && RD.o[karta.id] ? karta : a);
        karta.dataset.rn = f ? f[0] : '-';
        if (!f) continue;
        const o = f[1], w = RN_W[o.w] || RN_W.p;
        if (getComputedStyle(karta).position === 'static') karta.style.position = 'relative';
        karta.style.boxShadow = `0 0 0 ${o.w === 'p' ? 1 : 2}px ${w.ring}`;
        karta.style.borderRadius = '4px';
        karta.insertAdjacentHTML('beforeend', rnZnaczek());
        const rzad = document.createElement('div');
        rzad.dataset.rn = 'rzad';
        rzad.style.cssText = `display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding:8px 10px 10px;font:12.5px/1.4 ${FONT};color:${C.muted}`;
        rzad.innerHTML = skin(rnWerdykt(o) + rnZysk(o) +
          `<span>sprzedamy za <b style="color:${C.text}">~${zl(o.v)}</b>${czemu(o) ? ' · ' + esc(czemu(o)) : ''}</span>`);
        const tytul = karta.querySelector('[data-cy="ad-card-title"]');
        if (tytul && tytul.parentElement && tytul.parentElement !== karta) tytul.parentElement.appendChild(rzad);
        else karta.appendChild(rzad);
      }
      rnIle = document.querySelectorAll('[data-rn]:not([data-rn="-"]):not([data-rn="rzad"])').length;
      rnPasek(rnIle);
    }
    let RN_OPC = {};                                      // opcje z bota: sync {start, stan, mozna, stop}
    function rnPasek(ile) {
      let p = document.getElementById('radar-pasek');
      const karty = document.querySelectorAll('[data-cy="l-card"],[data-testid="l-card"]').length;
      const sync = RN_OPC.sync, st = sync && sync.stan(), mozna = sync && sync.mozna();
      if (!karty && !(st && !st.koniec)) { if (p) p.remove(); return; }
      if (!p) {
        p = document.createElement('div'); p.id = 'radar-pasek';
        p.style.cssText = `position:fixed;right:16px;bottom:16px;z-index:2147483646;display:flex;align-items:center;flex-wrap:wrap;gap:10px;max-width:calc(100vw - 120px);` +
          `background:${C.acc};color:${C.ink};border-radius:4px;padding:8px 10px 8px 14px;font:12.5px ${FONT};box-shadow:0 4px 16px ${C.shadow}`;
        p.addEventListener('click', e => {
          const b = e.target.closest && e.target.closest('button'); if (!b || !RN_OPC.sync) return;
          if (b.dataset.rnsync === 'start') RN_OPC.sync.start(); else if (b.dataset.rnsync === 'stop') RN_OPC.sync.stop();
          setTimeout(() => rnPasek(ile), 300);
        });
        document.body.appendChild(p);
      }
      const kupuj = RD ? [...document.querySelectorAll('[data-cy="l-card"],[data-testid="l-card"]')]
        .filter(k => k.dataset.rn && RD.o[k.dataset.rn] && RD.o[k.dataset.rn].w === 'k').length : 0;
      const at = RD ? Date.parse(RD.t || '') || 0 : 0;
      const przycisk = (co, t, jasny) => `<button type="button" data-rnsync="${co}" style="height:30px;padding:0 12px;border:0;border-radius:4px;cursor:pointer;` +
        `background:${jasny ? C.hi : 'transparent'};color:${jasny ? C.text : C.ink};font:700 12.5px ${FONT};${jasny ? '' : `border:1px solid ${C.ink}55`}">${t}</button>`;
      let h = `<span style="color:${C.hi};display:flex">${ic('check', 16, 2.4)}</span>` +
        (RD ? `<span>Radar na tej stronie: <b style="color:${C.hi}">${ile} z ${karty}</b> w bazie · <b>${kupuj}</b> do kupienia · oceny sprzed <b>${at ? age(at) : '?'}</b></span>`
            : `<span>Radar: wczytuję oceny…</span>`);
      if (st && !st.koniec) h += `<span>· synchronizuję: strona <b>${st.strona}/${st.z}</b> · ${nf(st.ofert)} ofert</span>${przycisk('stop', 'Zatrzymaj')}`;
      else {
        if (st && st.koniec && st.wynik) h += `<span style="opacity:.85">· ostatnio: ${esc(st.wynik)}</span>`;
        if (mozna) h += przycisk('start', 'Synchronizuj tę kategorię (do 25 stron)', true);
      }
      p.innerHTML = skin(h);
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
      setInterval(() => { const st = RN_OPC.sync && RN_OPC.sync.stan(); if (st && (!st.koniec || st.swiezy !== st.wynik)) { if (st.koniec) st.swiezy = st.wynik; rnPasek(rnIle); } }, 1500);
      new MutationObserver(rnOdswiez).observe(document.body, { childList: true, subtree: true });
      setInterval(async () => { const przed = RD && RD.t; await wczytajOceny(); if (RD && RD.t !== przed) {
        document.querySelectorAll('#radar-moduly,#radar-pasek,[data-rn="rzad"],[data-rnz]').forEach(e => e.remove());
        document.querySelectorAll('[data-rn]').forEach(e => { delete e.dataset.rn; e.style.boxShadow = ''; });
        rnOdswiez(); } }, 60e3);
    }
