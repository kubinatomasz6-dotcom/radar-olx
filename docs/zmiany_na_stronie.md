# Zmiany na stronie Radaru OLX

Najnowsze na górze. Każdy wpis `## <data> – <tytuł>` trafia raz na kanał #📋-changelog
(`python -m src.discord_info --zmiany`). Pisać krótko, dla zespołu (nie technicznie).

## 11.12 – 🟠 Allegro Lokalnie na stronie jako źródło ofert; bot OLX v3.37: cena OLX i cena Allegro Lokalnie obok siebie – podmień skrypt
Oferty z **Allegro Lokalnie** są teraz na stronie jak oferty z Vinted. W przełączniku źródła są cztery opcje: **Mix, OLX, Vinted, Allegro Lokalnie**. W trybie Mix oferty z Allegro mają znak „AL” i tytuł w kolorze Allegro. Zarobek liczymy jak dla Vinted: kupujesz na Allegro Lokalnie, sprzedajesz na OLX. Ceny z Allegro nadal nie zmieniają wyceny OLX. We **wtyczce OLX v3.37**, wszędzie gdzie jest podgląd ceny podzespołu, obok stoją dwie osobne ceny. **Cena OLX** to za ile sprzedamy na OLX, a **Allegro Lokalnie** to mediana z Allegro Lokalnie z linkiem do typowego ogłoszenia; „–” oznacza brak ofert. Na liście OLX są pod tytułem karty. Na stronie ogłoszenia są w module Opłacalność jako osobny kafelek. W „Wycenie części zestawu” każda część (procesor, karta) ma cenę OLX i cenę Allegro Lokalnie. Podmień skrypt: Update danych → OLX v3.37.

## 10.12 – 💰 Cennik: osobno cena OLX i cena Allegro Lokalnie; płyty główne w całym Radarze
W **Cenniku** są teraz dwie osobne ceny. **Cena OLX** to ta sama co dotąd: za ile sprzedamy na OLX. Nowa kolumna **Allegro Lokalnie** to mediana cen ofert z Allegro Lokalnie dla tej samej pozycji, z liczbą ofert w nawiasie, np. „1 650 zł (20)”. „?” oznacza mało ofert, a „—” brak ofert. Kolumna „AL ↗” otwiera typowe ogłoszenie. Ceny z Allegro Lokalnie nie zmieniają wyceny OLX, służą tylko do porównania; zwykle są wyższe, bo to ceny wystawienia, a nie sprzedaży. Płyty główne są też wszędzie tam, gdzie inne podzespoły: cennik zwijany po platformach (AM4, LGA1700…), kolumna gniazda w ofertach, pytania do sprzedawcy (piny, BIOS, zaślepka), podpowiedzi do zdjęć i znacznik „stary i tani” dla płyt na starych gniazdach.

## 10.12 – 🟠 Bot Allegro Lokalnie v1.0: ceny z Allegro Lokalnie trafiają do Radaru – nowa wtyczka
Nowa, osobna wtyczka dla **allegrolokalnie.pl**, z takim samym panelem jak bot OLX (uchwyt „Lokalnie” przy lewej krawędzi). Zbiera ogłoszenia z kategorii: karty graficzne, RAM, procesory, płyty główne, dyski SSD i komputery stacjonarne. Bierze tylko oferty z Allegro Lokalnie, bez wmieszanych ofert z allegro.pl. „Tylko nowe” leci co godzinę, a pełny skan raz na dobę, z przerwami 2–4 s między stronami. Gdy serwis pokaże captcha albo odmówi, bot staje na 30 minut i niczego nie obchodzi. Oferty trafiają do bazy jako osobne źródło. W tabelach strony ich nie ma, służą jako cena odniesienia: dla każdej pozycji cennika liczymy medianę z Allegro Lokalnie, najtańszą sensowną ofertę i link do typowego ogłoszenia (bez licytacji i uszkodzonych). Ceny pokazuje nakładka OLX od v3.36. Instalacja: Update danych → „Allegro Lokalnie – wtyczka”.

## 10.12 – 🧹 Bot OLX v3.36: bez reklam na OLX, negocjacja przy każdej ofercie – podmień skrypt
Wtyczka chowa reklamy na stronach OLX: bannery, boksy reklamowe, reklamy między ofertami i na stronie ogłoszenia. Dzieje się to tylko w Twojej przeglądarce, a oferty wyróżnione zostają, bo to prawdziwe ogłoszenia. Wyłączysz to w menu wtyczki: Ustaw. → „Pokazuj reklamy na OLX”. Przyciski **−10…−30%** i dymek „Kupuję od ręki” są teraz na **każdej** karcie na liście OLX, także przy ofertach spoza Radaru i z działów, których nie śledzimy. Kwoty liczą się od ceny widocznej na karcie. Przy „Zamienię”, „Za darmo” albo braku ceny jest sam dymek. Ten sam blok jest też na stronie ogłoszenia, pod ceną. Zasady się nie zmieniły: jedno kliknięcie wysyła jedną propozycję, a wspólny rejestr pyta „Wyślij mimo to”, gdy ktoś już negocjował. Nowe w tej wersji także: **płyty główne zbiera automat** (co godzinę nowe, raz na dobę pełny skan – jak inne działy) i są na stronie jako osobny dział, z filtrami gniazdo, chipset, format, DDR, seria i rodzaj oraz wyceną według chipsetu. Przy każdej rozpoznanej ofercie na liście OLX jest **cena z Allegro Lokalnie** („AL ~1 100 zł ↗”, kliknięcie otwiera typowe ogłoszenie), a na stronie ogłoszenia sekcja „Na Allegro Lokalnie” z medianą, najtańszą ofertą i linkiem. Znak „?” przy cenie oznacza mało ofert. Podmień skrypt: Update danych → OLX v3.36.

