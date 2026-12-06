"""Jeden „Zarobek” i jeden werdykt oferty – wspólne dla strony (panel/common.py) i wtyczki na OLX (src/oceny.py).

Zarobek (D-1 = A, 29.11): ostrożny, po rabacie i prowizji (okazje.zarobek); komputery – zysk z części. Werdykt (Z-2.2):
🟢 kupuj = TOP bez flag ryzyka · 🟡 negocjuj (AI) · 🟡 negocjuj = zarobek > 0 poniżej TOP albo z flagą · 🔴 AI odradza ·
⚪ pomiń (zarobek ≤ 0) · ⚪ brak wyceny. Tylko widok – `score` w bazie (Discord, ranking) bez zmian.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import jakosc, okazje

TOP_ZYSK, TOP_ZWROT = 150, 0.25          # wiersz „TOP” (🔥 Świeże): zarobek ≥ 150 zł albo zwrot ≥ 25% (i ≥ 40 zł)
W_KUPUJ, W_NEG_AI, W_NEG, W_ODPUSC, W_POMIN, W_BRAK = ("🟢 kupuj", "🟡 negocjuj (AI)", "🟡 negocjuj", "🔴 AI odradza",
                                                       "⚪ pomiń", "⚪ brak wyceny")
# etykiety flag (strona + wtyczka na OLX)
AI_STATUS = {"ai_kupuj": "🟢 potwierdzona", "ai_negocjuj": "🟡 tylko po negocjacji", "ai_odpusc": "🔴 odrzucona",
             "ai_wstepnie_tak": "✅ wstępnie OK", "ai_wstepnie_nie": "❌ odrzucona wstępnie"}
FLAG_LABELS = {
    "sa_tansze": "są tańsze (ten sam model)",
    "uszkodzony": "uszkodzony", "uszkodzony_opis": "uszkodzony (wg opisu)", "podejrzana": "podejrzanie tanio",
    "podrobka": "podróbka/zamiennik", "podrobka_wg_zdjec": "podróbka wg zdjęć (AI)", "zuzyty": "zużyty (<80%)",
    "kilka_sztuk": "kilka sztuk", "cena_za_komplet": "cena za komplet", "typ_niepewny": "typ niepewny",
    "zewnetrzny": "zewnętrzny", "z_dodatkami": "z dodatkami", "brak_pojemnosci": "brak pojemności",
    "zdjecia_stockowe": "zdjęcia katalogowe (AI)", "dane_ze_zdjec": "dane ze zdjęć (AI)",
    "niezgodnosc_pojemnosci": "⚠️ pojemność na zdjęciu ≠ w tytule", "niezgodnosc_typu": "⚠️ typ na zdjęciu ≠ w tytule",
    "niezgodnosc_kondycji": "⚠️ kondycja na zdjęciu ≠ w opisie", "niezgodnosc_godzin": "⚠️ godziny na zdjęciu ≠ w opisie",
    "slaba_karta": "karta słabsza niż GTX 1060", "stary_tani": "stary i bardzo tani", "karta_koparkowa": "karta koparkowa",
    "karta_laptopowa": "moduł z laptopa (MXM)", "cyrylica_w_tytule": "cyrylica w tytule", "handlarz": "handlarz / gotowiec",
    "niekompletny": "niekompletny", "maly_zysk": "mały zysk w zł", "za_drogi": "powyżej limitu ceny",
    "podejrzana_recznie": "podejrzana (oznaczona ręcznie)",
    **{k: v for k, v in AI_STATUS.items()},
}
# krótkie kody werdyktu (plik ocen dla wtyczki)
KOD = {W_KUPUJ: "k", W_NEG_AI: "na", W_NEG: "n", W_ODPUSC: "x", W_POMIN: "p", W_BRAK: "b"}


def zysk(market_median: pd.Series, total_cost: pd.Series, price: pd.Series, profile: pd.Series,
         brutto: pd.Series) -> tuple[pd.Series, pd.Series]:
    """-> (zysk, maska „grosze”). brutto = zysk z opisu wyceny (komputery: z części); bez niego – bez zarobku.
    Z-4.4 (DA-11): wycena < 10 zł to nie „Sprzedamy za” (np. dysk 2 GB za 4 zł) – bez wartości i zarobku."""
    mm = pd.to_numeric(market_median, errors="coerce")
    z = okazje.zarobek(mm, pd.to_numeric(total_cost, errors="coerce").fillna(price), profile, brutto).where(brutto.notna())
    grosze = (profile != "komputery") & (mm < 10)
    return z.mask(grosze), grosze


def top_mask(zysk: pd.Series, price: pd.Series, vs: pd.Series | None = None) -> pd.Series:
    """Próg TOP: zarobek ≥ TOP_ZYSK albo zwrot ≥ TOP_ZWROT (i ≥ 40 zł); ≥ 65% poniżej rynku to nie TOP."""
    z, p = zysk.astype(float), price.astype(float)
    top = ((z >= TOP_ZYSK) | ((z >= 40) & (z / p.where(p > 0) >= TOP_ZWROT))).fillna(False)
    if vs is not None:
        top &= ~(vs.astype(float) <= jakosc.PODEJRZANIE_TANIO_PCT).fillna(False)
    return top


def werdykt_ui(df: pd.DataFrame) -> pd.Series:
    """Werdykt wiersza (kolumny: zysk, price, vs_market_pct, fl, opcjonalnie fair_conf i profile)."""
    top = top_mask(df.zysk, df.price, df.vs_market_pct)
    if "fair_conf" in df:                           # Z-4.4: wycena z małej liczby sprzedaży (pewność niska) to nie TOP
        top &= ~(df.fair_conf.eq("niska") & df.profile.ne("komputery"))
    ryz = df.fl.map(lambda x: bool(set(x) & jakosc.HOT_BAD))
    odp = df.fl.map(lambda x: "ai_odpusc" in x)
    neg = df.fl.map(lambda x: "ai_negocjuj" in x)
    z = df.zysk
    return pd.Series(np.select([odp, neg, top & ~ryz, z > 0, z.notna()],
                               [W_ODPUSC, W_NEG_AI, W_KUPUJ, W_NEG, W_POMIN], W_BRAK), index=df.index)
