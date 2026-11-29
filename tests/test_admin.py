"""⚙️ Administracja (src/admin.py): zdrowie systemu, koszty AI, limit w config.yaml, dziennik Discorda, kontakt skryptu."""
import json
import threading
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

import pytest

from src import admin, db, odbiornik, powiadomienia
from test_aktualizacje import ad, conn, dump, run  # noqa: F401 – fixture conn wycisza Discord i klucze AI

T0 = datetime(2026, 11, 4, 10, 0, tzinfo=timezone.utc)
AI_OK = {"ok": True, "why": "", "spent": 0.1, "limit": 1.0}


def _rx(kontakt_min_ago=1, od_min_ago=120):
    now = T0 + timedelta(minutes=30)
    return {"ok": True, "od": (now - timedelta(minutes=od_min_ago)).isoformat(),
            "kontakt": {"at": (now - timedelta(minutes=kontakt_min_ago)).isoformat() if kontakt_min_ago is not None
                        else None, "co": "/status"}, "w_toku": []}


def test_health_fresh_data_has_no_problems(conn):
    run(conn, dump([ad(1, 300), ad(2, 400)], T0.isoformat()), "a")
    now = T0 + timedelta(minutes=30)
    d = admin.dzialy(conn, now)
    assert [x["profile"] for x in d] == ["dyski"] and d[0]["kolor"] == "🟢" and d[0]["aktywne"] == 2
    assert admin.problemy(conn, _rx(), AI_OK, 6, 50.0, now) == []


def test_health_lists_problems_with_instructions(conn):
    run(conn, dump([ad(1, 300)], T0.isoformat()), "a")
    later = T0 + timedelta(hours=15)
    p = admin.problemy(conn, None, {"ok": False, "why": "Brak klucza"}, 0, 1.0, later)
    co = " | ".join(x["co"] for x in p)
    assert "Odbiornik nie odpowiada" in co and "brak nowych danych od 15 h" in co
    assert "Agent AI nie działa" in co and "Discord bez kanałów" in co and "Mało miejsca" in co
    assert all(x["zrob"] for x in p) and [x["poziom"] for x in p if "Odbiornik" in x["co"]] == ["🔴"]
    quiet = admin.problemy(conn, _rx(kontakt_min_ago=45), {**AI_OK, "spent": 1.2}, 6, 50.0, T0 + timedelta(minutes=30))
    assert any("Skrypt Tampermonkey cichy" in x["co"] for x in quiet)
    assert any("limit AI wykorzystany" in x["co"] for x in quiet)


def test_ai_costs_sum_all_kinds(conn):
    from src import agent_czat
    run(conn, dump([ad(1, 300)], T0.isoformat()), "a")                 # oferta nr 1 (klucz obcy)
    agent_czat.ensure(conn)
    t = "2026-11-04T09:00:00+00:00"
    conn.execute("INSERT INTO llm_analyses (offer_id, created_at, model, text) VALUES (1, ?, 'm', ?)",
                 (t, json.dumps({"_meta": {"koszt_usd": 0.05}})))
    conn.execute("INSERT INTO ai_triage (offer_id, created_at, decyzja, koszt_usd) VALUES (1, ?, 'TAK', 0.002)", (t,))
    conn.execute("INSERT INTO agent_czat (created_at, kto, pytanie, odpowiedz, narzedzia, model, koszt_usd) "
                 "VALUES (?, 'Ola', 'co kupić?', '## Karty', ?, 'deepseek-flash', 0.04)", (t, json.dumps([{}, {}])))
    conn.commit()
    k = {r["rodzaj"]: r for r in admin.ai_koszty(conn, 7, T0)}
    assert k["Analizy ofert"]["koszt"] == pytest.approx(0.05) and k["Szybka selekcja"]["ile"] == 1
    assert k["Czat – Filtracja Agenta"]["dzien"] == "2026-11-04"
    assert admin.czat_log(conn)[0]["zapytan"] == 2
    assert admin.czat_osoby(conn, 30, T0) == [{"kto": "Ola", "pytan": 1, "koszt": 0.04, "ostatnio": t}]


