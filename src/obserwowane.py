"""⭐ Obserwowane ogłoszenia zespołu: kto dodał, kiedy, łapki w górę.

Zapis jak Ekwipunek: plik `obserwowane.json` w prywatnym repo z danymi (src/github_dane.py) – ten sam dla strony
online i panelu lokalnego. Bez GitHuba (brak GITHUB_TOKEN / GITHUB_REPO_DANE) – lokalny plik data/obserwowane.json.
Każda zmiana: wczytaj -> zmień -> zapisz; gdy ktoś zapisał w międzyczasie (Konflikt) – jeszcze raz (3 próby).

Format: {"wersja": 1, "oferty": {"<id>": {"dodal": "Imię", "kiedy": "ISO", "lapki": ["Imię", …], "lapki_dol": […],
                                          "tytul": str, "cena": float, "url": str}}}
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

PLIK_GITHUB = "obserwowane.json"
PLIK_LOKALNY = Path(__file__).resolve().parent.parent / "data" / "obserwowane.json"


def _pusty() -> dict:
    return {"wersja": 1, "oferty": {}}


def _gh():
    from . import github_dane as gh
    return gh if gh.wlaczone() else None


def wczytaj(plik: Path | None = None) -> tuple[dict, str | None]:
    """-> (dane, sha). plik= wymusza zapis lokalny (testy)."""
    gh = None if plik else _gh()
    if gh:
        data, sha = gh.czytaj_plik(PLIK_GITHUB)
        return (data or _pusty()), sha
    p = plik or PLIK_LOKALNY
    try:
        return json.loads(p.read_text(encoding="utf-8")), None
    except (OSError, ValueError):
        return _pusty(), None


def _zapisz(data: dict, sha: str | None, opis: str, plik: Path | None) -> None:
    gh = None if plik else _gh()
    if gh:
        gh.zapisz_plik(PLIK_GITHUB, data, sha, opis)
        return
    p = plik or PLIK_LOKALNY
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def _zmien(fn, opis: str, plik: Path | None = None) -> dict:
    """fn(dane) zmienia dane w miejscu. Konflikt (ktoś zapisał w międzyczasie) -> wczytaj jeszcze raz (3 próby)."""
    from .github_dane import Konflikt
    for proba in range(3):
        data, sha = wczytaj(plik)
        data.setdefault("oferty", {})
        fn(data)
        try:
            _zapisz(data, sha, opis, plik)
            return data
        except Konflikt:
            if proba == 2:
                raise
    return data


def _teraz() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def dodaj(oid: int, osoba: str, tytul: str = "", cena: float | None = None, url: str = "",
          plik: Path | None = None) -> dict:
    """Dodaj ogłoszenie (już obserwowane – bez zmian, pierwszy dodający zostaje)."""
    def fn(d):
        d["oferty"].setdefault(str(int(oid)), {"dodal": osoba, "kiedy": _teraz(), "lapki": [],
                                               "tytul": tytul or "", "cena": cena, "url": url or ""})
    return _zmien(fn, "Obserwowane: dodano ogłoszenie", plik)


def usun(oid: int, osoba: str, plik: Path | None = None) -> dict:
    """Usunąć może tylko osoba, która dodała."""
    def fn(d):
        w = d["oferty"].get(str(int(oid)))
        if w and w.get("dodal") == osoba:
            d["oferty"].pop(str(int(oid)), None)
    return _zmien(fn, "Obserwowane: usunięto ogłoszenie", plik)


def lapka(oid: int, osoba: str, plik: Path | None = None, w_dol: bool = False) -> dict:
    """👍 / 👎 (w_dol=True) – przełącz łapkę osoby: ta sama drugi raz ją cofa, przeciwna zastępuje poprzednią
    (jedna osoba = najwyżej jedna łapka na ogłoszenie)."""
    def fn(d):
        w = d["oferty"].get(str(int(oid)))
        if not w:
            return
        ta, druga = ("lapki_dol", "lapki") if w_dol else ("lapki", "lapki_dol")
        lista, inna = w.setdefault(ta, []), w.setdefault(druga, [])
        if osoba in inna:
            inna.remove(osoba)
        if osoba in lista:
            lista.remove(osoba)
        else:
            lista.append(osoba)
    return _zmien(fn, "Obserwowane: łapka w dół" if w_dol else "Obserwowane: łapka", plik)
