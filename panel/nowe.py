"""🆕 Nowe na rynku – ogłoszenia wystawione na OLX w ostatnich 48 godz. Ten sam widok co 🔎 Wszystkie oferty
(grupa -> zwijane serie -> modele -> oferty, filtry, Excel, karta oferty), tylko zawężony do świeżych ogłoszeń."""
from pathlib import Path

NOWE_H = 48
exec(compile((Path(__file__).parent / "oferty.py").read_text(encoding="utf-8"), "panel/oferty.py", "exec"))
