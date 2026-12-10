"""Import downloads made by pobieranie/pobierz_olx.js into SQLite, then the whole pipeline:
changes vs. the previous update -> classification -> features/score -> stats -> Discord -> publish.

Usage (from the project folder):
    python -m src.importer                 # all not-yet-imported files from data/raw/
    python -m src.importer plik.json ...   # given files
    python -m src.importer --przelicz      # only re-run classification + features on the DB
The automatic hourly updates go through the same run_pipeline() via src/odbiornik.py.
"""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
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
CATEGORY_PROFILE = {2182: "dyski", 2184: "karty_graficzne", 2189: "procesory", 2187: "ram", 1197: "komputery", 2188: "plyty_glowne"}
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


# ---------------------------------------------------------------------------------------------------------- Vinted
# Wtyczka Vinted (deploy/VINTED_BOT_chmura_szablon.js) wysyła ofertę z listy katalogu (api.vinted.pl/svc-catalogue/items)
# + „szczegoly” ze strony ogłoszenia: opis, „Dodane …” (przeliczone przez wtyczkę na datę), wysyłka, rezerwacja.
# Rozpoznanie: docs/vinted_rekon.md.
VINTED_STAN = {"nowy z metką": "Nowe", "nowy bez metki": "Nowe", "nowy": "Nowe", "bardzo dobry": "Używane",
               "dobry": "Używane", "zadowalający": "Używane", "uszkodzony": "Uszkodzone"}
VINTED_WYGASA_DNI = 14         # bez pełnego skanu Vinted: oferta niewidziana tyle dni -> nieaktywna


def _kwota(x) -> float | None:
    try:
        return float((x or {}).get("amount"))
    except (TypeError, ValueError):
        return None


def to_offer_vinted(item: dict, profile: str, run_ts: str, pelny: bool = False) -> dict:
    """Oferta Vinted (lista katalogu + szczegoly) -> wiersz tabeli offers (te same kolumny co OLX).
    pelny: oferta z pełnego skanu bez wejścia w ogłoszenie – data dodania nieznana (NIE „teraz”: to mogą być
    tysiące starych ofert z pierwszego pełnego skanu)."""
    sz = item.get("szczegoly") or {}
    box = item.get("item_box") or {}
    user = item.get("user") or {}
    url = item.get("url") or ""
    if url.startswith("/"):
        url = "https://www.vinted.pl" + url
    stan = (box.get("second_line") or "").strip()
    dodane = sz.get("dodane") or (None if pelny else run_ts)
    return {
        "id": int(item["id"]),
        "profile": profile,
        "url": url,
        "title": (item.get("title") or "").strip(),
        "description": (sz.get("opis") or "").strip(),
        "price": _kwota(item.get("price")),
        "currency": (item.get("price") or {}).get("currency_code") or "PLN",
        "city": None,
        "category_id": int(item["catalog_id"]) if str(item.get("catalog_id") or "").isdigit() else None,
        "condition": VINTED_STAN.get(stan.lower(), stan or None),
        "olx_delivery": 1,                      # Vinted = zawsze wysyłka z ochroną kupującego
        "region": None,
        "seller_id": user.get("id"),
        "seller_name": user.get("login"),
        "is_business": int(bool(user.get("business"))),
        "seller_since": None,
        "created_at": dodane,
        "refreshed_at": dodane,
        "zrodlo": "vinted",
    }