def test_set_ai_limit_keeps_comments_and_backs_up(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text("# góra\nai:\n  enabled: true\n  auto_limit_usd_dzien: 1.0       # dzienny limit (USD)\n"
                   "inne:\n  x: 1\n", encoding="utf-8")
    old = admin.set_ai_limit(2.5, cfg, tmp_path / "bk")
    assert old == 1.0
    txt = cfg.read_text(encoding="utf-8")
    assert "  auto_limit_usd_dzien: 2.5       # dzienny limit (USD)" in txt and txt.startswith("# góra")
    assert len(list((tmp_path / "bk").glob("config_*.yaml"))) == 1
    with pytest.raises(ValueError):
        admin.set_ai_limit(-1, cfg, tmp_path / "bk")
    with pytest.raises(ValueError):
        admin.set_ai_limit(admin.LIMIT_MAX_USD + 1, cfg, tmp_path / "bk")


def test_discord_sends_are_logged_next_to_db(conn, monkeypatch):
    assert not powiadomienia.send_discord("bez kanału", "ogloszenia") and powiadomienia.sent_log() == []

    class Ok:
        def __enter__(self): return self
        def __exit__(self, *a): return False

    monkeypatch.setenv("DISCORD_WEBHOOK_OGLOSZENIA", "http://127.0.0.1:9/hook")
    monkeypatch.setattr(powiadomienia.urllib.request, "urlopen", lambda *a, **k: Ok())
    assert powiadomienia.send_discord("📢 pierwsze", "ogloszenia") and powiadomienia.send_discord("📢 drugie", "ogloszenia")
    log = powiadomienia.sent_log()
    assert [x["tekst"] for x in log] == ["📢 drugie", "📢 pierwsze"] and log[0]["ok"] and log[0]["kanal"] == "ogloszenia"
    assert powiadomienia.log_path().parent == db.DB_PATH.parent


def test_receiver_tracks_script_contact_not_panel(conn):
    from http.server import ThreadingHTTPServer
    odbiornik.KONTAKT.update(at=None, co=None)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), odbiornik.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        st = json.loads(urllib.request.urlopen(base + "/status?panel=1").read())
        assert st["kontakt"]["at"] is None and st["od"]
        urllib.request.urlopen(base + "/oferta?token=zzz").read()
        st = json.loads(urllib.request.urlopen(base + "/status?panel=1").read())
        assert st["kontakt"]["co"] == "/oferta" and st["kontakt"]["at"]
    finally:
        srv.shutdown()


# ---------------- etap 2: jakość danych i ręczne poprawki ----------------
def _cls(conn, oid):
    return conn.execute("SELECT is_target, kind, reason, flags FROM classification WHERE offer_id = ?", (oid,)).fetchone()


def test_manual_decision_wins_over_rules_and_survives_reclassify(conn):
    from src.classify import classify_all
    run(conn, dump([ad(1, 300, "Dysk SSD Samsung 870 EVO 1TB")], T0.isoformat()), "a")
    assert _cls(conn, 1)[0] == 1
    admin.decide(conn, 1, "nie_cel", "akcesorium", "Ola")
    is_t, kind, reason, _ = _cls(conn, 1)
    assert (is_t, kind) == (0, "akcesorium") and "decyzja ręczna (Ola)" in reason
    classify_all(conn)
    conn.commit()
    assert _cls(conn, 1)[:2] == (0, "akcesorium")                       # przeliczenie nie cofa decyzji
    assert admin.decyzje(conn)[0]["kto"] == "Ola"
    admin.undo_decision(conn, 1)
    assert _cls(conn, 1)[:2] == (1, "ssd") and admin.decyzje(conn) == []
    admin.decide(conn, 1, "podejrzana")
    is_t, _, _, flags = _cls(conn, 1)
    assert is_t == 1 and {"podejrzana", "podejrzana_recznie"} <= set(json.loads(flags))
    with pytest.raises(ValueError):
        admin.decide(conn, 1, "nie_cel", "coś")


def test_manual_target_gets_features_at_once(conn):
    run(conn, dump([ad(2, 60, "Riser PCI-E 16x do karty graficznej", cat=2184)], T0.isoformat()), "a")
    assert _cls(conn, 2)[0] == 0
    admin.decide(conn, 2, "cel", kto="Ola")
    assert _cls(conn, 2)[:2] == (1, "karta")
    assert conn.execute("SELECT COUNT(*) FROM features WHERE offer_id = 2").fetchone()[0] == 1


def test_review_queue_catches_parts_and_skips_decided(conn):
    run(conn, dump([ad(10, 75, "EVGA GeForce GTX 970 FTW GAMING ACX 2.0 tylko układ chłodzenia", cat=2184),
                    ad(11, 900, "MSI GeForce RTX 3060 Ti Gaming X 8GB BOX pudełko", cat=2184)], T0.isoformat()), "a")
    q = {r["id"]: r for r in admin.do_sprawdzenia(conn)}
    assert 10 in q and "tylko układ chłodzenia" in q[10]["dlaczego"]
    assert 11 not in q                                                   # „box / pudełko” = pełny komplet, nie część
    admin.decide(conn, 10, "cel")
    assert 10 not in {r["id"] for r in admin.do_sprawdzenia(conn)}


