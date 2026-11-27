"""Sprawdzenie aktualności: czy wybrane ogłoszenia są jeszcze na OLX i w jakiej cenie.

Osobne od pobierania kategorii. Panel wrzuca oferty do kolejki (tabela check_queue: to, co widać na liście,
obserwowane...). Skrypt w przeglądarce (Tampermonkey) co minutę pyta odbiornik o kolejkę, sprawdza każde
ogłoszenie zapytaniem OLX o tę jedną ofertę (w tempie zwykłego użytkownika) i odsyła wyniki:
    active  -> oferta jest; aktualizujemy cenę (obniżka/podwyżka -> zdarzenie + historia ceny) i last_seen
    gone    -> ogłoszenia już nie ma (usunięte/sprzedane/wygasłe) -> active = 0 + zdarzenie "zniknela"
    unknown -> nie udało się sprawdzić (błąd sieci itp.) -> zostaje w kolejce do następnej próby
Obserwowane (⭐) trafiają do kolejki same, co watch_every_min minut (config.yaml -> aktualnosc).
"""
import collections
import json
import sqlite3
from datetime import timedelta

from . import db
from .score import load_config

SCHEMA = """
CREATE TABLE IF NOT EXISTS check_queue (
    offer_id     INTEGER PRIMARY KEY REFERENCES offers(id),
    requested_at TEXT NOT NULL,
    source       TEXT,               -- skąd: "panel: Możliwie opłacalne", "obserwowane (auto)"...
    tries        INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS check_log (
    run_ts   TEXT PRIMARY KEY,       -- koniec sprawdzenia
    source   TEXT,
    checked  INTEGER, active INTEGER, gone INTEGER, cheaper INTEGER, pricier INTEGER, unknown INTEGER
);
"""
MAX_TRIES = 3


def _cfg() -> dict:
    try:
        return load_config().get("aktualnosc") or {}
    except Exception:          # noqa: BLE001
        return {}


def ensure(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)


def enqueue(conn: sqlite3.Connection, ids, source: str) -> int:
    """Dodaj oferty do kolejki (aktywne w bazie). Zwraca, ile dodano."""
    ensure(conn)
    ids = [int(i) for i in ids]
    if not ids:
        return 0
    now = db.now_iso()
    before = conn.execute("SELECT COUNT(*) FROM check_queue").fetchone()[0]
    for chunk in range(0, len(ids), 500):
        part = ids[chunk:chunk + 500]
        conn.execute(f"""INSERT OR IGNORE INTO check_queue (offer_id, requested_at, source)
                         SELECT id, ?, ? FROM offers WHERE active = 1 AND id IN ({','.join('?' * len(part))})""",
                     (now, source, *part))
    conn.commit()
    return conn.execute("SELECT COUNT(*) FROM check_queue").fetchone()[0] - before


def enqueue_watched_if_due(conn: sqlite3.Connection) -> int:
    """Obserwowane co watch_every_min minut (domyślnie 60), gdy kolejka jest pusta."""
    ensure(conn)
    every = int(_cfg().get("watch_every_min", 60))
    if every <= 0 or conn.execute("SELECT COUNT(*) FROM check_queue").fetchone()[0]:
        return 0
    last = conn.execute("SELECT MAX(run_ts) FROM check_log WHERE source LIKE 'obserwowane%'").fetchone()[0]
    if last and (db.datetime.fromisoformat(db.now_iso()) - db.datetime.fromisoformat(last.replace("Z", "+00:00"))
                 ).total_seconds() < every * 60:
        return 0
    ids = [r[0] for r in conn.execute(
        "SELECT w.offer_id FROM watchlist w WHERE w.status NOT IN ('kupione', 'odpuszczone')")]
    return enqueue(conn, ids, "obserwowane (auto)") if ids else 0


OKAZJE_CO_MIN = 30          # okazje (src/okazje.py) sprawdzane co tyle minut (config aktualnosc.okazje_co_min)…
OKAZJE_MAX = 60             # …najwyżej tyle naraz (skrypt sprawdza ~2 s na ofertę, w tempie zwykłego użytkownika)
_OKAZJE_LAST: dict = {"at": None}


