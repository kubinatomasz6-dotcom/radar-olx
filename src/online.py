"""Strona online (Streamlit Community Cloud): skąd bierze dane.

app.py woła przygotuj() PRZED importem panelu, gdy jest zmienna RADAR_ONLINE=1 (Secrets w Streamlit Cloud):
  - baza bota: najnowsza odchudzona kopia z prywatnego repo GitHub (github_dane, release „baza”), rozpakowana do
    RADAR_ONLINE_DIR/olx.db jako TYLKO DO ODCZYTU – panel sam przechodzi w tryb podglądu (decyzje, ustawienia, czat
    zapisujący się w bazie działają tylko na komputerze z botem); co 2 min w tle sprawdza, czy jest nowsza kopia,
  - magazyn firmy: osobna, zapisywalna baza RADAR_ONLINE_DIR/magazyn.db synchronizowana z magazyn.json w repo.
"""
from __future__ import annotations

import gzip
import os
import shutil
import stat
import threading
import time
from pathlib import Path

CHECK_S = 120                  # co ile strona pyta GitHuba o nowszą kopię bazy (1 lekkie zapytanie)
STAN = {"sprawdzone": 0.0, "wersja": None, "blad": None, "pobieranie": False}
_LOCK = threading.Lock()


def katalog() -> Path:
    return Path(os.getenv("RADAR_ONLINE_DIR", "/tmp/radar"))


def wlaczone() -> bool:
    return os.getenv("RADAR_ONLINE", "").strip() == "1"


def baza() -> Path:
    return katalog() / "olx.db"


def magazyn_db() -> Path:
    return katalog() / "magazyn.db"


def _pobierz() -> None:
    from . import github_dane as gh
    if not _LOCK.acquire(blocking=False):
        return
    STAN["pobieranie"] = True
    try:
        STAN["sprawdzone"] = time.time()
        info = gh.baza_info()
        if not info:
            STAN["blad"] = "w repozytorium nie ma jeszcze kopii bazy – komputer z botem jej nie wysłał"
            return
        if info["updated_at"] == STAN["wersja"] and baza().exists():
            return
        d = katalog()
        gz = gh.pobierz_baze(info["id"], d / "olx.db.gz")
        tmp = d / "olx.db.nowa"
        with gzip.open(gz, "rb") as f, tmp.open("wb") as g:
            shutil.copyfileobj(f, g, 1 << 20)
        os.chmod(tmp, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)      # tylko do odczytu
        tmp.replace(baza())                                         # otwarte połączenia czytają starą do końca
        gz.unlink(missing_ok=True)
        STAN.update(wersja=info["updated_at"], blad=None)
    except Exception as e:                                          # noqa: BLE001 – strona działa na starej kopii
        STAN["blad"] = f"{e.__class__.__name__}: {e}"
    finally:
        STAN["pobieranie"] = False
        _LOCK.release()


def przygotuj() -> None:
    """Ustaw ścieżkę bazy, pobierz ją za pierwszym razem (czeka), potem odświeżaj w tle."""
    d = katalog()
    d.mkdir(parents=True, exist_ok=True)
    os.environ["OLX_DB"] = str(baza())
    if not baza().exists():
        _pobierz()
    elif time.time() - STAN["sprawdzone"] > CHECK_S and not STAN["pobieranie"]:
        threading.Thread(target=_pobierz, daemon=True).start()


def wiek_kopii_h() -> float | None:
    from datetime import datetime, timezone
    if not STAN["wersja"]:
        return None
    t = datetime.fromisoformat(STAN["wersja"].replace("Z", "+00:00"))
    return (datetime.now(timezone.utc) - t).total_seconds() / 3600
