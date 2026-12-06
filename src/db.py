"""SQLite schema and writes. Mapping raw OLX JSON -> offer dict lives in importer.py."""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "olx.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS offers (
    id          INTEGER PRIMARY KEY,   -- OLX offer id
    profile     TEXT,                  -- download profile, e.g. "dyski"
    url         TEXT,
    title       TEXT,
    description TEXT,
    price       REAL,
    currency    TEXT,
    city        TEXT,
    category_id INTEGER,               -- OLX category (2182 = Dyski, ...)
    condition   TEXT,                  -- OLX "Stan": Nowe / Używane / Uszkodzone
    olx_delivery INTEGER,              -- 1 = "Kup z Przesyłką OLX" (delivery.rock.mode = BuyWithDelivery)
    region      TEXT,                  -- województwo
    seller_id   INTEGER,
    seller_name TEXT,
    is_business INTEGER,               -- 1 = firma, 0 = osoba prywatna
    seller_since TEXT,                 -- od kiedy sprzedawca jest na OLX
    created_at  TEXT,                  -- as reported by OLX: when the ad was first created
    refreshed_at TEXT,                 -- OLX last_refresh_time: the date OLX shows (added / refreshed / renewed)
    first_seen  TEXT NOT NULL,
    last_seen   TEXT NOT NULL,
    active      INTEGER NOT NULL DEFAULT 1,
    raw_json    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS price_history (
    offer_id INTEGER NOT NULL REFERENCES offers(id),
    seen_at  TEXT NOT NULL,
    price    REAL,
    PRIMARY KEY (offer_id, seen_at)
);

-- What an offer actually is (per profile). Recomputed on every classification run.
CREATE TABLE IF NOT EXISTS classification (
    offer_id   INTEGER PRIMARY KEY REFERENCES offers(id),
    profile    TEXT NOT NULL,
    kind       TEXT NOT NULL,     -- dyski: ssd / hdd / akcesorium / sprzet / zestaw / inne / do_sprawdzenia
    is_target  INTEGER NOT NULL,  -- 1 = the thing the profile is about (here: a disk)
    reason     TEXT,              -- short human-readable why
    flags      TEXT               -- JSON list, e.g. ["zewnetrzny", "uszkodzony", "kilka_sztuk"]
);

-- Disk features (extract.py + score.py). Derived data: recomputed on every run.
CREATE TABLE IF NOT EXISTS features (
    offer_id    INTEGER PRIMARY KEY REFERENCES offers(id),
    is_ssd      INTEGER,
    capacity_gb INTEGER,
    disk_type   TEXT,      -- nvme_gen5/4/3, nvme, m2_sata, sata_25, zewnetrzny_ssd, hdd_35, hdd_25, ...
    brand       TEXT,
    model       TEXT,
    health_pct  INTEGER,   -- from the text, or from a photo (CrystalDiskInfo / SMART) – photo wins
    hours       INTEGER,   -- power-on hours, same rule
    tbw         REAL,      -- data written [TB], from a photo (Claude)
    temperature_c INTEGER, -- from a photo (Claude)
    part_number TEXT,      -- from the label on a photo (Claude)
    photos_own  TEXT,      -- tak / nie / nie_wiadomo: real photos of this unit or catalog images (Claude)
    model_key   TEXT,      -- same product for the market price, e.g. "Samsung 990 Pro 1000GB", "RTX 3060 12GB"
    market_n    INTEGER,   -- how many comparable active offers
    market_median REAL,    -- MARKET VALUE of this item (src/wycena.py; was: median of the same model_key)
    vs_market_pct REAL,    -- TOTAL COST vs market value, in % (negative = cheaper) – src/wycena.py
    total_cost  REAL,      -- price + delivery / travel (src/wycena.py)
    target_price REAL,     -- price at which the offer becomes "dobra" (for negotiating)
    fair_conf   TEXT,      -- valuation confidence: wysoka / srednia / niska
    wycena      TEXT,      -- JSON: valuation levels, adjustments, liquidity, days on OLX, price drops
    extra       TEXT,      -- JSON with profile-specific features (VRAM, socket, DDR type, PC parts, ...)
    pln_per_tb  REAL,
    score       TEXT,      -- swietna / dobra / droga (vs. thresholds in config.yaml)
    flags       TEXT       -- JSON list
);

