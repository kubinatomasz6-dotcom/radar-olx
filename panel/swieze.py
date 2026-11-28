"""🔥 Świeże ogłoszenia (28.11) – następca „Nowe na rynku 48 h” połączony z „Dziś – okazje”: JEDNA gęsta tabela
wszystkich ogłoszeń wystawionych w wybranym oknie (6 h / 24 h / 48 h / 7 dni), domyślnie od największego zarobku.
Najlepsze (zarobek ≥ 150 zł albo zwrot ≥ 25%) wyróżnione tylko kolorem wiersza – bez kart i porad (projekt Claude
Design „Radar OLX – nowe menu”, prompt v2). Silnik: panel/oferty.py w trybie SWIEZE."""
from pathlib import Path

SWIEZE = True
NOWE_H = 48
exec(compile((Path(__file__).parent / "oferty.py").read_text(encoding="utf-8"), "panel/oferty.py", "exec"))
