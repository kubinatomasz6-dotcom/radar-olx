"""Statystyki dzienne (src/staty.py) i raport tygodniowy (src/raport.py) – na bazie z pipeline'u, bez Discorda."""
from src import raport, staty, wycena
from test_aktualizacje import ad, conn, dump, run, sold_history  # noqa: F401 – fixture conn wycisza Discord


def test_daily_stats_count_each_offer_once(conn):
    sold_history(conn)                                                   # 10 sprzedanych (zniknęły 09:00)
    ads = [ad(i, 300) for i in range(1, 6)] + [ad(6, 250, "Dysk SSD Samsung 870 EVO 1TB nowy w bocie")]
    run(conn, dump(ads, "2026-11-04T10:00:00+00:00"), "a")
    s = wycena.settings()
    offers = wycena.load(conn)
    n = staty.update(conn, offers, wycena.Engine(offers, s), days_back=None)   # pełne przeliczenie, bez połykania błędów
    assert n > 0
    rows = conn.execute("""SELECT klucz, n_aktywnych, n_nowych, n_sprzedanych, med_sprzedazy, med_ofert
                           FROM statystyki_dzienne WHERE dzien = '2026-11-04'""").fetchall()
    tot = {r[0]: tuple(r[1:]) for r in rows}
    akt = sum(r[1] for r in rows)
    assert akt == conn.execute("SELECT COUNT(*) FROM offers WHERE active = 1").fetchone()[0]   # każda oferta raz
    (k, (n_akt, n_new, n_sold, med_s, med_o)), = [(k, v) for k, v in tot.items() if v[2] > 0]
    assert k.startswith("dyski|typ_poj|") and n_sold == 11 and med_s == 300                    # 10 + "x" z 2. skanu
    assert n_new == 7                     # "x" z 2. skanu + 6 z 3. skanu; startowy import (1. skan) się nie liczy
    assert med_o == 300


def test_weekly_report_renders_and_sends_once(conn, tmp_path, monkeypatch):
    import pandas as pd
    sold_history(conn)
    run(conn, dump([ad(i, 300) for i in range(1, 4)], "2026-11-04T10:00:00+00:00"), "a")
    now = pd.Timestamp("2026-11-06T12:00:00", tz="Europe/Warsaw")
    monkeypatch.setattr(raport.pd.Timestamp, "now", classmethod(lambda cls, tz=None: now))
    monkeypatch.setattr(raport, "STATE", tmp_path / "raport.json")
    png = raport.render(conn, "dyski")
    assert png and png[:4] == b"\x89PNG"
    sent = []
    assert raport.maybe_send(conn, "dyski", lambda p: sent.append(p) or True)
    assert not raport.maybe_send(conn, "dyski", lambda p: sent.append(p) or True)            # raz na 7 dni
    assert len(sent) == 1 and (tmp_path / "raport.json").exists()
    assert not raport.maybe_send(conn, "ram", lambda p: True)                                  # brak sprzedaży RAM