## 10.12 – 🧩 Bot OLX v3.35.1: zbieramy płyty główne – podmień skrypt
Radar zaczyna zbierać ogłoszenia z kategorii **Płyty główne**. Na razie tylko ręcznie: wejdź na OLX w Elektronika → Komputery → Podzespoły → Płyty główne i kliknij „Synchronizuj tę kategorię”. Radar rozpoznaje chipset i gniazdo (np. B450 AM4, Z790 LGA1700) oraz zestawy płyta + procesor + RAM. Wycen płyt i działu na stronie jeszcze nie ma. Pojawią się, kiedy zbierzemy dość ogłoszeń. Automat płyt jeszcze nie skanuje. Podmień skrypt: Update danych → OLX v3.35.1.

## 07.12 – 🟣 Bot OLX v3.35: na karcie widać, kto negocjował i za ile, fioletowa ramka – podmień skrypt
Oferty, na które ktoś z zespołu już wysłał propozycję albo „Kupuję od ręki”, mają na liście OLX **fioletową ramkę**, inną niż kolory ocen. Na samej karcie, bez najeżdżania, jest napisane, kto złożył ofertę i jaką cenę zaproponował, np. **🤝 Ania: 400 zł (−20%)** albo **💬 Kuba: od ręki**. Gdy było kilka propozycji, widać ostatnią i „+1”, a pełną historię pokazuje podpowiedź po najechaniu. Podmień skrypt: Update danych → OLX v3.35.

## 07.12 – 👥 Bot OLX v3.34: wtyczka pamięta, które oferty już negocjowaliśmy (cały zespół) – podmień skrypt
Każda wysłana propozycja ceny i każde „Kupuję od ręki” trafia do wspólnego rejestru. Widzą go wszystkie komputery i wszyscy z zespołu. Ponowne kliknięcie −X% albo dymka na takiej ofercie nic nie wysyła, tylko pokazuje okienko z historią, np. „300 zł (−10%) · Ania · 3 h temu”. Są w nim dwa przyciski: **Wyślij mimo to** i **Anuluj**. Na karcie oferty, którą negocjował ktoś inny, widać 👥 ✓ 300 zł, a po najechaniu: kto, ile i kiedy. Rejestr odświeża się co 2 minuty, więc dwie osoby klikające tę samą ofertę w tej samej chwili mogą się jeszcze minąć. Żeby zespół widział Twoje imię zamiast „urządzenie ab12”: ikonka Tampermonkey → „Radar: mój podpis przy negocjacjach”. Podmień skrypt: Update danych → OLX v3.34.

## 07.12 – 🔧 Bot OLX v3.33: poprawka negocjacji i „Kupuję od ręki” – podmień skrypt
W v3.32 po kliknięciu −X% albo dymka otwierała się karta z ogłoszeniem, ale nic się w niej nie działo: propozycja i wiadomość nie wychodziły, a na karcie pojawiał się długi napis, który rozpychał ofertę. Teraz karta ogłoszenia w tle od razu wysyła propozycję albo wiadomość i sama się zamyka. Na liście widać tylko krótki znak: ⏳ (wysyła), ✓ 288 zł albo ✓ 💬 (wysłane), ✗ (nie wyszło). Po najechaniu widać pełny opis i krok, na którym coś stanęło. Karta w tle jest potrzebna: OLX przyjmuje propozycje tylko ze swojej strony ogłoszenia. Podmień skrypt: Update danych → OLX v3.33.

## 07.12 – 🖱️ Bot OLX v3.32: negocjacja jednym kliknięciem −10…−30%, przyciski działają – podmień skrypt
Zamiast pola kwoty na śledzonej karcie jest teraz 5 dużych przycisków: **−10%, −15%, −20%, −25%, −30%**. Klik od razu wysyła sprzedającemu propozycję ceny niższej o tyle procent. Kwota jest zawsze zaokrąglona w górę do pełnych złotych, żeby nie wyszło za mało; widać ją po najechaniu. −30% to minimum OLX, czyli 70% ceny. Obok jest dymek „Kupuję od ręki”. W v3.31 kliknięcie w przycisk otwierało ogłoszenie, bo OLX łapał kliknięcie w całą kartę. Teraz przyciski są nad kartą i kliknięcie trafia do nich. Drugie kliknięcie w trakcie wysyłania nic nie robi. Podmień skrypt: Update danych → OLX v3.32.

## 07.12 – 💬 Bot OLX v3.31: „Negocjuj” i „Kupuję od ręki” prosto z listy ofert – podmień skrypt
Na każdej śledzonej karcie na liście OLX, w wierszu Radaru, jest pole kwoty, przycisk **Negocjuj** i ikonka dymku. Wpisz kwotę i kliknij Negocjuj (albo Enter), a propozycja od razu idzie do sprzedającego. Dymek od razu wysyła wiadomość „Kupuję od ręki”. Nie trzeba niczego potwierdzać, ale jedno kliknięcie wysyła dokładnie jedną propozycję albo wiadomość. Wtyczka robi to przez zwykłe okienka OLX w ogłoszeniu otwartym w karcie w tle, którą potem sama zamyka. Na karcie widać wynik, np. „✓ zaproponowano 350 zł” albo powód, dla którego się nie udało. OLX przyjmuje najmniej 70% ceny, więc niższej kwoty wtyczka nie wyśle i podpowie minimum. Podmień skrypt: Update danych → OLX v3.31. Tampermonkey zapyta o zgodę na otwieranie kart – zaakceptuj.