CREATE TABLE IF NOT EXISTS llm_analyses (
    offer_id   INTEGER NOT NULL REFERENCES offers(id),
    created_at TEXT NOT NULL,
    model      TEXT,
    text       TEXT,
    PRIMARY KEY (offer_id, created_at)
);

CREATE TABLE IF NOT EXISTS scrape_runs (
    started_at  TEXT PRIMARY KEY,
    finished_at TEXT,
    profile     TEXT,
    source      TEXT,      -- file the run was imported from
    complete    INTEGER,
    n_offers    INTEGER
);

-- Offers the user watches in the panel (star), with their own status and note.
CREATE TABLE IF NOT EXISTS watchlist (
    offer_id   INTEGER PRIMARY KEY REFERENCES offers(id),
    added_at   TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'obserwuję',   -- obserwuję / napisałem / czekam / kupione / odpuszczone
    note       TEXT,
    kto        TEXT,                                -- kto z zespołu prowadzi tę ofertę (panel: Obserwowane)
    price_when_added REAL
);

-- Offers skipped in the panel's one-by-one browser (🔥 Możliwie opłacalne): not shown there again.
CREATE TABLE IF NOT EXISTS skipped (
    offer_id   INTEGER PRIMARY KEY REFERENCES offers(id),
    skipped_at TEXT NOT NULL,
    price      REAL                 -- price when skipped: if it drops later, the offer comes back
);

-- Wstępna selekcja AI (ranking.py): jedno szybkie zapytanie o całą czołówkę rankingu, bez zdjęć.
CREATE TABLE IF NOT EXISTS ai_triage (
    offer_id   INTEGER NOT NULL REFERENCES offers(id),
    created_at TEXT NOT NULL,
    price      REAL,              -- decyzja dotyczy tej ceny
    decyzja    TEXT NOT NULL,     -- TAK (do pełnej analizy) / NIE
    powod      TEXT,
    model      TEXT,
    koszt_usd  REAL,              -- część kosztu zapytania przypadająca na ofertę
    PRIMARY KEY (offer_id, created_at)
);

-- Kosztorys AI na żądanie (panel: zaznaczone komputery): części z tytułu i opisu, bez zdjęć (llm.kosztorys).
CREATE TABLE IF NOT EXISTS ai_kosztorys (
    offer_id   INTEGER NOT NULL REFERENCES offers(id),
    created_at TEXT NOT NULL,
    price      REAL,              -- kosztorys liczony przy tej cenie
    data       TEXT NOT NULL,     -- JSON: kosztorys [{czesc, model, wartosc_zl}], pewnosc, uwagi
    model      TEXT,
    koszt_usd  REAL,              -- część kosztu zapytania przypadająca na ofertę
    PRIMARY KEY (offer_id, created_at)
);

