"""Obserwowane (src/obserwowane.py) i osobiste PIN-y (src/osoby.py) – bez GitHuba (plik w katalogu testu)."""
import json

from src import obserwowane as OB
from src import osoby as O


def test_osoby_z_env(monkeypatch):
    monkeypatch.setenv("PANEL_OSOBY", "Ala:111, Bartek:222 ,zły wpis, Celina:abc, :333")
    assert O.osoby() == {"111": "Ala", "222": "Bartek"}
    assert O.kto("222") == "Bartek"
    assert O.kto("999") is None and O.kto("") is None and O.kto(None) is None


def test_podpis_osoby(monkeypatch):
    monkeypatch.setenv("PANEL_OSOBY", "Ala:111,Bartek:222")
    z = O.znak("haslo", "Ala")
    assert O.z_znaku("haslo", z) == "Ala"
    assert O.z_znaku("inne", z) is None                 # zmiana hasła unieważnia zapamiętanie
    assert O.z_znaku("haslo", "") is None
    assert O.znak("haslo", "Ala") != O.znak("haslo", "Bartek")


def test_dodaj_lapka_usun(tmp_path):
    p = tmp_path / "obs.json"
    OB.dodaj(5, "Ala", "RTX 3060", 900.0, "https://olx.pl/x", plik=p)
    OB.dodaj(5, "Bartek", "inne", 1.0, "", plik=p)        # już jest – pierwszy dodający zostaje
    d = json.loads(p.read_text(encoding="utf-8"))["oferty"]["5"]
    assert d["dodal"] == "Ala" and d["tytul"] == "RTX 3060" and d["lapki"] == []

    OB.lapka(5, "Bartek", plik=p)
    OB.lapka(5, "Ala", plik=p)
    assert OB.wczytaj(p)[0]["oferty"]["5"]["lapki"] == ["Bartek", "Ala"]
    OB.lapka(5, "Bartek", plik=p)                        # druga łapka cofa
    assert OB.wczytaj(p)[0]["oferty"]["5"]["lapki"] == ["Ala"]

    OB.lapka(5, "Ala", plik=p, w_dol=True)               # w dół zastępuje łapkę w górę
    d = OB.wczytaj(p)[0]["oferty"]["5"]
    assert d["lapki"] == [] and d["lapki_dol"] == ["Ala"]
    OB.lapka(5, "Ala", plik=p, w_dol=True)               # drugi raz cofa
    assert OB.wczytaj(p)[0]["oferty"]["5"]["lapki_dol"] == []

    OB.usun(5, "Bartek", plik=p)                         # nie jego – zostaje
    assert "5" in OB.wczytaj(p)[0]["oferty"]
    OB.usun(5, "Ala", plik=p)
    assert OB.wczytaj(p)[0]["oferty"] == {}


def test_pusty_plik(tmp_path):
    assert OB.wczytaj(tmp_path / "brak.json")[0] == {"wersja": 1, "oferty": {}}
    OB.lapka(1, "Ala", plik=tmp_path / "brak.json")      # łapka dla nieobserwowanej – nic się nie dzieje
    assert OB.wczytaj(tmp_path / "brak.json")[0]["oferty"] == {}