def test_outlier_sale_can_be_excluded_from_price(conn):
    from src import extract
    from src.score import load_config
    run(conn, dump([ad(900 + i, 300, f"Dysk SSD Samsung 870 EVO 1TB nr {i}") for i in range(4)]
                   + [ad(950, 1500, "Dysk SSD Samsung 870 EVO 1TB drogi")], "2026-11-04T08:00:00+00:00"), "s1")
    run(conn, dump([ad(960, 300, "Dysk SSD Samsung 870 EVO 1TB inny")], "2026-11-04T09:00:00+00:00"), "s2")
    odst = admin.sprzedaze_odstajace(conn, now=datetime(2026, 11, 5, tzinfo=timezone.utc))
    assert [r["id"] for r in odst] == [950] and odst[0]["x"] == pytest.approx(5.0)
    admin.wyklucz(conn, 950, "Ola", "odstająca")
    assert conn.execute("SELECT do_ceny, powod FROM sprzedaze WHERE offer_id = 950").fetchone()[:] == (0, "wykluczone ręcznie")
    extract.market_pass(conn, load_config())                             # pełne przeliczenie zachowuje wykluczenie
    conn.commit()
    assert conn.execute("SELECT do_ceny, powod FROM sprzedaze WHERE offer_id = 950").fetchone()[:] == (0, "wykluczone ręcznie")
    assert admin.wykluczone(conn)[0]["kto"] == "Ola"
    admin.przywroc(conn, 950)
    extract.market_pass(conn, load_config())
    conn.commit()
    assert conn.execute("SELECT do_ceny FROM sprzedaze WHERE offer_id = 950").fetchone()[0] == 1


def test_sandbox_shows_what_bot_does(conn):
    r = admin.piaskownica(conn, "MSI GeForce RTX 3060 Ti Gaming X 8GB", "karty_graficzne", price=1000)
    assert r["is_target"] and r["cechy"]["model / konfiguracja"] == "RTX 3060 Ti 8GB" and r["cechy"]["VRAM [GB]"] == 8
    assert [x["poziom"] for x in r["pozycje"]] == ["układ", "model"]
    assert not admin.piaskownica(conn, "Riser PCI-E 16x do karty graficznej", "karty_graficzne")["is_target"]


def test_quality_summary(conn):
    run(conn, dump([ad(1, 300), ad(2, 20, "Dysk 2,5 cala")], T0.isoformat()), "a")
    j = {r["profile"]: r for r in admin.jakosc(conn)}
    assert j["dyski"]["aktywne"] >= 1 and "bez_wyceny" in j["dyski"]


# ---------------- etap 3: ustawienia, kopie bazy, dziennik ----------------
def _cfg_copy(tmp_path):
    import shutil
    p = tmp_path / "config.yaml"
    shutil.copy2(admin.CONFIG, p)
    return p


def test_settings_change_only_values_keep_comments(tmp_path, conn):
    import yaml

    from src import ustawienia
    cfg = _cfg_copy(tmp_path)
    before = cfg.read_text(encoding="utf-8").split("\n")
    ch = {"wycena.dobra_pct": -12, "dostawa.zl_za_km": 0.75, "ai.auto_sprawdzanie": False,
          "wycena.swietna_min_pewnosc": "wysoka", "preferencje.miasto": "Kraków", "wycena.min_zysk_zl.domyslnie": 100}
    p = ustawienia.plan(ch, cfg)
    assert not p["bledy"] and len(p["zmiany"]) == 6 and "+  dobra_pct: -12" in p["diff"]
    done = ustawienia.zapisz(ch, "Ola", conn, cfg, tmp_path / "bk")
    assert len(done) == 6
    after = cfg.read_text(encoding="utf-8").split("\n")
    changed = [(a, b) for a, b in zip(before, after) if a != b]
    assert len(before) == len(after) and len(changed) == 6                 # tylko 6 linii, reszta (komentarze) bez zmian
    line = next(b for a, b in changed if "dobra_pct" in b)
    assert line.endswith("# co najmniej 10% poniżej -> dobra")              # komentarz został
    c = yaml.safe_load("\n".join(after))
    assert (c["wycena"]["dobra_pct"], c["dostawa"]["zl_za_km"], c["ai"]["auto_sprawdzanie"]) == (-12, 0.75, False)
    assert (c["preferencje"]["miasto"], c["wycena"]["min_zysk_zl"]["domyslnie"]) == ("Kraków", 100)
    h = ustawienia.historia(conn)
    assert len(h) == 6 and h[0]["kto"] == "Ola" and h[0]["kopia"].startswith("config_")
    assert ustawienia.zapisz({"wycena.dobra_pct": -12}, "", conn, cfg, tmp_path / "bk") == []   # bez zmian = nic


