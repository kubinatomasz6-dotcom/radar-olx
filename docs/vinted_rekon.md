# Vinted – rozpoznanie (Etap 2.1, 06.12.2026)

Źródło: dwa zrzuty HAR z Chrome użytkownika (vinted.pl, zalogowany). Poniżej tylko budowa danych – bez tokenów,
ciasteczek i danych konta (HAR-y zawierały dane osobowe; nie są w repo).

## Lista ofert (katalog)

`GET https://api.vinted.pl/svc-catalogue/items` – wołane przez stronę www.vinted.pl (inny host → CORS z ciasteczkami).

Parametry (dokładnie jak strona):
`page=1&per_page=96&search_text=&order=newest_first&attribute_ids[catalog]=<id>&attribute_ids[brand]=&attribute_ids[status]=&attribute_ids[color]=`

Nagłówki dodawane przez stronę: `x-csrf-token` (z HTML strony: `"CSRF_TOKEN":"…"`), `x-anon-id` (z HTML: `"anonId":"…"`),
`x-next-app: marketplace-web`, `platform: web`, `locale: pl-PL`, `accept: application/json`.

Odpowiedź: `{items: [...96], pagination: {current_page, per_page, total_entries, total_pages, time}}`.
`total_entries` zatrzymuje się na **960** (10 stron × 96) – jak limit 1000 na OLX: pełny skan musi dzielić na mniejsze kawałki
(filtr ceny – nazwa parametru do sprawdzenia).

Oferta na liście: `id`, `title`, `price.amount`, `service_fee`, `total_item_price`, `item_box.first_line` (marka),
`item_box.second_line` (stan, np. „Bardzo dobry”), `photo`/`photos` (url), `user {id, login, business}`, `promoted`,
`favourite_count`, `view_count`, `url`.
**Brak daty dodania, opisu i miasta.** `photo.high_resolution` nie ma już `timestamp`.

Kolejność `newest_first`: id w większości malejące, ale ~25/95 par rośnie (podbicia „push up” wracają na górę) – id nie
jest pewną granicą. Na liście bywają oferty z zagranicy (np. Rumunia, tytuł po rumuńsku) – ok. 2/96.

## Kategorie (Elektronika → Komputery i akcesoria 3564 → Części i podzespoły 3582)

| id | kategoria | ofert (06.12) |
|---|---|---|
| 3603 | Pamięci RAM | 25 082 |
| 3607 | Wewnętrzne dyski twarde | 12 203 |
| 3602 | Karty graficzne | 11 349 |
| 3599 | Procesory | 10 842 |
| 3600 | Płyty główne | 11 498 |
| 3601 | Płyty główne z procesorami | 643 |

(lista z `svc-filters/faceted_categories`). Komputery stacjonarne – id do sprawdzenia.

## Strona ogłoszenia

`GET https://www.vinted.pl/items/<id>-<slug>` – HTML ~1,8 MB (Next.js, dane w `self.__next_f.push`).
Bloki (`"name":…,"section":…`): `summary`, `attributes` (marka, stan, `upload_date` = **tylko „31 min.” / „2 dni”**),
`description` (pełny opis), `pricing`, `shipping` (koszt wysyłki), `gallery` (zdjęcia, `is_closed`), `favourite`,
`user_info_header` (sprzedawca: opinie, ostatnie logowanie), `breadcrumbs` (`catalog_id`), `buy` (`is_reserved`, `is_hidden`).
Opis jest też w `<script type="application/ld+json">` (Product: name, description).
Miasta sprzedawcy brak.

## Wnioski do wtyczki

- „Tylko nowe”: lista `newest_first` + zbiór już znanych id (nie data, której nie ma); koniec, gdy kolejne strony nie
  mają nowych id.
- Szczegóły (opis, data „Dodane …”, zarezerwowana) – wejście w ogłoszenie tylko dla NOWYCH ofert, z przerwami.
- Pełny skan: podział ceną (limit 960), parametr filtra ceny do rozpoznania.

