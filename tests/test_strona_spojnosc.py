"""Spójność strony z dwoma źródłami (OLX + Vinted): sortowanie po kliknięciu w nagłówek działa na wartościach (data
zostaje datą, liczby liczbami), wycena Vinted liczy opłatę Vinted i jej wysyłkę, rynek cen (sprzedaże, cennik) = tylko
OLX, etykiety mówią, z którego serwisu jest oferta."""
import collections

import numpy as np
import pandas as pd

from src import okazje, wycena


def test_data_wystawienia_sortuje_sie_chronologicznie():
    from panel import common as C
    d = pd.DataFrame({"wystawiono": pd.to_datetime(["2026-11-30 09:00", "2026-12-05 17:46", "2026-12-01 23:10", None])})
    sty = C.styled(d)
    assert pd.api.types.is_datetime64_any_dtype(sty.data.wystawiono)        # wartość = data, nie napis „05.12 17:46”
    html = sty.to_html()
    assert "05.12 17:46" in html and "30.11 09:00" in html and "—" in html
    kol = sty.data.wystawiono.sort_values().dropna().dt.day.tolist()
    assert kol == [30, 1, 5]                                                 # 30.11 < 01.12 < 05.12 (alfabetycznie byłoby odwrotnie)


def test_liczby_typu_object_zostaja_liczbami():
    from panel import common as C
    d = pd.DataFrame({"zysk": pd.Series([1799, None, 85, -20], dtype=object), "title": ["a", "b", None, "d"]})
    sty = C.styled(d)
    assert pd.api.types.is_numeric_dtype(sty.data.zysk)                      # sortuje 1799 > 85, nie „85” > „1 799”
    assert sty.data.zysk.sort_values().dropna().tolist() == [-20, 85, 1799]
    assert sty.data.title.tolist() == ["a", "b", "—", "d"]                   # tekst dalej z „—”


def test_koszt_vinted_z_oplata_i_wysylka_vinted():
    s, loc = {"ship": 13.99, "per_km": 1}, {"miasto": "Kraków", "home": (50, 19)}
    o = {"zrodlo": "vinted", "price": 180.0, "vt_total": "185.00", "vt_wysylka": 5.89}
    koszt, opis = wycena.total_cost(o, s, loc)
    assert koszt == 185 + 5.89 and "Vinted" in opis                         # nie „Przesyłka OLX +14 zł”
    koszt, _ = wycena.total_cost({"zrodlo": "vinted", "price": 100.0}, s, loc)
    assert koszt == round(100 * 1.05 + 0.70, 2) + 13.99                      # brak danych: 5% + 0,70 zł i domyślna wysyłka


def test_vinted_nie_wchodzi_do_rynku_olx():
    eng = wycena.Engine.__new__(wycena.Engine)
    eng.s = {"pc_min": 300}
    eng.ask, eng.sold, eng.groups = (collections.defaultdict(list) for _ in range(3))
    o = {"zrodlo": "vinted", "profile": "ram", "price": 180.0, "flags": set(), "condition": "Bardzo dobry", "active": 1}
    eng._add(o)
    assert not eng.ask and not eng.sold and not eng.groups
    assert eng._new_factor([dict(o, model_key="x", condition="Nowy")] * 9 + [dict(o, model_key="x", condition="Używany")] * 9) == {}


def test_nazwa_serwisu_z_linku():
    assert okazje.serwis("https://www.vinted.pl/items/1-ram") == "Vinted"
    assert okazje.serwis("https://www.olx.pl/d/oferta/x.html") == "OLX"
    assert okazje.serwis(None) == "OLX"


def test_stare_etykiety_filtrow_nie_wywracaja_strony():
    """Sesja z poprzedniej wersji („Przesyłka OLX”, „Dni na OLX”) – strona nie może się wywrócić na st.radio/selectbox."""
    import re
    from pathlib import Path
    for plik in ("panel/oferty.py", "panel/szukaj.py"):
        kod = Path(plik).read_text(encoding="utf-8")
        assert '"Przesyłka OLX"' not in kod and '"Dni na OLX"' not in kod, plik
        assert re.search(r"not in \(None, \*DOSTAWA\)|if x in SZYBKIE", kod), plik     # stara wartość z sesji -> domyślna


def test_duplikaty_nie_myla_kont_olx_i_vinted():
    from panel import common as C
    d = pd.DataFrame({"seller_id": [77, 77], "title": ["Kingston Fury 16GB", "Kingston Fury 16GB"], "price": [150.0, 150.0],
                      "zrodlo": ["olx", "vinted"]}, index=[1, 2])
    g, kto = C._grupy_duplikatow(d)
    assert g[1] != g[2] and kto[1] != kto[2]                                 # ten sam numer konta, inne serwisy
    d2 = d.assign(zrodlo=["olx", "olx"])
    g2, _ = C._grupy_duplikatow(d2)
    assert g2[1] == g2[2]                                                    # w jednym serwisie: ta sama oferta