## 07.12 – 🧹 Bot OLX v3.30: Radar sam sprząta oferty, których nie ma już na OLX – podmień skrypt
Zdjęte i sprzedane ogłoszenia znikały z Radaru dopiero przy pełnym skanie, raz na dobę. Do tego czasu strona i wtyczka pokazywały oferty, których już nie ma. Teraz co godzinę, przy „Tylko nowe”, bot przegląda też listę z ostatniej doby. Oferta z tego okresu, której nie ma na liście dwa razy z rzędu, wypada z Radaru i trafia do rejestru jako zniknięta, zwykle po 1,5–2 h. Wyróżnionych ofert to nie dotyczy, bo OLX pokazuje je na zmianę; te dalej usuwa pełny skan. Jeśli lista wygląda podejrzanie (brakuje dużej części ofert), nic nie jest usuwane. Działy, których nikt nie skanuje od tygodnia (stare laptopy), też znikają ze strony. Kontrola rusza w każdym dziale po pierwszym pełnym skanie na v3.30 i kosztuje kilkanaście zapytań do OLX na godzinę. Podmień skrypt: Update danych → OLX v3.30.

## 07.12 – ⏩ Bot OLX v3.29: „Synchronizuj tę kategorię” zawsze pierwsza, opłacalne tylko ze świeżego skanu – podmień skrypt
Kliknięcie „Synchronizuj tę kategorię” ma teraz pierwszeństwo przed wszystkim. Trwający skan bota, nawet pełny i nawet w innej karcie OLX, robi przerwę przy najbliższym zapytaniu i zapisuje postęp. Synchronizacja rusza po kilku sekundach, a długi skan wznawia się od tego samego miejsca dopiero po niej. Wcześniej wtyczka czekała, aż bot skończy. „Pokaż tylko opłacalne” bierze oferty tylko ze skanu tej listy z ostatniej godziny, bo starsze ogłoszenia bywają już zdjęte z OLX. Jeśli skan jest starszy albo go nie ma, zielony przycisk „Odśwież listę i pokaż opłacalne” najpierw synchronizuje listę, a po ocenach sam pokazuje opłacalne. Podmień skrypt: Update danych → OLX v3.29.

## 06.12 – ✂️ Bot OLX v3.28: koniec z dopełnianiem strony – podmień skrypt
Wtyczka nie dokłada już ofert z dalszych stron OLX. Strona pokazuje dokładnie to, co OLX, bez kopii kart i bez „Szukaj dalej”. „Śledzone” chowa tylko oferty z działów, których nie śledzimy, na bieżącej stronie. Wystarcza do tego jedno zapytanie o tę stronę, zapamiętane na 10 minut. „Pokaż tylko opłacalne” działa bez zmian, ze skanu 25 stron listy. Podmień skrypt: Update danych → OLX v3.28.

## 06.12 – 🔧 Bot OLX v3.27 i chmura: skan listy się odnajduje, wszystkie działy się aktualizują – podmień skrypt
Po synchronizacji z filtrem (np. „Tylko z przesyłką”) „Pokaż tylko opłacalne” dalej prosiło o synchronizację. OLX sam dopisuje i usuwa w adresie domyślne sortowanie, więc wtyczka nie rozpoznawała własnego skanu. Teraz porównuje same filtry i znajduje skan, także zrobiony przed podmianą skryptu. W chmurze: jedna synchronizacja wysyła paczkę na każdy dział z tym samym czasem, a kolejne działy nadpisywały poprzednie w statystykach. Na stronie wyglądało to tak, jakby aktualizowały się tylko procesory. Teraz każdy dział ma swój przebieg. Podmień skrypt: Update danych → OLX v3.27.

## 06.12 – 🎯 Bot OLX v3.26: skan i „opłacalne” dokładnie z listy, którą widzisz na OLX – podmień skrypt
„Synchronizuj tę kategorię” skanuje teraz 25 stron dokładnie tej listy, którą pokazuje OLX: z Twoimi filtrami (przesyłka, stan, lokalizacja, prywatne/firmowe, cena) i sortowaniem. „Pokaż tylko opłacalne” bierze wyłącznie oferty z ostatniego skanu tej listy, w kolejności OLX. Starych ofert z bazy, których w skanie nie było (często już usuniętych), nie pokazuje. Gdy zmienisz filtr OLX bez nowego skanu, opłacalne biorą skan samej kategorii i nakładają na niego filtr; karta pisze wtedy „w skanie kategorii + filtry OLX”. Bez żadnego skanu karta prosi najpierw o synchronizację. Podmień skrypt: Update danych → OLX v3.26.

## 06.12 – 🚚 Bot OLX v3.25: „Tylko z przesyłką” zmienia listę opłacalnych – podmień skrypt
OLX zapisuje „Tylko z przesyłką” w adresie inaczej niż pozostałe filtry, więc wtyczka go nie widziała. Po zaznaczeniu przesyłki „Pokaż tylko opłacalne” dalej pokazywało liczbę i oferty z całej listy. Teraz liczba w przycisku od razu pokazuje opłacalne z przesyłką OLX, a lista zawiera tylko je. Dopełnianie „Śledzone” też szuka tylko ofert z przesyłką. Podmień skrypt: Update danych → OLX v3.25.

## 06.12 – 🖼️ Bot OLX v3.24: właściwe tytuły na kartach opłacalnych, bez powtórek – podmień skrypt
Karty dokładane przez wtyczkę („Pokaż tylko opłacalne” i dopełnianie „Śledzone”) miały tytuł skopiowany z innej oferty, np. „Nowa Pamięć RAM…” przy zdjęciu karty graficznej. Zdjęcie, cena i link były dobre, a mylił tytuł. Teraz każda karta ma swój tytuł. Lista opłacalnych pomija też tę samą ofertę wystawioną kilka razy (ten sam tytuł, cena i miasto) i zostawia najnowszą. Podmień skrypt: Update danych → OLX v3.24.

