"""Import downloads made by pobieranie/pobierz_olx.js into SQLite, then the whole pipeline:
changes vs. the previous update -> classification -> features/score -> stats -> Discord -> publish.

Usage (from the project folder):
    python -m src.importer                 # all not-yet-imported files from data/raw/
    python -m src.importer plik.json ...   # given files
    python -m src.importer --przelicz      # only re-run classification + features on the DB
The automatic hourly updates go through the same run_pipeline() via src/odbiornik.py.
"""
import argparse
import html
import json
import re
import sys
from pathlib import Path

from . import db, zmiany
from .classify import classify_all
from .extract import extract_all

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"

# An offer belongs to the profile of its OLX category (a GPU found by the "ssd" search stays a GPU).
CATEGORY_PROFILE = {2182: "dyski", 2184: "karty_graficzne", 2189: "procesory", 2187: "ram", 1197: "komputery"}
LAPTOP_CATEGORIES = {1199, 3100, 3101, 3102, 3103, 3104, 3105, 3106, 3107, 3108, 3109, 3110, 3111, 3112, 3113, 3114, 5447}


def param(ad: dict, key: str):
    """Value of an OLX API param: the label for selects, the dict for price."""
    for p in ad.get("params") or []:
        if p.get("key") == key:
            v = p.get("value")
            return v.get("label") if isinstance(v, dict) and key != "price" else v
    return None


def clean_text(s: str | None) -> str:
    s = re.sub(r"<br\s*/?>", "\n", s or "", flags=re.I)
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


def olx_delivery(ad: dict) -> int:
    """1 when the offer has "Kup z Przesyłką OLX" (checked on real data 04.11: 73% of disk offers)."""
    rock = (ad.get("delivery") or {}).get("rock") or {}
    return int(bool(rock.get("active")) and rock.get("mode") == "BuyWithDelivery")


def profile_for(ad: dict, dump_profile: str) -> str:
    cat = (ad.get("category") or {}).get("id")
    if cat in LAPTOP_CATEGORIES:
        return "laptopy"
    return CATEGORY_PROFILE.get(cat, dump_profile)


def to_offer(ad: dict, profile: str) -> dict:
    """OLX API ad (format of /api/v1/offers/) -> row for the offers table."""
    pr = param(ad, "price") or {}
    city = ((ad.get("location") or {}).get("city") or {}).get("name")
    return {
        "id": ad["id"],
        "profile": profile_for(ad, profile),
        "url": ad.get("url"),
        "title": (ad.get("title") or "").strip(),
        "description": clean_text(ad.get("description")),
        "price": pr.get("value"),
        "currency": pr.get("currency"),
        "city": city,
        "category_id": (ad.get("category") or {}).get("id"),
        "condition": param(ad, "state"),
        "olx_delivery": olx_delivery(ad),
        "region": (((ad.get("location") or {}).get("region")) or {}).get("name"),
        "seller_id": (ad.get("user") or {}).get("id"),
        "seller_name": ((ad.get("user") or {}).get("company_name") or (ad.get("user") or {}).get("name")),
        "is_business": int(bool(ad.get("business"))),
        "seller_since": (ad.get("user") or {}).get("created"),
        "created_at": ad.get("created_time"),
        "refreshed_at": ad.get("last_refresh_time") or ad.get("created_time"),
    }


def import_dump(conn, dump: dict, source: str) -> dict:
    """Import one download (dict) and record what changed. Returns a per-run summary."""
    profile = dump.get("profil") or "dyski"
    run_ts = dump.get("finishedAt") or db.now_iso()
    complete = bool(dump.get("complete"))
    before = zmiany.snapshot(conn, profile)
    db.start_run(conn, run_ts, profile, source)
    for ad in dump["ads"]:
        db.upsert_offer(conn, to_offer(ad, profile), ad, run_ts)
    db.backfill_offer_columns(conn)            # wiersze dodane przez starszą wersję bota
    db.finish_run(conn, run_ts, profile, complete)
    pokr = dump.get("pokrycie") or {}
    diag = _diag(dump)
    conn.execute("UPDATE scrape_runs SET pokrycie_od = ?, pokrycie_do = ?, wersja = ?, diag = ? WHERE started_at = ?",
                 (pokr.get("od"), pokr.get("do"), dump.get("wersja"), json.dumps(diag, ensure_ascii=False) if diag else None, run_ts))
    events = zmiany.record_events(conn, before, run_ts, profile, {ad["id"] for ad in dump["ads"]}, complete)
    conn.commit()
    return {"run_ts": run_ts, "profile": profile, "mode": dump.get("mode", "full"), "complete": complete,
            "source": source, "n_ads": len(dump["ads"]), "events": events, "pokrycie": pokr.get("do"),
            "wersja": dump.get("wersja"), "diag": diag}