# ------------------------------------------------------------------------------------------------- Allegro Lokalnie
# Wtyczka deploy/ALLEGRO_LOKALNIE_BOT_chmura_szablon.js czyta strony listy kategorii allegrolokalnie.pl (HTML z serwera,
# 56–60 kart na stronę, tylko zrodlo=lokalnie) i wysyła karty: uuid, slug, tytuł, cena, typ (kup_teraz / licytacja /
# ogloszenie), stan (z ld+json strony: nowy / uzywany / uszkodzony), miasto, osoba prywatna / firma, parametry karty.
# Opisu nie ma (v1.0 nie wchodzi w ogłoszenia) – klasyfikacja z samego tytułu. Parametrów Allegro („Seria”, „Model”)
# NIE używamy do klucza (bywają błędne) – leżą tylko w raw_json.
AL = "allegro_lokalnie"
AL_URL = "https://allegrolokalnie.pl"
# id w naszej bazie: OLX ma id do ~1,2 mld, Vinted ~11 mld, numeryczne id Allegro (gdy jest) ~1–20 mld – kolizje
# kluczy głównych realne, więc AL ma osobną przestrzeń: 9 bln + numeryczne id Allegro (< 100 mld). Na liście Lokalnie
# numerycznego id NIE ma (data-experiment-analytics: offer_id = null), więc w praktyce id = stabilny hash UUID oferty
# (lokalnie_offer_id; bez UUID – sluga) w zakresie od 9,1 bln. Wszystko < 2^53, więc bezpieczne w JS (nakładka).
AL_ID_BAZA = 9_000_000_000_000
AL_NUM_MAX = 100_000_000_000
AL_HASH_BAZA = AL_ID_BAZA + AL_NUM_MAX
AL_HASH_ZAKRES = 900_000_000_000_000
AL_KATEGORIA_PROFIL = {260019: "karty_graficzne", 257226: "ram", 257222: "procesory", 4228: "plyty_glowne",
                       257335: "dyski", 486: "komputery"}
# odpowiednik kategorii na OLX – klasyfikatory działów mają reguły zależne od kategorii OLX (np. płyty 2188)
AL_KATEGORIA_OLX = {260019: 2184, 257226: 2187, 257222: 2189, 4228: 2188, 257335: 2182, 486: 1197}
AL_DYSK = {257335: "ssd"}                 # jak parametr OLX disktype_components_and_parts (classify.py bez zmian)
AL_STAN = {"nowy": "Nowe", "uzywany": "Używane", "uszkodzony": "Uszkodzone"}
AL_WYGASA_DNI = 14             # bez pełnego skanu AL: oferta niewidziana tyle dni -> nieaktywna (jak Vinted)
OBCE = {"vinted": VINTED_WYGASA_DNI, AL: AL_WYGASA_DNI}     # źródła inne niż OLX -> dni do wygaśnięcia


def al_id(ad: dict) -> int:
    """Id oferty Allegro Lokalnie w naszej bazie (patrz AL_ID_BAZA)."""
    num = str(ad.get("allegro_id") or "")
    if num.isdigit() and 0 < int(num) < AL_NUM_MAX:
        return AL_ID_BAZA + int(num)
    klucz = str(ad.get("uuid") or ad.get("slug") or "").strip().lower()
    if not klucz:
        raise ValueError("oferta Allegro Lokalnie bez uuid i sluga")
    return AL_HASH_BAZA + int(hashlib.sha1(klucz.encode("utf-8")).hexdigest()[:16], 16) % AL_HASH_ZAKRES


def _al_kat(ad: dict) -> int | None:
    k = str(ad.get("kategoria") or "")
    return int(k) if k.isdigit() else None


def al_raw(ad: dict) -> dict:
    """Surowy JSON oferty AL do bazy: karta z wtyczki + to, czego potrzebuje klasyfikacja (kategoria OLX, typ dysku)."""
    kat = _al_kat(ad)
    raw = {**ad, "zrodlo": AL}
    if kat in AL_KATEGORIA_OLX:
        raw["kategoria_olx"] = AL_KATEGORIA_OLX[kat]
    if kat in AL_DYSK:
        raw["params"] = [{"key": "disktype_components_and_parts", "value": AL_DYSK[kat]}]
    return raw


