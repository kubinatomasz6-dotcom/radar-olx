"""Etap 2 (Vinted): paczki wtyczki Vinted w tej samej chmurze/bazie – osobno od OLX tam, gdzie liczy się źródło."""
import sqlite3

from src import chmura
from test_aktualizacje import ad, conn, dump, run  # noqa: F401


def vitem(i, price, title="Pamięć RAM DDR4 Kingston Fury 16GB 3200", stan="Bardzo dobry", opis="Sprawna, z komputera."):
    """Oferta tak, jak wysyła ją wtyczka: pozycja z listy katalogu + szczegóły ze strony ogłoszenia."""
    return {"id": i, "title": title, "url": f"/items/{i}-ram", "catalog_id": "3603", "promoted": False,
            "price": {"amount": f"{price:.2f}", "currency_code": "PLN"},
            "total_item_price": {"amount": f"{price + 5:.2f}", "currency_code": "PLN"},
            "item_box": {"first_line": "Kingston", "second_line": stan},
            "user": {"id": 77, "login": "sprzedawca1", "business": False},
            "photo": {"url": f"https://images1.vinted.net/t/{i}/f800/x.webp"},
            "szczegoly": {"opis": opis, "dodane": "2026-12-06T12:30:00.000Z", "dodane_txt": "31 min.",
                          "wysylka_zl": 5.89, "zarezerwowana": False}}


def vdump(items, ts, max_id=None, profil="ram"):
    d = {"zrodlo": "vinted", "profil": profil, "mode": "quick", "complete": False, "finishedAt": ts, "ads": items,
         "wersja": "v1.0", "jobs": []}
    if max_id:
        d["pokrycie"] = {"od": None, "do": str(max_id)}
    return d


def test_vinted_oferta_trafia_do_bazy_jako_vinted(conn):
    r = run(conn, vdump([vitem(11109429213, 180)], "2026-12-06T13:00:00.000Z"), "v1")
    assert r["zrodlo"] == "vinted" and r["events"]["nowa"] == 1
    o = conn.execute("SELECT zrodlo, profile, price, condition, description, url, olx_delivery, seller_name, created_at "
                     "FROM offers WHERE id = 11109429213").fetchone()
    assert tuple(o) == ("vinted", "ram", 180.0, "Używane", "Sprawna, z komputera.",
                        "https://www.vinted.pl/items/11109429213-ram", 1, "sprzedawca1", "2026-12-06T12:30:00.000Z")
    assert conn.execute("SELECT is_target FROM classification WHERE offer_id = 11109429213").fetchone()[0] == 1
    assert conn.execute("SELECT profile FROM run_stats").fetchone()[0] == "vinted:ram"


def test_pelny_skan_olx_nie_wylacza_ofert_vinted(conn):
    run(conn, vdump([vitem(11109429213, 180)], "2026-12-06T13:00:00.000Z"), "v1")
    run(conn, dump([ad(1, 150, "Pamięć RAM DDR4 16GB", cat=2187)], "2026-12-06T14:00:00+00:00", profil="ram"), "olx")
    akt = dict(conn.execute("SELECT id, active FROM offers"))
    assert akt == {11109429213: 1, 1: 1}
    # i odwrotnie: paczka Vinted nie rusza OLX, a pełny skan OLX bez tej oferty wyłącza tylko OLX
    run(conn, dump([ad(2, 150, "Pamięć RAM DDR4 8GB", cat=2187)], "2026-12-06T15:00:00+00:00", profil="ram"), "olx2")
    akt = dict(conn.execute("SELECT id, active FROM offers"))
    assert akt == {11109429213: 1, 1: 0, 2: 1}


def test_vinted_bez_szczegolow_nie_kasuje_opisu(conn):
    run(conn, vdump([vitem(5, 180)], "2026-12-06T13:00:00.000Z"), "v1")
    goly = vitem(5, 170)
    del goly["szczegoly"]
    run(conn, vdump([goly], "2026-12-06T14:00:00.000Z"), "v2")
    assert tuple(conn.execute("SELECT price, description FROM offers WHERE id = 5").fetchone()) == (170.0, "Sprawna, z komputera.")


