"""☁️ Automat w chmurze (GitHub Actions, .github/workflows/chmura.yml): przetwarza paczki od skryptów całego zespołu.

Prywatne repo z danymi (GITHUB_REPO_DANE) ma „szuflady” (release):
  skrzynka  – paczki od skryptów Tampermonkey v3.0 (gzip JSON):
                dump_<profil>_<tryb>_<ms>_<x>.json.gz        szybka aktualizacja – gotowa paczka (meta + ads)
                                                             (Vinted / Allegro Lokalnie: dump_vinted_… / dump_allegro_lokalnie_…)
                skan_<scan_id>_cz<ms>_<x>.json.gz            kawałek pełnego skanu ({"ads": [...]})
                skan_<scan_id>_koniec.json.gz                koniec skanu ({"meta": {...}}) – dopiero wtedy składamy
  pelna     – olx_pelna.db.gz: pełna baza (430 MB / 65 MB gz) – źródło prawdy, tylko dla automatu
  baza      – olx_online.db.gz: odchudzona kopia dla strony (src/publikacja.py)
  + plik stan.json (zwykły plik w repo): kiedy ostatnia aktualizacja / pełny skan działu – czyta go skrypt, żeby kilka
    osób nie robiło pełnych skanów naraz.
Przebieg: pusta skrzynka -> koniec (kilkanaście sekund). Inaczej: pobierz pełną bazę -> zaimportuj paczki po kolei (ten sam
importer co odbiornik) -> wyślij pełną bazę, kopię dla strony, stan.json -> usuń przetworzone paczki.
Kawałki skanu bez „koniec” czekają (skan trwa); starsze niż 2 doby wchodzą jako NIEPEŁNY skan.
W logach (publiczne repo!) tylko liczby – żadnych tytułów, cen ani danych sprzedawców.

    python -m src.chmura                 # przetwórz skrzynkę (automat)
    python -m src.chmura --wyslij-baze   # jednorazowo: wyślij obecną lokalną bazę jako pełną (przeniesienie)
"""
from __future__ import annotations

import gzip
import json
import re
import shutil
import sqlite3
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

SKRZYNKA, PELNA, PELNA_ASSET = "skrzynka", "pelna", "olx_pelna.db.gz"
STAN = "stan.json"
STARY_SKAN_H = 48
ZRODLO_LOG = {"vinted": "Vinted ", "allegro_lokalnie": "Allegro Lokalnie "}     # przedrostek w logach automatu
RE_DUMP = re.compile(r"^dump_(?P<profil>[a-z_]+)_(?P<tryb>[a-z]+)_(?P<ms>\d+)_\w+\.json\.gz$")
RE_SKAN = re.compile(r"^skan_(?P<scan>[A-Za-z0-9_\-]+?)_(?P<cz>cz\d{13}_[a-z0-9]{1,8}|koniec)\.json\.gz$")