## 06.12 – 🔢 Bot OLX v3.23: spokojne, jasne liczby w karcie Radaru – podmień skrypt
Kafelki w karcie Radaru liczą teraz tylko oferty, które widać na ekranie, bez schowanych kart. Pierwszy kafelek nazywa się „w Radarze (widoczne)” i pokazuje np. „38 z 40”: tyle widocznych ofert Radar zna. „Opłacalne” i „czeka na ocenę” też dotyczą tylko widocznych. W trakcie dopełniania strony liczby stoją w miejscu i zmieniają się raz, gdy strona jest gotowa, zamiast skakać przy każdej dokładanej ofercie. Podmień skrypt: Update danych → OLX v3.23.

## 06.12 – 💚 Bot OLX v3.22: „Pokaż tylko opłacalne” z całej listy naraz – podmień skrypt
„Pokaż tylko opłacalne” to teraz osobny zielony przycisk w karcie Radaru („… · 27 w całej liście”). Po kliknięciu wtyczka przechodzi na 1. stronę listy i pokazuje wszystkie oferty „kupuj” z całej kategorii, czyli ze wszystkich 25 stron, z uwzględnieniem frazy, ceny od–do i filtrów OLX. Nie przegląda przy tym podstron OLX, tylko bierze oferty już ocenione w Radarze. Najnowsze są na górze, każda ze zdjęciem, ceną, miastem i zyskiem. Filtry OLX działają razem z Radarem i sobie nie przeszkadzają: lokalizacja z adresu (miasto albo województwo), stan, prywatne/firmowe, tylko ze zdjęciem, z przesyłką OLX i sortowanie po cenie zawężają też listę opłacalnych. Karta pokazuje, które filtry OLX uwzględniła, a których Radar nie zna (np. marka) i je pomija. Promienia „+ km” Radar nie liczy, więc bierze samo miasto. „Śledzone” dopełnia stronę z tymi samymi filtrami OLX (z lokalizacją i promieniem). Jeśli jakiegoś filtra nie da się odtworzyć, wtyczka nie dokłada ofert spoza niego, tylko pisze, że dopełnianie jest wyłączone. „Wróć do listy” przywraca zwykłą stronę OLX. Przełącznik „Pokaż” ma teraz tylko „Wszystkie / Śledzone” (bez liczb przy przyciskach, bo myliły; liczby są w kafelkach). „Śledzone” dalej dopełnia stronę z dalszych stron, a ramki opłacalności są jak były. Podmień skrypt: Update danych → OLX v3.22. Oferty „kupuj” mają zdjęcia od najbliższego przeliczenia w chmurze (kilka minut).

## 06.12 – 🛡️ Bot OLX v3.21: dopełnianie strony oszczędza OLX – podmień skrypt
Po komunikacie OLX o przeciążeniu dopełnianie strony („Śledzone”, „Opłacalne”) działa dużo ostrożniej. Automatycznie sprawdza najwyżej 2 dalsze strony OLX, a dalej tylko po kliknięciu „Szukaj dalej” w karcie Radaru. Robi przerwy 4–7 s między zapytaniami i ma wspólny limit 20 zapytań na 10 minut dla wszystkich kart. Przy każdym błędzie OLX robi 30 minut przerwy, a gdy bot właśnie pobiera, nie pyta wcale. Odpowiedzi pamięta przez 10 minut, więc powrót na stronę nie pyta OLX drugi raz. „Śledzone” zwykle i tak wypełnia stronę z 2 dalszych stron. Przy „Opłacalnych” strona może być niepełna, a „Szukaj dalej” sprawdza kolejne 3 strony. Podmień skrypt: Update danych → OLX v3.21.

## 06.12 – 📄 Bot OLX v3.20: „Śledzone” i „Opłacalne” zawsze dają pełną stronę – podmień skrypt
Po wybraniu „Pokaż: Śledzone” albo „Opłacalne” wtyczka nie zostawia dziur na liście OLX. Schowane oferty uzupełnia pasującymi z dalszych stron tej samej listy (te same filtry i sortowanie), aż na stronie jest 40 ofert. Dobrane oferty wyglądają jak zwykłe karty OLX i mają w wierszu Radaru plakietkę „z dalszych stron”. Następna podstrona zaczyna się tam, gdzie skończyła poprzednia, bez powtórek, więc pasujących ofert starcza na mniej podstron. „Śledzone” zna teraz dział każdej oferty od razu, bez synchronizacji. Postęp widać w karcie Radaru („Uzupełniam stronę: 23/40”). Wtyczka robi przerwy 1,5–3 s między stronami i zatrzymuje się, gdy OLX odmówi. „Wszystkie” przywraca zwykłą stronę OLX. Podmień skrypt: Update danych → OLX v3.20.

## 06.12 – 🎛️ Bot OLX v3.19: nowa karta Radaru na OLX i „Pokaż: Opłacalne” – podmień skrypt
Długi pasek na dole listy OLX zastąpiła karta Radaru w prawym dolnym rogu. Ma ten sam układ we wszystkich stanach: nagłówek z wiekiem ocen, trzy liczniki (w bazie, opłacalne, czeka na ocenę), przełącznik „Pokaż” i strefę akcji. Synchronizacja (kroki, pasek z procentem, „Zatrzymaj”), wynik i komunikaty pojawiają się w tej strefie, a karta nie zmienia kształtu. Nowy przełącznik „Pokaż: Wszystkie · Śledzone · Opłacalne”: „Opłacalne” zostawia na liście tylko zielone „kupuj”, a „Śledzone” chowa zasilacze, wentylatory i inne działy, których nie śledzimy (zastępuje „Ukryj nieśledzone”). Wybór działa na kolejnych stronach. Strzałka w lewym dolnym rogu dalej zwija kartę do zakładki. Podmień skrypt: Update danych → OLX v3.19.