def test_vinted_wygasa_bez_pelnego_skanu(conn):
    run(conn, vdump([vitem(5, 180)], "2026-11-01T13:00:00.000Z"), "v1")
    run(conn, vdump([vitem(6, 180)], "2026-12-06T13:00:00.000Z"), "v2")
    assert dict(conn.execute("SELECT id, active FROM offers")) == {5: 0, 6: 1}


def test_przebiegi_vinted_nie_psuja_od_kiedy_olx(conn):
    run(conn, dump([ad(1, 300)], "2026-12-06T10:00:00+00:00"), "olx")
    run(conn, vdump([vitem(11109429213, 180)], "2026-12-06T13:00:00.000Z", max_id=11109429213), "v1")
    conn.commit()
    c = sqlite3.connect(":memory:")
    conn.backup(c)
    assert set(chmura.ostatnia_pokrycie(c)) == {"dyski"}


def vfull(items, ts, profil="ram", complete=True):
    return {"zrodlo": "vinted", "profil": profil, "mode": "full", "complete": complete, "finishedAt": ts, "ads": items,
            "wersja": "v1.1", "jobs": [], "pokrycie": {"od": None, "do": ts} if complete else None}


def test_pelny_skan_vinted_wylacza_zniknietych_tylko_vinted(conn):
    run(conn, vdump([vitem(5, 180), vitem(6, 190)], "2026-12-06T13:00:00.000Z"), "v1")
    run(conn, dump([ad(1, 150, "Pamięć RAM DDR4 16GB", cat=2187)], "2026-12-06T13:30:00+00:00", profil="ram"), "olx")
    run(conn, vfull([vitem(5, 175)], "2026-12-06T14:00:00.000Z"), "vf")
    assert dict(conn.execute("SELECT id, active FROM offers")) == {5: 1, 6: 0, 1: 1}
    pelne = dict(conn.execute("SELECT profile, complete FROM scrape_runs WHERE profile LIKE 'vinted:%' AND complete = 1"))
    assert pelne == {"vinted:ram": 1}


def test_pelny_skan_vinted_nie_robi_starych_ofert_nowymi(conn):
    """Oferta z pełnego skanu bez wejścia w ogłoszenie: data dodania nieznana (NULL), nie „teraz”."""
    goly = vitem(7, 200)
    del goly["szczegoly"]
    run(conn, vfull([goly], "2026-12-06T14:00:00.000Z"), "vf")
    assert conn.execute("SELECT created_at FROM offers WHERE id = 7").fetchone()[0] is None


def test_niekompletny_pelny_vinted_nic_nie_wylacza(conn):
    run(conn, vdump([vitem(5, 180), vitem(6, 190)], "2026-12-06T13:00:00.000Z"), "v1")
    run(conn, vfull([vitem(5, 175)], "2026-12-06T14:00:00.000Z", complete=False), "vf")
    assert dict(conn.execute("SELECT id, active FROM offers")) == {5: 1, 6: 1}


def test_stan_ma_pelne_i_baze_vinted(conn, tmp_path):
    run(conn, vfull([vitem(5, 175)], "2026-12-06T14:00:00.000Z"), "vf")
    run(conn, dump([ad(1, 150, "Pamięć RAM DDR4 16GB", cat=2187)], "2026-12-06T13:30:00+00:00", profil="ram"), "olx")
    conn.commit()
    plik = tmp_path / "b.db"
    c = sqlite3.connect(plik)
    conn.backup(c)
    c.close()
    s = chmura.stan(plik)
    assert s["pelne_vinted"] == {"ram": "2026-12-06T14:00:00.000Z"}
    assert s["baza_vinted"]["ram"]["aktywne"] == 1
    assert "vinted:ram" not in s["pelne"] and s["baza"]["ram"]["aktywne"] == 1
