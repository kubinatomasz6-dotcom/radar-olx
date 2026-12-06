// Testy czystych funkcji wtyczki Vinted (uruchamia tests/test_vinted_wtyczka.py). Dane = budowa z rozpoznania 06.12
// (docs/vinted_rekon.md), wartości zmyślone.
'use strict';
const assert = require('assert');
const path = require('path');
const V = require(path.join(__dirname, '..', '..', 'deploy', 'VINTED_BOT_chmura_szablon.js'));

const teraz = Date.parse('2026-12-06T13:00:00Z');
assert.strictEqual(V.wzgledna('31 min.', teraz), '2026-12-06T12:29:00.000Z');
assert.strictEqual(V.wzgledna('2 godz.', teraz), '2026-12-06T11:00:00.000Z');
assert.strictEqual(V.wzgledna('3 dni', teraz), '2026-12-03T13:00:00.000Z');
assert.strictEqual(V.wzgledna('tydzień', teraz), '2026-11-29T13:00:00.000Z');
assert.strictEqual(V.wzgledna('wczoraj', teraz), '2026-12-05T13:00:00.000Z');
assert.strictEqual(V.wzgledna('przed chwilą', teraz), '2026-12-06T13:00:00.000Z');
assert.strictEqual(V.wzgledna('', teraz), null);

// strona ogłoszenia: ld+json + dane Next.js w kilku kawałkach self.__next_f.push (jak na prawdziwej stronie)
const dane =
  'b1:{"data":{"attributes":[{"code":"brand","data":{"title":"Marka","value":"Asus"},"type":"favouritable"},' +
  '{"code":"status","data":{"id":50,"title":"Stan","value":"Bardzo dobry"},"type":"faq"},' +
  '{"code":"upload_date","data":{"title":"Dodane","value":"31 min."},"type":"text"}]}}\n' +
  'b2:{"breadcrumbs":[],"catalog_id":"3602","item_id":"1"}\n' +
  'b3:{"item":{"is_hidden":false,"is_reserved":true,"price":{"amount":"289"}},"shipping":{"type":"shipping","originalPrice":{"amount":"5.89","currencyCode":"PLN"}}}\n' +
  'b4:{"accessibility_label":"x","is_closed":false}';
const k1 = dane.slice(0, 150), k2 = dane.slice(150);           // podział w środku bloku – sklejanie musi działać
const push = s => `<script>self.__next_f.push([1,${JSON.stringify(s)}])</script>`;
const ldOk = JSON.stringify({ '@type': 'Product', name: 'Asus RX 570', description: 'Karta sprawna,\nbez artefaktów.' });
const html = `<html><head><script type="application/ld+json">${ldOk}</script></head><body>${push(k1)}${push(k2)}</body></html>`;
const s = V.szczegoly(html, teraz);
assert.strictEqual(s.opis, 'Karta sprawna,\nbez artefaktów.');
assert.strictEqual(s.dodane_txt, '31 min.');
assert.strictEqual(s.dodane, '2026-12-06T12:29:00.000Z');
assert.strictEqual(s.zarezerwowana, true);
assert.strictEqual(s.zamknieta, false);
assert.strictEqual(s.wysylka_zl, 5.89);
assert.strictEqual(s.catalog_id, '3602');

// ld+json z „gołym” znakiem nowej linii w opisie (niepoprawny JSON) – opis i tak jest
const zly = '<script type="application/ld+json">{"@type":"Product","description":"A' + String.fromCharCode(10) + 'B"}</script>';
assert.strictEqual(V.szczegoly(zly, teraz).opis, 'A\nB');

// pusta / obca strona – nic nie wymyśla
const p = V.szczegoly('<html></html>', teraz);
assert.deepStrictEqual([p.opis, p.dodane, p.zarezerwowana, p.wysylka_zl], [null, null, null, null]);

// tokeny z HTML strony (uciekane cudzysłowy w danych Next.js)
const u = '123e4567-e89b-12d3-a456-426614174000', a = '00000000-1111-2222-3333-444444444444';
const BS = String.fromCharCode(92);
const t = V.tokeny(`x${BS}"CSRF_TOKEN${BS}":${BS}"${u}${BS}",y {${BS}"anonId${BS}":${BS}"${a}${BS}",`);
assert.deepStrictEqual(t, { csrf: u, anon: a });

// nowe = niewidziane (podbite stare oferty nie są „nowe”, nawet gdy są wyżej na liście)
const widziane = new Set([100, 200]);
const n = V.nowePozycje([{ id: 300 }, { id: 100 }, { id: 250 }, { id: 200 }], widziane, new Map([[250, {}]]));
assert.deepStrictEqual(n.map(i => i.id), [300]);
console.log('ok');
