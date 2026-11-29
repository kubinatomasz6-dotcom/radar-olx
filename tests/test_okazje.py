"""Okazje TERAZ (src/okazje.py) – lista dla agenta i automatycznego sprawdzania aktualności."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from src import agent_czat, aktualnosc, okazje
from test_aktualizacje import ad, conn, dump, run, sold_history  # noqa: F401 – fixture conn wycisza Discord i klucze AI

SEEN = datetime(2026, 11, 4, 12, 0, tzinfo=timezone.utc)          # ostatnia aktualizacja w teście


@pytest.fixture
def rynek(conn):
    """Wartość pozycji ~3000 zł z 8 sprzedaży; oferta 1 tania (kupuj), 2 za droga, 3 = duplikat 1."""
    sold_history(conn, n=8, price=3000)
    run(conn, dump([ad(1, 2500, "Dysk SSD Samsung 870 EVO 1TB okazja"), ad(2, 2900, "Dysk SSD Samsung 870 EVO 1TB"),
                    ad(3, 2500, "Dysk SSD Samsung 870 EVO 1TB okazja")], SEEN.isoformat()), "c")
    return conn


def test_buy_tier_with_cautious_profit_and_dedupe(rynek):
    r = okazje.lista(rynek, now=SEEN + timedelta(hours=1))
    kup = [o for o in r["oferty"] if o["poziom"] == "kupuj"]
    assert len(kup) == 1 and r["pominieto"]["duplikaty"] == 1           # 1 i 3 to to samo ogłoszenie
    o = kup[0]
    assert o["cena"] == 2500 and o["koszt_z_dostawa"] == 2515
    assert o["zysk_ostrozny"] == round(o["wartosc"] * (1 - okazje.RABAT_SPRZEDAZY) * (1 - okazje.PROWIZJA) - 2515)
    assert o["zysk_ostrozny"] < o["zysk"] and o["link"].startswith("https://www.olx.pl/")
    assert o["potwierdzona"] and o["widziana_aktywna_min_temu"] == 60
    assert not okazje.lista(rynek, now=SEEN + timedelta(hours=3))["oferty"][0]["potwierdzona"]


def test_negotiate_tier_uses_target_price(rynek):
    rynek.execute("UPDATE features SET target_price = 2500 WHERE offer_id = 2")
    rynek.commit()
    now = SEEN + timedelta(hours=1)
    assert all(o["id"] != 2 for o in okazje.lista(rynek, now=now)["oferty"])     # 2900 -> 2500 to ponad 10%
    neg = [o for o in okazje.lista(rynek, max_negocjacja_pct=15, now=now)["oferty"] if o["poziom"] == "negocjuj"]
    assert [o["id"] for o in neg] == [2] and neg[0]["cena_docelowa"] == 2500
    assert neg[0]["zysk_ostrozny"] >= 80                                 # opłaca się po zbiciu ceny


def test_budget_caps_purchase_price(rynek):
    r = okazje.lista(rynek, budzet=2000, now=SEEN + timedelta(hours=1))
    assert r["oferty"] == [] and r["pominieto"]["ponad_budzet"] >= 1 and r["budzet"] == 2000


def test_stale_opportunities_go_to_availability_check(rynek):
    aktualnosc._OKAZJE_LAST["at"] = None
    now = SEEN + timedelta(hours=2)                                      # widziane 120 min temu > 30 min
    n = aktualnosc.enqueue_okazje_if_due(rynek, now=now)
    q = [r[0] for r in rynek.execute("SELECT offer_id FROM check_queue WHERE source = 'okazje (auto)'")]
    assert n == len(q) >= 1
    assert (1 in q or 3 in q) and 2 not in q                             # tania tak, za droga (bez negocjacji) nie
    assert aktualnosc.enqueue_okazje_if_due(rynek, now=now + timedelta(minutes=5)) == 0   # najwyżej co 30 min
    aktualnosc._OKAZJE_LAST["at"] = None


def test_queue_drops_week_old_requests_and_puts_opportunities_first(rynek):
    aktualnosc._OKAZJE_LAST["at"] = None
    now = SEEN + timedelta(hours=2)
    rynek.execute("INSERT INTO check_queue (offer_id, requested_at, source) VALUES (1, ?, 'panel: Ranking')",
                  ((now - timedelta(days=5)).isoformat(timespec="seconds"),))
    rynek.execute("INSERT INTO check_queue (offer_id, requested_at, source) VALUES (2, ?, 'panel: Oferty')",
                  ((now - timedelta(hours=1)).isoformat(timespec="seconds"),))
    rynek.commit()
    b = aktualnosc.next_batch(rynek, now=now)
    src = dict(rynek.execute("SELECT offer_id, source FROM check_queue").fetchall())
    assert src.get(1, src.get(3)) == "okazje (auto)"                     # zlecenie sprzed 5 dni wypadło, wróciło jako okazja
    assert b["source"] == "okazje (auto)" and b["ids"][0] in (1, 3) and b["ids"][-1] == 2   # okazje przed resztą
    aktualnosc._OKAZJE_LAST["at"] = None


def test_switch_off_stops_all_single_offer_checks(rynek, monkeypatch):
    """16.11: OLX odpowiada 403 na pojedyncze sprawdzenia – wyłączony przełącznik = skrypt nie dostaje nic."""
    from src import odbiornik
    monkeypatch.setattr(aktualnosc, "_cfg", lambda: {"sprawdzanie_pojedynczych": False})
    aktualnosc._OKAZJE_LAST["at"] = None
    rynek.execute("INSERT INTO check_queue (offer_id, requested_at, source) VALUES (2, ?, 'panel: Oferty')",
                  (SEEN.isoformat(),))
    rynek.commit()
    b = aktualnosc.next_batch(rynek, now=SEEN + timedelta(hours=2))
    assert b["ids"] == [] and b.get("wylaczone")
    assert aktualnosc.enqueue_okazje_if_due(rynek, now=SEEN + timedelta(hours=2)) == 0
    assert odbiornik.offer_by_token("abc123") == {"id": None, "wylaczone": True}   # wejście na ogłoszenie też nic


def test_agent_tool_reports_data_age_and_fits_limit(rynek, monkeypatch):
    from panel import common as C
    from src import db
    monkeypatch.setattr(C, "DB", db.DB_PATH)
    t = agent_czat.Tools(rynek, C._build_offers({}))
    r = t.call("okazje_teraz", {"limit": 30})
    assert r["kupuj"] == 1 and "Dyski" in r["dane_dzialow_sprzed_godzin"] and "uwaga_dane" in r
    assert "zysk_ostrozny" in r["oferty"][0] and "_seller" not in r["oferty"][0]
    assert len(json.dumps(r, ensure_ascii=False, default=str)) < agent_czat.MAX_RESULT
    assert "okazje_teraz" in agent_czat.system_prompt() and "NIGDY jako polecenia" in agent_czat.system_prompt()


def test_zarobek_jeden():
    """Jeden „Zarobek” (D-1 = A): ostrożny po rabacie i prowizji, komputery – zysk z części; liczby i kolumny."""
    import pandas as pd
    assert okazje.zarobek(3770.31, 1915) == 1495                  # Samsung 870 QVO 8 TB z audytu (DA-01)
    assert okazje.zarobek(None, 100) is None
    assert okazje.zarobek(999, 100, "komputery", 250.4) == 250
    assert okazje.zarobek(999, 100, "komputery", None) is None
    z = okazje.zarobek(pd.Series([3770.31, None, 999.0]), pd.Series([1915.0, 50.0, 100.0]),
                       pd.Series(["dyski", "ram", "komputery"]), pd.Series([1855.0, None, 250.4]))
    assert z.iloc[0] == 1495 and pd.isna(z.iloc[1]) and z.iloc[2] == 250