def _diag(dump: dict) -> dict:
    """Pomiar skanu z paczki bota (v3.6+): od kiedy, ile stron, ile świeżych, czy doszedł do granicy."""
    if not dump.get("wersja"):
        return {}
    jobs = [{k: j.get(k) for k in ("name", "strony", "pobrane", "swieze", "granica") if j.get(k) is not None}
            for j in dump.get("jobs") or [] if isinstance(j, dict)]
    return {"since": dump.get("since"), "error": dump.get("error"), "requests": dump.get("requests"),
            "jobs": [j for j in jobs if len(j) > 1]}


def run_pipeline(conn, dumps: list[tuple[dict, str]], quiet: bool = False) -> list[dict]:
    """The whole update for downloads [(dump, source_name), ...]. Used by the CLI and the receiver."""
    say = (lambda *a: None) if quiet else print
    runs = []
    for dump, source in sorted(dumps, key=lambda d: d[0].get("finishedAt", "")):   # chronologicznie
        r = import_dump(conn, dump, source)
        # klasyfikacja i cechy po KAŻDYM pliku, żeby statystyki opisywały stan po tej aktualizacji
        classify_all(conn)
        extract_all(conn)
        r["stats"] = zmiany.record_stats(conn, r["run_ts"], r["profile"], r["complete"], r["events"])
        conn.commit()
        ev = r["events"]
        say(f"  {source}: {r['n_ads']} ogłoszeń, profil {r['profile']} ({'pełne' if r['complete'] else 'częściowe'}) – "
            f"nowe {ev.get('nowa', 0)}, zniknęło {ev.get('zniknela', 0)}, wróciło {ev.get('wrocila', 0)}, "
            f"taniej {ev.get('obnizka', 0)}, drożej {ev.get('podwyzka', 0)} · aktywnych {r['stats']['n_active']}")
        runs.append(r)
    if runs:
        from .powiadomienia import notify_runs
        notify_runs(conn, runs)              # publikuj.py (git push na hosting) usunięty 27.11 – strona działa na serwerze
    return runs


def main(argv=None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Import pobranych ogłoszeń OLX do bazy + klasyfikacja.")
    ap.add_argument("pliki", nargs="*", type=Path, help="pliki JSON (domyślnie nowe pliki z data/raw/)")
    ap.add_argument("--przelicz", action="store_true", help="tylko przelicz klasyfikację i cechy, bez importu")
    a = ap.parse_args(argv)

    conn = db.connect()
    if a.przelicz:
        classify_all(conn)
        extract_all(conn)
        conn.commit()
        dumps = []
    else:
        done = {r["source"] for r in conn.execute("SELECT source FROM scrape_runs")}
        files = a.pliki or sorted(p for p in RAW_DIR.glob("olx_*.json") if p.name not in done)
        dumps = [(json.loads(p.read_text(encoding="utf-8")), p.name) for p in files]
        if not dumps:
            print("Brak nowych plików w data/raw/ (wszystkie już zaimportowane).")
        else:
            print("Import:")
            run_pipeline(conn, dumps)

    total = conn.execute("SELECT COUNT(*) FROM offers WHERE active = 1").fetchone()[0]
    print(f"\nAktywne ogłoszenia w bazie: {total}")
    for profile, kind, n in conn.execute(
            """SELECT c.profile, c.kind, COUNT(*) FROM classification c JOIN offers o ON o.id = c.offer_id
               WHERE o.active = 1 GROUP BY 1, 2 ORDER BY 1, 3 DESC"""):
        print(f"  {profile:16} {kind:16} {n:6}")
    print("\nOpłacalność (progi z config.yaml):")
    for s, n in conn.execute("SELECT COALESCE(score, 'brak_zl_tb'), COUNT(*) FROM features f "
                             "JOIN offers o ON o.id = f.offer_id WHERE o.active = 1 GROUP BY 1"):
        print(f"  {s:12} {n:6}")


if __name__ == "__main__":
    main()
