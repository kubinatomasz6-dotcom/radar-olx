// Nakładka Radaru na OLX (deploy/radar_nakladka.js, bot v3.9) w Node na sztucznej stronie OLX (uruchamia
// tests/test_nakladka_olx.py): plik ocen z „chmury” (gzip, jak src/oceny.py) -> lista ofert: „Zsynchronizowane”,
// werdykt, zysk; oferta spoza bazy bez zmian; strona komputera: 3 moduły (opłacalność, części, te same części).
'use strict';
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const zlib = require('zlib');

const ROOT = path.join(__dirname, '..', '..');
const kod = [fs.readFileSync(path.join(ROOT, 'deploy', 'radar_menu.js'), 'utf8'),
             fs.readFileSync(path.join(ROOT, 'deploy', 'radar_nakladka.js'), 'utf8')].join('\n');

// --- minimalny DOM: elementy z atrybutami, dziećmi, closest/querySelector po prostych selektorach ---
function El(tag, attrs = {}) {
  const e = { tag, attrs: { ...attrs }, children: [], parentElement: null, style: {}, dataset: {}, html: '', id: attrs.id || '' };
  if (attrs['data-rn']) e.dataset.rn = attrs['data-rn'];
  e.appendChild = c => { c.parentElement = e; e.children.push(c); return c; };
  e.insertBefore = (c, ref) => { c.parentElement = e; if (ref == null) e.children.push(c); else e.children.splice(Math.max(0, e.children.indexOf(ref)), 0, c); return c; };
  Object.defineProperty(e, 'nextSibling', { get: () => (e.parentElement ? e.parentElement.children[e.parentElement.children.indexOf(e) + 1] || null : null) });
  e.insertAdjacentHTML = (pos, h) => { e.html += h; };
  e.on = {}; e.addEventListener = (t, f) => { e.on[t] = f; };
  e.setAttribute = (k, v) => { e.attrs[k] = String(v); if (k === 'id') e.id = String(v); };
  e.getAttribute = k => (k in e.attrs ? e.attrs[k] : null);
  e.removeAttribute = k => { delete e.attrs[k]; };
  e.cloneNode = () => { const c = El(e.tag, { ...e.attrs }); c.id = e.id; Object.assign(c.dataset, e.dataset); Object.assign(c.style, e.style); c.html = e.html;
                        e.children.forEach(x => c.appendChild(x.cloneNode(true))); return c; };
  Object.defineProperty(e, 'textContent', { get: () => e.html + e.children.map(x => x.textContent).join(''), set(v) { e.html = String(v); e.children = []; } });
  e.remove = () => { if (e.parentElement) e.parentElement.children.splice(e.parentElement.children.indexOf(e), 1); };
  e.matches = sel => sel.split(',').some(s => pasuje(e, s.trim()));
  e.closest = sel => { for (let x = e; x; x = x.parentElement) if (x.matches(sel)) return x; return null; };
  e.querySelectorAll = sel => wszystkie(e).filter(x => x !== e && x.matches(sel));
  e.querySelector = sel => e.querySelectorAll(sel)[0] || null;
  Object.defineProperty(e, 'innerHTML', { set(v) { e.html = v; }, get: () => e.html });
  Object.defineProperty(e, 'href', { get: () => e.attrs.href });
  return e;
}
const wszystkie = e => [e, ...e.children.flatMap(wszystkie)];
function pasuje(e, s) {
  let m;
  if ((m = s.match(/^\[([\w-]+)="([^"]*)"\]$/))) return (m[1] === 'data-rn' ? e.dataset.rn : e.attrs[m[1]]) === m[2];
  if ((m = s.match(/^([a-z]+)\[([\w-]+)="([^"]*)"\]$/))) return e.tag === m[1] && e.attrs[m[2]] === m[3];
  if ((m = s.match(/^a\[href\*="([^"]+)"\]$/))) return e.tag === 'a' && String(e.attrs.href || '').includes(m[1]);
  if ((m = s.match(/^#([\w-]+)$/))) return e.id === m[1];
  if (s.startsWith('[data-rn]:not')) return e.dataset.rn && e.dataset.rn !== '-' && e.dataset.rn !== 'rzad';
  if (s === '[data-rn]') return 'rn' in e.dataset;
  if ((m = s.match(/^\[data-([\w-]+)\]$/))) return e.dataset[m[1]] != null || e.attrs['data-' + m[1]] != null;
  if (s === '[data-rnz]') return false;
  if (s === 'a[href]') return e.tag === 'a' && !!e.attrs.href;
  if (/^[a-z0-9]+$/.test(s)) return e.tag === s;
  // ogólnie: tag.klasa[atr], [atr="v"], [atr^="v"], [atr*="v"] (selektory reklam v3.36)
  if ((m = s.match(/^([a-z0-9]+)?((?:\.[\w-]+)*)((?:\[[\w-]+(?:[\^*$]?="[^"]*")?\])*)$/)) && (m[1] || m[2] || m[3])) {
    if (m[1] && e.tag !== m[1]) return false;
    const kl = String(e.attrs.class || '').split(/\s+/);
    if (m[2] && !m[2].split('.').filter(Boolean).every(c => kl.includes(c))) return false;
    for (const [, n, op, v] of m[3].matchAll(/\[([\w-]+)(?:([\^*$]?)="([^"]*)")?\]/g)) {
      const w = n === 'id' ? e.id || e.attrs.id : e.attrs[n];
      if (w == null) return false;
      if (v === undefined) continue;
      const x = String(w);
      if (op === '^' ? !x.startsWith(v) : op === '*' ? !x.includes(v) : op === '$' ? !x.endsWith(v) : x !== v) return false;
    }
    return true;
  }
  return false;
}
function karta(id, href, tytul, cena = '10 zł') {
  const k = El('div', { 'data-cy': 'l-card', id: String(id) });
  const tresc = k.appendChild(El('div'));
  tresc.appendChild(El('img', { src: 'stare.jpg' }));
  tresc.appendChild(El('div', { 'data-cy': 'ad-card-title' })).appendChild(El('a', { href })).appendChild(El('h4')).html = tytul || '';
  tresc.appendChild(El('span')).html = tytul || '';                 // tytuł bywa na karcie OLX drugi raz (np. dla czytników ekranu)
  tresc.appendChild(El('p', { 'data-testid': 'ad-price' })).html = cena;
  tresc.appendChild(El('a', { href }));
  tresc.appendChild(El('p', { 'data-testid': 'location-date' }));
  k.appendChild(El('a', { href }));
  return k;
}

const PC = 1117000001, RAM = 1117000002, OBCA = 1117000003, CPU = 1117000004;
const dane = { v: 1, t: new Date(Date.now() - 6 * 60e3).toISOString(), fl: { sa_tansze: 'są tańsze (ten sam model)' },
  o: {
    [PC]: { s: 'o', p: 'komputery', w: 'k', z: 170, v: 750, c: 505, vs: -40, pw: 'niska', k: 'komputery|pelna|i5-8400|16',
            t: 'Komputer DELL i5-8400 16 GB', cena: 490, m: 'Szamotuły', u: '/d/oferta/komputer-dell-CID99-IDQaXBQ.html',
            pc: { cpu: 'i5-8400', cpu_key: 'Intel i5-8400', ram_gb: 16, ddr: 'DDR4', dyski: [{ gb: 256, typ: 'SSD' }],
                  czesci: { procesor: 80, RAM: 350, dyski: 120, reszta: 200 }, wartosc_czesci: 750 } },
    [RAM]: { s: 'o', p: 'ram', w: 'p', z: -3, v: 45, c: 55, k: 'ram|model|DDR4 8GB', n: 14, t: 'RAM DDR4 8GB', cena: 40, m: 'Radomsko',
             u: '/d/oferta/ram-ddr4-CID99-IDabc123.html', fl: ['sa_tansze'] },
    [CPU]: { s: 'o', p: 'procesory', w: 'n', z: 20, v: 120, k: 'procesory|model|Intel i5-8400', t: 'Procesor i5-8400', cena: 90,
             m: 'Kraków', u: '/d/oferta/i5-8400-CID99-IDcpu1.html' },
  },
  sp: { 'ram|model|DDR4 8GB': [['DDR4 8GB', 42, '2026-12-01', 3]] } };

(async () => {
  const gm = new Map(), notatki = [], obserwatorzy = [], repoRej = { d: {}, sha: null, n: 0, msg: [] };
  let przesuniecie = 0, plik = dane, wersja = 'T1';
  const body = El('body'), lista = body.appendChild(El('main'));
  for (const [id, u, c] of [[PC, dane.o[PC].u, '490 zł'], [RAM, dane.o[RAM].u, '40 zł do negocjacji'], [OBCA, '/d/oferta/obca-CID99-IDzzz.html', '100 zł']])
    lista.appendChild(karta(id, 'https://www.olx.pl' + u, '', c));
  const ctx = {
    console, Date, Math, JSON, Promise, TextEncoder, TextDecoder, Blob, Response, DecompressionStream, Uint8Array, URL, atob, btoa, String, Object,
    setTimeout: f => setImmediate(f), setInterval: () => 1, clearInterval() {},
    getComputedStyle: () => ({ position: 'static' }),
    location: { href: 'https://www.olx.pl/elektronika/komputery/', origin: 'https://www.olx.pl' }, URLSearchParams,
    sessionStorage: { _m: {}, getItem(k) { return this._m[k] ?? null; }, setItem(k, v) { this._m[k] = String(v); }, removeItem(k) { delete this._m[k]; } },
    document: { body, createElement: t => El(t), getElementById: id => wszystkie(body).find(x => x.id === id) || null,
                querySelectorAll: s => body.querySelectorAll(s), querySelector: s => body.querySelector(s) },
    MutationObserver: function (cb) { this.observe = () => { obserwatorzy.push(cb); }; this.disconnect = () => { obserwatorzy.splice(obserwatorzy.indexOf(cb), 1); }; },
    GM_getValue: (k, d) => (gm.has(k) ? gm.get(k) : d), GM_setValue: (k, v) => gm.set(k, v),
    now: () => Date.now() + przesuniecie, get: (k, d) => (gm.has(k) ? gm.get(k) : d), set: (k, v) => gm.set(k, v),
    note: (m, k) => notatki.push([m, k]), PANEL_URL: 'https://radar.example',
    CHM: { repo: 'x/radar-dane', token: 't' }, GH_API: 'https://api.github.com',
    gh: async (m, u, data) => {
      if (/contents\/negocjacje\.json$/.test(u)) {                // wspólny rejestr negocjacji (repo z danymi)
        if (m === 'GET') return repoRej.sha ? { status: 200, text: JSON.stringify({ sha: repoRej.sha, content: Buffer.from(JSON.stringify(repoRej.d)).toString('base64') }) } : { status: 404, text: '' };
        const b = JSON.parse(data);
        if ((b.sha || null) !== repoRej.sha) return { status: 409, text: '' };
        repoRej.d = JSON.parse(Buffer.from(b.content, 'base64').toString('utf8')); repoRej.sha = 's' + (++repoRej.n); repoRej.msg.push(b.message);
        return { status: 200, text: '{}' };
      }
      return /releases\/tags\/oceny$/.test(u) ? { status: 200, text: JSON.stringify({ assets: [{ id: 7, name: 'oceny.json.gz', updated_at: wersja }] }) } : { status: 404, text: '' };
    },
    GM_xmlhttpRequest: req => { assert.ok(/releases\/assets\/7$/.test(req.url) && req.responseType === 'arraybuffer');
      const gz = zlib.gzipSync(Buffer.from(JSON.stringify(plik)));
      setImmediate(() => req.onload({ status: 200, response: gz.buffer.slice(gz.byteOffset, gz.byteOffset + gz.length) })); },
  };
  ctx.RADAR_MOTYW = 'olx';                               // jak w bocie OLX v3.9
  vm.createContext(ctx);
  vm.runInContext(kod + '\nthis.T = { rnAdblock, rnAdSkan, rnStronaNeg, rnCenaTekst, rnNegOdswiezKarty, rnNegRamka, rnNegBlok, rnRejDodaj, rnRejSync, rnNegOpisy, rnNegKwoty: c => RN_NEG_PROC.map(p => rnNegKwota(c, p)), rnNegWykonaj, czyscMsg: () => { RN_MSG = null; }, rnStart, rnIleTeraz: () => rnIle, radarNakladka, rnKarty, rnStrona, rnPasek, rnPoSync, wczytajOceny, rnOplLista, rnLista, rnAl, rnAlPill, alUstaw: al => { RD = Object.assign({}, RD || { o: {} }, { al }); } };', ctx, { filename: 'nakladka.js' });

  let sync = null, startow = 0, stopow = 0;
  const opc = { sync: { start: () => { startow++; sync = { nazwa: 'Komputery', start: Date.now() - 30e3, faza: 'pobieram', strona: 3, z: 25, ofert: 120, koniec: false }; },
                        stan: () => sync, mozna: () => true,
                        stop: () => { stopow++; Object.assign(sync, { koniec: true, koniecAt: Date.now(), wyslane: 120, nowe: 40, przerwano: true, wynik: 'x', oferty: [[String(OBCA), 'https://www.olx.pl/d/oferta/obca-CID99-IDzzz.html']], poza: [['555', 'https://www.olx.pl/d/oferta/wentylator-CID99-IDwen1.html']] }); } } };
  await ctx.T.radarNakladka(opc);
  const rnIleTeraz = () => ctx.T.rnIleTeraz();
  await new Promise(r => setTimeout(r, 50));
  assert.ok(notatki.some(([m]) => /nowe oceny \(3 ofert\)/.test(m)), 'plik ocen pobrany i rozpakowany: ' + JSON.stringify(notatki));
  assert.ok(gm.get('rn_oceny_gz') && gm.get('rn_oceny_at') === 'T1', 'plik zapamiętany (bez pobierania przy każdej stronie)');

  const [kPc, kRam, kObca] = lista.children;
  assert.strictEqual(kPc.dataset.rn, String(PC));
  assert.ok(/Zsynchronizowane/.test(kPc.html), 'plakietka');
  assert.strictEqual(kObca.dataset.rn, '-', 'oferta spoza bazy: bez plakietki');
  assert.ok(!/Zsynchronizowane/.test(kObca.html));
  const rzad = kPc.children[0].children.find(x => x.dataset.rn === 'rzad');
  const tr = kPc.children[0].children;
  assert.ok(tr.indexOf(rzad) === tr.findIndex(x => x.attrs['data-testid'] === 'location-date') - 1, 'wiersz w ramce karty, tuż przed „miasto · data”');
  assert.ok(!kPc.children.some(x => x.dataset.rn === 'rzad'), 'nie pod kartą');
  assert.ok(rzad && /kupuj/.test(rzad.html) && /\+170 zł/.test(rzad.html) && /Cena OLX/.test(rzad.html), 'werdykt i zysk pod tytułem');
  assert.ok(/^0 0 0 3px #16A34A, 0 0 18px/i.test(kPc.style.boxShadow), 'opłacalna („kupuj”): gruba zielona ramka i poświata: ' + kPc.style.boxShadow);
  assert.ok(/^0 0 0 2px /.test(kRam.style.boxShadow), 'pozostałe: wyraźniejsza ramka');
  const rzadRam = kRam.children[0].children.find(x => x.dataset.rn === 'rzad');
  assert.ok(/pomiń · cena rynkowa/.test(rzadRam.html) && /−3 zł/.test(rzadRam.html));
  assert.ok(!/border-radius:(1[0-9]|[5-9])px/.test(rzad.html), 'paleta OLX: kanciaste rogi');
  const pasek = ctx.document.getElementById('radar-pasek');
  // karta Radaru (v3.19, projekt „4 · Pasek Radaru”): nagłówek, 3 kafelki, „Pokaż”, strefa akcji – ten sam układ w każdym stanie
  const kafel = (t, v) => new RegExp(t + '</span><b[^>]*>' + v).test(pasek.html);
  const uklad = () => ['hd', 'ts', 'sg', 'ak'].every(n => pasek.html.includes(`data-rnsek="${n}"`)) && /width:400px/.test(pasek.style.cssText);
  assert.ok(pasek && uklad() && kafel('w Radarze .widoczne.', '2 z 3') && kafel('opłacalne', '1') && kafel('czeka na ocenę', '0'), 'karta: ' + (pasek && pasek.html));
  assert.ok(/Synchronizuj tę kategorię/.test(pasek.html) && /data-rnsync="start"/.test(pasek.html), 'przycisk synchronizacji');
  assert.ok(/data-rnsync="pokaz:wszystkie"/.test(pasek.html) && /data-rnsync="pokaz:sledzone"/.test(pasek.html) && !/pokaz:oplacalne/.test(pasek.html), 'Pokaż: Wszystkie · Śledzone (Opłacalne osobno)');
  const klik = co => pasek.on.click({ target: { closest: () => ({ dataset: { rnsync: co } }) } });
  // strzałka w lewym dolnym rogu: zwija kartę do zakładki „Radar”, kliknięcie zakładki rozwija (zapamiętane)
  assert.ok(/data-rnsync="zwin"/.test(pasek.html) && /left:-11px;bottom:-11px/.test(pasek.html), 'strzałka zwijania');
  klik('zwin');
  assert.ok(gm.get('rn_pasek_zwiniety') === true && /data-rnsync="rozwin"/.test(pasek.html) && /Radar · 2\/3 · <span[^>]*>1 opłacalne/.test(pasek.html) && !/Synchronizuj/.test(pasek.html), 'zwinięta: ' + pasek.html);
  klik('rozwin');
  assert.ok(gm.get('rn_pasek_zwiniety') === false && uklad() && /Synchronizuj tę kategorię/.test(pasek.html), 'rozwinięta');
  ctx.T.czyscMsg();
  klik('start'); assert.strictEqual(startow, 1);
  ctx.T.rnPasek(2);
  const h1 = pasek.html;
  assert.ok(uklad() && kafel('w Radarze .widoczne.', '2 z 3'), 'ten sam układ w trakcie synchronizacji');
  assert.ok(/Pobieranie z OLX/.test(h1) && /Synchronizuję: Komputery/.test(h1) && />12%</.test(h1) && /width:12%/.test(h1), 'karta postępu: ' + h1);
  assert.ok(/strona <b>3<\/b> z 25/.test(h1) && /zostało ~/.test(h1) && /data-rnsync="stop"/.test(h1) && !/data-rnsync="start"/.test(h1) && !/NaN/.test(h1));
  sync.faza = 'wysylam'; ctx.T.rnPasek(2);
  assert.ok(/Wysyłam 120 ofert do Radaru/.test(pasek.html) && /rnFala/.test(pasek.html), 'krok 2: wysyłka');
  klik('stop'); assert.strictEqual(stopow, 1);
  ctx.T.rnPasek(2);
  await ctx.T.rnPoSync(); ctx.T.rnPasek(rnIleTeraz());
  assert.ok(/chmura liczy zysk/.test(pasek.html) && /wysłano <b>120<\/b> ofert · <b>40<\/b> nowych/.test(pasek.html) && /zatrzymano/.test(pasek.html), 'krok 3: ' + pasek.html);
  // od razu, bez czekania na chmurę: wysłana oferta „Zsynchronizowane · ocena za chwilę”, też po F5 (GM rn_czeka)
  assert.ok(/Zsynchronizowane/.test(kObca.html) && kObca.dataset.rn === 'c' + OBCA, 'oferta wysłana od razu oznaczona: ' + kObca.dataset.rn);
  const rzadObca = kObca.children[0].children.find(x => x.dataset.rn === 'rzad');
  assert.ok(rzadObca && /ocena za chwilę/.test(rzadObca.html));
  assert.ok(gm.get('rn_czeka')[OBCA], 'zapamiętane na F5');
  assert.ok(gm.get('rn_poza')['555'] && gm.get('rn_poza')['555'][1] === 'wen1', 'działy poza Radarem zapamiętane (szary dopisek na karcie)');
  assert.ok(kafel('w Radarze .widoczne.', '3 z 3 <span[^>]*>\\+1') && kafel('czeka na ocenę', '1'), 'stan strony od razu: ' + pasek.html);
  // chmura przeliczyła: nowy plik ocen (oferta „obca” już w bazie) -> stan po
  plik = { ...dane, t: new Date().toISOString(), o: { ...dane.o, [OBCA]: { s: 'o', p: 'ram', w: 'k', z: 60, v: 200, k: 'ram|x', t: 'X', cena: 100, m: 'Ł', u: '/d/oferta/obca-CID99-IDzzz.html' } } };
  wersja = 'T2'; przesuniecie = 3 * 60e3;
  await ctx.T.rnPoSync(); ctx.T.rnPasek(rnIleTeraz());
  assert.ok(/Gotowe – oceny zaktualizowane/.test(pasek.html) && kafel('w Radarze .widoczne.', '3 z 3 <span[^>]*>\\+1') && kafel('opłacalne', '2') && kafel('czeka na ocenę', '0'), 'koniec: ' + pasek.html);
  assert.ok(/Synchronizuj ponownie/.test(pasek.html) && uklad());
  assert.ok(/Zsynchronizowane/.test(kObca.html), 'karta przebudowana z nowymi ocenami');
  assert.ok(!gm.get('rn_czeka')[OBCA] && /kupuj/.test(kObca.children[0].children.find(x => x.dataset.rn === 'rzad').html), 'po ocenie: zwykły werdykt zamiast „czeka”');
  klik('zamknij'); ctx.T.rnPasek(3);
  assert.ok(kafel('w Radarze .widoczne.', '3 z 3<') && /Synchronizuj tę kategorię/.test(pasek.html), 'spoczynek ze świeżym stanem: ' + pasek.html);
  przesuniecie = 0;
  const kWen = lista.appendChild(karta('555', 'https://www.olx.pl/d/oferta/wentylator-CID99-IDwen1.html'));
  ctx.T.rnKarty();
  const rWen = kWen.children[0].children.find(x => x.dataset.rn === 'rzad');
  assert.ok(kWen.dataset.rn === '-' && rWen && /dział, którego nie śledzimy/.test(rWen.html) && !/Zsynchronizowane/.test(kWen.html), 'oferta spoza działów Radaru');
  // Pokaż: Śledzone – chowa tylko działy spoza Radaru (zapamiętane)
  klik('pokaz:sledzone');
  assert.ok(kWen.style.display === 'none' && gm.get('rn_pokaz') === 'sledzone' && kPc.style.display !== 'none' && kRam.style.display !== 'none', 'ukryte tylko nieśledzone');
  ctx.T.rnPasek(4); assert.ok(/Schowano 1 ofert z działów/.test(pasek.html), 'komunikat: ' + pasek.html);
  klik('pokaz:wszystkie'); assert.ok(kWen.style.display === '', 'pokazane z powrotem');
  // nic nie wiadomo o działach + bot zajęty: komunikat w karcie, synchronizacja rusza sama, gdy bot skończy
  kWen.remove();
  let proby = 0; opc.sync.start = () => (++proby === 1 ? 'zajety' : undefined);
  const stareTO = ctx.setTimeout; ctx.setTimeout = (f, ms) => (ms >= 20e3 ? 0 : stareTO(f, ms));   // ponowienie za 20 s – ręcznie
  klik('pokaz:sledzone');
  await new Promise(r => setTimeout(r, 20));
  assert.ok(proby === 1 && /Bot właśnie pobiera nowe oferty – synchronizacja ruszy sama/.test(pasek.html), 'komunikat o zajętym bocie: ' + pasek.html);
  ctx.setTimeout = stareTO; ctx.T.rnStart();
  await new Promise(r => setTimeout(r, 20));
  assert.ok(proby >= 2, 'ponowiona synchronizacja po zajętym bocie: ' + proby);
  assert.ok(/Pobieranie z OLX/.test(pasek.html) && uklad(), 'po ponowieniu: karta synchronizacji widoczna');
  gm.set('rn_pokaz', 'wszystkie');

  // strona ogłoszenia komputera: moduły przed opisem
  const tresc = body.appendChild(El('div'));
  const opis = tresc.appendChild(El('div', { 'data-cy': 'ad_description' }));
  ctx.location.href = 'https://www.olx.pl' + dane.o[PC].u;
  ctx.T.rnStrona();
  const box = tresc.children[0];
  assert.strictEqual(box.id, 'radar-moduly');
  assert.strictEqual(tresc.children[1], opis, 'moduły tuż przed opisem');
  for (const t of ['Opłacalność', 'Wycena części zestawu', 'Te same części na OLX', 'Zsynchronizowane', 'Suma części osobno', '750 zł', 'i5-8400', 'Procesor i5-8400'])
    assert.ok(box.html.includes(t), 'moduły: brak „' + t + '”');
  assert.ok(box.html.includes('https://radar.example/oferta?id=' + PC), 'link do Radaru');
  ctx.T.rnStrona();
  assert.strictEqual(tresc.children.filter(x => x.id === 'radar-moduly').length, 1, 'bez dublowania przy odświeżeniu');

  // RAM: flagi z etykietą jak na stronie, ostatnie sprzedaże
  ctx.location.href = 'https://www.olx.pl' + dane.o[RAM].u;
  ctx.T.rnStrona();
  const box2 = tresc.children.find(x => x.id === 'radar-moduly');
  assert.ok(/są tańsze \(ten sam model\)/.test(box2.html) && /Ostatnio sprzedane/.test(box2.html) && !/Wycena części/.test(box2.html));
  // ---- „Śledzone”: działy ofert z bieżącej strony (strumień ofert OLX) ----
  const STRUMIEN = Array.from({ length: 200 }, (_, i) => ({ id: 9000 + i, title: 'Oferta ' + i, url: `https://www.olx.pl/d/oferta/o-CID99-IDs${i}.html`,
    category: { id: i % 4 === 3 ? 9 : 2184 }, params: [{ key: 'price', value: { label: `${100 + i} zł`, negotiable: i % 2 === 0 } }, { key: 'state', value: { label: 'Używane' } }],
    location: { city: { name: 'Kraków' } }, created_time: new Date().toISOString(), photos: [{ link: `https://img/${i};s={width}x{height}` }] }));
  const zapytania = [];
  ctx.fetch = async u => { const q = new URL(String(u)).searchParams; zapytania.push(Object.fromEntries(q));
    const off = +q.get('offset'), lim = +q.get('limit');
    return { ok: true, status: 200, json: async () => ({ data: STRUMIEN.slice(off, off + lim), metadata: { visible_total_count: STRUMIEN.length } }) }; };
  opc.olx = { lista: () => ({ categoryId: 2184, query: null }), sledzony: ad => ad.category.id !== 9, pauza: async () => {}, przerwa: () => false, odmowa() {}, zajety: () => false };
  const strona = (n, ...ofs) => {                  // strona OLX nr n: karty z pozycji (n-1)*40 … (tu: pierwsze 4)
    lista.children.slice().forEach(x => x.remove());
    ctx.location.href = `https://www.olx.pl/elektronika/komputery/podzespoly-i-czesci/karty-graficzne/?page=${n}&search%5Border%5D=created_at%3Adesc`;
    for (const i of ofs) lista.appendChild(karta(String(9000 + i), STRUMIEN[i].url, STRUMIEN[i].title));
  };
  const widoczne = () => lista.children.filter(k => k.style.display !== 'none');
  // „Śledzone” bez dopełniania: jedno zapytanie o bieżącą stronę (działy ofert), nieśledzone schowane, nic nie dochodzi z dalszych stron
  strona(1, 0, 1, 2, 3);
  gm.set('rn_pokaz', 'wszystkie'); klik('pokaz:sledzone');
  await new Promise(r => setTimeout(r, 80));
  assert.ok(lista.children.find(k => k.id === '9003').style.display === 'none' && widoczne().length === 3, 'nieśledzona z tej strony schowana (dział z OLX, bez synchronizacji)');
  assert.ok(lista.children.length === 4 && !lista.children.some(k => k.dataset.rnfill), 'bez kopii kart z dalszych stron');
  assert.ok(zapytania.length === 1 && zapytania[0].offset === '0' && zapytania[0].category_id === '2184' && zapytania[0].sort_by === 'created_at:desc', 'jedno zapytanie – ta strona: ' + JSON.stringify(zapytania));
  strona(2, 40, 41, 42, 43); zapytania.length = 0; ctx.T.rnKarty(); await new Promise(r => setTimeout(r, 80));
  assert.ok(zapytania.length === 1 && zapytania[0].offset === '40' && widoczne().length === 3, 'strona 2: jej własne oferty, jedno zapytanie: ' + JSON.stringify(zapytania));
  ctx.T.rnKarty(); await new Promise(r => setTimeout(r, 30));
  assert.strictEqual(zapytania.length, 1, 'ta sama strona nie pyta OLX drugi raz');
  klik('pokaz:wszystkie');

  // „Pokaż tylko opłacalne”: z bazy Radaru (bez przeglądania podstron), cała lista naraz na 1. stronie
  const iso = h => new Date(Date.now() - h * 3600e3).toISOString();
  plik = { ...dane, t: new Date().toISOString(), o: { ...dane.o,
    9101: { s: 'o', p: 'karty_graficzne', w: 'k', z: 300, v: 1200, t: 'RTX 3070 Ti', cena: 900, m: 'Poznań', u: '/d/oferta/rtx-CID99-IDk1.html', kat: 2184, ts: iso(5), f: 'https://img/k1;s={width}x{height}', st: 'Używane', b: 0, dl: 0, lm: 'poznan', lw: 'wielkopolskie' },
    9102: { s: 'o', p: 'karty_graficzne', w: 'k', z: 150, v: 500, t: 'RX 6600', cena: 350, m: 'Łódź', u: '/d/oferta/rx-CID99-IDk2.html', kat: 2184, ts: iso(1), f: 'https://img/k2;s={width}x{height}', st: 'Używane', b: 0, dl: 0, lm: 'lodz', lw: 'lodzkie' },
    9103: { s: 'o', p: 'ram', w: 'k', z: 80, v: 200, t: 'RAM 32GB', cena: 100, m: 'Gdańsk', u: '/d/oferta/ram-CID99-IDk3.html', kat: 2187, ts: iso(2) },
    9106: { s: 'o', p: 'karty_graficzne', w: 'k', z: 150, v: 500, t: 'RX  6600', cena: 350, m: 'Łódź', u: '/d/oferta/rx-again-CID99-IDk6.html', kat: 2184, ts: iso(30), st: 'Używane' },
    9104: { s: 'v', p: 'karty_graficzne', w: 'k', z: 90, v: 400, t: 'GTX z Vinted', cena: 250, u: '/x', kat: 2184, ts: iso(3) } } };
  wersja = 'T3'; gm.set('rn_oceny_spr', 0); await ctx.T.wczytajOceny();
  opc.olx.lista = () => ({ categoryId: 2184, allowedCats: [2184], query: null, key: 'K', keyBase: 'K' });
  klik('pokaz:wszystkie');
  strona(2, 40, 41, 42, 43); ctx.T.rnKarty(); ctx.T.rnPasek(rnIleTeraz());
  assert.ok(/Odśwież listę i pokaż opłacalne <span[^>]*>· brak skanu tej listy/.test(pasek.html), 'bez skanu tej listy nie ma opłacalnych ze starej bazy: ' + pasek.html);
  // klik: najpierw synchronizacja tej listy; bot zajęty długim skanem -> „czeka” (skan ustępuje), po chwili ponowny start
  const startOrg = opc.sync.start, stanOrg = opc.sync.stan; let starty = 0;
  opc.sync.stan = () => null; opc.sync.start = () => (++starty === 1 ? 'czeka' : 'koniec testu');
  ctx.T.czyscMsg(); klik('opl'); await new Promise(r => setTimeout(r, 30));
  assert.ok(starty === 2 && /page=2/.test(ctx.location.href) && !lista.children.some(k => k.dataset.rnopl), 'bez skanu: synchronizacja z pierwszeństwem (ponowiona po „czeka”), bez starych ofert: ' + starty);
  opc.sync.start = startOrg; opc.sync.stan = stanOrg; ctx.T.czyscMsg();
  // skan sprzed 2 h jest za stary – oferty mogły zniknąć z OLX
  gm.set('rn_skan', { K: { t: Date.now() - 2 * 3600e3, ids: ['9102', '9101'] } }); ctx.T.rnPasek(rnIleTeraz());
  assert.ok(ctx.T.rnOplLista().length === 0 && /skan sprzed 2 h jest za stary/.test(pasek.html), 'stary skan: najpierw odświeżenie: ' + pasek.html);
  // skan 25 stron tej listy (kolejność OLX): tylko te oferty wchodzą do „opłacalnych”; 9107 jest w bazie, ale nie w skanie
  plik.o[9107] = { s: 'o', p: 'karty_graficzne', w: 'k', z: 500, v: 900, t: 'Stara RTX', cena: 400, m: 'Kielce', u: '/d/oferta/stara-CID99-IDk7.html', kat: 2184, ts: iso(0.5) };
  wersja = 'T3b'; gm.set('rn_oceny_spr', 0); await ctx.T.wczytajOceny();
  gm.set('rn_skan', { K: { t: Date.now() - 60e3, ids: ['9102', '9101', '9103', '9104', '9106', '9105'] } });
  ctx.T.rnPasek(rnIleTeraz());
  assert.ok(/data-rnsync="opl"/.test(pasek.html) && /Pokaż tylko opłacalne <span[^>]*>· 2 w skanie tej listy/.test(pasek.html), 'przycisk z liczbą ze skanu: ' + pasek.html);
  klik('opl');
  assert.ok(!/page=/.test(ctx.location.href), 'przejście na 1. stronę listy: ' + ctx.location.href);
  strona(1, 0, 1, 2, 3); ctx.T.rnKarty(); ctx.T.rnPasek(rnIleTeraz());
  const opl = lista.children.filter(k => k.dataset.rnopl === '1');
  assert.deepStrictEqual(opl.map(k => k.id), ['9102', '9101'], 'tylko „kupuj” ze skanu tej listy (bez Vinted, bez powtórzonej, bez spoza skanu), kolejność OLX');
  assert.ok(opl.every(k => !k.textContent.includes(STRUMIEN[0].title)) && wszystkie(opl[1]).some(x => x.tag === 'h4' && x.textContent === 'RTX 3070 Ti'), 'tytuł oferty, nie karty-wzoru: ' + opl.map(k => k.textContent));
  assert.ok(widoczne().length === 2 && widoczne().every(k => k.dataset.rnopl === '1'), 'reszta schowana');
  assert.ok(opl[0].textContent.includes('RX 6600') && opl[0].textContent.includes('350 zł') && opl[0].textContent.includes('Łódź') &&
            wszystkie(opl[0]).some(x => x.tag === 'img' && x.attrs.src === 'https://img/k2;s=400x300'), 'karta z danymi z bazy: ' + opl[0].textContent);
  assert.ok(/Tylko opłacalne: 2 ze skanu tej listy/.test(pasek.html) && /data-rnsync="opl-wyjdz"/.test(pasek.html), 'stan w karcie: ' + pasek.html);
  assert.ok(/kupuj/.test(opl[0].children[0].children.find(x => x.dataset.rn === 'rzad').html), 'werdykt na karcie');
  klik('opl-wyjdz');
  assert.ok(!lista.children.some(k => k.dataset.rnopl) && widoczne().length === 4, 'Wróć do listy: zwykła strona OLX: ' + JSON.stringify(lista.children.map(k => [k.id, k.style.display, k.dataset.rnopl, k.dataset.rnfill, k.dataset.rnbylo])) + gm.get('rn_pokaz'));

  // zgodność z filtrami OLX: lokalizacja z adresu, stan, prywatne/firmowe, przesyłka, zdjęcie, sortowanie – niezależnie od Radaru
  plik = { ...plik, t: new Date().toISOString(), o: { ...plik.o,
    9105: { s: 'o', p: 'karty_graficzne', w: 'k', z: 200, v: 900, t: 'RTX 3060 nowa', cena: 500, m: 'Warszawa', u: '/d/oferta/rtx3060-CID99-IDk5.html', kat: 2184, ts: iso(8), st: 'Nowe', b: 1, dl: 1, lm: 'warszawa', lw: 'mazowieckie' } } };
  wersja = 'T4'; gm.set('rn_oceny_spr', 0); await ctx.T.wczytajOceny();
  const BAZA = 'https://www.olx.pl/elektronika/komputery/podzespoly-i-czesci/karty-graficzne/';
  const oplDla = (lok, qs) => { opc.olx.lista = () => ({ categoryId: 2184, allowedCats: [2184], query: null, lok, key: lok || qs ? `K|${lok || ''}|${qs}` : 'K', keyBase: 'K' });
    ctx.location.href = BAZA + (lok ? lok + '/' : '') + (qs ? '?' + qs : ''); return ctx.T.rnOplLista().map(([id]) => id); };
  assert.deepStrictEqual(oplDla(null, ''), ['9102', '9101', '9105'], 'bez filtrów OLX: cały skan, kolejność OLX');
  assert.deepStrictEqual(oplDla('lodzkie', ''), ['9102'], 'województwo z adresu');
  assert.deepStrictEqual(oplDla('warszawa', ''), ['9105'], 'miasto z adresu');
  assert.deepStrictEqual(oplDla(null, 'search%5Bfilter_enum_state%5D%5B0%5D=new'), ['9105'], 'stan: nowe');
  assert.deepStrictEqual(oplDla(null, 'search%5Bfilter_enum_state%5D%5B0%5D=used&search%5Bfilter_enum_state%5D%5B1%5D=new').length, 3, 'stan: używane lub nowe');
  assert.deepStrictEqual(oplDla(null, 'search%5Bprivate_business%5D=private'), ['9102', '9101'], 'tylko prywatne');
  assert.deepStrictEqual(oplDla(null, 'search%5Bprivate_business%5D=business'), ['9105'], 'tylko firmowe');
  assert.deepStrictEqual(oplDla(null, 'search%5Bcourier%5D=1'), ['9105'], 'z przesyłką OLX');
  assert.deepStrictEqual(oplDla(null, 'search%5Bphotos%5D=1'), ['9102', '9101'], 'tylko ze zdjęciem');
  assert.deepStrictEqual(oplDla(null, 'courier=1&search%5Border%5D=created_at%3Adesc'), ['9105'], '„Tylko z przesyłką” z adresu OLX (courier=1)');
  klik('pokaz:wszystkie'); ctx.T.rnPasek(rnIleTeraz());
  assert.ok(/Pokaż tylko opłacalne <span[^>]*>· 1 w skanie kategorii \+ filtry OLX/.test(pasek.html), 'zmiana filtra OLX bez nowego skanu -> filtr nałożony na skan kategorii: ' + pasek.html);
  // skan dokładnie tej listy (z przesyłką) ma pierwszeństwo: jego oferty, w jego kolejności
  gm.set('rn_skan', { ...gm.get('rn_skan'), 'K||courier=1&search%5Border%5D=created_at%3Adesc': { t: Date.now(), ids: ['9101', '9105'] } });
  assert.deepStrictEqual(ctx.T.rnOplLista().map(([id]) => id), ['9101', '9105'], 'skan tej listy: dokładnie to, co OLX pokazał z filtrami');
  // OLX dokleja/usuwa domyślne sortowanie w adresie – skan zrobiony przy ?courier=1 dalej pasuje
  gm.set('rn_skan', { K: gm.get('rn_skan').K, 'K||courier=1': { t: Date.now(), ids: ['9101', '9105'] } });
  assert.deepStrictEqual(ctx.T.rnOplLista().map(([id]) => id), ['9101', '9105'], 'ten sam skan mimo innego zapisu sortowania w adresie');
  ctx.T.rnPasek(rnIleTeraz()); assert.ok(/· 2 w skanie tej listy/.test(pasek.html), 'opis: skan tej listy');
  // synchronizacja dostaje filtry OLX tej listy (bot skanuje 25 stron dokładnie tej listy)
  let filtrySync = null; const startPrzed = opc.sync.start; opc.sync.start = f => { filtrySync = f; return 'zajety'; };
  ctx.T.czyscMsg(); klik('start'); await new Promise(r => setTimeout(r, 20));
  assert.ok(filtrySync && filtrySync.api.some(([k, v]) => k === 'courier' && v === '1') && filtrySync.sort === 'created_at:desc' &&
            !filtrySync.api.some(([k]) => k === 'category_id'), 'filtry do synchronizacji: ' + JSON.stringify(filtrySync));
  opc.sync.start = startPrzed;
  assert.strictEqual(Object.fromEntries(ctx.T.rnLista().api).courier, '1', 'przesyłka też w zapytaniu o tę stronę / synchronizacji');
  assert.deepStrictEqual(oplDla(null, 'search%5Border%5D=filter_float_price%3Aasc'), ['9102', '9105', '9101'], 'sortowanie OLX: od najtańszych');
  assert.deepStrictEqual(oplDla(null, 'search%5Border%5D=filter_float_price%3Adesc'), ['9101', '9105', '9102'], 'sortowanie OLX: od najdroższych');
  oplDla('mazowieckie', 'search%5Bfilter_enum_state%5D%5B0%5D=new&search%5Bfilter_enum_brand%5D%5B0%5D=nvidia');
  klik('opl'); ctx.T.rnPasek(rnIleTeraz());
  assert.ok(/Tylko opłacalne: 1 ze skanu kategorii \(25 stron\)/.test(pasek.html) && /Filtry OLX: mazowieckie · Nowe · pominięte: filter_enum_brand/.test(pasek.html), 'opis filtrów OLX w karcie: ' + pasek.html);
  klik('opl-wyjdz');
  // zapytania wtyczki (synchronizacja, działy strony): filtry OLX idą do zapytania (lokalizacja -> id z danych strony, promień, prywatne/firmowe)
  const skrypt = body.appendChild(El('script')); skrypt.html = 'window.__PRERENDERED_STATE__="{\\"location\\":{\\"cityName\\":\\"Kraków\\",\\"cityId\\":8959,\\"cityNormalizedName\\":\\"krakow\\",\\"regionId\\":4}}"';
  oplDla('krakow', 'search%5Bdist%5D=15&search%5Bprivate_business%5D=private&search%5Bfilter_enum_state%5D%5B0%5D=used');
  const api = Object.fromEntries(ctx.T.rnLista().api);
  assert.ok(api.city_id === '8959' && api.distance === '15' && api.owner_type === 'private' && api['filter_enum_state[0]'] === 'used' && api.category_id === '2184', 'filtry OLX w zapytaniu: ' + JSON.stringify(api));
  skrypt.remove(); klik('pokaz:wszystkie');

  // ochrona OLX: przerwa po każdym błędzie
  const ileZap = zapytania.length;
  ctx.fetch = async () => { zapytania.push({}); return { ok: false, status: 503, json: async () => ({}) }; };
  let odmowy = 0; opc.olx.odmowa = () => { odmowy++; };
  ctx.sessionStorage._m = {};
  klik('pokaz:sledzone'); await new Promise(r => setTimeout(r, 80));
  assert.ok(odmowy === 1 && zapytania.length === ileZap + 1, 'błąd OLX (503): jedna próba i przerwa, bez dobijania się');
  ctx.T.rnPasek(rnIleTeraz());
  assert.ok(/HTTP 503\) – przerwa 30 min/.test(pasek.html), 'komunikat o przerwie: ' + pasek.html);

  // v3.31 „Negocjuj” na karcie: pole kwoty + przycisk; klik = od razu propozycja przez okienko OLX w karcie w tle
  ctx.T.rnKarty();
  const neg = rzadRam.children.find(x => x.dataset.rnneg === String(RAM));
  assert.ok(neg, 'blok Negocjuj na karcie śledzonej oferty');
  const btnyNeg = neg.children.filter(x => x.dataset.rnnegp), btnDym = neg.children.find(x => x.dataset.rnmsg), stNeg = neg.children.find(x => x.dataset.rnnegs);
  assert.deepStrictEqual(btnyNeg.map(x => x.textContent), ['−10%', '−15%', '−20%', '−25%', '−30%'], '5 przycisków procentowych, bez pola kwoty');
  assert.ok(/28 zł \(−30%/.test(btnyNeg[4].attrs.title), 'kwota −30% = minimum OLX 70%: ' + btnyNeg[4].attrs.title);
  assert.strictEqual(JSON.stringify(ctx.T.rnNegKwoty(333)), '[300,284,267,250,234]', 'zaokrąglenie zawsze w górę do pełnych zł (−10% z 333 = 299,7 -> 300)');
  assert.ok(/position:relative;z-index:5/.test(neg.style.cssText), 'blok nad linkiem karty OLX');
  const otwarte = []; ctx.GM_openInTab = (u, o) => { otwarte.push([u, o]); return { close() { otwarte.push('zamknieta'); } }; };
  const zdarzenie = { preventDefault() {}, stopPropagation() {} };
  btnyNeg[3].on.click(zdarzenie);                                       // −25% z 40 zł = 30 zł
  assert.ok(otwarte.length === 1 && /IDabc123\.html$/.test(otwarte[0][0]) && otwarte[0][1].active === false, 'ogłoszenie w karcie w tle: ' + JSON.stringify(otwarte));
  assert.ok(/Wysyłam 30 zł/.test(stNeg.textContent) && /⏳/.test(stNeg.textContent), stNeg.textContent);
  btnyNeg[0].on.click(zdarzenie);
  assert.strictEqual(otwarte.length, 1, 'drugi klik w trakcie wysyłania nic nie robi');
  // karta w tle = strona ogłoszenia z okienkiem OLX (DOM z prawdziwego OLX 07.12)
  ctx.location.href = 'https://www.olx.pl' + dane.o[RAM].u;
  const dlg = body.appendChild(El('div', { role: 'dialog' }));
  const przyciskNeg = body.appendChild(El('button', { 'data-testid': 'negotiate-price-button' }));
  let wartosc = null, zdarzenia = [];
  class HTMLInputElement {} Object.defineProperty(HTMLInputElement.prototype, 'value', { set(v) { wartosc = v; }, get() { return wartosc; }, configurable: true });
  ctx.HTMLInputElement = HTMLInputElement; ctx.Event = function (t) { this.type = t; };
  przyciskNeg.click = () => {
    const pole = dlg.appendChild(El('input', { name: 'price proposal', type: 'number' }));
    pole.dispatchEvent = ev => { zdarzenia.push(ev.type); if (wartosc) wyslijB.attrs['data-button-disabled'] = 'false'; };
    const wyslijB = dlg.appendChild(El('button', { 'data-testid': 'send-proposal-button', 'data-button-disabled': 'true' }));
    wyslijB.click = () => { pole.remove(); };
  };
  await ctx.T.rnNegWykonaj();
  assert.ok(wartosc === '30' && zdarzenia.includes('input'), 'kwota wpisana w pole OLX (React: input)');
  assert.deepStrictEqual({ k: gm.get('rn_neg')[RAM].k, p: gm.get('rn_neg')[RAM].p, ok: gm.get('rn_neg')[RAM].ok }, { k: 30, p: 25, ok: true }, 'wynik zapisany');
  assert.strictEqual(gm.get('rn_neg_plan'), null, 'zlecenie jednorazowe');
  await ctx.T.rnNegWykonaj();
  assert.strictEqual(zdarzenia.filter(x => x === 'input').length, 1, 'drugi raz nie wysyła');

  // dymek „Kupuję od ręki”: klik = od razu wiadomość przez formularz OLX (DOM z prawdziwego OLX 07.12)
  ctx.location.href = 'https://www.olx.pl/elektronika/komputery/';
  btnDym.on.click(zdarzenie);
  assert.ok(otwarte.filter(x => Array.isArray(x)).length === 2 && gm.get('rn_neg_plan').typ === 'msg', 'wiadomość: karta w tle');
  ctx.location.href = 'https://www.olx.pl' + dane.o[RAM].u;
  let tekstMsg = null;
  class HTMLTextAreaElement {} Object.defineProperty(HTMLTextAreaElement.prototype, 'value', { set(v) { tekstMsg = v; }, get() { return tekstMsg; }, configurable: true });
  ctx.HTMLTextAreaElement = HTMLTextAreaElement;
  const form = body.appendChild(El('form'));
  const ta = form.appendChild(El('textarea', { name: 'message.text' }));
  Object.defineProperty(ta, 'value', { get: () => tekstMsg });
  const sub = form.appendChild(El('button', { 'aria-label': 'Submit message', type: 'submit' }));
  sub.disabled = true;
  ta.dispatchEvent = () => { sub.disabled = !tekstMsg; };
  sub.click = () => { tekstMsg = ''; };
  await ctx.T.rnNegWykonaj();
  assert.ok(gm.get('rn_msg')[RAM].ok === true, 'wiadomość wysłana: ' + JSON.stringify(gm.get('rn_msg')));
  assert.ok(notatki.some(([m]) => /napisano „Kupuję od ręki”/.test(m)));

  // v3.34: wspólny rejestr – udana wysyłka trafia do negocjacje.json w repo z danymi (inne urządzenia / zespół to widzą)
  gm.set('rn_kto', 'Kuba');
  await ctx.T.rnRejDodaj(String(RAM), 'neg', gm.get('rn_neg')[RAM]);
  assert.ok(repoRej.d[RAM] && repoRej.d[RAM][0].k === 30 && repoRej.d[RAM][0].p === 25 && repoRej.d[RAM][0].kto === 'Kuba', 'rejestr w repo: ' + JSON.stringify(repoRej.d));
  assert.strictEqual(JSON.stringify(gm.get('rn_rej_kolejka')), '[]', 'kolejka pusta po zapisie');
  repoRej.d[PC] = [{ typ: 'neg', k: 400, p: 20, kto: 'Ania', u: 'innyKomp', t: Date.now() - 3 * 3600e3 }]; repoRej.sha = 'z-innego';   // kolega z innego komputera
  await ctx.T.rnRejDodaj(String(RAM), 'msg', gm.get('rn_msg')[RAM]);                                   // konflikt sha -> wczytaj i ponów
  assert.ok(repoRej.d[PC] && repoRej.d[RAM].length === 2 && repoRej.d[RAM][1].typ === 'msg', 'zapis po konflikcie nie gubi wpisu kolegi: ' + JSON.stringify(repoRej.d));
  // ponowny klik na tej samej ofercie: nic nie wysyła, tylko okienko z historią i „Wyślij mimo to”
  ctx.location.href = 'https://www.olx.pl/elektronika/komputery/';
  const ileOtw = () => otwarte.filter(x => Array.isArray(x)).length, przed = ileOtw();
  btnyNeg[0].on.click(zdarzenie);
  assert.strictEqual(ileOtw(), przed, 'już negocjowana – bez wysyłki');
  let pyt = neg.children.find(x => x.dataset.rnnegpyt);
  assert.ok(pyt && /była już negocjowana/.test(pyt.textContent) && /30 zł \(−25%\) · to urządzenie/.test(pyt.textContent), 'okienko: ' + (pyt && pyt.textContent));
  const [mimo, anuluj] = pyt.querySelectorAll('button');
  assert.ok(/Wyślij mimo to 36 zł \(−10%\)/.test(mimo.textContent) && anuluj.textContent === 'Anuluj', mimo.textContent);
  anuluj.on.click(zdarzenie);
  assert.ok(!neg.children.find(x => x.dataset.rnnegpyt) && ileOtw() === przed, 'Anuluj zamyka, nic nie wysyła');
  btnDym.on.click(zdarzenie);
  pyt = neg.children.find(x => x.dataset.rnnegpyt);
  assert.ok(pyt && /Już pisaliśmy „Kupuję od ręki”/.test(pyt.textContent) && ileOtw() === przed, 'wiadomość też pyta');
  pyt.querySelectorAll('button')[0].on.click(zdarzenie);
  assert.ok(ileOtw() === przed + 1 && gm.get('rn_neg_plan').typ === 'msg', '„Wyślij mimo to” = jedna wysyłka');
  // oferta negocjowana przez kogoś z zespołu (rejestr) – status 👥 i pytanie przed wysłaniem
  await ctx.T.rnRejSync();
  assert.ok(/🤝 Ania: 400 zł/.test(ctx.T.rnNegOpisy(String(PC))) && /Ania · 3 h temu/.test(ctx.T.rnNegOpisy(String(PC))), 'na karcie kto i jaka cena: ' + ctx.T.rnNegOpisy(String(PC)));
  assert.ok(/🤝 Kuba: 30 zł/.test(ctx.T.rnNegOpisy(String(RAM))) && /⏳/.test(ctx.T.rnNegOpisy(String(RAM))), ctx.T.rnNegOpisy(String(RAM)));
  const kartaRam = rzadRam.parentElement ? rzadRam.closest('[data-cy="l-card"]') : null;
  if (kartaRam) ctx.T.rnNegRamka(kartaRam, String(RAM));
  if (kartaRam) assert.ok(/7C3AED/.test(kartaRam.style.boxShadow), 'negocjowana karta: fioletowa ramka: ' + kartaRam.style.boxShadow);
  const negPc = body.appendChild(ctx.T.rnNegBlok(String(PC), dane.o[PC], 'https://www.olx.pl' + dane.o[PC].u));
  assert.ok(/Ania: 400 zł/.test(negPc.children.find(x => x.dataset.rnnegs).textContent), 'status na karcie: kto i cena');
  negPc.children.find(x => x.dataset.rnnegp === '15').on.click(zdarzenie);
  pyt = negPc.children.find(x => x.dataset.rnnegpyt);
  assert.ok(pyt && /400 zł \(−20%\) · Ania/.test(pyt.textContent) && ileOtw() === przed + 1, 'negocjacja kolegi blokuje: ' + (pyt && pyt.textContent));
  const kartaTest = El('div', { 'data-cy': 'l-card' }); kartaTest.style.boxShadow = '0 0 0 3px green';
  ctx.T.rnNegRamka(kartaTest, String(PC));
  assert.ok(/^0 0 0 4px #7C3AED/.test(kartaTest.style.boxShadow), 'ramka negocjowanej: ' + kartaTest.style.boxShadow);
  ctx.T.rnNegRamka(kartaTest, String(OBCA));
  assert.strictEqual(kartaTest.style.boxShadow, '0 0 0 3px green', 'bez negocjacji: kolor werdyktu wraca');

  // ---- v3.36: negocjacja na KAŻDEJ karcie (spoza bazy: cena z karty OLX) ----
  assert.strictEqual(ctx.T.rnCenaTekst('1 200 zł'), 1200);
  assert.strictEqual(ctx.T.rnCenaTekst('1 200 zł do negocjacji'), 1200);
  assert.strictEqual(ctx.T.rnCenaTekst('350,50 zł'), 350.5);
  assert.strictEqual(ctx.T.rnCenaTekst('Zamienię'), null);
  assert.strictEqual(ctx.T.rnCenaTekst('Za darmo'), 0);
  assert.strictEqual(ctx.T.rnCenaTekst(''), null);
  ctx.location.href = 'https://www.olx.pl/elektronika/komputery/';
  const NOWA = '1117000099';
  const kNowa = lista.appendChild(karta(NOWA, 'https://www.olx.pl/d/oferta/dysk-ssd-CID99-IDnowa1.html', 'Dysk SSD 1 TB', '1 200 zł do negocjacji'));
  const kZam = lista.appendChild(karta('1117000098', 'https://www.olx.pl/d/oferta/zamiana-CID99-IDzam1.html', 'Zamiana', 'Zamienię'));
  const kDarmo = lista.appendChild(karta('1117000097', 'https://www.olx.pl/d/oferta/darmo-CID99-IDdar1.html', 'Za darmo', 'Za darmo'));
  ctx.T.rnKarty();
  assert.ok(kNowa.dataset.rn === '-' && !/Zsynchronizowane/.test(kNowa.html), 'spoza bazy: bez plakietki i oceny');
  const trN = kNowa.children[0].children, rzN = trN.find(x => x.dataset.rn === 'rzad');
  assert.ok(rzN && trN.indexOf(rzN) === trN.findIndex(x => x.attrs['data-testid'] === 'location-date') - 1, 'wiersz negocjacji w karcie, przed „miasto · data”');
  assert.ok(!kNowa.children.some(x => x.dataset.rn === 'rzad') && /flex-wrap:wrap/.test(rzN.style.cssText) && /max-width:100%/.test(rzN.style.cssText) && /overflow:hidden/.test(rzN.style.cssText),
            'wiersz nie wychodzi poza kartę: ' + rzN.style.cssText);
  const negN = rzN.children.find(x => x.dataset.rnneg === NOWA);
  const pN = negN.children.filter(x => x.dataset.rnnegp);
  assert.ok(pN.length === 5 && negN.children.some(x => x.dataset.rnmsg), 'spoza bazy: 5 przycisków i dymek');
  assert.ok(/1.?080 zł \(−10% z 1.?200 zł\)/.test(pN[0].attrs.title) && /840 zł \(−30%/.test(pN[4].attrs.title), 'kwoty z ceny z karty: ' + pN[0].attrs.title);
  for (const k of [kZam, kDarmo]) {
    const n = k.children[0].children.find(x => x.dataset.rn === 'rzad').children.find(x => x.dataset.rnneg);
    assert.ok(n && !n.children.some(x => x.dataset.rnnegp) && n.children.some(x => x.dataset.rnmsg), 'bez ceny: tylko dymek (' + k.id + ')');
  }
  // klik −20% = jedna propozycja przez kartę w tle; zlecenie z id karty i tokenem linku
  const otwPrzed = ileOtw();
  pN[2].on.click(zdarzenie);
  const planN = gm.get('rn_neg_plan');
  assert.ok(ileOtw() === otwPrzed + 1 && planN.id === NOWA && planN.tok === 'nowa1' && planN.kwota === 960 && planN.typ === 'neg', 'zlecenie: ' + JSON.stringify(planN));
  pN[0].on.click(zdarzenie);
  assert.strictEqual(ileOtw(), otwPrzed + 1, 'drugi klik w trakcie – nic');
  ctx.location.href = 'https://www.olx.pl/d/oferta/dysk-ssd-CID99-IDnowa1.html';
  dlg.children.length = 0;                                               // świeże okienko OLX w nowej karcie
  await ctx.T.rnNegWykonaj();
  assert.ok(wartosc === '960' && gm.get('rn_neg')[NOWA].ok === true && gm.get('rn_neg')[NOWA].p === 20, 'wysłane w karcie w tle: ' + JSON.stringify(gm.get('rn_neg')[NOWA]));
  await ctx.T.rnRejDodaj(NOWA, 'neg', gm.get('rn_neg')[NOWA]);
  assert.ok(repoRej.d[NOWA] && repoRej.d[NOWA][0].k === 960, 'rejestr zespołu z id karty spoza bazy: ' + JSON.stringify(repoRej.d[NOWA]));
  ctx.location.href = 'https://www.olx.pl/elektronika/komputery/';
  ctx.T.rnNegOdswiezKarty();
  assert.ok(/7C3AED/.test(kNowa.style.boxShadow) && /🤝 Kuba: 960 zł/.test(negN.children.find(x => x.dataset.rnnegs).textContent), 'fioletowa ramka i kto/ile też spoza bazy');
  pN[0].on.click(zdarzenie);
  assert.ok(ileOtw() === otwPrzed + 1 && negN.children.find(x => x.dataset.rnnegpyt), 'powtórka spoza bazy: okienko „Wyślij mimo to”, bez wysyłki');

  // ---- v3.36: blok negocjacji na stronie ogłoszenia (cena ze strony) ----
  const strOgl = body.appendChild(El('div'));
  const cenaStr = strOgl.appendChild(El('div', { 'data-testid': 'ad-price-container' })); cenaStr.html = '799 zł';
  const poCenie = strOgl.appendChild(El('div'));
  body.appendChild(El('div', { 'data-testid': 'ad-footer-bar-section' })).html = 'ID: 1117000077 · Wyświetlenia: 12';
  ctx.location.href = 'https://www.olx.pl/d/oferta/monitor-CID99-IDmon1.html';
  ctx.T.rnStronaNeg();
  const negStr = ctx.document.getElementById('radar-neg-strona');
  assert.ok(negStr && negStr.parentElement === strOgl && strOgl.children.indexOf(negStr) === 1 && strOgl.children[2] === poCenie, 'blok tuż pod ceną');
  const blokStr = negStr.children.find(x => x.dataset.rnneg);
  assert.ok(blokStr.dataset.rnneg === '1117000077' && /720 zł \(−10% z 799 zł\)/.test(blokStr.children.find(x => x.dataset.rnnegp === '10').attrs.title), 'id ze strony i kwoty z ceny strony');
  ctx.T.rnStronaNeg();
  assert.strictEqual(wszystkie(body).filter(x => x.id === 'radar-neg-strona').length, 1, 'bez dublowania');
  blokStr.children.find(x => x.dataset.rnnegp === '25').on.click(zdarzenie);
  assert.ok(gm.get('rn_neg_plan').tok === 'mon1' && gm.get('rn_neg_plan').kwota === 600 && ileOtw() === otwPrzed + 2, 'strona ogłoszenia: jedna propozycja');
  cenaStr.html = 'Zamienię'; ctx.location.href = 'https://www.olx.pl/d/oferta/monitor2-CID99-IDmon2.html'; ctx.T.rnStronaNeg();
  const negStr2 = ctx.document.getElementById('radar-neg-strona');
  assert.ok(negStr2 !== negStr && !negStr2.children.find(x => x.dataset.rnneg).children.some(x => x.dataset.rnnegp), 'strona bez ceny: tylko dymek');
  ctx.location.href = 'https://www.olx.pl/elektronika/komputery/'; ctx.T.rnStronaNeg();
  assert.ok(!ctx.document.getElementById('radar-neg-strona'), 'na liście bloku strony nie ma');

  // ---- v3.36: reklamy OLX schowane (tylko wygląd), oferty i nakładka nietknięte ----
  const ukryta = x => x.getAttribute('data-rnad') != null;
  const reklTop = body.appendChild(El('div', { id: 'baxter-l-top', class: 'baxter-container' }));
  reklTop.appendChild(El('iframe', { src: 'https://securepubads.g.doubleclick.net/x' }));
  const owijka = body.appendChild(El('div', { class: 'css-x1' }));
  const ramkaCriteo = owijka.appendChild(El('iframe', { src: 'https://static.criteo.net/ad.html' }));
  const gpt = body.appendChild(El('div', { id: 'div-gpt-ad-1234' }));
  const zEtyk = body.appendChild(El('div', { class: 'css-r1' }));
  zEtyk.appendChild(El('span')).html = 'Reklama';
  zEtyk.appendChild(El('div')).appendChild(El('img', { src: 'https://cdn.example/b.jpg' }));
  const wLiscie = lista.appendChild(El('div', { 'data-testid': 'listing-advert-slot' }));
  const wyrozniona = lista.appendChild(karta('1117000096', 'https://www.olx.pl/d/oferta/wyr-CID99-IDwyr1.html', 'Wyróżnione RTX', '900 zł'));
  wyrozniona.children[0].appendChild(El('span')).html = 'Reklama';   // nawet z takim napisem karta oferty zostaje
  const banerZOferta = body.appendChild(El('div', { id: 'baner-promo' }));
  banerZOferta.appendChild(El('a', { href: 'https://www.olx.pl/d/oferta/x-CID99-IDx1.html' }));
  const zKontaktem = body.appendChild(El('div', { class: 'advertisement-box' }));
  zKontaktem.appendChild(El('button', { 'data-testid': 'ad-contact-message-button' }));
  const opisZReklama = body.appendChild(El('div', { 'data-cy': 'ad_description' }));
  const wOpisie = opisZReklama.appendChild(El('div', { id: 'adv-w-opisie' }));
  assert.strictEqual(gm.get('rn_adblock'), undefined, 'domyślnie włączone (bez ustawienia)');
  ctx.T.rnAdSkan();
  assert.ok(ukryta(reklTop) && ukryta(gpt) && ukryta(ramkaCriteo) && ukryta(wLiscie), 'bannery, sloty i ramki sieci reklamowych schowane');
  assert.ok(ukryta(owijka), 'puste pudełko po reklamie też');
  assert.ok(ukryta(zEtyk), 'pudełko z napisem „Reklama”');
  assert.ok(!ukryta(wyrozniona) && !wszystkie(wyrozniona).some(ukryta), 'oferta wyróżniona zostaje');
  assert.ok(!lista.children.filter(k => k.attrs['data-cy'] === 'l-card').some(k => wszystkie(k).some(ukryta)), 'żadna karta oferty nie ruszona');
  assert.ok(!ukryta(banerZOferta) && !ukryta(zKontaktem) && !ukryta(wOpisie), 'nic, co ma ofertę, kontakt albo jest w opisie');
  assert.ok(!ukryta(pasek) && !wszystkie(pasek).some(ukryta) && !wszystkie(body).some(x => x.dataset.rnneg && ukryta(x)), 'nakładka Radaru nietknięta');
  const css = ctx.document.getElementById('radar-adblock-css');
  assert.ok(css && /doubleclick\.net"\]\{display:none!important\}/.test(css.textContent) && /\[data-rnad\]\{display:none!important\}/.test(css.textContent), 'CSS wstrzyknięty');
  // nowe węzły (MutationObserver): reklama doładowana później też znika
  const pozniej = body.appendChild(El('div', { id: 'baxter-l-bottom' }));
  obserwatorzy.forEach(f => f([]));
  await new Promise(r => setTimeout(r, 30));
  assert.ok(ukryta(pozniej), 'reklama dodana później – schowana');
  // wyłączenie w ustawieniach: wszystko wraca od razu
  ctx.T.rnAdblock(false);
  assert.ok(!wszystkie(body).some(ukryta) && !ctx.document.getElementById('radar-adblock-css'), 'wyłączone: reklamy wracają');
  const pozniej2 = body.appendChild(El('div', { id: 'baxter-x' }));
  obserwatorzy.forEach(f => f([])); await new Promise(r => setTimeout(r, 30));
  assert.ok(!ukryta(pozniej2), 'wyłączone: nowe też nie znikają');
  ctx.T.rnAdblock(true);
  assert.ok(ukryta(pozniej2) && ukryta(reklTop) && ctx.document.getElementById('radar-adblock-css'), 'włączone z powrotem');
  // v3.36: cena z Allegro Lokalnie przy pozycji (oceny „al”: [mediana, najtaniej, url, n])
  ctx.T.alUstaw({ 'karty_graficzne|model|RTX 3060 12GB': [1100, 950, 'https://allegrolokalnie.pl/oferta/rtx-3060', 7],
                  'ram|model|x': [80, null, 'https://zla-strona.pl/oferta/x', 2], 'ram|model|y': [60, null, 'https://allegrolokalnie.pl/oferta/y', 2] });
  const al = ctx.T.rnAl('karty_graficzne|model|RTX 3060 12GB');
  assert.ok(al && al.med === 1100 && al.min === 950 && al.n === 7, 'odczyt al');
  assert.strictEqual(ctx.T.rnAl('ram|model|x'), null, 'link spoza allegrolokalnie.pl odrzucony');
  assert.strictEqual(ctx.T.rnAl('brak'), null);
  const pill = ctx.T.rnAlPill('karty_graficzne|model|RTX 3060 12GB');
  assert.ok(/data-rnal="https:\/\/allegrolokalnie\.pl\/oferta\/rtx-3060"/.test(pill) && /Allegro Lokalnie <b>~1\D?100 zł<\/b> ↗/.test(pill), 'pigułka: ' + pill);
  assert.ok(/~60.*\?/.test(ctx.T.rnAlPill('ram|model|y')), 'mało danych -> znak zapytania');
  assert.ok(/Allegro Lokalnie <b>–/.test(ctx.T.rnAlPill('brak')), 'brak ofert AL -> kreska');
  console.log('ok');
})().catch(e => { console.error(e); process.exit(1); });
