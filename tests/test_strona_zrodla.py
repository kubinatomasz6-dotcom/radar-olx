"""Etap 3: strona z ofertami OLX i Vinted – ramka ofert ma oba źródła, przełącznik Mix / OLX / Vinted, subtelne
oznaczenie Vinted (znak „V” i tytuł w kolorze Vinted w trybie Mix), zdjęcie i „nowa” także dla Vinted."""
import pytest

from test_aktualizacje import ad, conn, dump, run  # noqa: F401 – fixture conn wycisza Discord i klucze AI
from test_vinted_import import vitem, vdump


@pytest.fixture
def df(conn, monkeypatch):
    from panel import common as C
    from src import db
    run(conn, dump([ad(1, 150, "Pamięć RAM DDR4 16GB Kingston Fury 3200", cat=2187)], "2026-12-06T12:00:00+00:00", profil="ram"), "olx")
    run(conn, vdump([vitem(11109429213, 180)], "2026-12-06T13:00:00.000Z"), "v1")
    conn.commit()
    monkeypatch.setattr(C, "DB", db.DB_PATH)
    return C._build_offers({})


def test_ramka_ma_oba_zrodla(df):
    z = dict(zip(df.id, df.zrodlo))
    assert z == {1: "olx", 11109429213: "vinted"}
    v = df[df.id == 11109429213].iloc[0]
    assert v.dost == "📦 Vinted" and v.url.startswith("https://www.vinted.pl/items/")
    assert v.foto == "https://images1.vinted.net/t/11109429213/f800/x.webp"     # zdjęcie z listy Vinted
    assert bool(v.nowa)                                                       # „nowa” z przebiegu vinted:ram
    assert df[df.id == 1].iloc[0].dost == "📦 OLX"


def test_przelacznik_zrodla(df):
    from panel import common as C
    assert set(C.filtr_zrodla(df, "Mix").id) == {1, 11109429213}
    assert set(C.filtr_zrodla(df, "OLX").id) == {1}
    assert set(C.filtr_zrodla(df, "Vinted").id) == {11109429213}
    assert C.ZRODLA == ["Mix", "OLX", "Vinted", "Allegro Lokalnie"]
    al = df.assign(zrodlo="allegro_lokalnie")
    assert set(C.filtr_zrodla(al, "Allegro Lokalnie").id) == set(df.id) and C.filtr_zrodla(al, "OLX").empty
    assert set(C.znak_zrodla(al)) == {"AL"} and C.serwis("https://allegrolokalnie.pl/oferta/x") == "Allegro Lokalnie"


def test_vinted_subtelnie_w_tabeli(df):
    from panel import common as C
    t = df.assign(zr=C.znak_zrodla(df))[["zr", "title", "price"]]
    assert dict(zip(df.id, t.zr)) == {1: "", 11109429213: "V"}
    html = C.styled(t).to_html()
    kolor = C.colors()["vinted"].lower()
    assert html.lower().count(kolor) == 2                                     # tylko „V” i tytuł oferty Vinted
    assert 'href' not in C.znaczek_vinted() and "Vinted" in C.znaczek_vinted()