def test_settings_validation_and_restore(tmp_path, conn):
    from src import ustawienia
    cfg = _cfg_copy(tmp_path)
    assert any("Świetna" in e for e in ustawienia.plan({"wycena.swietna_pct": -5}, cfg)["bledy"])   # -5 > dobra -10
    with pytest.raises(ValueError):
        ustawienia.zapisz({"wycena.swietna_pct": -5}, "", conn, cfg, tmp_path / "bk")
    with pytest.raises(ValueError):
        ustawienia.plan({"receiver.port": 1}, cfg)                         # spoza listy pól panelu
    ustawienia.zapisz({"swietne.max_cena_zl": 6000}, "Ola", conn, cfg, tmp_path / "bk")
    kop = ustawienia.kopie(tmp_path / "bk")
    rows = ustawienia.przywroc(kop[-1]["plik"], "Ola", conn, cfg, tmp_path / "bk")
    assert rows == [("swietne.max_cena_zl", 6000, 5000)]
    assert len(ustawienia.kopie(tmp_path / "bk")) == 2                     # obecny plik też dostał kopię


def test_db_backup_is_consistent_and_rotates(conn, tmp_path):
    import sqlite3
    run(conn, dump([ad(1, 300)], T0.isoformat()), "a")
    for _ in range(3):
        p = admin.kopia_bazy(db.DB_PATH, tmp_path / "kopie", keep=2)
    assert sqlite3.connect(p).execute("SELECT COUNT(*) FROM offers").fetchone()[0] == 1
    assert [k["plik"] for k in admin.kopie_bazy(tmp_path / "kopie")][0] == p.name
    assert len(admin.kopie_bazy(tmp_path / "kopie")) == 2
    assert admin.magazyn(db.DB_PATH)["baza_mb"] > 0


def test_journal_collects_all_sources(conn, monkeypatch):
    from src import dziennik
    run(conn, dump([ad(1, 300)], datetime.now(timezone.utc).isoformat(timespec="seconds")), "a")
    admin.decide(conn, 1, "podejrzana", kto="Ola")
    dziennik.blad("test", ValueError("coś nie tak"))
    powiadomienia._log_sent("aktualizacje", "🔄 liczby", True)
    ev = admin.dziennik(conn, 1)
    kinds = {e["rodzaj"] for e in ev}
    assert {"import", "poprawki", "bledy", "discord"} <= kinds
    assert next(e for e in ev if e["rodzaj"] == "bledy")["co"] == "test: ValueError: coś nie tak"
    assert dziennik.path().parent == db.DB_PATH.parent


def test_receiver_errors_go_to_journal(conn):
    from http.server import ThreadingHTTPServer

    from src import dziennik
    srv = ThreadingHTTPServer(("127.0.0.1", 0), odbiornik.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}/check-results", data=b"to nie json",
                                     headers={"Content-Type": "application/json"}, method="POST")
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(req)
    finally:
        srv.shutdown()
    assert dziennik.bledy()[0]["gdzie"] == "odbiornik /check-results"


def test_stan_danych_jedno_zrodlo(conn):
    """Z-2.5: jedno źródło świeżości – 21,6 h -> „22 h”, czerwony, „nieaktualne”, akcja update; to samo zaokrąglenie
    w ago(); świeże dane -> zielony."""
    run(conn, dump([ad(1, 300)], T0.isoformat()), "a")
    s = admin.stan_danych(conn, T0 + timedelta(hours=21.6))
    assert s["kolor"] == "🔴" and s["poziom"] == "nieaktualne" and "22 h" in s["tekst"] and "update" in s["akcja"]
    assert admin.wiek_tekst(21.6) == "22 h" and admin.ago(T0, T0 + timedelta(hours=21.6)) == "22 h temu"
    ok = admin.stan_danych(conn, T0 + timedelta(minutes=30))
    assert ok["kolor"] == "🟢" and ok["akcja"] == "wszystkie działy aktualne" and ok["wiek_h"] == 0.5
    assert admin.stan_danych(conn, T0 + timedelta(hours=5))["kolor"] == "🟡"
