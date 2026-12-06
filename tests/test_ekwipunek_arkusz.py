"""Nasz Ekwipunek = tylko podgląd arkusza Google: ID z linku albo samo ID, ramka /preview, link do edycji; bez linku –
komunikat zamiast błędu. ID w teście jest zmyślone (prawdziwe jest w prywatnym repo z danymi)."""
from streamlit.testing.v1 import AppTest

FAKE = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-xyz"


def _strona(monkeypatch, wartosc):
    import streamlit as st
    st.cache_data.clear()                                # ID arkusza jest w pamięci strony (10 min)
    monkeypatch.setenv("EKWIPUNEK_ARKUSZ", wartosc)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    at = AppTest.from_file("../panel/firma.py", default_timeout=30)
    at.run()
    assert not at.exception
    return at


def test_podglad_arkusza(monkeypatch):
    at = _strona(monkeypatch, f"https://docs.google.com/spreadsheets/d/{FAKE}/edit?usp=sharing")
    ramki = [e for e in at.get("iframe")]
    assert any(f"/spreadsheets/d/{FAKE}/preview" in str(r.proto) for r in ramki)
    assert any(f"/spreadsheets/d/{FAKE}/edit" in str(b.proto) for b in at.get("link_button"))
    assert not at.get("data_editor") and not at.get("dataframe")      # sama kopia podglądowa, bez dawnej aplikacji


def test_bez_linku_komunikat(monkeypatch):
    at = _strona(monkeypatch, "")
    assert at.info and "arkusza" in at.info[0].value
