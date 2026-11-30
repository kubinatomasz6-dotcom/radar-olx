"""🐞 Zgłoszenia problemów ze strony – zespół pisze do asystenta AI („tu jest źle …”), asystent zapisuje zgłoszenie
narzędziem zglos_problem (src/agent_czat.py), a my je później naprawiamy.

Zapis jak Obserwowane / Ekwipunek: plik `zgloszenia.json` w prywatnym repo z danymi (src/github_dane.py) – wspólny dla
strony online i panelu lokalnego; bez GitHuba – lokalny plik data/zgloszenia.json. Konflikt zapisu -> ponów (3×).

Format: {"wersja": 1, "zgloszenia": [{"id": int, "kiedy": ISO, "kto": str, "strona": str, "opis": str,
                                      "cytat": str (słowa użytkownika), "status": "nowe" | "naprawione" | "odrzucone"}]}
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

PLIK_GITHUB = "zgloszenia.json"
PLIK_LOKALNY = Path(__file__).resolve().parent.parent / "data" / "zgloszenia.json"


def _pusty() -> dict:
    return {"wersja": 1, "zgloszenia": []}


def _gh():
    from . import github_dane as gh
    return gh if gh.wlaczone() else None


def wczytaj(plik: Path | None = None) -> tuple[dict, str | None]:
    gh = None if plik else _gh()
    if gh:
        data, sha = gh.czytaj_plik(PLIK_GITHUB)
        return (data or _pusty()), sha
    try:
        return json.loads((plik or PLIK_LOKALNY).read_text(encoding="utf-8")), None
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


def dodaj(opis: str, kto: str = "", strona: str = "", cytat: str = "", plik: Path | None = None) -> dict:
    """Zapisz zgłoszenie. -> zapisane zgłoszenie (z numerem)."""
    from .github_dane import Konflikt
    opis = " ".join(str(opis or "").split())[:1500]
    if not opis:
        raise ValueError("puste zgłoszenie")
    for proba in range(3):
        data, sha = wczytaj(plik)
        lista = data.setdefault("zgloszenia", [])
        z = {"id": max((x.get("id", 0) for x in lista), default=0) + 1,
             "kiedy": datetime.now(timezone.utc).isoformat(timespec="seconds"), "kto": kto or "",
             "strona": " ".join(str(strona or "").split())[:200], "opis": opis,
             "cytat": " ".join(str(cytat or "").split())[:1500], "status": "nowe"}
        lista.append(z)
        try:
            _zapisz(data, sha, f"Zgłoszenie #{z['id']} z panelu", plik)
            return z
        except Konflikt:
            if proba == 2:
                raise
    return z


def otwarte(plik: Path | None = None) -> list[dict]:
    return [z for z in wczytaj(plik)[0].get("zgloszenia", []) if z.get("status", "nowe") == "nowe"]