## 06.12 – ↘️ Bot OLX v3.18: pasek Radaru można schować – podmień skrypt
W lewym dolnym rogu paska Radaru na liście OLX jest mała strzałka. Kliknięcie zwija pasek do małej zakładki „Radar · 30/40 · 2 kupuj” (w trakcie synchronizacji z procentem), która nie zasłania ofert. Kliknięcie zakładki rozwija pasek z powrotem. Wybór działa na kolejnych stronach i po odświeżeniu. Podmień skrypt: Update danych → OLX v3.18.

## 06.12 – 💚 Bot OLX v3.17: opłacalne oferty świecą na zielono – podmień skrypt
Na liście OLX oferty „kupuj” (opłacalne wg Radaru) mają grubą zieloną ramkę z zieloną poświatą, a werdykt i zysk są na zielono. Widać je od razu przy przewijaniu. Ramka wszystkich ofert z Radaru jest grubsza i wyraźniejsza: żółta przy „negocjuj”, czerwona przy „AI odradza”, szara przy „pomiń”, turkusowa przy „ocena za chwilę”. Podmień skrypt: Update danych → OLX v3.17.

## 06.12 – 👆 Bot OLX v3.16: przyciski na pasku Radaru zawsze reagują – podmień skrypt
Przyciski na pasku Radaru („Ukryj nieśledzone”, „Synchronizuj”) czasem nie łapały kliknięcia, bo pasek ciągle się przerysowywał. To naprawione. Po każdym kliknięciu pasek pokazuje, co się stało, np. „Schowano 12 ofert z działów, których nie śledzimy” albo „Rozpoznaję działy ofert – synchronizuję tę listę”. Gdy bot akurat pobiera nowe oferty, pasek o tym pisze, a synchronizacja rusza sama, gdy bot skończy. Podmień skrypt: Update danych → OLX v3.16.

## 06.12 – 🧩 Bot OLX v3.15: werdykt w ramce ogłoszenia, „Ukryj nieśledzone” zawsze pod ręką, szybsze oceny – podmień skrypt
Werdykt, zysk i „sprzedamy za” są teraz w środku karty ogłoszenia, nad „miasto · data”. Wcześniej wychodziły pod kartę i nachodziły na następną ofertę. Przycisk „Ukryj nieśledzone” jest zawsze na pasku Radaru na liście kategorii. Jeśli wtyczka jeszcze nie zna działów ofert z tej listy, kliknięcie samo uruchamia synchronizację, a zasilacze, wentylatory itp. chowają się, gdy tylko ich dział jest znany. Chmura liczy teraz oceny dużo szybciej: klasyfikacja i wycena robią się raz na całą paczkę, a nie osobno dla każdego działu (wcześniej ok. 3 min, teraz ok. 1 min). Podmień skrypt: Update danych → OLX v3.15.

## 06.12 – 🙈 Bot OLX v3.14: „Ukryj nieśledzone” jednym kliknięciem – podmień skrypt
Na pasku Radaru na liście OLX jest przycisk „Ukryj nieśledzone (N)”. Jedno kliknięcie chowa z listy oferty z działów, których nie śledzimy (zasilacze, wentylatory, obudowy, napędy itd.), i zostają tylko te, które nas interesują. Drugie kliknięcie, „Pokaż nieśledzone”, przywraca je. Wybór działa też na kolejnych stronach i po odświeżeniu. Wtyczka rozpoznaje takie oferty po „Synchronizuj tę kategorię”, więc na nowej liście najpierw kliknij synchronizację. Podmień skrypt: Update danych → OLX v3.14.

## 06.12 – 🏷️ Bot OLX v3.13: werdykt i zysk zawsze widoczne na karcie OLX – podmień skrypt
Wiersz Radaru z werdyktem, zyskiem i „sprzedamy za” jest teraz na dole karty ogłoszenia, na całą szerokość. Wcześniej OLX potrafił go schować pod tytułem i widać było samo „Zsynchronizowane”. Po „Synchronizuj tę kategorię” oferty z działów, których Radar nie śledzi (np. wentylatory, obudowy, napędy na liście „Podzespoły i części”), dostają szary dopisek „dział, którego nie śledzimy – bez oceny”. Dzięki temu wiadomo, że to nie brak danych. Śledzimy dyski, karty graficzne, procesory, RAM, komputery i laptopy. Podmień skrypt: Update danych → OLX v3.13.

## 06.12 – ⚡ Bot OLX v3.12: zsynchronizowane oferty widać od razu, oceny szybciej – podmień skrypt
Po „Synchronizuj tę kategorię” wysłane oferty od razu dostają na liście OLX „Zsynchronizowane · ocena za chwilę”, także po odświeżeniu strony. Gdy chmura policzy zysk, zamiast tego pojawia się zwykły werdykt i zarobek. Na karcie postępu od razu widać nowy stan strony, np. „teraz 37 z 39 w Radarze (+7)”. Chmura robi teraz plik ocen dla wtyczki zaraz po dodaniu ofert, a nie na końcu (po wysłaniu całej bazy), a wtyczka sprawdza nowe oceny co 30 s po synchronizacji i co 3 min normalnie (wcześniej co 10). Pasek postępu przesuwa się płynnie, bez zacinania. Podmień skrypt: Update danych → OLX v3.12.

