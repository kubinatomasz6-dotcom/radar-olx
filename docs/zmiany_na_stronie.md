# Zmiany na stronie Radaru OLX

Najnowsze na górze. Każdy wpis `## <data> – <tytuł>` trafia raz na kanał 🆕-zmiany-na-stronie
(`python -m src.discord_info --zmiany`). Pisać krótko, dla zespołu (nie technicznie).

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