def wlaczone() -> bool:
    """Główny przełącznik sprawdzania pojedynczych ogłoszeń (config aktualnosc.sprawdzanie_pojedynczych).
    16.11 wyłączone: OLX odpowiada 403 – skrypt nie może pytać o pojedyncze oferty (nie obchodzimy blokady)."""
    return bool(_cfg().get("sprawdzanie_pojedynczych", False))


def enqueue_okazje_if_due(conn: sqlite3.Connection, now=None) -> int:
    """Okazje znikają z OLX w godzinę-dwie, a pełny skan jest co 12 h – dlatego co OKAZJE_CO_MIN minut (gdy w kolejce
    nie ma już okazji) wrzucamy do sprawdzenia te opłacalne oferty, których nie widzieliśmy jako aktywnych od tylu
    minut. Zniknięte wypadają z bazy, zanim agent albo panel je pokaże. Tylko gdy wlaczone()."""
    from .okazje import lista
    every = int(_cfg().get("okazje_co_min", OKAZJE_CO_MIN))
    if not wlaczone() or every <= 0:
        return 0
    ensure(conn)
    now = now or db.datetime.fromisoformat(db.now_iso())
    last = _OKAZJE_LAST["at"]
    if (last and (now - last).total_seconds() < every * 60) \
            or conn.execute("SELECT COUNT(*) FROM check_queue WHERE source LIKE 'okazje%'").fetchone()[0]:
        return 0
    _OKAZJE_LAST["at"] = now
    stale = [o["id"] for o in lista(conn, now=now)["oferty"]
             if o["widziana_aktywna_min_temu"] is None or o["widziana_aktywna_min_temu"] > every][:OKAZJE_MAX]
    return enqueue(conn, stale, "okazje (auto)") if stale else 0


KOLEJKA_MAX_H = 48          # starsze zlecenia (np. kliknięte w panelu tydzień temu) wypadają – pełne skany je pokryły


def next_batch(conn: sqlite3.Connection, n: int = 50, now=None) -> dict:
    ensure(conn)
    if not wlaczone():                          # OLX odmawia (403) – skrypt nie dostaje nic do sprawdzania
        return {"ids": [], "source": None, "w_kolejce": 0, "wylaczone": True}
    now = now or db.datetime.fromisoformat(db.now_iso())
    old = (now - timedelta(hours=KOLEJKA_MAX_H)).isoformat(timespec="seconds")
    conn.execute("DELETE FROM check_queue WHERE requested_at < ?", (old,))
    conn.commit()
    enqueue_watched_if_due(conn)
    try:
        enqueue_okazje_if_due(conn, now=now)
    except Exception as e:      # noqa: BLE001 – kolejka ma działać zawsze
        from . import dziennik
        dziennik.blad("sprawdzanie okazji", e)
    rows = conn.execute("""SELECT offer_id, source FROM check_queue
                           ORDER BY source LIKE 'okazje%' DESC, requested_at, offer_id LIMIT ?""", (n,)).fetchall()
    total = conn.execute("SELECT COUNT(*) FROM check_queue").fetchone()[0]
    return {"ids": [r[0] for r in rows], "source": rows[0][1] if rows else None, "w_kolejce": total}