## 06.12 – 📊 Bot OLX v3.11: synchronizacja kategorii z paskiem postępu – podmień skrypt
Po kliknięciu „Synchronizuj tę kategorię” w prawym dolnym rogu pojawia się karta postępu z trzema krokami: pobieranie z OLX, wysyłka do Radaru i przeliczenie ocen. Przy pobieraniu widać pasek z procentami, stronę („7 z 25”), liczbę ofert i szacowany czas do końca, a przycisk „Zatrzymaj” przerywa pobieranie. Po wysyłce karta pokazuje, ile ofert wysłano i ile z nich jest nowych w Radarze, a potem czeka, aż chmura przeliczy oceny (zwykle 3–5 min). Gdy oceny są gotowe, karty na OLX same się odświeżają, a na karcie widać nowy stan strony, np. „teraz 37 z 39 w bazie (+7), było 30”. Podmień skrypt: Update danych → OLX v3.11.

## 06.12 – 🔄 Bot OLX v3.10: „Synchronizuj tę kategorię” jednym kliknięciem – podmień skrypt
Na liście OLX (np. Karty graficzne, Dyski, RAM, także z wpisaną frazą albo ceną od–do) w prawym dolnym rogu jest przycisk „Synchronizuj tę kategorię”. Jedno kliknięcie i bot przechodzi wszystkie strony tej listy (do 25, czyli tyle, ile pokazuje OLX) i wysyła oferty do Radaru, tak jak co godzinę przy „Tylko nowe”. Na pasku widać postęp („strona 7/25 · 280 ofert”), a przyciskiem „Zatrzymaj” można przerwać. Na koniec pasek pokazuje, ile ofert wysłano i ile z nich było spoza Radaru. Oceny nowych ofert pojawiają się na OLX po kilku minutach, gdy przeliczy je chmura. Oferty z działów, których nie śledzimy (np. zasilacze), są pomijane. Podmień skrypt: Update danych → OLX v3.10.

## 06.12 – 🟢 Bot OLX v3.9: oceny Radaru prosto na OLX, w kolorach OLX – podmień skrypt
Przeglądając OLX, od razu widać, co mamy w bazie: oferta z Radaru ma w rogu „Zsynchronizowane”, ramkę w kolorze werdyktu (turkus = kupuj, żółty = negocjuj, szary = cena rynkowa) i pod tytułem zysk oraz „sprzedamy za”. Zysk i werdykt są dokładnie te same co na stronie Radaru. Na stronie ogłoszenia, nad opisem, są trzy moduły: opłacalność, wycena części (przy komputerach) i te same części w innych ofertach z ostatnimi sprzedażami. Cała wtyczka, razem z panelem z lewej, ma teraz kolory OLX. Oceny można wyłączyć w menu → Ustaw. Podmień skrypt: Update danych → OLX v3.9.

## 06.12 – 🔐 Stary wspólny kod logowania wyłączony
Stary wspólny kod do strony już nie działa. Logujcie się swoim osobistym PIN-em. Może się zdarzyć, że strona raz poprosi o PIN ponownie, nawet jeśli było „zapamiętane logowanie”.

## 06.12 – 📦 Nasz Ekwipunek = podgląd naszego arkusza Google
Strona „Nasz Ekwipunek” pokazuje teraz tylko podgląd naszego arkusza w Google Sheets, sam się z nim synchronizuje. Zmiany wpisuje się w arkuszu (przycisk „Otwórz arkusz ↗”), a na stronie widać je po chwili („Odśwież” wczytuje od razu). Dawna aplikacja z kartami towaru zniknęła ze strony, ale jej dane zostały zachowane.

## 06.12 – ↕️ Sortowanie po kliknięciu w nagłówek i filtry pasują też do Vinted
Kliknięcie w nagłówek kolumny sortuje teraz poprawnie: „Wystawiono” chronologicznie (wcześniej jak tekst, np. 05.12 przed 30.11), a zarobek, cena i inne liczby jak liczby. Filtry i opisy są wspólne dla OLX i Vinted: „Tylko przesyłka” zamiast „Przesyłka OLX”, „Dni wystawione” zamiast „Dni na OLX”, a karta, Podgląd i Obserwowane piszą, z którego serwisu jest oferta („zniknęło z Vinted”, „Vinted ↗”). Koszt oferty z Vinted liczy opłatę Vinted za ochronę kupującego i wysyłkę z ogłoszenia. Wartość części dalej liczymy z cen sprzedaży na OLX, a oferty z Vinted porównujemy do niej.

## 06.12 – 🟢 Oferty z Vinted na stronie: przełącznik Mix / OLX / Vinted
W Świeżych, Wszystkich ofertach i Szukaj jest nowy wiersz „Źródło”: Mix (oba razem), tylko OLX albo tylko Vinted. Wybór pamięta się między stronami. W trybie Mix oferty z Vinted mają mały znak „V” i tytuł w morskim kolorze Vinted, a na telefonie dopisek „Vinted”. Przycisk w karcie oferty prowadzi wtedy na Vinted („Vinted ↗”), a dostawa to „📦 Vinted”. Oferty z Vinted pojawią się, gdy ktoś uruchomi wtyczkę Vinted v1.1.

## 06.12 – 🧭 Bot OLX v3.8 i Vinted v1.1: nowy panel z lewej, Vinted kompletny – podmień oba skrypty
Obie wtyczki mają teraz ten sam panel: przy lewej krawędzi strony jest uchwyt z radarem (zielony = czeka, niebieski = pobiera, czerwony = problem), a po kliknięciu z lewej wysuwa się menu na całą wysokość. Zakładki i przyciski są takie same w OLX i Vinted. Wtyczka Vinted umie już wszystko, co bot OLX: „Tylko nowe” co godzinę, pełny skan co 12 h (zespół dzieli się działami, oferty, których już nie ma, znikają z bazy), Chmurę, Ustawienia i Dziennik. Podmień oba skrypty: Update danych → OLX v3.8 i „Vinted – wtyczka” v1.1.

