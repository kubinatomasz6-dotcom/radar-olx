"""Kopia bazy dla strony online (Streamlit Community Cloud): spójna kopia + odchudzenie + gzip.

Strona w chmurze czyta tę kopię (tylko do odczytu). Odchudzenie: z pełnego JSON-a ogłoszenia z OLX (raw_json, ~55% bazy)
zostaje tylko to, czego używa panel: zdjęcia (do 10), położenie (map.lat/lon), koniec ważności i typ oferty Allegro
Lokalnie (cena AL w cenniku). Reszta tabel bez zmian.

    python -m src.publikacja            -> data/online/olx_online.db.gz (+ rozmiar)
"""
from __future__ import annotations

import gzip
import shutil
import sqlite3
import time
from pathlib import Path

from . import db

OUT = Path(db.DB_PATH).parent / "online"
SLIM_SQL = """
UPDATE offers SET raw_json = json_object(
    'photos', (SELECT json_group_array(json_object('link', json_extract(p.value, '$.link'),
                                                   'width', json_extract(p.value, '$.width'),
                                                   'height', json_extract(p.value, '$.height')))
               FROM json_each(offers.raw_json, '$.photos') AS p WHERE CAST(p.key AS INTEGER) < 10),
    'map', json_object('lat', json_extract(raw_json, '$.map.lat'), 'lon', json_extract(raw_json, '$.map.lon')),
    'valid_to_time', json_extract(raw_json, '$.valid_to_time'),
    'typ', json_extract(raw_json, '$.typ'),                                   -- Allegro Lokalnie: Kup teraz / licytacja (cennik AL)
    'photo', json_object('url', json_extract(raw_json, '$.photo.url')))      -- Vinted: jedno zdjęcie z listy
WHERE raw_json IS NOT NULL AND json_valid(raw_json)
"""
POMIN = ("check_queue", "check_log", "skipped", "watchlist")      # robocze tabele bota – na stronie zbędne


def zrob(dest: Path | None = None, src: Path | None = None) -> dict:
    """-> {"plik", "mb_bazy", "mb_gz", "s"}"""
    t = time.time()
    dest = Path(dest or OUT)
    dest.mkdir(parents=True, exist_ok=True)
    tmp = dest / "olx_online.db"
    tmp.unlink(missing_ok=True)
    s = sqlite3.connect(f"file:{Path(src or db.DB_PATH)}?mode=ro", uri=True, timeout=60)
    d = sqlite3.connect(tmp)
    try:
        s.backup(d, pages=4096, sleep=0.05)
    finally:
        s.close()
    d.execute("PRAGMA journal_mode = DELETE")
    d.execute(SLIM_SQL)
    for tname in POMIN:
        d.execute(f"DELETE FROM {tname}") if d.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tname,)).fetchone() else None
    d.commit()
    d.execute("VACUUM")
    d.close()
    gz = dest / "olx_online.db.gz"
    with tmp.open("rb") as f, gzip.open(gz, "wb", compresslevel=6) as g:
        shutil.copyfileobj(f, g, 1 << 20)
    return {"plik": str(gz), "mb_bazy": round(tmp.stat().st_size / 1e6, 1), "mb_gz": round(gz.stat().st_size / 1e6, 1),
            "s": round(time.time() - t, 1)}


CO_MIN = 30                                       # najczęściej co tyle minut (44 MB w górę na łącze domowe)
_STAN = {"ostatnio": 0.0, "trwa": False, "wynik": None, "blad": None}


def wyslij() -> dict:
    """Zrób kopię i wyślij do prywatnego repo (src/github_dane.py). -> {"mb_gz", "s", "updated_at"}."""
    from . import github_dane as gh
    if not gh.wlaczone():
        raise RuntimeError("brak GITHUB_TOKEN / GITHUB_REPO_DANE w .env")
    t = time.time()
    k = zrob()
    a = gh.wyslij_baze(Path(k["plik"]))
    return {"mb_gz": k["mb_gz"], "s": round(time.time() - t, 1), "updated_at": a["updated_at"]}


def wyslij_jesli_pora(now: float | None = None) -> bool:
    """Po imporcie (odbiornik): w tle, najwyżej co CO_MIN minut, tylko gdy GitHub skonfigurowany. Nie rzuca.
    W trybie chmury (GITHUB_REPO_KOD ustawione) NIC nie wysyła: kopię dla strony robi wtedy automat w chmurze
    z pełnej bazy w chmurze – lokalna (starsza) baza nadpisałaby świeże dane."""
    import os
    import threading

    from . import github_dane as gh
    now = now or time.time()
    if os.getenv("GITHUB_REPO_KOD", "").strip():
        return False
    if not gh.wlaczone() or _STAN["trwa"] or now - _STAN["ostatnio"] < CO_MIN * 60:
        return False
    _STAN.update(trwa=True, ostatnio=now)

    def run():
        try:
            _STAN.update(wynik=wyslij(), blad=None)
            print(f"[{time.strftime('%H:%M')}] strona online: wysłano kopię bazy ({_STAN['wynik']['mb_gz']} MB)")
        except Exception as e:                    # noqa: BLE001 – brak internetu itp.: spróbuje po następnym imporcie
            _STAN["blad"] = f"{e.__class__.__name__}: {e}"
            _STAN["ostatnio"] = now - CO_MIN * 60 + 300          # ponów za ~5 min
            from . import dziennik
            dziennik.blad("wysyłka kopii bazy na stronę online", e)
        finally:
            _STAN["trwa"] = False
    threading.Thread(target=run, daemon=True, name="publikacja").start()
    return True


if __name__ == "__main__":
    import sys
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    print(wyslij() if "--wyslij" in sys.argv else zrob())
