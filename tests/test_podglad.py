"""🔍 Podgląd oferty i 📦 profil produktu (src/podglad.py) na danych z pipeline'u."""
import pytest

from src import okazje, podglad
from test_aktualizacje import ad, conn, dump, run, sold_history  # noqa: F401


@pytest.fixture
def rynek(conn):
    sold_history(conn, n=8, price=300)
    run(conn, dump([ad(1, 200, "Dysk SSD Samsung 870 EVO 1TB okazja"), ad(2, 350, "Dysk SSD Samsung 870 EVO 1TB"),
                    ad(3, 290, "Dysk SSD Samsung 870 EVO 1TB tani")], "2026-11-04T12:00:00+00:00"), "c")
    return conn


@pytest.mark.parametrize("koszt,wartosc,ryzyka,etykieta", [
    (200, 300, [], "🟢 Okazja"), (265, 300, [], "🟡 Dobra cena"), (300, 300, [], "⚪ Uczciwa cena"),
    (400, 300, [], "🔴 Za drogo"), (200, 300, ["x"], "🟢 Okazja – ale z ryzykiem"), (200, None, [], "❔ Brak wyceny")])
def test_verdict(koszt, wartosc, ryzyka, etykieta):
    assert podglad.werdykt(koszt, wartosc, ryzyka)[0] == etykieta


def test_offer_preview_compares_with_same_product(rynek):
    d = podglad.dane(rynek, 1)
    o, w, m = d["oferta"], d["werdykt"], d["model"]
    assert o["tytul"].endswith("okazja") and o["aktywna"] and o["przesylka"]
    assert w["wartosc"] and w["zarobek"] == round(w["wartosc"] * (1 - okazje.RABAT_SPRZEDAZY) * (1 - okazje.PROWIZJA)
                                                  - w["koszt_z_dostawa"])
    assert m and len(m["ceny_sprzedazy"]) == 9 and m["taniej_sprzedanych_proc"] == 0     # 200 zł < wszystkie po 300
    assert {a["id"] for a in m["konkurencja"]} == {2, 3} and m["taniej_ofert"] == 0      # sama siebie nie liczy
    assert podglad.dane(rynek, 99999) is None


def test_product_profile_lists_all_offers_with_profit(rynek):
    k = podglad.klucz_cennika(rynek, 1)
    m = podglad.produkt(rynek, k)
    assert m["dzial"] == "dyski" and {a["id"] for a in m["konkurencja"]} == {1, 2, 3}
    assert next(a for a in m["konkurencja"] if a["id"] == 1)["zarobek"] > 0
    assert podglad.produkt(rynek, "dyski|typ|sata_25") is None                          # poziom spoza cennika


def test_opis_punktor_na_kropke():
    assert podglad.czysc_opis("Zestaw: Punktor Procesor: FX-4300 Punktor Płyta") == "Zestaw: • Procesor: FX-4300 • Płyta"
    assert podglad.czysc_opis(None) == "" and podglad.czysc_opis("Punktorek") == "Punktorek"
