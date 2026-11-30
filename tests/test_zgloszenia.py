"""Zgłoszenia problemów (src/zgloszenia.py) – bez GitHuba (plik w katalogu testu)."""
import pytest

from src import zgloszenia as Z


def test_dodaj_i_numeracja(tmp_path):
    p = tmp_path / "z.json"
    a = Z.dodaj("W Wycenach RTX 3060 ma złą cenę", kto="Kemot", strona="Wyceny OLX", cytat="tu jest zła cena", plik=p)
    b = Z.dodaj("  Przycisk   nie działa  ", plik=p)
    assert (a["id"], b["id"]) == (1, 2)
    assert b["opis"] == "Przycisk nie działa" and a["kto"] == "Kemot" and a["status"] == "nowe"
    assert [z["id"] for z in Z.otwarte(p)] == [1, 2]


def test_puste(tmp_path):
    with pytest.raises(ValueError):
        Z.dodaj("   ", plik=tmp_path / "z.json")