def apply_results(conn: sqlite3.Connection, results: list[dict], run_ts: str | None = None) -> dict:
    """results: [{"id", "status": active|gone|unknown, "price"}] -> zmiany w bazie + zdarzenia."""
    ensure(conn)
    run_ts = run_ts or db.now_iso()
    cnt = collections.Counter()
    events = []
    for r in results:
        oid, status = int(r["id"]), r.get("status")
        row = conn.execute("SELECT price, active FROM offers WHERE id = ?", (oid,)).fetchone()
        if row is None:
            conn.execute("DELETE FROM check_queue WHERE offer_id = ?", (oid,))
            continue
        old_price, was_active = row[0], row[1]
        cnt["checked"] += 1
        if status == "gone":
            cnt["gone"] += 1
            if was_active:
                conn.execute("UPDATE offers SET active = 0 WHERE id = ?", (oid,))
                events.append((run_ts, oid, "zniknela", old_price, None))
        elif status == "active":
            cnt["active"] += 1
            price = r.get("price")
            conn.execute("UPDATE offers SET active = 1, last_seen = MAX(last_seen, ?) WHERE id = ?", (run_ts, oid))
            if not was_active:
                events.append((run_ts, oid, "wrocila", old_price, price))
            if price is not None and old_price is not None and abs(float(price) - old_price) >= 0.5:
                kind = "obnizka" if float(price) < old_price else "podwyzka"
                cnt["cheaper" if kind == "obnizka" else "pricier"] += 1
                events.append((run_ts, oid, kind, old_price, float(price)))
                conn.execute("UPDATE offers SET price = ? WHERE id = ?", (float(price), oid))
                conn.execute("INSERT OR REPLACE INTO price_history (offer_id, seen_at, price) VALUES (?, ?, ?)",
                             (oid, run_ts, float(price)))
        else:
            cnt["unknown"] += 1
            conn.execute("UPDATE check_queue SET tries = tries + 1 WHERE offer_id = ?", (oid,))
            conn.execute("DELETE FROM check_queue WHERE offer_id = ? AND tries >= ?", (oid, MAX_TRIES))
            continue
        conn.execute("DELETE FROM check_queue WHERE offer_id = ?", (oid,))
    conn.executemany("INSERT OR IGNORE INTO offer_events (run_ts, offer_id, event, old_price, new_price) "
                     "VALUES (?, ?, ?, ?, ?)", events)
    conn.commit()
    return dict(cnt)


def finish(conn: sqlite3.Connection, totals: dict, source: str | None, run_ts: str | None = None) -> dict:
    """Zapisz podsumowanie całego sprawdzenia (gdy kolejka się opróżniła)."""
    ensure(conn)
    run_ts = run_ts or db.now_iso()
    row = {k: int(totals.get(k, 0)) for k in ("checked", "active", "gone", "cheaper", "pricier", "unknown")}
    conn.execute("INSERT OR REPLACE INTO check_log (run_ts, source, checked, active, gone, cheaper, pricier, unknown) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (run_ts, source, *row.values()))
    conn.commit()
    return {"run_ts": run_ts, "source": source, **row}


def message(summary: dict) -> str:
    s = summary
    pct = f" ({s['active'] / s['checked'] * 100:.0f}% nadal aktywnych)" if s.get("checked") else ""
    lines = [f"🔎 **Sprawdzenie aktualności** · {s.get('source') or 'panel'}",
             f"Sprawdzono **{s['checked']}** ogłoszeń: ✅ {s['active']} aktywnych{pct} · ❌ {s['gone']} zniknęło · "
             f"📉 {s['cheaper']} taniej · 📈 {s['pricier']} drożej"
             + (f" · ❔ {s['unknown']} nie udało się sprawdzić" if s.get("unknown") else "")]
    return "\n".join(lines)


def status(conn: sqlite3.Connection) -> dict:
    ensure(conn)
    q = conn.execute("SELECT COUNT(*), MIN(source) FROM check_queue").fetchone()
    last = conn.execute("SELECT run_ts, source, checked, active, gone, cheaper, pricier, unknown FROM check_log "
                        "ORDER BY run_ts DESC LIMIT 1").fetchone()
    return {"w_kolejce": q[0], "zrodlo": q[1],
            "ostatnie": dict(zip(("run_ts", "source", "checked", "active", "gone", "cheaper", "pricier", "unknown"), last))
            if last else None}


def watched_alerts(conn: sqlite3.Connection, run_ts_from: str) -> list[tuple]:
    from .powiadomienia import watched_events
    ts = [r[0] for r in conn.execute("SELECT DISTINCT run_ts FROM offer_events WHERE run_ts >= ?", (run_ts_from,))]
    return watched_events(conn, ts)


def load_json(body: bytes) -> dict:
    return json.loads(body.decode("utf-8"))