def to_offer_allegro_lokalnie(ad: dict, profile: str, run_ts: str, pelny: bool = False) -> dict:
    """Karta z listy Allegro Lokalnie -> wiersz tabeli offers. Data dodania: na liście jej nie ma – „teraz” tylko dla
    ofert, które wtyczka uznała za nowe w „Tylko nowe” (lista od najnowszych); inaczej NULL."""
    kat = _al_kat(ad)
    url = ad.get("url") or (f"/oferta/{ad['slug']}" if ad.get("slug") else "")
    if url.startswith("/"):
        url = AL_URL + url
    url = url.split("?")[0]
    miasto = (ad.get("miasto") or "").strip()
    dodane = run_ts if (ad.get("nowa") and not pelny) else None
    try:
        cena = float(ad["cena"]) if ad.get("cena") is not None else None
    except (TypeError, ValueError):
        cena = None
    return {
        "id": al_id(ad),
        "profile": AL_KATEGORIA_PROFIL.get(kat, profile),
        "url": url,
        "title": (ad.get("tytul") or "").strip(),
        "description": "",
        "price": cena,
        "currency": "PLN",
        "city": miasto.split(",")[0].strip() or None,
        "category_id": kat,
        "condition": AL_STAN.get(str(ad.get("stan") or "").lower()),
        "olx_delivery": int(bool(ad.get("smart") or ad.get("darmowa_dostawa"))),
        "region": None,
        "seller_id": None,                      # lista nie pokazuje sprzedawcy (tylko osoba prywatna / firma)
        "seller_name": None,
        "is_business": int(bool(ad.get("firma"))),
        "seller_since": None,
        "created_at": dodane,
        "refreshed_at": dodane,
        "zrodlo": AL,
    }


def _unikalny_ts(conn, run_ts: str, klucz: str) -> str:
    """Synchronizacja kategorii z wtyczki wysyła paczkę na dział z TYM SAMYM finishedAt. Przebieg (scrape_runs,
    run_stats) jest kluczowany czasem, więc kolejne działy nadpisywały poprzednie: w statystykach zostawał tylko
    ostatni dział, a reszta wyglądała na nieaktualizowaną. Ten sam czas dla innego działu -> +1 ms."""
    while True:
        r = conn.execute("SELECT profile FROM scrape_runs WHERE started_at = ?", (run_ts,)).fetchone()
        if not r or r[0] == klucz:
            return run_ts
        t = datetime.fromisoformat(run_ts.replace("Z", "+00:00")) + timedelta(milliseconds=1)
        run_ts = t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


KONTROLA_DOL_MIN = 10          # kontrola zniknięć: zapas przy dolnej granicy okna (mediana dat ostatniej strony)…
KONTROLA_GORA_MIN = 5          # …i przy górnej (oferty odświeżone w chwili startu skanu mogą być w ruchu)
KONTROLA_MAX_UDZIAL = 0.2      # bezpiecznik: brak więcej niż 20% ofert okna (i ponad 30 sztuk) = coś nie tak z listą, nic nie usuwamy
KONTROLA_KANDYDAT_H = 48       # kandydat bez drugiego potwierdzenia przez tyle godzin – zapominamy
PORZUCONE_DNI = 7              # oferta OLX niewidziana tyle dni (dział nieskanowany, np. laptopy) -> nieaktywna, bez zdarzenia

KONTROLA_SCHEMA = """
CREATE TABLE IF NOT EXISTS znikniecia_kandydaci (
    offer_id   INTEGER PRIMARY KEY,
    run_ts     TEXT NOT NULL,      -- kontrola, w której oferty zabrakło pierwszy raz
    profile    TEXT
);
-- oferty widziane jako wyróżnione (promotion.top_ad): OLX pokazuje je rotacyjnie, nie na swoim miejscu w kolejności –
-- kontrola zniknięć ich nie rusza (zniknięcie ustali pełny skan)
CREATE TABLE IF NOT EXISTS wyroznione (
    offer_id   INTEGER PRIMARY KEY,
    seen_at    TEXT NOT NULL
);
"""


def _wersja(w) -> tuple:
    try:
        return tuple(int(x) for x in str(w).split("."))
    except ValueError:
        return ()