## Projekt (Etap 2.2)

1. **Chmura** – ta sama skrzynka i ten sam import. Paczka ma `zrodlo: "vinted"`; oferta dostaje kolumnę `offers.zrodlo`
   (`olx` domyślnie). Wszystko, co działa „po dziale” przy imporcie (znikanie ofert po pełnym skanie, zdarzenia nowa/
   obniżka, statystyki przebiegu, data „od kiedy”), działa osobno dla źródła – pełny skan OLX nie wyłącza ofert Vinted
   i odwrotnie. Przebiegi Vinted zapisane jako dział `vinted:<dział>`.
   Oferta Vinted → wiersz `offers` (`importer.to_offer_vinted`): cena, stan, marka, opis, wysyłka, sprzedawca,
   `created_at` ≈ czas skanu − „Dodane …”. Klasyfikacja, cechy i wycena – te same co dla OLX.
   Dopóki nie ma pełnego skanu Vinted: oferta Vinted niewidziana od 14 dni → nieaktywna.
2. **Wtyczka** `deploy/VINTED_BOT_chmura_szablon.js` (Tampermonkey, www.vinted.pl), budowa jak bot OLX v3.7
   (harmonogram, blokada kart, przerwa po odmowie, menu). „Tylko nowe” co 60 min:
   lista `newest_first` po 96; NOWA = id, którego przeglądarka jeszcze nie widziała (zbiór ostatnich 20 tys. id
   na dział, zapisywany tylko po udanym przebiegu). NIE „id większe niż najwyższe znane”: ~25% par na liście ma rosnące
   id – podbicia albo oferty wystawione ze starych szkiców (te drugie reguła „większe id” by gubiła).
   Koniec po 2 stronach z rzędu bez nowych albo po 10 stronach; pierwsze uruchomienie – 2 najnowsze strony.
   Dla każdej nowej: wejście na stronę ogłoszenia (opis, „Dodane”, wysyłka, zarezerwowana), przerwa 3–6 s.
   Do sprawdzenia na żywo (pomiar w paczce: strony / nowe na dział): czy 2 strony bez nowych to pewna granica.
3. **Strona** – do Etapu 3 oferty Vinted są w bazie, ale tabela ofert pokazuje tylko OLX (Etap 3: odznaka + filtr źródła).
4. Później (2.5): pełny skan Vinted (podział ceną – filtr do rozpoznania), sprawdzanie, czy oferta jeszcze jest.

## v1.1 (06.12) – kompletna wtyczka, wspólny panel

- Panel: `deploy/radar_menu.js` – jeden dla bota OLX i Vinted, wklejany przez `src/chmura.skrypt()` w miejsce
  znacznika `/*__RADAR_MENU__*/` (projekt: Claude Design „Radar – wysuwany panel z lewej (OLX i Vinted)”).
- Pełny skan działu: liczba ofert bez filtra; ≤ 900 → wprost; więcej → test filtra ceny (`price_from`, `price_to`,
  `currency=PLN` – **nazwa do potwierdzenia na żywo**: przedział 100 000–10 000 000 zł musi być prawie pusty), potem
  bisekcja ceny do przedziałów ≤ 900 ofert i strony każdego przedziału. Filtr nie działa → paczka `complete: false`
  (nic nie zniknie przez pomyłkę) + wpis w dzienniku. Komplet → chmura wyłącza oferty Vinted działu, których nie było.
- Oferta z pełnego skanu bez wejścia w ogłoszenie: `created_at` = NULL (nie „teraz”); wejścia tylko w nowe
  (niewidziane) – najwyżej 250 na dział; pierwszy pełny skan bez wejść.
- Chmura: `stan.json` ma `pelne_vinted` (ostatni pełny skan działu w zespole) i `baza_vinted` (liczby ofert).
- Bez wznawiania przerwanego pełnego skanu (dział trwa kilkanaście minut – po przerwie zaczyna od nowa).