-- ===== Ceny sprzedaży (src/wycena.py, panel 💰 Cennik): wartość = po ile części NAPRAWDĘ się sprzedają =====
-- Rejestr sprzedaży = WSZYSTKIE zniknięcia właściwych ofert (zrodlo olx_znikniecie; wraca na OLX -> wpis znika):
-- rodzaj "sprzedana" (zdjęte przed wygaśnięciem) albo "wygasla"; do_ceny = 1, gdy liczy się do ceny pozycji, inaczej
-- powod (uszkodzony, komplet, nierozpoznany model…). Ręcznie z panelu: nasza_sprzedaz / nasz_zakup / obserwacja.
-- Kolumny klucze / rodzaj / do_ceny / powod dokłada connect() (ALTER) w starszych bazach.
CREATE TABLE IF NOT EXISTS sprzedaze (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    klucz      TEXT NOT NULL,     -- pozycja cennika, np. "karty_graficzne|model|GTX 1050 Ti 4GB"
    profile    TEXT NOT NULL,
    nazwa      TEXT,              -- czytelna nazwa pozycji
    price      REAL NOT NULL,     -- zł
    sold_at    TEXT NOT NULL,
    zrodlo     TEXT NOT NULL,
    offer_id   INTEGER,
    stan       TEXT,
    dni_na_olx REAL,
    obnizki    INTEGER,
    url        TEXT,
    kto        TEXT,
    notatka    TEXT,
    pewna      INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS sprzedaze_oferta ON sprzedaze (zrodlo, offer_id) WHERE offer_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS sprzedaze_klucz ON sprzedaze (klucz, sold_at);

-- Cena ustalona przez zespół – ma pierwszeństwo przed wyliczoną.
CREATE TABLE IF NOT EXISTS cennik (
    klucz       TEXT PRIMARY KEY,
    profile     TEXT NOT NULL,
    nazwa       TEXT,
    cena_reczna REAL,             -- NULL = bez ustalonej ceny (liczona z danych)
    kto         TEXT,
    notatka     TEXT,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cennik_historia (
    klucz       TEXT NOT NULL,
    cena_reczna REAL,
    kto         TEXT,
    notatka     TEXT,
    changed_at  TEXT NOT NULL
);

-- Ręczne poprawki z panelu (⚙️ Administracja): wygrywają z regułami i zostają po każdym przeliczeniu.
-- decyzja: cel (to JEST właściwa oferta działu) / nie_cel (nie jest – kind mówi czym) / podejrzana (zostaje, ale poza ceną)
CREATE TABLE IF NOT EXISTS klasyfikacja_reczna (
    offer_id   INTEGER PRIMARY KEY,
    decyzja    TEXT NOT NULL,
    kind       TEXT,
    kto        TEXT,
    created_at TEXT NOT NULL
);
-- Oferty / sprzedaże, które NIE liczą się do ceny pozycji (np. odstająca sprzedaż) – flaga wykluczona_recznie w wycenie.
CREATE TABLE IF NOT EXISTS cena_wykluczone (
    offer_id   INTEGER PRIMARY KEY,
    kto        TEXT,
    powod      TEXT,
    created_at TEXT NOT NULL
);

-- Statystyki dzienne pozycji (src/staty.py, panel 📊 Statystyki, raport tygodniowy). Każde ogłoszenie liczone RAZ, przy
-- swojej najbardziej konkretnej pozycji (jak rejestr sprzedaży) – sumy po serii/grupie się zgadzają. Dzień = doba PL.
CREATE TABLE IF NOT EXISTS statystyki_dzienne (
    dzien         TEXT NOT NULL,
    klucz         TEXT NOT NULL,
    profile       TEXT NOT NULL,
    n_aktywnych   INTEGER,        -- ile ogłoszeń wisiało na koniec dnia
    n_nowych      INTEGER,        -- ile pojawiło się tego dnia (bez startowego importu)
    n_sprzedanych INTEGER,        -- ile sprzedało się tego dnia (rejestr: rodzaj sprzedana, wszystkie)
    n_obnizek     INTEGER,        -- ile obniżek ceny
    med_sprzedazy REAL,           -- mediana cen czystych sprzedaży tego dnia
    med_ofert     REAL,           -- mediana cen wystawienia (aktywne, bez uszkodzonych itp.)
    p25_ofert     REAL,
    PRIMARY KEY (dzien, klucz)
);
CREATE INDEX IF NOT EXISTS statystyki_profil ON statystyki_dzienne (profile, dzien);

-- Sprawozdania rynkowe (src/sprawozdanie.py, panel 📰): fakty liczy kod, tekst pisze AI – tylko fakty z danych,
-- bez hipotez i rekomendacji; liczby w tekście sprawdzane z faktami (status ok / odrzucone).
CREATE TABLE IF NOT EXISTS sprawozdania (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at  TEXT NOT NULL,
    profile     TEXT NOT NULL,
    okres_od    TEXT,
    okres_do    TEXT,
    fakty       TEXT NOT NULL,     -- JSON: dane wejściowe (do wykresów i kontroli)
    tekst       TEXT,              -- JSON: sekcje sprawozdania
    status      TEXT NOT NULL,     -- ok / odrzucone
    bledne      TEXT,              -- liczby z tekstu, których nie ma w faktach
    model       TEXT,
    koszt_usd   REAL
);

-- Czat 🤖 Filtracja Agenta (src/agent_czat.py): pytanie, odpowiedź, użyte narzędzia, koszt (do dziennego limitu AI).
CREATE TABLE IF NOT EXISTS agent_czat (
    id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, kto TEXT, pytanie TEXT NOT NULL,
    odpowiedz TEXT, narzedzia TEXT, model TEXT, tokeny_we INTEGER, tokeny_wy INTEGER, koszt_usd REAL);

-- Zdjęcie cennika po każdej wycenie (ostatnie w danym dniu): cena i z czego, liczby sprzedaży i ofert -> trend.
CREATE TABLE IF NOT EXISTS cennik_dzienny (
    dzien        TEXT NOT NULL,
    klucz        TEXT NOT NULL,
    profile      TEXT NOT NULL,
    poziom       TEXT,
    nazwa        TEXT,
    cena         REAL,            -- cena pozycji (ręczna > mediana sprzedaży > najtańsza ćwiartka ofert)
    zrodlo       TEXT,            -- reczna / sprzedaz / oferty
    n_sprzedazy  REAL,
    med_sprzedazy REAL,
    min_sprzedazy REAL,
    max_sprzedazy REAL,
    n_ofert      INTEGER,
    p25_ofert    REAL,
    med_ofert    REAL,
    PRIMARY KEY (dzien, klucz)
);

-- What changed in each update (zmiany.py). One row per offer per event.
CREATE TABLE IF NOT EXISTS offer_events (
    run_ts    TEXT NOT NULL,
    offer_id  INTEGER NOT NULL REFERENCES offers(id),
    event     TEXT NOT NULL,      -- nowa / zniknela / wrocila / obnizka / podwyzka
    old_price REAL,
    new_price REAL,
    PRIMARY KEY (run_ts, offer_id, event)
);

-- Totals after each update: how the market grows or shrinks over time.
CREATE TABLE IF NOT EXISTS run_stats (
    run_ts         TEXT PRIMARY KEY,
    profile        TEXT,
    complete       INTEGER,
    n_active       INTEGER,   -- all active offers of the profile
    n_new          INTEGER,
    n_removed      INTEGER,
    n_back         INTEGER,
    n_price_down   INTEGER,
    n_price_up     INTEGER,
    n_disks        INTEGER,   -- active offers that are disks
    n_ssd          INTEGER,
    n_hdd          INTEGER,
    n_swietna      INTEGER,
    median_ssd_tb  REAL,      -- median zł/TB, SSD, without damaged/suspicious/lots
    median_hdd_tb  REAL
);
"""

# Tests and a future server can point the bot at another database file.
import os as _os
if _os.getenv("OLX_DB"):
    DB_PATH = Path(_os.environ["OLX_DB"])


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path: Path | None = None) -> sqlite3.Connection:
    path = Path(path) if path else DB_PATH            # DB_PATH może nadpisać zmienna OLX_DB
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=60)        # analizy AI w tle i import mogą pisać jednocześnie
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    # WAL (27.11): czytający (panel) nie blokują piszącego (odbiornik) i odwrotnie – wcześniej panel potrafił
    # zablokować odbiornik na minuty. Ustawienie zapisuje się w pliku bazy; gdy baza zajęta – spróbuje następnym razem.
    try:
        if conn.execute("PRAGMA journal_mode").fetchone()[0].lower() != "wal":
            conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
    except sqlite3.OperationalError:
        pass
    # features is derived data: if its columns changed, just rebuild it.
    cols = {r[1] for r in conn.execute("PRAGMA table_info(features)")}
    if cols and "photos_own" not in cols:
        conn.execute("DROP TABLE features")          # odbuduje ją: python -m src.importer --przelicz
    elif cols:                                        # nowe kolumny dokładamy bez kasowania
        for col, typ in (("model_key", "TEXT"), ("market_n", "INTEGER"), ("market_median", "REAL"),
                         ("vs_market_pct", "REAL"), ("extra", "TEXT"), ("total_cost", "REAL"),
                         ("target_price", "REAL"), ("fair_conf", "TEXT"), ("wycena", "TEXT")):
            if col not in cols:
                conn.execute(f"ALTER TABLE features ADD COLUMN {col} {typ}")
    conn.executescript(SCHEMA)
    from .aktualnosc import SCHEMA as CHECK_SCHEMA      # kolejka sprawdzania aktualności
    conn.executescript(CHECK_SCHEMA)
    from .ml import SCHEMA as ML_SCHEMA                  # oceny modelu "do serwisu?"
    conn.executescript(ML_SCHEMA)
    from .ustawienia import SCHEMA as UST_SCHEMA         # historia zmian ustawień z panelu
    conn.executescript(UST_SCHEMA)
    # watchlist.kto added 2026-11-05 (praca zespołowa w panelu)
    # Vinted (Etap 2, 06.12): skąd oferta – 'olx' (domyślnie) albo 'vinted'
    if "zrodlo" not in {r[1] for r in conn.execute("PRAGMA table_info(offers)")}:
        conn.execute("ALTER TABLE offers ADD COLUMN zrodlo TEXT NOT NULL DEFAULT 'olx'")
        conn.commit()
    # v3.6 bota: pokrycie „Tylko nowe” (do kiedy dział jest kompletny) + pomiar skanu
    rcols = {r[1] for r in conn.execute("PRAGMA table_info(scrape_runs)")}
    for col in ("pokrycie_od", "pokrycie_do", "wersja", "diag"):
        if col not in rcols:
            conn.execute(f"ALTER TABLE scrape_runs ADD COLUMN {col} TEXT")
    if "kto" not in {r[1] for r in conn.execute("PRAGMA table_info(watchlist)")}:
        conn.execute("ALTER TABLE watchlist ADD COLUMN kto TEXT")
        conn.commit()
    # sprzedaze (05.11): klucze = wszystkie pozycje cennika (";a;b;"); rodzaj / do_ceny / powod = rejestr WSZYSTKICH
    # zniknięć, a do ceny tylko czyste sprzedaże
    have = {r[1] for r in conn.execute("PRAGMA table_info(sprzedaze)")}
    for col, typ in (("klucze", "TEXT"), ("rodzaj", "TEXT"), ("do_ceny", "INTEGER"), ("powod", "TEXT")):
        if col not in have:
            conn.execute(f"ALTER TABLE sprzedaze ADD COLUMN {col} {typ}")
            conn.commit()
    # offers.olx_delivery added 2026-11-04: add the column and fill it from the stored raw JSON.
    ocols = {r[1] for r in conn.execute("PRAGMA table_info(offers)")}
    if "olx_delivery" not in ocols:
        conn.execute("ALTER TABLE offers ADD COLUMN olx_delivery INTEGER")
        conn.execute(f"UPDATE offers SET olx_delivery = {DELIVERY_SQL}")
        conn.commit()
    # offers.region / seller_* added 2026-11-04
    added = False
    for col, typ in (("region", "TEXT"), ("seller_id", "INTEGER"), ("seller_name", "TEXT"),
                     ("is_business", "INTEGER"), ("seller_since", "TEXT")):
        if col not in ocols:
            conn.execute(f"ALTER TABLE offers ADD COLUMN {col} {typ}")
            added = True
    if added:
        backfill_offer_columns(conn)
        conn.commit()
    if "refreshed_at" not in ocols:
        conn.execute("ALTER TABLE offers ADD COLUMN refreshed_at TEXT")
        conn.execute("UPDATE offers SET refreshed_at = json_extract(raw_json, '$.last_refresh_time')")
        conn.commit()
    return conn


# Same rule as importer.olx_delivery(), in SQL, for backfilling old rows.
DELIVERY_SQL = ("(json_extract(raw_json, '$.delivery.rock.active') = 1 AND "
                "json_extract(raw_json, '$.delivery.rock.mode') = 'BuyWithDelivery')")


def backfill_offer_columns(conn: sqlite3.Connection) -> None:
    """Fill region/seller columns from the stored raw OLX JSON (rows imported by older code)."""
    conn.execute(
        """UPDATE offers SET
             region = json_extract(raw_json, '$.location.region.name'),
             seller_id = json_extract(raw_json, '$.user.id'),
             seller_name = COALESCE(NULLIF(json_extract(raw_json, '$.user.company_name'), ''),
                                    json_extract(raw_json, '$.user.name')),
             is_business = CASE WHEN json_extract(raw_json, '$.business') THEN 1 ELSE 0 END,
             seller_since = json_extract(raw_json, '$.user.created')
           WHERE region IS NULL AND seller_id IS NULL AND zrodlo = 'olx'""")


def upsert_offer(conn: sqlite3.Connection, offer: dict, raw: dict, run_ts: str) -> None:
    """Insert or refresh one offer; log a price_history row when the price changed."""
    prev = conn.execute("SELECT price FROM offers WHERE id = ?", (offer["id"],)).fetchone()
    conn.execute(
        """
        INSERT INTO offers (id, profile, url, title, description, price, currency, city,
                            category_id, condition, olx_delivery, region, seller_id, seller_name, is_business,
                            seller_since, created_at, refreshed_at, first_seen, last_seen, active, raw_json, zrodlo)
        VALUES (:id, :profile, :url, :title, :description, :price, :currency, :city,
                :category_id, :condition, :olx_delivery, :region, :seller_id, :seller_name, :is_business,
                :seller_since, :created_at, :refreshed_at, :run_ts, :run_ts, 1, :raw_json, :zrodlo)
        ON CONFLICT(id) DO UPDATE SET
            profile = excluded.profile, url = excluded.url, title = excluded.title,
            description = excluded.description, price = excluded.price,
            currency = excluded.currency, city = excluded.city,
            category_id = excluded.category_id, condition = excluded.condition,
            olx_delivery = excluded.olx_delivery, region = excluded.region, seller_id = excluded.seller_id,
            seller_name = excluded.seller_name, is_business = excluded.is_business,
            seller_since = excluded.seller_since, created_at = excluded.created_at,
            refreshed_at = excluded.refreshed_at,
            last_seen = MAX(offers.last_seen, excluded.last_seen), active = 1,
            raw_json = excluded.raw_json
        """,
        {"zrodlo": "olx", **offer, "run_ts": run_ts, "raw_json": json.dumps(raw, ensure_ascii=False)},
    )
    if prev is None or prev["price"] != offer["price"]:
        conn.execute(
            "INSERT OR REPLACE INTO price_history (offer_id, seen_at, price) VALUES (?, ?, ?)",
            (offer["id"], run_ts, offer["price"]),
        )


def start_run(conn: sqlite3.Connection, run_ts: str, profile: str, source: str) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO scrape_runs (started_at, profile, source) VALUES (?, ?, ?)",
        (run_ts, profile, source),
    )


def finish_run(conn: sqlite3.Connection, run_ts: str, profile: str, complete: bool, zrodlo: str = "olx") -> None:
    """Record the run. Only a complete download may mark this profile's unseen offers inactive – only offers of the
    same source (a full OLX scan must not switch off Vinted offers)."""
    if complete:
        conn.execute(
            "UPDATE offers SET active = 0 WHERE profile = ? AND zrodlo = ? AND last_seen < ?", (profile, zrodlo, run_ts)
        )
    n = conn.execute(
        "SELECT COUNT(*) FROM offers WHERE profile = ? AND zrodlo = ? AND last_seen = ?", (profile, zrodlo, run_ts)
    ).fetchone()[0]
    conn.execute(
        "UPDATE scrape_runs SET finished_at = ?, complete = ?, n_offers = ? WHERE started_at = ?",
        (now_iso(), int(complete), n, run_ts),
    )
    conn.commit()