def zapisz_wyroznione(conn, dump: dict, run_ts: str) -> None:
    conn.executescript(KONTROLA_SCHEMA)
    ids = {int(ad["id"]) for ad in dump.get("ads") or [] if ((ad.get("promotion") or {}).get("top_ad"))}
    ids |= {int(i) for i in ((dump.get("kontrola") or {}).get("promo") or [])}
    conn.executemany("INSERT OR REPLACE INTO wyroznione (offer_id, seen_at) VALUES (?, ?)", [(i, run_ts) for i in ids])


def _czas(t) -> datetime | None:
    if not t:
        return None
    try:
        d = datetime.fromisoformat(str(t).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def kontrola_znikniec(conn, profile: str, run_ts: str, kontrola: dict, widziane: set[int]) -> dict:
    """v3.30: „Tylko nowe” przejrzało listę działu od najnowszych do kontrola["od"] (albo do końca listy) i podało id
    wszystkich ofert z tych stron. Aktywna oferta działu odświeżona w tym oknie, której na liście nie było, zniknęła
    z OLX (sprzedana/usunięta) – ale dopiero za DRUGIM razem z rzędu (przestawki w kolejności OLX w trakcie skanu
    mogą zgubić pojedynczą ofertę). Zwraca {"kandydaci", "usuniete", "pominieto"}."""
    conn.executescript(KONTROLA_SCHEMA)
    # dopiero gdy dział ma pełny skan z v3.30+ (zna wszystkie wyróżnione) – inaczej wyróżnione wyglądałyby na zniknięte
    if not any(_wersja(w) >= (3, 30) for (w,) in conn.execute(
            "SELECT wersja FROM scrape_runs WHERE profile = ? AND complete = 1", (profile,))):
        return {"kandydaci": 0, "usuniete": 0, "pominieto": "czeka na pełny skan v3.30"}
    ids = {int(i) for i in kontrola.get("ids") or []} | widziane
    do = _czas(kontrola.get("do"))
    od = None if kontrola.get("pelna_lista") else _czas(kontrola.get("od"))
    if do is None or (od is None and not kontrola.get("pelna_lista")):
        return {"kandydaci": 0, "usuniete": 0, "pominieto": "brak okna"}
    gora = do - timedelta(minutes=KONTROLA_GORA_MIN)
    dol = od + timedelta(minutes=KONTROLA_DOL_MIN) if od else None
    w_oknie, brak = 0, []
    for oid, price, ref, cre in conn.execute(
            "SELECT id, price, refreshed_at, created_at FROM offers WHERE zrodlo = 'olx' AND profile = ? AND active = 1 "
            "AND id NOT IN (SELECT offer_id FROM wyroznione)", (profile,)):
        t = max([x for x in (_czas(ref), _czas(cre)) if x], default=None)
        if t is None or t > gora or (dol and t < dol):
            continue
        w_oknie += 1
        if oid not in ids:
            brak.append((oid, price))
    # widziane / wyłączone gdzie indziej przestają być kandydatami
    conn.execute("DELETE FROM znikniecia_kandydaci WHERE offer_id IN (SELECT id FROM offers WHERE active = 0)")
    for chunk in range(0, len(ids), 500):
        part = list(ids)[chunk:chunk + 500]
        conn.execute(f"DELETE FROM znikniecia_kandydaci WHERE offer_id IN ({','.join('?' * len(part))})", part)
    stare = (do - timedelta(hours=KONTROLA_KANDYDAT_H)).isoformat()
    conn.execute("DELETE FROM znikniecia_kandydaci WHERE run_ts < ?", (stare,))
    if len(brak) > 30 and len(brak) > KONTROLA_MAX_UDZIAL * w_oknie:
        return {"kandydaci": 0, "usuniete": 0, "pominieto": f"bezpiecznik: brak {len(brak)} z {w_oknie}"}
    byli = {r[0]: r[1] for r in conn.execute("SELECT offer_id, run_ts FROM znikniecia_kandydaci WHERE profile = ?", (profile,))}
    usun = [(oid, price) for oid, price in brak if oid in byli and byli[oid] < run_ts]
    nowi = [(oid, run_ts, profile) for oid, _ in brak if oid not in byli]
    conn.executemany("INSERT OR IGNORE INTO znikniecia_kandydaci (offer_id, run_ts, profile) VALUES (?, ?, ?)", nowi)
    if usun:
        conn.executemany("UPDATE offers SET active = 0 WHERE id = ?", [(o,) for o, _ in usun])
        conn.executemany("INSERT OR IGNORE INTO offer_events (run_ts, offer_id, event, old_price, new_price) "
                         "VALUES (?, ?, 'zniknela', ?, NULL)", [(run_ts, o, pr) for o, pr in usun])
        conn.executemany("DELETE FROM znikniecia_kandydaci WHERE offer_id = ?", [(o,) for o, _ in usun])
    return {"kandydaci": len(nowi), "usuniete": len(usun), "w_oknie": w_oknie}


def wylacz_porzucone(conn, teraz: datetime | None = None) -> int:
    """Oferty OLX niewidziane od PORZUCONE_DNI dni w dziale, którego nikt nie skanuje od tylu dni (np. laptopy z listopada)
    -> nieaktywne. Bez zdarzenia „zniknęła” (nie wiemy, kiedy zniknęły – nie fałszujemy rejestru sprzedaży)."""
    if teraz is None:            # liczone od najświeższej oferty, nie od zegara: bot wyłączony na tydzień nie czyści bazy
        teraz = _czas(conn.execute("SELECT MAX(last_seen) FROM offers WHERE zrodlo = 'olx'").fetchone()[0])
        if teraz is None:
            return 0
    granica = (teraz - timedelta(days=PORZUCONE_DNI)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    n = 0
    for (profil,) in conn.execute("SELECT DISTINCT profile FROM offers WHERE zrodlo = 'olx' AND active = 1").fetchall():
        ostatni = conn.execute("SELECT MAX(started_at) FROM scrape_runs WHERE profile = ?", (profil,)).fetchone()[0]
        if ostatni and ostatni >= granica:                  # dział dalej skanowany – zniknięcia ustala skan/kontrola
            continue
        n += conn.execute("UPDATE offers SET active = 0 WHERE zrodlo = 'olx' AND profile = ? AND active = 1 AND last_seen < ?",
                          (profil, granica)).rowcount
    conn.commit()
    return n


def import_dump(conn, dump: dict, source: str) -> dict:
    """Import one download (dict) and record what changed. Returns a per-run summary."""
    profile = dump.get("profil") or "dyski"
    zrodlo = dump.get("zrodlo") or "olx"
    run_ts = dump.get("finishedAt") or db.now_iso()
    complete = bool(dump.get("complete"))
    klucz = profile if zrodlo == "olx" else f"{zrodlo}:{profile}"          # przebiegi Vinted / AL osobno od OLX
    run_ts = _unikalny_ts(conn, run_ts, klucz)
    before = zmiany.snapshot(conn, profile, zrodlo)
    db.start_run(conn, run_ts, klucz, source)
    ids: set[int] = set()
    for ad in dump["ads"]:
        if zrodlo == "vinted":
            o = to_offer_vinted(ad, profile, run_ts, pelny=dump.get("mode") == "full")
            stary = conn.execute("SELECT description, created_at FROM offers WHERE id = ?", (o["id"],)).fetchone()
            if stary and not ad.get("szczegoly"):          # sama lista (bez wejścia w ogłoszenie) nie kasuje opisu
                o.update(description=stary[0], created_at=stary[1], refreshed_at=stary[1])
            db.upsert_offer(conn, o, ad, run_ts)
        elif zrodlo == AL:
            try:
                o = to_offer_allegro_lokalnie(ad, profile, run_ts, pelny=dump.get("mode") == "full")
            except ValueError:
                continue                                    # karta bez uuid i sluga – nie da się jej zidentyfikować
            stary = conn.execute("SELECT condition, created_at FROM offers WHERE id = ?", (o["id"],)).fetchone()
            if stary:                                       # znana oferta: data pierwszego zobaczenia i stan zostają
                o.update(created_at=stary[1], refreshed_at=stary[1], condition=o["condition"] or stary[0])
            db.upsert_offer(conn, o, al_raw(ad), run_ts)
        else:
            o = to_offer(ad, profile)
            db.upsert_offer(conn, o, ad, run_ts)
        ids.add(int(o["id"]))
    db.backfill_offer_columns(conn)            # wiersze dodane przez starszą wersję bota
    db.finish_run(conn, run_ts, profile, complete, zrodlo)
    if zrodlo in OBCE and not complete:        # Vinted / Allegro Lokalnie: bez pełnego skanu wygasa po N dniach
        granica = (datetime.fromisoformat(run_ts.replace("Z", "+00:00")) - timedelta(days=OBCE[zrodlo])).isoformat()
        conn.execute("UPDATE offers SET active = 0 WHERE zrodlo = ? AND profile = ? AND active = 1 AND last_seen < ?",
                     (zrodlo, profile, granica))
    conn.execute("UPDATE scrape_runs SET profile = ? WHERE started_at = ?", (klucz, run_ts))
    pokr = dump.get("pokrycie") or {}
    diag = _diag(dump)
    conn.execute("UPDATE scrape_runs SET pokrycie_od = ?, pokrycie_do = ?, wersja = ?, diag = ? WHERE started_at = ?",
                 (pokr.get("od"), pokr.get("do"), dump.get("wersja"), json.dumps(diag, ensure_ascii=False) if diag else None, run_ts))
    events = zmiany.record_events(conn, before, run_ts, profile, ids, complete, zrodlo)
    kontrola = None
    if zrodlo == "olx":
        zapisz_wyroznione(conn, dump, run_ts)
    if zrodlo == "olx" and not complete and isinstance(dump.get("kontrola"), dict):
        kontrola = kontrola_znikniec(conn, profile, run_ts, dump["kontrola"], {int(ad["id"]) for ad in dump["ads"]})
        events["zniknela"] += kontrola["usuniete"]
        diag = {**diag, "kontrola": kontrola}
        conn.execute("UPDATE scrape_runs SET diag = ? WHERE started_at = ?", (json.dumps(diag, ensure_ascii=False), run_ts))
    conn.commit()
    return {"run_ts": run_ts, "profile": profile, "zrodlo": zrodlo, "mode": dump.get("mode", "full"), "complete": complete,
            "source": source, "n_ads": len(dump["ads"]), "events": events, "pokrycie": pokr.get("do"),
            "wersja": dump.get("wersja"), "diag": diag, "kontrola": kontrola}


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
        runs.append(import_dump(conn, dump, source))
        conn.commit()
    if runs:
        wylacz_porzucone(conn)
        # klasyfikacja i cechy RAZ po wszystkich paczkach (06.12: wcześniej po każdej – ~45 s × liczba paczek,
        # a wtyczka na OLX czekała na oceny); import nie korzysta z klasyfikacji, statystyki liczone po niej
        classify_all(conn)
        extract_all(conn)
    for r in runs:
        r["stats"] = zmiany.record_stats(conn, r["run_ts"], r["profile"], r["complete"], r["events"], r["zrodlo"])
        conn.commit()
        source = r.get("source", "")
        ev = r["events"]
        say(f"  {source}: {r['n_ads']} ogłoszeń, profil {r['profile']} ({'pełne' if r['complete'] else 'częściowe'}) – "
            f"nowe {ev.get('nowa', 0)}, zniknęło {ev.get('zniknela', 0)}, wróciło {ev.get('wrocila', 0)}, "
            f"taniej {ev.get('obnizka', 0)}, drożej {ev.get('podwyzka', 0)} · aktywnych {r['stats']['n_active']}")
    if runs:
        from .powiadomienia import notify_runs
        # Vinted / Allegro Lokalnie na Discord – nie (powiadomienia = okazje z OLX)
        notify_runs(conn, [r for r in runs if r["zrodlo"] == "olx"])              # publikuj.py (git push na hosting) usunięty 27.11 – strona działa na serwerze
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
