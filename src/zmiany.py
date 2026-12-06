"""What changed between updates: new / removed / returned offers, price drops and rises.

Usage in the pipeline (importer.run_pipeline):
    before = snapshot(conn, profile)          # BEFORE importing a download
    ... import the download ...
    events = record_events(conn, before, run_ts, profile, seen_ids, complete)
    ... classify + features ...
    stats = record_stats(conn, run_ts, profile, complete, events)

A quick update (only the newest offers) cannot tell what disappeared – removals are recorded
only after a complete (full) download.
"""
import collections
import sqlite3
import statistics

EVENTS = ("nowa", "zniknela", "wrocila", "obnizka", "podwyzka")


def snapshot(conn: sqlite3.Connection, profile: str, zrodlo: str = "olx") -> dict[int, tuple[float | None, int]]:
    """id -> (price, active) for every offer of the profile (and source), taken before an import."""
    return {r[0]: (r[1], r[2]) for r in conn.execute(
        "SELECT id, price, active FROM offers WHERE profile = ? AND zrodlo = ?", (profile, zrodlo))}


def record_events(conn: sqlite3.Connection, before: dict, run_ts: str, profile: str,
                  seen_ids: set[int], complete: bool, zrodlo: str = "olx") -> collections.Counter:
    now = {r[0]: (r[1], r[2]) for r in conn.execute(
        "SELECT id, price, active FROM offers WHERE profile = ? AND zrodlo = ?", (profile, zrodlo))}
    rows, cnt = [], collections.Counter()
    for oid in seen_ids:
        if oid not in now:
            continue
        price = now[oid][0]
        if oid not in before:
            rows.append((run_ts, oid, "nowa", None, price))
            continue
        old_price, was_active = before[oid]
        if not was_active:
            rows.append((run_ts, oid, "wrocila", old_price, price))
        if old_price is not None and price is not None and abs(price - old_price) >= 0.5:
            rows.append((run_ts, oid, "obnizka" if price < old_price else "podwyzka", old_price, price))
    if complete:
        for oid, (old_price, was_active) in before.items():
            if was_active and oid in now and not now[oid][1]:
                rows.append((run_ts, oid, "zniknela", old_price, None))
    conn.executemany("INSERT OR IGNORE INTO offer_events (run_ts, offer_id, event, old_price, new_price) "
                     "VALUES (?, ?, ?, ?, ?)", rows)
    for r in rows:
        cnt[r[2]] += 1
    return cnt


def _median(vals):
    return round(statistics.median(vals), 1) if vals else None


def record_stats(conn: sqlite3.Connection, run_ts: str, profile: str, complete: bool,
                 events: collections.Counter, zrodlo: str = "olx") -> dict:
    """Statystyki przebiegu. Vinted zapisuje się jako dział „vinted:<dział>” (osobno od OLX)."""
    n_active = conn.execute("SELECT COUNT(*) FROM offers WHERE profile = ? AND zrodlo = ? AND active = 1",
                            (profile, zrodlo)).fetchone()[0]
    disks = conn.execute(
        """SELECT c.kind, f.score, f.pln_per_tb, c.flags, f.flags FROM offers o
           JOIN classification c ON c.offer_id = o.id LEFT JOIN features f ON f.offer_id = o.id
           WHERE o.profile = ? AND o.zrodlo = ? AND o.active = 1 AND c.is_target = 1""", (profile, zrodlo)).fetchall()
    bad = ("uszkodzony", "podejrzana", "kilka_sztuk", "podrobka")
    clean = lambda k: [r[2] for r in disks if r[0] == k and r[2] and not any(b in (r[3] or "") + (r[4] or "") for b in bad)]
    row = {
        "run_ts": run_ts, "profile": profile if zrodlo == "olx" else f"{zrodlo}:{profile}", "complete": int(complete),
        "n_active": n_active,
        "n_new": events.get("nowa", 0), "n_removed": events.get("zniknela", 0), "n_back": events.get("wrocila", 0),
        "n_price_down": events.get("obnizka", 0), "n_price_up": events.get("podwyzka", 0),
        "n_disks": len(disks), "n_ssd": sum(r[0] == "ssd" for r in disks), "n_hdd": sum(r[0] == "hdd" for r in disks),
        "n_swietna": sum(r[1] == "swietna" for r in disks),
        "median_ssd_tb": _median(clean("ssd")), "median_hdd_tb": _median(clean("hdd")),
    }
    conn.execute(f"INSERT OR REPLACE INTO run_stats ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                 tuple(row.values()))
    return row
