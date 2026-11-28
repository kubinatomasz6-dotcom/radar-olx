"""✉️ Wiadomość do sprzedawcy przez AI (src/negocjacje.py): kwota startowa i dane dla modelu – bez prawdziwego API."""
import pytest

from src import negocjacje


def test_start_amount_always_below_price():
    assert negocjacje.kwota_startowa(1290, 1106, 1247) == 1050          # 95% ceny docelowej
    assert negocjacje.kwota_startowa(1000, None, None) == 850            # 85% ceny
    assert negocjacje.kwota_startowa(1000, 1200, 1500) == 850            # dobra cena – i tak niżej
    assert negocjacje.kwota_startowa(35, None, None) >= 10


def test_payload_has_listing_and_market_facts():
    o = {"tytul": "RTX 3060 12GB", "cena": 1290, "stan": "Używane", "miasto": "Opole", "przesylka": True,
         "dni_na_olx": 5, "historia_ceny": [{"cena": 1350}, {"cena": 1290}], "opis": "Sprawna karta", "cechy": {}}
    w = {"cena_docelowa": 1106, "dostawa": "Przesyłka OLX +15 zł"}
    m = {"nazwa": "RTX 3060 12GB", "cena_sprzedazy": 1247, "sprzedazy_60d": 82, "mediana_ofert": 1347,
         "konkurencja": [{"cena": 850}, {"cena": 1200}, {"cena": 1400}]}
    d = negocjacje.dane_wiadomosci(o, w, m)
    assert d["rynek_z_naszej_bazy"]["ile_tanszych_ofert_teraz"] == 2
    assert d["rynek_z_naszej_bazy"]["najtansza_oferta_teraz_zl"] == 850
    assert d["ogloszenie"]["historia_ceny"] == [1350, 1290] and d["kwota_startowa_zl"] < 1290


def test_no_key_raises_so_panel_uses_template(monkeypatch):
    monkeypatch.setattr(negocjacje.llm, "available", lambda: (False, "brak klucza"))
    with pytest.raises(RuntimeError):
        negocjacje.napisz({"cena": 100}, {}, None)