## 06.12 – 🧪 Vinted: wtyczka testowa
Nowa wtyczka do Tampermonkey dla vinted.pl (Update danych → „Vinted – wtyczka testowa”). Na otwartej karcie Vinted co godzinę zbiera nowe oferty z dysków, kart graficznych, procesorów i RAM i wchodzi w każdą po opis. Oferty z Vinted trafiają do bazy, ale w tabelach pojawią się dopiero z oznaczeniem OLX / Vinted (następny etap). Na razie testuje tylko Tomek.

## 05.12 – 🔓 Bot v3.7: koniec z „inna karta OLX pobiera”, gdy nic nie pobiera – podmień skrypt
Zawieszona karta nie blokuje już pozostałych: jeśli przez 10 min nic nie pobrała, jej blokada przestaje się liczyć, a po 20 min bot sam ją restartuje. Kliknięcie „Tylko nowe”, gdy inna karta robi pełny skan, prosi ją o przerwę i rusza od razu. Menu pokazuje, co robi ta druga karta. Po podmianie skryptu odśwież (F5) wszystkie otwarte karty OLX.

## 05.12 – ⏩ Nowe oferty szybciej na stronie
Strona sprawdza nową paczkę danych co 2 minuty zamiast co 10. Po „Tylko nowe” oferty pojawiają się na stronie po ok. 5 minutach (przeliczenie w chmurze + odświeżenie strony).

## 05.12 – 🛠️ Bot v3.6: „Tylko nowe” już nic nie gubi – WAŻNE, podmień skrypt
„Tylko nowe” mają teraz pierwszeństwo: pełny skan robi im przerwę co godzinę i potem sam dokańcza. Data „od kiedy” przesuwa się tylko po udanym skanie, więc błąd albo przerwany skan nie zostawia już dziury w ofertach. Gdy OLX odmówi, bot robi 30 min przerwy zamiast pytać co minutę. W dzienniku zamiast „+undefined” widać, ile ofert wysłano. Podmień skrypt: Update danych → skopiuj albo pobierz i wgraj do Tampermonkey.

## 01.12 – 🕒 Czas dodania w każdej tabeli
Kolumna „Wystawiono” (dzień i godzina) jest teraz po lewej także we Wszystkich ofertach i w Szukaj, nie tylko w Świeżych.

## 01.12 – ↕️ Sortowanie po dwóch cechach i chronologicznie
W Świeżych, Wszystkich ofertach i Szukaj przycisk „Sortuj: …” pozwala wybrać cechę i kierunek (malejąco / rosnąco), a do tego drugą cechę, gdy pierwsza jest równa. Do wyboru: zarobek, data wystawienia (od najnowszych albo od najstarszych), cena, „Sprzedamy za”, „Vs rynek”, dni na OLX, a przy dyskach zł za TB.

## 30.11 – 🛠️ Bot v3.5: poprawka „Tylko nowe” – WAŻNE, podmień skrypt
OLX układa listę „od najnowszych” po dacie odświeżenia ogłoszenia, nie dodania. Wersje 3.2–3.4 przez to mogły kończyć skan za wcześnie i gubić nowe oferty. v3.5 zbiera wszystko, co dodane albo odświeżone od ostatniego skanu. Podmień skrypt: Update danych → skopiuj albo pobierz i wgraj do Tampermonkey.

## 30.11 – 📡 Stan Radaru na górze Discorda
Na górze serwera jest kategoria „📡 STAN RADARU”: świeżość danych (🟢/🟡/🔴), ostatni pełny skan, ile jest okazji (kupuj / negocjuj), najlepszy zarobek, nowe ogłoszenia i sprzedaże z ostatniej doby. Nazwy odświeżają się co godzinę.

## 30.11 – ⏱️ Bot v3.4: sam ustawiasz, co ile „Tylko nowe”
W menu bota ⚙ → Ustawienia → „Tylko nowe co … min” wpisujesz dowolny czas, np. 10, 30 albo 60 minut (najczęściej co 5 min). Pełny skan ustawiasz tam samo. Nowy skrypt: Update danych → podmień w Tampermonkey.

## 30.11 – 🔄 Bot v3.3: pełny skan raz na dobę
Bot ma dwa tryby: „Tylko nowe” (główny przycisk, automatycznie co godzinę – tylko ogłoszenia dodane od ostatniego skanu zespołu) i „Pełny skan” (wykrywa sprzedane / zniknięte oferty i zmiany cen) – teraz automatycznie raz na dobę zamiast co 12 h. Nowy skrypt: Update danych → podmień w Tampermonkey.

## 30.11 – 📋 Discord: tylko ogólny i changelog
Serwer jest uproszczony: #💬-ogólny do rozmów i #📋-changelog – tu trafia każda zmiana w Radarze.

## 30.11 – 🔄 Bot v3.2: „Tylko nowe”
Główny przycisk bota pobiera tylko ogłoszenia dodane od ostatniego skanu działu w całym zespole – szybciej i mniej zapytań do OLX. Nowy skrypt: strona Update danych → skopiuj albo pobierz i podmień w Tampermonkey.

## 30.11 – ⚡ Lżejsza strona online
Strona zużywa dużo mniej pamięci serwera (koniec z „over its resource limits”).

## 30.11 – 🧩 Pamięć serwerowa wyceniana osobno
Pamięci ECC / RDIMM (do serwerów) mają teraz własną wycenę – nie udają już okazji wycenianych jak zwykły RAM do PC.