def log(*a) -> None:
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def _gz_json(path: Path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def _spakuj(src: Path, dst: Path) -> Path:
    with src.open("rb") as f, gzip.open(dst, "wb", compresslevel=6) as g:
        shutil.copyfileobj(f, g, 1 << 20)
    return dst


def plan(pliki: list[dict], now: datetime | None = None) -> tuple[list[dict], dict]:
    """Co przetworzyć: (gotowe paczki dump, {scan_id: {"koniec": asset|None, "czesci": [asset], "stary": bool}})."""
    now = now or datetime.now(timezone.utc)
    dumps, skany = [], {}
    for a in pliki:
        if RE_DUMP.match(a["name"]):
            dumps.append(a)
            continue
        m = RE_SKAN.match(a["name"])
        if not m:
            continue
        s = skany.setdefault(m["scan"], {"koniec": None, "czesci": [], "stary": False})
        if m["cz"] == "koniec":
            s["koniec"] = a
        else:
            s["czesci"].append(a)
    for s in skany.values():
        t = min((datetime.fromisoformat(a["updated_at"].replace("Z", "+00:00")) for a in s["czesci"]), default=now)
        s["stary"] = now - t > timedelta(hours=STARY_SKAN_H)
    return sorted(dumps, key=lambda a: int(RE_DUMP.match(a["name"])["ms"])), skany


def przetworz(praca: Path | None = None, now: datetime | None = None) -> dict:
    """Jeden przebieg automatu. -> podsumowanie (same liczby)."""
    from . import db, github_dane as gh, importer, publikacja
    t0 = time.time()
    pliki = gh.pliki(SKRZYNKA)
    dumps, skany = plan(pliki, now)
    gotowe = {k: s for k, s in skany.items() if s["koniec"] or s["stary"]}
    if not dumps and not gotowe:
        from . import oceny
        if any(a["name"] == oceny.ASSET for a in gh.pliki(oceny.TAG)):
            log(f"skrzynka: {len(pliki)} plików, nic gotowego do przetworzenia")
            return {"przetworzono": 0}
        log("brak pliku ocen dla wtyczki – robię go z pełnej bazy")      # pierwszy raz (v3.9) albo po usunięciu
    praca = Path(praca or tempfile.mkdtemp(prefix="radar_"))
    praca.mkdir(parents=True, exist_ok=True)
    baza = praca / "olx.db"
    pelna = next((a for a in gh.pliki(PELNA) if a["name"] == PELNA_ASSET), None)
    if pelna is None:
        raise SystemExit("Brak pełnej bazy w chmurze – najpierw: python -m src.chmura --wyslij-baze")
    log(f"pobieram pełną bazę ({pelna['size'] / 1e6:.0f} MB)")
    etap = lambda co: log(f"  ⏱ {co}: {time.time() - t0:.0f} s od startu")   # gdzie leci czas (plik ocen ma być jak najszybciej)
    gz = gh.pobierz_baze(pelna["id"], praca / PELNA_ASSET)
    etap("pobrana baza")
    with gzip.open(gz, "rb") as f, baza.open("wb") as g:
        shutil.copyfileobj(f, g, 1 << 20)
    gz.unlink()
    db.DB_PATH = baza
    importer.RAW_DIR = praca / "raw"

    paczki, zuzyte = [], []
    for a in dumps:
        p = gh.pobierz_baze(a["id"], praca / a["name"])
        paczki.append((_gz_json(p), a["name"]))
        zuzyte.append(a)
    for scan, s in gotowe.items():
        meta = _gz_json(gh.pobierz_baze(s["koniec"]["id"], praca / s["koniec"]["name"]))["meta"] if s["koniec"] else \
            {"profil": scan.rsplit("_", 1)[0], "mode": "full", "complete": False,
             "finishedAt": datetime.now(timezone.utc).isoformat(), "error": "skan przerwany (stare kawałki)"}
        ads: dict = {}
        for c in s["czesci"]:
            for ad in _gz_json(gh.pobierz_baze(c["id"], praca / c["name"])).get("ads") or []:
                prev = ads.get(ad.get("id"))
                if prev:
                    ad["_zrodla"] = sorted(set(prev.get("_zrodla") or []) | set(ad.get("_zrodla") or []))
                ads[ad.get("id")] = ad
        if ads:
            paczki.append(({**meta, "ads": list(ads.values()), "nAds": len(ads)}, f"skan_{scan}"))
        zuzyte += s["czesci"] + ([s["koniec"]] if s["koniec"] else [])

    etap("rozpakowana baza i paczki")
    conn = db.connect(baza)
    try:
        runs = importer.run_pipeline(conn, paczki, quiet=True) if paczki else []
    finally:
        conn.close()
    etap("import paczek")
    for r in runs:
        ev = r["events"]
        log(f"{ZRODLO_LOG.get(r.get('zrodlo'), '')}{r['profile']} ({'pełny' if r['complete'] else 'szybki'}): {r['n_ads']} ofert, +{ev.get('nowa', 0)} nowych, "
            f"-{ev.get('zniknela', 0)} zniknęło, {ev.get('obnizka', 0)} obniżek")
        d = r.get("diag") or {}
        if d:                                            # pomiar „Tylko nowe” (bot v3.6+)
            listy = "; ".join(f"{j.get('strony')} str./{j.get('swieze')} świeżych{'' if j.get('granica') else ' BEZ granicy'}"
                              for j in d.get("jobs") or [])
            log(f"  pomiar v{r.get('wersja')}: od {d.get('since') or '-'} · {listy or '-'} · pokrycie do {r.get('pokrycie') or 'BRAK'}"
                + (f" · błąd: {d['error']}" if d.get("error") else ""))

    # pełna baza -> szuflada „pelna”, kopia dla strony -> „baza”, stan.json
    c = sqlite3.connect(baza)
    c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    c.execute("PRAGMA journal_mode = DELETE")
    c.close()
    _oceny(baza, praca)                                # najpierw plik ocen – wtyczka na OLX czeka na niego (v3.12)
    etap("plik ocen dla wtyczki")
    gh.wyslij_do(PELNA, PELNA_ASSET, _spakuj(baza, praca / PELNA_ASSET))
    etap("wysłana pełna baza")
    k = publikacja.zrob(praca / "online", src=baza)
    gh.wyslij_baze(Path(k["plik"]))
    etap("baza strony")
    zapisz_stan(baza)
    for a in zuzyte:
        gh.usun(a["id"])
    out = {"przetworzono": len(zuzyte), "importow": len(runs), "s": round(time.time() - t0)}
    log(f"gotowe: {out}")
    return out


def _oceny(baza: Path, praca: Path) -> None:
    """Plik ocen dla wtyczki na OLX (src/oceny.py) – błąd nie zatrzymuje automatu (baza i stan i tak idą)."""
    try:
        from . import oceny
        k = oceny.wyslij(baza, praca)
        log(f"oceny dla wtyczki: {k['ofert']} ofert, {k['kb_gz']} KB")
    except Exception as e:                              # noqa: BLE001
        log(f"oceny dla wtyczki: błąd {e.__class__.__name__}: {e}")


ZAPAS_BEZ_POKRYCIA_H = 3      # dział bez żadnej paczki v3.6: stara data minus zapas (jednorazowo, przy przejściu)


def ostatnia_pokrycie(c: sqlite3.Connection) -> dict:
    """„Od kiedy” dla „Tylko nowe” całego zespołu: najnowsze POKRYCIE działu (bot v3.6 wysyła je tylko po udanym
    skanie: doszedł do granicy / pełny komplet; = START tamtego skanu). Działy bez paczki v3.6 (przejście z v3.5):
    stara data ostatniej paczki minus ZAPAS_BEZ_POKRYCIA_H – v3.5 przesuwało ją także po błędach, więc z zapasem."""
    cols = {r[1] for r in c.execute("PRAGMA table_info(scrape_runs)")}
    pokr = dict(c.execute("SELECT profile, MAX(pokrycie_do) FROM scrape_runs WHERE pokrycie_do IS NOT NULL "
                          "AND profile NOT LIKE '%:%' GROUP BY profile")) if "pokrycie_do" in cols else {}
    out = {}
    for p, ts in c.execute("SELECT profile, MAX(run_ts) FROM run_stats WHERE profile NOT LIKE '%:%' GROUP BY profile"):
        if pokr.get(p):
            continue
        try:
            t = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
            out[p] = (t - timedelta(hours=ZAPAS_BEZ_POKRYCIA_H)).isoformat(timespec="seconds")
        except ValueError:
            pass
    return {**out, **{p: v for p, v in pokr.items() if v}}


def stan(baza: Path) -> dict:
    c = sqlite3.connect(f"file:{baza}?mode=ro", uri=True)
    try:
        pelne = dict(c.execute("SELECT profile, MAX(started_at) FROM scrape_runs WHERE complete = 1 "
                               "AND profile NOT LIKE '%:%' GROUP BY profile"))
        ostatnia = ostatnia_pokrycie(c)
        # wtyczka Vinted: pełne skany zespołu i liczby ofert Vinted (osobno od OLX)
        pelne_vinted = {p.split(":", 1)[1]: t for p, t in c.execute(
            "SELECT profile, MAX(started_at) FROM scrape_runs WHERE complete = 1 AND profile LIKE 'vinted:%' GROUP BY profile")}
        bz_vinted = {p: {"aktywne": a, "nowe_24h": n} for p, a, n in c.execute(
            """SELECT profile, SUM(active), SUM(first_seen >= strftime('%Y-%m-%dT%H:%M:%S', 'now', '-1 day'))
               FROM offers WHERE zrodlo = 'vinted' GROUP BY profile""")}
        # wtyczka Allegro Lokalnie (v1.0, 10.12): to samo co Vinted – pełne skany zespołu i liczby ofert AL
        pelne_al = {p.split(":", 1)[1]: t for p, t in c.execute(
            "SELECT profile, MAX(started_at) FROM scrape_runs WHERE complete = 1 AND profile LIKE 'allegro_lokalnie:%' "
            "GROUP BY profile")}
        bz_al = {p: {"aktywne": a, "nowe_24h": n} for p, a, n in c.execute(
            """SELECT profile, SUM(active), SUM(first_seen >= strftime('%Y-%m-%dT%H:%M:%S', 'now', '-1 day'))
               FROM offers WHERE zrodlo = 'allegro_lokalnie' GROUP BY profile""")}
        bz = {p: {"aktywne": a, "nowe_24h": n} for p, a, n in c.execute(
            """SELECT profile, SUM(active), SUM(first_seen >= strftime('%Y-%m-%dT%H:%M:%S', 'now', '-1 day'))
               FROM offers WHERE zrodlo = 'olx' GROUP BY profile""")}
        # do kanałów stanu na Discordzie (src/discord_stan.py): okazje teraz i sprzedaże z doby
        extra = {}
        try:
            from . import okazje
            oo = okazje.lista(c, None, None)["oferty"]
            extra["okazje"] = {"kupuj": sum(o["poziom"] == "kupuj" for o in oo),
                               "negocjuj": sum(o["poziom"] == "negocjuj" for o in oo),
                               "najlepszy": max((o["zysk_ostrozny"] for o in oo if o["poziom"] == "kupuj"), default=None)}
        except Exception as e:                          # noqa: BLE001 – stan i tak się zapisze
            log(f"okazje do stanu: {e.__class__.__name__}")
        try:
            extra["sprzedane_24h"] = c.execute(
                """SELECT COUNT(*) FROM sprzedaze WHERE COALESCE(rodzaj, 'sprzedana') = 'sprzedana'
                   AND sold_at >= strftime('%Y-%m-%dT%H:%M:%S', 'now', '-1 day')""").fetchone()[0]
        except sqlite3.Error:
            pass
    finally:
        c.close()
    return {"zaktualizowano": datetime.now(timezone.utc).isoformat(timespec="seconds"), "pelne": pelne,
            "ostatnia": ostatnia, "baza": bz, "pelne_vinted": pelne_vinted, "baza_vinted": bz_vinted,
            "pelne_al": pelne_al, "baza_al": bz_al, **extra}


def zapisz_stan(baza: Path) -> None:
    from . import github_dane as gh
    _, sha = gh.czytaj_plik(STAN)
    try:
        gh.zapisz_plik(STAN, stan(baza), sha, "Automat: stan danych")
    except gh.Konflikt:
        _, sha = gh.czytaj_plik(STAN)
        gh.zapisz_plik(STAN, stan(baza), sha, "Automat: stan danych")


def wyslij_baze_lokalna() -> dict:
    """Przeniesienie: obecna baza z tego komputera -> szuflada „pelna” + kopia dla strony + stan.json."""
    from . import db, github_dane as gh, publikacja
    praca = Path(tempfile.mkdtemp(prefix="radar_"))
    kopia = praca / "olx.db"
    s = sqlite3.connect(f"file:{db.DB_PATH}?mode=ro", uri=True, timeout=60)
    d = sqlite3.connect(kopia)
    s.backup(d, pages=4096, sleep=0.05)
    s.close()
    d.execute("PRAGMA journal_mode = DELETE")
    d.execute("DELETE FROM check_queue") if d.execute(
        "SELECT 1 FROM sqlite_master WHERE name = 'check_queue'").fetchone() else None
    d.commit()
    d.execute("VACUUM")
    d.close()
    a = gh.wyslij_do(PELNA, PELNA_ASSET, _spakuj(kopia, praca / PELNA_ASSET))
    k = publikacja.zrob(praca / "online", src=kopia)
    gh.wyslij_baze(Path(k["plik"]))
    _oceny(kopia, praca)
    zapisz_stan(kopia)
    return {"pelna_mb": round(a["size"] / 1e6), "strona_mb": k["mb_gz"]}


def skrypt(token: str | None = None, plik: str = "OLX_BOT_chmura_szablon.js") -> str | None:
    """Gotowy skrypt Tampermonkey dla zespołu (z kluczem) – albo None, gdy chmura nie jest skonfigurowana.
    plik: szablon z deploy/ (bot OLX, VINTED_BOT_chmura_szablon.js albo ALLEGRO_LOKALNIE_BOT_chmura_szablon.js)."""
    import os
    repo = os.getenv("GITHUB_REPO_DANE", "").strip()
    kod = os.getenv("GITHUB_REPO_KOD", "").strip()
    token = (token or os.getenv("GITHUB_TOKEN_SKRYPT", "") or os.getenv("GITHUB_TOKEN", "")).strip()
    if not (repo and kod and token):
        return None
    deploy = Path(__file__).resolve().parent.parent / "deploy"
    s = (deploy / plik).read_text(encoding="utf-8")
    # wspólne menu wtyczek (bot OLX, Vinted i Allegro Lokalnie wyglądają identycznie): deploy/radar_menu.js w miejsce znacznika
    s = s.replace("/*__RADAR_MENU__*/", (deploy / "radar_menu.js").read_text(encoding="utf-8"))
    # nakładka Radaru na stronach OLX (v3.9): oceny ofert na liście i moduły na stronie ogłoszenia
    s = s.replace("/*__RADAR_NAKLADKA__*/", (deploy / "radar_nakladka.js").read_text(encoding="utf-8"))
    panel = os.getenv("RADAR_PANEL_URL", "").strip() or "https://radar-olx.streamlit.app"
    return (s.replace("__REPO_DANE__", repo).replace("__REPO_KOD__", kod).replace("__TOKEN__", token)
            .replace("__PANEL_URL__", panel))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    if "--wyslij-baze" in sys.argv:
        print(wyslij_baze_lokalna())
    else:
        przetworz()
        try:                                            # 📡 kanały stanu na Discordzie (co godzinę, także bez paczek)
            from . import discord_stan
            log(f"kanały stanu: zmieniono {discord_stan.odswiez(*discord_stan.z_chmury())}")
        except Exception as e:                          # noqa: BLE001 – Discord nie może zatrzymać automatu
            log(f"kanały stanu: {e.__class__.__name__}")
