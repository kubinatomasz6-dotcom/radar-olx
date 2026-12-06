"""Plik ocen dla wtyczki na OLX (src/oceny.py): zarobek i werdykt identyczne jak na stronie (ta sama funkcja
src/werdykt), oferty bez wyceny pominięte, link bez domeny, plik gz czytelny."""
import gzip
import json

import pytest

from test_aktualizacje import ad, conn, dump, run  # noqa: F401 – fixture conn wycisza Discord i klucze AI
from test_vinted_import import vitem, vdump


@pytest.fixture
def baza(conn, monkeypatch):
    from panel import common as C
    from src import db
    run(conn, dump([ad(1, 150, "Pamięć RAM DDR4 16GB Kingston Fury 3200", cat=2187),
                    ad(2, 90, "Pamięć RAM DDR4 8GB Kingston Fury 3200", cat=2187)], "2026-12-06T12:00:00+00:00",
                   profil="ram"), "olx")
    run(conn, vdump([vitem(11109429213, 180)], "2026-12-06T13:00:00.000Z"), "v1")
    conn.commit()
    monkeypatch.setattr(C, "DB", db.DB_PATH)
    return conn


def test_te_same_liczby_co_strona(baza):
    from panel import common as C
    from src import oceny, werdykt
    d = oceny.zbuduj(baza)
    df = C._build_offers({}).set_index("id")
    assert len(df) == 3 and len(d["o"]) + (df.werdykt_ui == werdykt.W_BRAK).sum() == 3
    for i, o in d["o"].items():
        r = df.loc[int(i)]
        assert o["w"] == werdykt.KOD[r.werdykt_ui]
        assert o.get("z") == (None if r.zysk != r.zysk else round(r.zysk))
        assert o["s"] == ("v" if r.zrodlo == "vinted" else "o")
    pominiete = {str(i) for i, w in df.werdykt_ui.items() if w == werdykt.W_BRAK}
    assert not pominiete & d["o"].keys()                                   # bez wyceny = bez plakietki
    assert all(not o["u"].startswith("https://www.olx.pl") for o in d["o"].values())


def test_plik_gz(baza, tmp_path):
    from src import db, oceny
    k = oceny.zapisz(tmp_path / "oceny.json.gz", src=db.DB_PATH)
    d = json.load(gzip.open(k["plik"], "rt", encoding="utf-8"))
    assert d["v"] == 1 and k["ofert"] == len(d["o"]) and "sp" in d