## 30.11 – 🤖 Asystent AI w menu + zgłaszanie błędów
W menu bocznym jest Asystent AI – pytasz o naszą bazę (ceny sprzedaży, oferty, okazje, historia). Asystent czyta opisy ogłoszeń i odrzuca te z haczykami (uszkodzenia, koparki, samo pudełko, rezerwacje, zdjęcia poglądowe…). Widzisz błąd na stronie? Napisz go asystentowi – opisze problem i zapisze do naprawy.

## 30.11 – 📊 Statystyki i Wyceny bez braków
Historia sprzedaży w Wycenach i porównanie modeli w Statystykach mają teraz wszystkie modele (wcześniej część działów była nie do wybrania). „Nasze wyniki” w Statystykach biorą dane z Ekwipunku.

## 30.11 – 🖼️ Galeria zdjęć w Podglądzie
Duże zdjęcie, strzałki, miniatury, przewijanie palcem i pełny ekran z powiększeniem po kliknięciu.

## 30.11 – ⭐ Obserwowane i osobiste PIN-y
Każdy loguje się swoim PIN-em – na swój profil. Nowa strona Obserwowane: dodajesz ofertę przyciskiem ⭐ Obserwuj w Podglądzie (albo linkiem), widać kto dodał, można dać 👍 albo 👎, a zakładka „Moje” pokazuje tylko Twoje.

## 29.11 – 📱 Telefon i wygląd
Na telefonie oferty są od razu na pierwszym ekranie, filtry pod „Filtry”, domyślnie lista, przyciski wielkości palca, Ekwipunek i Wyceny jako karty. Na komputerze widać, co jest wybrane, tabele się mieszczą, polskie daty i liczby na wykresach, czytelny ciemny motyw. Strefa testowa i listy ładują się dużo szybciej.

## 29.11 – ✅ Porządki po audycie: jeden zarobek i jasny werdykt
Panel przeszedł pełny audyt. Najważniejsze: jeden „Zarobek” wszędzie (liczony ostrożnie – po rabacie przy sprzedaży i prowizji), kolumna Werdykt (🟢 kupuj / 🟡 negocjuj / 🔴 AI odradza) zamiast sprzecznych ocen, oferty odradzane przez AI nie wiszą już na górze, Oferty i Szukaj chowają te same wątpliwe ogłoszenia (z dopiskiem „ukryto N…” i przełącznikiem „Pokaż ukryte”). W Podglądzie jedna kwota: „Zaproponuj ok. X · opłaca się do Y”, a oferta zniknięta z OLX jest wyraźnie zablokowana. Daty sprzedaży są teraz prawdziwe, zarobek komputerów liczy dostawę, a wycena z 1–2 sprzedaży nie dostaje 🟢.

## 16.11 – 🤖 Agent szuka zysku teraz
Filtracja Agenta zaczyna teraz od okazji: co kupić od razu, co negocjować (z ceną, jaką zaproponować) i na co uważać. Pokazuje „zysk ostrożny” – po rabacie przy sprzedaży i prowizji z naszych prawdziwych transakcji – oraz to, kiedy oferta była ostatnio widziana na OLX. Bot sam sprawdza, czy opłacalne ogłoszenia jeszcze są, gdy karta OLX ze skryptem jest otwarta. Zakładka Obserwowane i pole z imieniem zostały usunięte.

## 07.11 – ⚙️ Administracja: zdrowie systemu, koszty AI, jakość danych
Nowe zakładki dla osoby, która opiekuje się botem. 🩺 Zdrowie systemu pokazuje, czy działa odbiornik i skrypt w przeglądarce, jak świeże są dane każdego działu, i co zrobić, gdy coś stoi. 💸 AI i koszty pokazuje, ile wydajemy i na co, oraz ostatnie pytania do agenta. 🧹 Klasyfikacja zbiera podejrzane oferty (np. „tylko układ chłodzenia” wyceniony jak cała karta): jednym kliknięciem oznaczysz „to nie jest karta” albo „podejrzana” – takie oferty znikają z wyceny i z podpowiedzi agenta. 🧪 Jakość danych pozwala wykluczyć z ceny dziwne sprzedaże. Piaskownica pokazuje, co bot zrobi z wklejonym tytułem. Do tego 📜 Dziennik (co bot robił i kiedy, w tym błędy), 🔧 Ustawienia (progi i limity bez grzebania w plikach, z historią zmian) i kopia bazy jednym przyciskiem.

## 07.11 – 🤖 Filtracja Agenta i nowe menu
Nowa strona startowa: czat z agentem AI, który sam przeszukuje naszą bazę – oferty, cennik realnych cen sprzedaży, historię sprzedaży. Zapytaj np. „karty do 1200 zł – co kupić?”, a dostaniesz półki cenowe z modelami, na co uważać i oferty, które mogą być okazją (z linkami). Odpowiedź trwa do minuty i kosztuje kilka groszy. Wszystkie strony są teraz w jednym menu; Ranking okazji jest na razie schowany.

## 07.11 – Discord tylko z informacjami
Discord nie wysyła już ofert. Zostały kanały informacyjne: ogłoszenia, zmiany na stronie, co godzinę liczby z aktualizacji (ile nowych, ile wyłapano opłacalnych), tydzień w liczbach i awarie. Wszystkie oferty są w panelu.

## 07.11 – Ogłoszenie znika z bazy, gdy wejdziesz na nie i go już nie ma
Wchodzisz w link do OLX, a ogłoszenia już nie ma? Bot od razu oznacza je jako nieaktywne (i liczy jako zniknięte), a zmianę ceny zapisuje. Działa w przeglądarce ze skryptem Tampermonkey w wersji 2.3.

## 06.11 – 🆕 Nowe na rynku
Nowa zakładka: ogłoszenia wystawione w ostatnich 48 godzinach, pogrupowane jak w cenniku (grupa → seria → model → oferty), od najświeższych.
