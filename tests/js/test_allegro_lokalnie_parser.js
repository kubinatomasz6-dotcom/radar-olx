// Czyste funkcje wtyczki Allegro Lokalnie na PRAWDZIWYM fragmencie strony listy (tests/dane/allegro_lokalnie_lista.html,
// Karty graficzne 10.12, 8 kart). Uruchamia tests/test_allegro_lokalnie.py.
'use strict';
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const A = require(path.join(__dirname, '..', '..', 'deploy', 'ALLEGRO_LOKALNIE_BOT_chmura_szablon.js'));

const html = fs.readFileSync(path.join(__dirname, '..', 'dane', 'allegro_lokalnie_lista.html'), 'utf8');
const d = A.parsujListe(html);

// stronicowanie i liczba ofert z nagłówka
assert.strictEqual(d.blokada, null);
assert.strictEqual(d.ofert, 4762);
assert.deepStrictEqual([d.strona.page, d.strona.has_next_page, d.strona.pages_count], [1, true, 80]);

// 8 kart, z czego 1 „oferta z allegro” (link na allegro.pl) – pominięta
assert.strictEqual(d.karty.length, 7);
assert.ok(d.karty.every(k => k.url.startsWith('/oferta/') && /^[0-9a-f-]{36}$/.test(k.uuid) && k.kategoria === '260019'));
assert.ok(!d.karty.some(k => /savage/i.test(k.tytul)), 'oferta z allegro.pl pominięta');

const po = slug => d.karty.find(k => k.slug === slug);
// kup teraz, cena z separatorem tysięcy „1 750”, miasto z dzielnicą, osoba prywatna, parametry karty
const rx = po('asus-radeon-rx-9060-8gb-ddr6');
assert.deepStrictEqual(
  [rx.tytul, rx.cena, rx.typ, rx.stan, rx.miasto, rx.firma, rx.uuid, rx.url, rx.allegro_id],
  ['Asus Radeon RX 9060 8GB DDR6', 1750, 'kup_teraz', 'uzywany', 'Szczecin, Prawobrzeże', false,
   'f3fc1d53-a298-4e27-8c7b-58990ae89e6c', '/oferta/asus-radeon-rx-9060-8gb-ddr6', null]);
assert.deepStrictEqual(rx.parametry, { Seria: 'Radeon RX 9xxx', Model: '9060' });
assert.strictEqual(rx.promowana, true);

// licytacja: koniec i liczba licytujących
const gtx = po('zotac-gtx-1060-6-gb-ddr-5');
assert.deepStrictEqual([gtx.typ, gtx.cena, gtx.miasto, gtx.smart], ['licytacja', 200, 'Siedlce', true]);
assert.deepStrictEqual(gtx.licytacja, { koniec: '2026-12-16T16:39:10.418452Z', osob: 11 });

// ogłoszenie; stan z ld+json (Nowy / Uszkodzony) – też gdy karta nie ma znaczka
assert.strictEqual(po('amd-instinct-mi50-32-gb').typ, 'ogloszenie');
assert.strictEqual(po('karta-graficzna-ati-radeon-7500-tt5').stan, 'nowy');
const usz = po('gigabyte-rtx-3080-turbo-lhr-10gb-2mg');
assert.deepStrictEqual([usz.stan, usz.cena, usz.typ, usz.promowana], ['uszkodzony', 1750, 'kup_teraz', false]);
assert.strictEqual(po('radeon-rx-vega-64-8gb-hbm-sprawny-z-wada-bcm-1zl-4mc').tytul, 'Radeon RX Vega 64 8GB HBM - sprawny - z wadą - bcm & 1zł');
assert.strictEqual(po('karta-graficzna-asus-geforce-rtx-3060-dual-v2-oc-12gb-gddr6-192bit-dlss').darmowa_dostawa, true);

// ceny i encje
assert.strictEqual(A.cenaZl('1 750'), 1750);
assert.strictEqual(A.cenaZl('30 000'), 30000);
assert.strictEqual(A.cenaZl('12,50 zł'), 12.5);
assert.strictEqual(A.cenaZl('za darmo'), null);
assert.strictEqual(A.encje('&quot;a&quot; &amp; &#322;&#x105;'), '"a" & łą');

// adres listy: zawsze tylko Allegro Lokalnie, od najnowszych, strona i cena
assert.strictEqual(A.adresListy(260019, 1), 'https://allegrolokalnie.pl/oferty/podzespoly-komputerowe/karty-graficzne-260019?zrodlo=lokalnie&sort=startingTime-desc');
assert.strictEqual(A.adresListy(4228, 3, [0, 500]),
  'https://allegrolokalnie.pl/oferty/podzespoly-komputerowe/plyty-glowne-4228?zrodlo=lokalnie&sort=startingTime-desc&price_from=0&price_to=500&page=3');
assert.deepStrictEqual(Object.keys(A.DZIALY).sort(), ['dyski', 'karty_graficzne', 'komputery', 'plyty_glowne', 'procesory', 'ram']);
assert.ok(Object.values(A.DZIALY).flat().every(k => A.KATEGORIE[k]));

// captcha / obca strona = blokada (stop, bez obchodzenia); pusta lista serwisu to NIE blokada
assert.ok(A.parsujListe('<html><body><div id="captcha-container">Potwierdź, że nie jesteś robotem</div></body></html>').blokada);
assert.ok(A.parsujListe('<html><body>Coś zupełnie innego</body></html>').blokada);
assert.strictEqual(A.parsujListe('<main class="mlc-listing-layout"><p>Brak ofert</p></main>').blokada, null);

// nowe = niewidziane (po uuid)
const widziane = new Set(['f3fc1d53-a298-4e27-8c7b-58990ae89e6c']);
const n = A.nowePozycje(d.karty, widziane, new Set(['c8ebc704-2f66-4e0a-b608-89550301a3a9']));
assert.strictEqual(n.length, 5);
assert.deepStrictEqual(A.podzielPrzedzial([0, 1000]), [[0, 500], [500, 1000]]);
assert.strictEqual(A.podzielPrzedzial([5, 6]), null);
console.log('ok');
