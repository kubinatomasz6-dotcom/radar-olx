"""Statystyki dzienne pozycji (tabela statystyki_dzienne): dla każdego dnia i pozycji cennika – ile ogłoszeń wisiało,
ile nowych, ile sprzedanych, ile obniżek, mediany cen sprzedaży i wystawienia. Źródło wykresów w panelu 📊 Statystyki
i raportu tygodniowego (src/raport.py).

Każde ogłoszenie liczy się RAZ – przy swojej najbardziej konkretnej pozycji (jak rejestr sprzedaży), więc sumy po
serii / grupie / dziale się zgadzają. Dzień = doba w czasie polskim.

Liczone przy każdej wycenie (wycena.run) dla ostatnich dni; gdy tabela pusta – całość wstecz z historii ogłoszeń
(first_seen, zniknięcia, historia cen, zdarzenia). Ręcznie od nowa:  python -m src.staty --przelicz
"""
import argparse
import sqlite3
import sys

import pandas as pd

TZ = "Europe/Warsaw"
DAYS_BACK = 2                      # przy zwykłej wycenie przeliczamy dziś i wczoraj (spóźnione zniknięcia, obniżki)


def _local(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s, utc=True, errors="coerce", format="ISO8601").dt.tz_convert(TZ)


def update(conn: sqlite3.Connection, offers: list[dict], eng, days_back: int | None = DAYS_BACK) -> int:
    """Przelicza ostatnie days_back dni (None = całą historię; też gdy tabela jest pusta). Zwraca liczbę wierszy."""
    from .wycena import PRICED_KINDS, key_str, levels, rynek_olx, sold_ts
    try:
        empty = conn.execute("SELECT COUNT(*) FROM statystyki_dzienne").fetchone()[0] == 0
    except sqlite3.OperationalError:
        return 0
    pos, base = {}, []
    for o in offers:                                                # najbardziej konkretna pozycja ogłoszenia
        if not rynek_olx(o):                                        # statystyki rynku = OLX (jak cennik)
            continue
        lv = [x for x in levels(o) if x[3] is None and x[1][1] in PRICED_KINDS]
        if lv:
            pos[o["id"]] = key_str(lv[-1][1])
            base.append({"id": o["id"], "profile": o["profile"], "price": o["price"], "active": o["active"],
                         "first": o["first_seen"], "gone": sold_ts(o) if o.get("gone_ts") else None,
                         "ok": eng.ok(o)})                          # do ostatnio widzianej (Z-4.2)
    if not base:
        return 0
    od = pd.DataFrame(base)
    od["klucz"] = od.id.map(pos)
    od["first"], od["gone"] = _local(od["first"]), _local(od["gone"])
    # startowy import działu (pierwszy skan) to nie "nowe" ogłoszenia; dział bez zapisanego skanu = właśnie trwa start
    first_run = {p: ts for p, ts in conn.execute("SELECT profile, MIN(run_ts) FROM run_stats GROUP BY profile")}
    fr = _local(od.profile.map(first_run))
    od["baseline"] = fr.isna() | (od["first"] <= fr)
    now = pd.Timestamp(eng.now).tz_convert(TZ)
    start = od["first"].min().normalize() if (days_back is None or empty) else now.normalize() - pd.Timedelta(
        days=days_back - 1)
    days = pd.date_range(start, now.normalize(), freq="D")

    ph = pd.read_sql("SELECT offer_id AS id, seen_at, price AS p_hist FROM price_history", conn)
    ph["ts"] = _local(ph.seen_at)
    ph = ph.dropna(subset=["ts"]).sort_values("ts")
    reg = pd.read_sql("""SELECT klucz, profile, sold_at, price, COALESCE(do_ceny, 1) AS do_ceny FROM sprzedaze
                         WHERE COALESCE(rodzaj, 'sprzedana') = 'sprzedana'""", conn)
    reg["d"] = _local(reg.sold_at).dt.normalize()
    ev = pd.read_sql("SELECT offer_id AS id, run_ts FROM offer_events WHERE event = 'obnizka'", conn)
    ev["d"] = _local(ev.run_ts).dt.normalize()
    ev["klucz"] = ev.id.map(pos)

    out = []
    for day in days:
        end = day + pd.Timedelta(days=1) - pd.Timedelta(microseconds=1)
        a = od[(od["first"] <= end) & ((od.active == 1) | (od.gone > end))].copy()
        if len(a):                                                   # cena z tamtego dnia (historia cen)
            a["ts"] = end
            a = pd.merge_asof(a.sort_values("ts"), ph[["id", "ts", "p_hist"]], on="ts", by="id", direction="backward")
            a["p"] = a.p_hist.fillna(a.price)
        g_act = a.groupby("klucz").size() if len(a) else pd.Series(dtype=int)
        asks = a[a.ok & (a.p > 1)] if len(a) else a
        g_med = asks.groupby("klucz").p.median() if len(asks) else pd.Series(dtype=float)
        g_p25 = asks.groupby("klucz").p.quantile(0.25) if len(asks) else pd.Series(dtype=float)
        new = od[(od["first"] >= day) & (od["first"] <= end) & ~od.baseline.fillna(False)]
        g_new = new.groupby("klucz").size()
        r = reg[reg.d == day]
        g_sold = r.groupby("klucz").size()
        g_smed = r[r.do_ceny == 1].groupby("klucz").price.median()
        g_drop = ev[(ev.d == day) & ev.klucz.notna()].groupby("klucz").size()
        keys = set(g_act.index) | set(g_new.index) | set(g_sold.index) | set(g_drop.index)
        prof = {**od.drop_duplicates("klucz").set_index("klucz").profile.to_dict(),
                **r.drop_duplicates("klucz").set_index("klucz").profile.to_dict()}
        dstr = day.date().isoformat()
        for k in keys:
            out.append((dstr, k, prof.get(k, k.split("|")[0]), int(g_act.get(k, 0)), int(g_new.get(k, 0)),
                        int(g_sold.get(k, 0)), int(g_drop.get(k, 0)),
                        _f(g_smed.get(k)), _f(g_med.get(k)), _f(g_p25.get(k))))
    conn.execute(f"DELETE FROM statystyki_dzienne WHERE dzien >= ?", (days[0].date().isoformat(),))
    conn.executemany("INSERT INTO statystyki_dzienne VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", out)
    return len(out)


def _f(x):
    return None if x is None or pd.isna(x) else round(float(x), 2)


def main(argv=None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    from . import db, wycena
    ap = argparse.ArgumentParser(description="Statystyki dzienne pozycji.")
    ap.add_argument("--przelicz", action="store_true", help="przelicz całą historię od nowa")
    a = ap.parse_args(argv)
    conn = db.connect()
    s = wycena.settings()
    offers = wycena.load(conn)
    eng = wycena.Engine(offers, s)
    n = update(conn, offers, eng, days_back=None if a.przelicz else DAYS_BACK)
    conn.commit()
    print(f"statystyki dzienne: {n} wierszy")


if __name__ == "__main__":
    main()
