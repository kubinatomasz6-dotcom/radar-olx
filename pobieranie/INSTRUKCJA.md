# Automatyczne aktualizacje co godzinę

Bot pobiera oferty przez **Twoją przeglądarkę** (rozszerzenie Tampermonkey) i wysyła je do
**odbiornika** na tym komputerze. Odbiornik importuje dane, liczy zmiany, wysyła powiadomienie na Discorda
(jeśli ustawione) i odświeża bazę, którą widzi panel.

## Jednorazowa instalacja (5 minut)

1. Zainstaluj rozszerzenie **Tampermonkey** (Chrome/Edge: Chrome Web Store → „Tampermonkey” → Dodaj).
2. Chrome/Edge: wejdź w `chrome://extensions` (Edge: `edge://extensions`), włącz **Tryb dewelopera**
   (przełącznik w prawym górnym rogu). Bez tego nowsze wersje przeglądarek nie uruchamiają skryptów.
3. Kliknij ikonę Tampermonkey → **Utwórz nowy skrypt** → usuń, co tam jest → wklej CAŁY plik
   `pobieranie\pobierz_olx.js` → **Plik → Zapisz** (Ctrl+S).

## Na co dzień

1. Uruchom **`odbiornik.bat`** (okno z napisem „Odbiornik OLX bota działa…”) i zostaw je otwarte.
2. Otwórz **olx.pl** w przeglądarce, najlepiej w **osobnym oknie** (przeglądarki spowalniają ukryte karty).
3. W prawym dolnym rogu strony OLX pojawi się plakietka **🤖 OLX bot**:
   - przy pierwszym uruchomieniu robi **pełne skanowanie** wszystkich profili (ok. 30–40 min),
   - potem **co 60 min szybka aktualizacja** (tylko nowe ogłoszenia, kilka zapytań),
   - **co 12 h pełne skanowanie** (wykrywa oferty, które zniknęły, i zmiany cen starszych ogłoszeń).
4. Panel (`panel.bat`) pokazuje wyniki: zakładka **Zmiany**, filtr **„🆕 nowe z ostatniej aktualizacji”**,
   sortowanie **„najnowsze”**.

## Ustawienia (na górze pliku `pobierz_olx.js`, sekcja AUTO)

- `profiles` – które podzespoły (dodaj `'laptopy'`, jeśli chcesz też laptopy – to ~27 tys. ofert),
- `quickEveryMin` – co ile minut szybka aktualizacja (domyślnie 60),
- `fullEveryHours` – co ile godzin pełne skanowanie (domyślnie 12).

Po zmianie zapisz skrypt w Tampermonkey ponownie.

## Powiadomienia na Discorda

Discord → ustawienia kanału → **Integracje → Webhooki → Nowy webhook → Kopiuj URL webhooka**.
Wklej do pliku `.env`:  `DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/...`
i uruchom ponownie `odbiornik.bat`. Po każdej aktualizacji przyjdzie wiadomość: ile nowych ofert
względem poprzedniej aktualizacji, ile zniknęło, obniżki cen i najlepsze nowe okazje z linkami.

## Gdy coś nie działa

- Plakietka: „odbiornik nie odpowiada” → uruchom `odbiornik.bat`. Dane z tej aktualizacji zapiszą się
  wtedy jako plik w Pobranych (możesz je wczytać `importuj.bat` po przeniesieniu do `data\raw\`).
- Plakietka: „BŁĄD HTTP 403” albo captcha na OLX → odśwież stronę OLX, rozwiąż captchę; skrypt spróbuje
  przy następnej aktualizacji. Nie zmniejszaj odstępów między aktualizacjami.

## Menu bota (⚙️ zębatka)

W prawym dolnym rogu każdej strony olx.pl jest pasek bota z zębatką ⚙️. Kliknij ją:

- **Stan** – co bot robi teraz (dział, ile ofert, ile zapytań), każdy dział: kiedy był ostatni pełny skan i szybka
  aktualizacja, wynik (+nowe −zniknęło ↓taniej), kiedy następny pełny skan, ewentualny błąd.
- **Połączenia** – czy działa odbiornik (`odbiornik.bat`), czy OLX odpowiada bez błędów, czy jest ustawiony Discord
  i czy włączona jest strona online.
- **Dziennik** – ostatnie ~400 wpisów (ostrzeżenia na pomarańczowo, błędy na czerwono). „Pobierz dziennik” zapisuje go
  do pliku .txt – ten plik wyślij Claude'owi, gdy coś nie działa.
- Przyciski: **Aktualizuj teraz**, **Pełny skan teraz**, **Wstrzymaj / Wznów** (wstrzymany bot nic nie pobiera,
  także po odświeżeniu strony, dopóki go nie wznowisz).

## Sprawdzenie aktualności (🔄)

W panelu (Możliwie opłacalne, Komputery, Oferty, Obserwowane) przycisk **🔄 Sprawdź aktualność** wrzuca widoczne
oferty (maks. 300) do kolejki. Karta OLX z botem w ciągu ~minuty sprawdza je po kolei (1,5–3 s na ogłoszenie):
czy ogłoszenie jeszcze jest i w jakiej cenie. Zniknięte znikają z list, zmiany cen trafiają do historii i zakładki
Zmiany, a na koniec przychodzi podsumowanie na Discordzie. Obserwowane (⭐) sprawdzają się same co godzinę.
Postęp widać na plakietce i w menu ⚙️. Pełne skany i szybkie aktualizacje mają pierwszeństwo przed sprawdzaniem.
