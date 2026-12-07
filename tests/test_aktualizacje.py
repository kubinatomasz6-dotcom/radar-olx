"""Hourly update pipeline: changes between updates, stats, Discord message, receiver."""
import json
import threading
import urllib.request

import pytest

from src import db, importer, karta, odbiornik, powiadomienia


def ad(i, price, title=None, cat=2182, created="2026-11-04T10:00:00+01:00"):
    return {"id": i, "title": title or f"Dysk SSD Samsung 870 EVO 1TB nr {i}", "url": f"https://www.olx.pl/d/oferta/x-{i}.html",
            "description": "Sprzedam dysk SSD SATA 2,5", "category": {"id": cat}, "created_time": created,
            "location": {"city": {"name": "Kraków"}}, "delivery": {"rock": {"active": True, "mode": "BuyWithDelivery"}},
            "params": [{"key": "price", "value": {"value": price, "currency": "PLN"}},
                       {"key": "state", "value": {"label": "Używane"}}], "photos": []}


def dump(ads, ts, complete=True, mode="full", profil="dyski"):
    return {"profil": profil, "mode": mode, "complete": complete, "finishedAt": ts, "ads": ads}


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(importer, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(odbiornik, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "")
    for k in ("STAN", "OBSERWOWANE", "SWIETNE", "KOMPUTERY", "STATUS", "AKTUALNOSC"):
        monkeypatch.setenv(f"DISCORD_WEBHOOK_{k}", "")           # testy nigdy nie piszą na prawdziwy Discord
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "")                  # ani nie zmieniają nazw kanałów-liczników
    for k in [k for k in __import__('os').environ if k.startswith("DISCORD_")]:
        monkeypatch.setenv(k, "")                              # też kanały działów z prawdziwego .env
    for k in ("DEEPSEEK_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(k, "")                              # ani nie płacą za prawdziwe analizy AI
    from src import aktualnosc                                 # testy mechanizmu sprawdzania: włączony (w config 16.11
    real = aktualnosc._cfg                                     # wyłączony – OLX odpowiada 403)
    monkeypatch.setattr(aktualnosc, "_cfg", lambda: {**real(), "sprawdzanie_pojedynczych": True, "watch_every_min": 60})
    c = db.connect()
    yield c
    c.close()


def run(conn, d, name):
    return importer.run_pipeline(conn, [(d, name)], quiet=True)[0]


def sold_history(conn, n=10, price=300, title="Dysk SSD Samsung 870 EVO 1TB sprzedany {}", start=900):
    """Historia sprzedaży: n ogłoszeń znika przy pełnym skanie (zdjęte przed wygaśnięciem = sprzedane). Wycena
    liczy wartość z cen SPRZEDAŻY – bez tego ma tylko szacunek z ofert (pewność niska)."""
    run(conn, dump([ad(start + i, price, title.format(i)) for i in range(n)], "2026-11-04T08:00:00+00:00"), "s1")
    run(conn, dump([ad(start + n, price, title.format("x"))], "2026-11-04T09:00:00+00:00"), "s2")


def test_events_across_updates(conn):
    r1 = run(conn, dump([ad(1, 300), ad(2, 400), ad(3, 500)], "2026-11-04T10:00:00+00:00"), "a")
    assert r1["events"]["nowa"] == 3

    # szybka: nowa oferta + obniżka; brak informacji o zniknięciach
    r2 = run(conn, dump([ad(4, 250), ad(2, 350)], "2026-11-04T11:00:00+00:00", complete=False, mode="quick"), "b")
    assert (r2["events"]["nowa"], r2["events"]["obnizka"], r2["events"].get("zniknela", 0)) == (1, 1, 0)
    assert conn.execute("SELECT COUNT(*) FROM offers WHERE active = 1").fetchone()[0] == 4

    # pełna bez oferty 1 -> zniknęła; oferta 3 drożeje
    r3 = run(conn, dump([ad(2, 350), ad(3, 550), ad(4, 250)], "2026-11-04T12:00:00+00:00"), "c")
    assert (r3["events"]["zniknela"], r3["events"]["podwyzka"], r3["events"].get("nowa", 0)) == (1, 1, 0)
    assert conn.execute("SELECT active FROM offers WHERE id = 1").fetchone()[0] == 0

    # oferta 1 wraca
    r4 = run(conn, dump([ad(1, 300), ad(2, 350), ad(3, 550), ad(4, 250)], "2026-11-04T13:00:00+00:00"), "d")
    assert r4["events"]["wrocila"] == 1

    st = conn.execute("SELECT run_ts, n_active, n_new, n_removed, n_disks, n_ssd FROM run_stats ORDER BY run_ts").fetchall()
    assert [tuple(x)[1:] for x in st] == [(3, 3, 0, 3, 3), (4, 1, 0, 4, 4), (3, 0, 1, 3, 3), (4, 0, 0, 4, 4)]
    kinds = conn.execute("SELECT event, COUNT(*) FROM offer_events GROUP BY 1").fetchall()
    assert dict(kinds) == {"nowa": 4, "obnizka": 1, "zniknela": 1, "podwyzka": 1, "wrocila": 1}


def test_offer_keeps_profile_of_its_category(conn):
    # karta graficzna znaleziona przez frazę "ssd" w profilu dyski należy do profilu karty_graficzne
    run(conn, dump([ad(10, 900, "RTX 3060 + gratis ssd", cat=2184)], "2026-11-04T10:00:00+00:00"), "a")
    assert conn.execute("SELECT profile FROM offers WHERE id = 10").fetchone()[0] == "karty_graficzne"


def test_discord_message(conn, monkeypatch):
    run(conn, dump([ad(1, 300), ad(2, 400)], "2026-11-04T10:00:00+00:00"), "a")
    r = run(conn, dump([ad(3, 380), ad(1, 280), ad(2, 400)], "2026-11-04T11:00:00+00:00"), "b")
    msg = powiadomienia.build_message(conn, [r])
    assert "**+1 nowych** względem poprzedniej aktualizacji" in msg
    assert "❌ 0 zniknęło" in msg and "📉 1 taniej" in msg and "📈 0 drożej" in msg
    assert "aktywnych **3** (+1)" in msg and "Stan ogłoszeń OLX" in msg
    assert "https://www.olx.pl/d/oferta/x-3.html" not in msg             # okazje domyślnie wyłączone
    monkeypatch.setattr(powiadomienia, "show_deals", lambda: True)
    msg = powiadomienia.build_message(conn, [r])
    assert "https://www.olx.pl/d/oferta/x-3.html" in msg                 # nowa okazja (380 zł/TB) z linkiem
    assert "~~300~~ → 280 zł" in msg                                      # obniżka z przekreśloną ceną


def test_discord_send_uses_webhook(conn, monkeypatch):
    got = {}

    class H(__import__("http.server").server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def do_POST(self):
            got["type"] = self.headers["Content-Type"]
            got["body"] = self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(204); self.end_headers()

    srv = __import__("http.server").server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", f"http://127.0.0.1:{srv.server_port}/hook")
    run(conn, dump([ad(1, 300)], "2026-11-04T10:00:00+00:00"), "a")
    assert got == {}                                             # import nie wysyła stanu / ofert (Discord = informacje)
    monkeypatch.setenv("DISCORD_WEBHOOK_OGLOSZENIA", f"http://127.0.0.1:{srv.server_port}/hook")
    assert powiadomienia.send_discord("📢 test", "ogloszenia")
    srv.shutdown()
    assert got["type"].startswith("application/json") and json.loads(got["body"])["content"] == "📢 test"


def test_status_card_png(conn):
    run(conn, dump([ad(1, 300), ad(2, 400)], "2026-11-04T10:00:00+00:00"), "a")
    runs = [{"run_ts": "2026-11-04T10:00:00+00:00", "profile": "dyski", "complete": True,
             "events": {"nowa": 2}, "stats": {"n_active": 2, "median_ssd_tb": 400.0}}]
    png = karta.render(conn, runs, "Kraków", lambda r: (2, 1, 0))
    assert png is None or png.startswith(b"\x89PNG")


def test_discord_only_info_channels(conn, monkeypatch):
    """Discord = tylko informacje: stare kanały ofert / działów nic nie wysyłają, nawet z adresem w .env."""
    for k in ("STAN", "SWIETNE", "OBSERWOWANE", "DZIAL_DYSKI_STAN", "DZIAL_DYSKI_SWIETNE", "URL"):
        monkeypatch.setenv(f"DISCORD_WEBHOOK_{k}", "https://example.invalid/hook")
    for k in ("stan", "swietne", "obserwowane", "dzial_dyski_stan", "dzial_dyski_swietne", "komputery", "aktualnosc"):
        assert powiadomienia.webhook_for(k) == ""
    monkeypatch.setenv("DISCORD_WEBHOOK_AKTUALIZACJE", "https://example.invalid/info")
    assert powiadomienia.webhook_for("aktualizacje") == "https://example.invalid/info"


def test_receiver_roundtrip(conn):
    srv = odbiornik.make_server(0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    status = json.loads(urllib.request.urlopen(base + "/status").read())
    assert status["ok"]
    body = json.dumps(dump([ad(1, 300), ad(2, 400)], "2026-11-04T10:00:00+00:00")).encode()
    req = urllib.request.Request(base + "/import", data=body, headers={"Content-Type": "application/json"})
    out = json.loads(urllib.request.urlopen(req).read())
    srv.shutdown()
    assert out["ok"] and out["nowe"] == 2 and out["aktywnych"] == 2 and out["pelna"]


def test_watchlist_alerts(conn):
    run(conn, dump([ad(1, 300), ad(2, 400), ad(5, 500)], "2026-11-04T10:00:00+00:00"), "a")
    conn.execute("INSERT INTO watchlist (offer_id, added_at, price_when_added) VALUES (1, 'x', 300), (2, 'x', 400)")
    conn.execute("INSERT INTO watchlist (offer_id, added_at, status) VALUES (5, 'x', 'kupione')")
    r = run(conn, dump([ad(1, 250)], "2026-11-04T11:00:00+00:00"), "b")     # pełne: 2 i 5 zniknęły
    msg = powiadomienia.build_message(conn, [r])
    assert "⭐ **Obserwowane:**" in msg
    assert "taniej: ~~300~~ → **250 zł**" in msg
    assert "x-2.html) – ❌ zniknęło" in msg
    assert "x-5.html) – ❌" not in msg                                     # kupione – bez alertu


def test_seller_and_region_columns(conn):
    a = ad(7, 300)
    a.update(location={"city": {"name": "Kraków"}, "region": {"name": "Małopolskie"}},
             user={"id": 42, "name": "Jan", "created": "2015-01-01T00:00:00+01:00"}, business=True)
    run(conn, dump([a], "2026-11-04T10:00:00+00:00", complete=False), "a")
    row = conn.execute("SELECT region, seller_id, seller_name, is_business, seller_since FROM offers WHERE id = 7").fetchone()
    assert tuple(row) == ("Małopolskie", 42, "Jan", 1, "2015-01-01T00:00:00+01:00")


@pytest.mark.parametrize("text,expected", [
    ("Dysk 1TB 100% sprawny, tylko odbiór osobisty.", True),
    ("Odbiór tylko osobisty, proszę nie pytać o przesyłkę", True),
    ("wyłącznie odbiór osobisty w godz. dogodnych", True),
    ("Nie wysyłam. Kontakt telefoniczny", True),
    ("bez możliwości wysyłki", True),
    ("Nie wysyłam za pobraniem.", False),
    ("Nie wysyłamy za pobraniem. Wystawiamy faktury", False),
    ("Odbiór osobisty lub wysyłka OLX", False),
    ("Możliwy tylko odbiór osobisty albo wysyłka", False),
    ("Wysyłka OLX, możliwy odbiór osobisty", False),
])
def test_pickup_only(text, expected):
    from src.lokalizacja import pickup_only
    assert pickup_only("", text) is expected


def test_distance_and_far_pickup():
    from src.lokalizacja import distance_km, far_pickup
    cfg = {"miasto": "Warszawa", "home": (52.2297, 21.0122), "daleko_km": 40}
    krakow = distance_km(50.0647, 19.9450)
    assert 240 < krakow < 260
    assert distance_km(None, 21) is None
    assert far_pickup(True, krakow, "Kraków", cfg)
    assert not far_pickup(True, 15, "Piaseczno", cfg)          # blisko – OK
    assert not far_pickup(False, krakow, "Kraków", cfg)        # wysyła – OK
    assert far_pickup(True, None, "Kraków", cfg) and not far_pickup(True, None, "Warszawa", cfg)


def test_pickup_real_false_positives():
    from src.lokalizacja import far_pickup, pickup_only
    cfg = {"miasto": "Warszawa", "home": (52.2297, 21.0122), "daleko_km": 40}
    assert not pickup_only("", "Zamówienia opłacone odpowiednio wcześnie wysyłamy tego samego dnia.")
    txt = "Tylko odbiór osobisty: Łódź / Warszawa."
    assert pickup_only("", txt) and not far_pickup(True, 120, "Łódź", cfg, txt)


@pytest.mark.parametrize("text,expected", [
    ("Karta do naprawy", True), ("GTX 1080 do serwisu, brak obrazu", True), ("nietestowana, stan nieznany", True),
    ("po naprawie gwarancyjnej", True), ("karta z wadą fabryczną", True), ("błąd 43 w windows", True),
    ("przegrzewa się i wyłącza", True), ("sprzedaję jak jest", True), ("pęknięty PCB", True),
    ("sprzedaję jako uszkodzoną", True), ("karta jest uszkodzona", True), ("26 realokowanych sektorów", True),
    ("idealny do naprawy laptopa", False), ("bez wad, nie była naprawiana", False), ("nigdy nie serwisowana", False),
    ("dysk na części zamienne do innego komputera", False), ("w pełni sprawna, bez wad", False),
    ("nie był naprawiany ani serwisowany", False), ("mogą występować wady o których sprzedający nie wie", False),
    ("odpowiedzialność z tytułu rękojmi za wady fizyczne", False), ("produkt powystawowy, uszkodzone opakowanie", False),
    ("ram serwerowy - nie działa ze zwykłymi płytami", False), ("rozebrałem go na części i wystawiam", False),
    ("do wymiany jednordzeniowych procesorów", False), ("wyciągnięty z laptopa z uszkodzoną matrycą", False),
    ("realokowane sektory: 0", False), ("legalnie działającą firmą", False), ("brak uszkodzonych sektorów", False),
])
def test_damaged_in_text(text, expected):
    from src.jakosc import damaged_in_text
    assert damaged_in_text(text) is expected


def test_pc_profitability_and_dealer(conn):
    """Wartość części komputera z median bazy -> zysk, ocena; handlarz: nowy/gotowiec/totalnie nieopłacalny."""
    ts = "2026-11-04T10:00:00+00:00"
    ads = [ad(100 + i, 400, f"Procesor AMD Ryzen 5 5600 nr {i}", cat=2189) for i in range(5)]
    ads += [ad(200 + i, 1000, f"Karta graficzna MSI RTX 3060 12GB nr {i}", cat=2184) for i in range(5)]
    ads += [ad(300 + i, 160, f"Pamięć RAM DDR4 16GB (2x8GB) 3200MHz nr {i}", cat=2187) for i in range(5)]
    ads += [ad(400 + i, 250, f"Dysk SSD Samsung 870 EVO 1TB nr {i}") for i in range(5)]
    pcs = [ad(500, 1500, "Komputer Ryzen 5 5600 RTX 3060 12GB 16GB RAM DDR4 1TB SSD", cat=1197),
           ad(501, 3000, "Komputer Ryzen 5 5600 RTX 3060 12GB 16GB RAM DDR4 1TB SSD", cat=1197),
           ad(502, 1500, "Nowy komputer gamingowy Ryzen 5 5600 RTX 3060 12GB 16GB DDR4 1TB SSD gwarancja", cat=1197)]
    run(conn, dump(ads + pcs, ts), "a")
    ex = {i: json.loads(e) for i, e in conn.execute("SELECT offer_id, extra FROM features WHERE offer_id >= 500")}
    fl = {i: json.loads(f) for i, f in conn.execute("SELECT offer_id, flags FROM features WHERE offer_id >= 500")}
    # 400 + 1000 + 16 GB × 10 zł + 1 TB × 250 zł + 200 (reszta) = 2010 zł; po 10% kosztów 1809 -> minus koszt zakupu
    # Z DOSTAWĄ (Z-4.1: 1500 + 15 zł Przesyłki OLX) -> zysk 294 zł
    assert ex[500]["czesci"] == {"procesor": 400, "karta": 1000, "RAM": 160, "dyski": 250, "reszta": 200}
    assert ex[500]["wartosc_czesci"] == 2010 and ex[500]["zysk_zl"] == 294 and ex[500]["ocena_rent"] == "oplacalny"
    assert ex[500]["koszt_zl"] == 1515 and ex[500]["dostawa"].startswith("Przesyłka OLX")
    assert "handlarz" not in fl[500]
    assert ex[501]["ocena_rent"] == "nieoplacalny" and any("totalnie" in r for r in ex[501]["handlarz"])
    assert "handlarz" in fl[501] and "handlarz" in fl[502]
    assert any("gotowiec" in r for r in ex[502]["handlarz"])


def test_check_aktualnosci_roundtrip(conn, monkeypatch):
    """Panel -> kolejka -> skrypt pobiera partię -> wyniki: zniknęło / taniej / bez zmian -> podsumowanie."""
    from src import aktualnosc
    sent = []
    monkeypatch.setattr(powiadomienia, "send_discord", lambda text, kanal="stan": sent.append(text) or True)
    run(conn, dump([ad(1, 300), ad(2, 400), ad(3, 500)], "2026-11-04T10:00:00+00:00"), "a")
    assert aktualnosc.enqueue(conn, [1, 2, 3], "panel: test") == 3
    srv = odbiornik.make_server(0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    q = json.loads(urllib.request.urlopen(base + "/check-queue").read())
    assert sorted(q["ids"]) == [1, 2, 3] and q["w_kolejce"] == 3
    res = [{"id": 1, "status": "gone"}, {"id": 2, "status": "active", "price": 350}, {"id": 3, "status": "active", "price": 500}]
    req = urllib.request.Request(base + "/check-results", data=json.dumps({"results": res, "source": "panel: test"}).encode(),
                                 headers={"Content-Type": "application/json"})
    out = json.loads(urllib.request.urlopen(req).read())
    srv.shutdown()
    assert out["w_kolejce"] == 0 and out["podsumowanie"]["checked"] == 3
    assert (out["podsumowanie"]["gone"], out["podsumowanie"]["cheaper"], out["podsumowanie"]["active"]) == (1, 1, 2)
    c2 = db.connect()
    assert c2.execute("SELECT active FROM offers WHERE id = 1").fetchone()[0] == 0
    assert c2.execute("SELECT price FROM offers WHERE id = 2").fetchone()[0] == 350
    ev = {(r[0], r[1]) for r in c2.execute("SELECT offer_id, event FROM offer_events WHERE event IN ('zniknela', 'obnizka')")}
    assert ev == {(1, "zniknela"), (2, "obnizka")}
    assert sent and "Sprawdzono **3**" in sent[-1] and "❌ 1 zniknęło" in sent[-1]   # [0] = podsumowanie importu


def test_hourly_digest_numbers_only(conn, monkeypatch, tmp_path):
    """🔄-aktualizacje: co godzinę same liczby (nowe, zniknęły, taniej, wyłapane opłacalne) – bez linków do ofert."""
    from datetime import datetime, timedelta, timezone
    from src import discord_info
    sent = []
    monkeypatch.setattr(discord_info, "DIGEST_STATE", tmp_path / "d.json")
    monkeypatch.setattr(powiadomienia, "send_discord", lambda text, kanal="stan": sent.append((kanal, text)) or True)
    monkeypatch.setenv("DISCORD_WEBHOOK_AKTUALIZACJE", "https://example.invalid/info")
    monkeypatch.setattr(powiadomienia, "pref_city", lambda: "Kraków")
    run(conn, dump([ad(1, 300), ad(2, 400)], "2026-11-04T10:00:00+00:00"), "a")
    run(conn, dump([ad(1, 280), ad(3, 250)], "2026-11-04T11:00:00+00:00"), "b")
    sent.clear()
    discord_info.DIGEST_STATE.unlink(missing_ok=True)
    now = datetime(2026, 11, 4, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(discord_info, "EVERY_MIN", 24 * 60 * 365)       # okno obejmuje oba importy testu
    since = (now - timedelta(minutes=discord_info.EVERY_MIN)).isoformat()
    text, tot = discord_info.digest(conn, since)
    assert tot["nowe"] >= 1 and tot["zniknely"] == 1 and tot["taniej"] == 1
    assert "olx.pl" not in text and "Dyski" in text and "wyłapano" in text
    assert discord_info.maybe_digest(conn, now) and [k for k, _ in sent] == ["aktualizacje"]
    assert not discord_info.maybe_digest(conn, now + timedelta(minutes=5))          # nie częściej niż co godzinę

def test_receiver_import_in_parts(conn):
    """Duża wysyłka w częściach: części w dowolnej kolejności, import dopiero po ostatniej."""
    srv = odbiornik.make_server(0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    d = dump([ad(i, 300 + i) for i in range(1, 6)], "2026-11-04T10:00:00+00:00")
    meta = {**d, "ads": []}

    def post(body):
        req = urllib.request.Request(base + "/import-part", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        return json.loads(urllib.request.urlopen(req).read())

    a = post({"id": "x1", "part": 1, "parts": 3, "meta": None, "ads": d["ads"][2:4]})
    b = post({"id": "x1", "part": 0, "parts": 3, "meta": meta, "ads": d["ads"][:2]})
    assert a == {"ok": True, "czesc": 2, "z": 3} and b["czesc"] == 1
    out = post({"id": "x1", "part": 2, "parts": 3, "meta": None, "ads": d["ads"][4:]})
    srv.shutdown()
    assert out["ok"] and out["nowe"] == 5 and out["aktywnych"] == 5


def test_receiver_scan_chunks_resume(conn):
    """Pełny skan zapisywany na bieżąco: paczki na dysk, duplikaty scalone, import dopiero na koniec."""
    srv = odbiornik.make_server(0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"

    def call(path, body=None):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json"})
        return json.loads(urllib.request.urlopen(req).read())

    full = dump([ad(1, 300), ad(2, 400), ad(3, 500)], "2026-11-04T10:00:00+00:00")
    a1, a2, a3 = full["ads"]
    assert call("/scan-chunk", {"scan_id": "komp_1", "profil": full["profil"], "ads": [a1, a2]})["zapisane"] == 2
    # "F5": skrypt pyta, ile już jest, i dosyła resztę (a2 drugi raz – z innego przedziału cen)
    assert call("/scan-info?id=komp_1")["zapisane"] == 2
    assert any(w["scan_id"] == "komp_1" for w in call("/status")["w_toku"])
    call("/scan-chunk", {"scan_id": "komp_1", "profil": full["profil"], "ads": [a2, a3]})
    out = call("/scan-finish", {"scan_id": "komp_1", "meta": {**full, "ads": []}})
    status = call("/status")
    srv.shutdown()
    assert out["ok"] and out["ofert_w_pliku"] == 3 and out["nowe"] == 3 and out["pelna"]
    assert status["w_toku"] == [] and status["baza"][full["profil"]]["aktywne"] == 3


def test_receiver_scan_id_is_validated():
    import pytest as _pt
    with _pt.raises(ValueError):
        odbiornik._scan_path("../../etc")


@pytest.mark.parametrize("title, cpu, gpu, ram, ddr, disks", [
    ("Komputer stacjonarny Dell OptiPlex 5090 i5 10505 16GB RAM", "Intel i5-10505", None, 16, "DDR4", []),
    ("Dell OptiPlex 3090 Micro i3-10105T 16GB 256SSD", "Intel i3-10105T", None, 16, "DDR4", []),
    ("Komputer Ryzen 7 3700X/ RTX 2070 Super / 32GB RAM/ 512TB SSD NVMe", "AMD Ryzen 7 3700X", "RTX 2070 Super 8GB", 32, "DDR4", [512]),
    ("Komputer i7-4790K GTX 970 4GB 16GB RAM 3,25TB SSD", "Intel i7-4790K", "GTX 970 4GB", 16, "DDR3", [3250]),
    ("Komputer intel i5 12400 gtx 1650 16 gb ram", "Intel i5-12400", "GTX 1650", 16, "DDR4", []),
    ("Komputer R5 3600 RTX 4060", "AMD Ryzen 5 3600", "RTX 4060 8GB", None, "DDR4", []),
    ("PC R7 7800X3D/B650/RTX4070S/32GB/1TB", "AMD Ryzen 7 7800X3D", "RTX 4070 Super 12GB", 32, "DDR5", []),
    ("I5 6400,SSD 256GB, GTX 750 1GB DDR5,Ram 16 GB DDR3", "Intel i5-6400", "GTX 750", 16, "DDR3", [256]),
    ("Komputer Lenovo SSD Samsung 128GB, DDR4 8 GB", None, None, 8, "DDR4", []),
    ("Gigabyte 1660 Super i5 9400f 16gb", "Intel i5-9400F", "GTX 1660 Super 6GB", 16, "DDR4", []),
])
def test_pc_parse_no_crazy_values(title, cpu, gpu, ram, ddr, disks):
    """Komputery: modele obudów (OptiPlex 5090) to nie karty, literówki w dyskach i RAM nie pompują wyceny."""
    from src.profiles.komputery import extract
    e = extract(title, "", "komputer", [])["extra"]
    assert (e["cpu_key"], e["gpu_key"], e["ram_gb"]) == (cpu, gpu, ram)
    assert e["ddr"] == ddr or (ram is None and cpu is None)
    if disks:
        assert [d["gb"] for d in e["dyski"]] == disks


def test_section_stats(conn):
    from src import statystyki
    run(conn, dump([ad(1, 300), ad(2, 400)], "2026-11-04T10:00:00+00:00"), "a")
    run(conn, dump([ad(1, 280), ad(3, 250)], "2026-11-04T11:00:00+00:00"), "b")
    s = statystyki.collect(conn, "dyski")
    assert s["n_active"] == 2 and s["new_24h"] == 1 and s["gone_24h"] == 1
    png = statystyki.render(conn, "dyski")
    assert png is None or png[1:4] == b"PNG"


def test_synchronizacja_wiele_dzialow_ten_sam_czas(conn):
    """Synchronizacja kategorii z wtyczki: paczka na dział z tym samym finishedAt – każdy dział ma swój przebieg
    (wcześniej kolejny dział nadpisywał poprzedni i strona pokazywała, że reszta działów się nie aktualizuje)."""
    ts = "2026-12-06T19:22:31.597Z"
    d1 = dump([ad(1, 100)], ts, complete=False, mode="quick", profil="dyski")
    d2 = dump([ad(2, 900, title="Karta graficzna RTX 3060", cat=2184)], ts, complete=False, mode="quick", profil="karty_graficzne")
    importer.run_pipeline(conn, [(d1, "a.json"), (d2, "b.json")], quiet=True)
    runs = dict(conn.execute("SELECT profile, started_at FROM scrape_runs").fetchall())
    assert set(runs) == {"dyski", "karty_graficzne"} and len(set(runs.values())) == 2
    assert {p for (p,) in conn.execute("SELECT profile FROM run_stats")} >= {"dyski", "karty_graficzne"}
    importer.run_pipeline(conn, [(d1, "a.json")], quiet=True)                   # ponowny import tej samej paczki
    assert conn.execute("SELECT COUNT(*) FROM scrape_runs WHERE profile = 'dyski'").fetchone()[0] == 1


def test_kontrola_znikniec_dwa_razy_z_rzedu(conn):
    """v3.30: „Tylko nowe” z kontrolą: oferta odświeżona w oknie, której nie ma na liście dwa razy z rzędu -> nieaktywna
    + zdarzenie „zniknęła”. Raz – tylko kandydat (przestawka OLX). Spoza okna i widziane – bez zmian."""
    t = "2026-12-07T{}:00:00+01:00"
    oferty = [ad(1, 100, created=t.format("10")), ad(2, 200, created=t.format("11")), ad(3, 300, created=t.format("05")),
              ad(4, 400, created=t.format("11"))]
    stary = dump(oferty, "2026-12-07T11:00:00.000Z")
    stary["wersja"] = "3.29"
    importer.run_pipeline(conn, [(stary, "stary.json")], quiet=True)
    d0 = dump([], "2026-12-07T11:10:00.000Z", complete=False, mode="quick")
    d0["kontrola"] = {"od": "2026-12-07T08:00:00+00:00", "do": "2026-12-07T11:10:00.000Z", "ids": []}
    assert "czeka" in importer.run_pipeline(conn, [(d0, "q0.json")], quiet=True)[0]["kontrola"]["pominieto"]
    pelny = dump(oferty + [{**ad(5, 500, created=t.format("10")), "promotion": {"top_ad": True}}], "2026-12-07T11:30:00.000Z")
    pelny["wersja"] = "3.30"
    importer.run_pipeline(conn, [(pelny, "pelny.json")], quiet=True)

    def szybki(ts, ids):
        d = dump([], ts, complete=False, mode="quick")
        d["kontrola"] = {"od": "2026-12-07T08:00:00+00:00", "do": ts, "ids": ids, "pelna_lista": False}
        return importer.run_pipeline(conn, [(d, f"q{ts}.json")], quiet=True)[0]

    aktywne = lambda: {i for (i,) in conn.execute("SELECT id FROM offers WHERE active = 1")} - {5}   # 5 wyróżniona
    r1 = szybki("2026-12-07T12:30:00.000Z", [2])           # brak 1 i 4 (w oknie); 3 sprzed okna
    assert r1["kontrola"]["kandydaci"] == 2 and aktywne() == {1, 2, 3, 4}
    r2 = szybki("2026-12-07T13:30:00.000Z", [2, 4])        # 4 wróciła na listę (przestawka) – zostaje
    assert r2["kontrola"]["usuniete"] == 1 and aktywne() == {2, 3, 4}
    assert conn.execute("SELECT COUNT(*) FROM offer_events WHERE event = 'zniknela' AND offer_id = 1").fetchone()[0] == 1
    assert r2["events"]["zniknela"] == 1
    r3 = szybki("2026-12-07T14:30:00.000Z", [2, 4])
    assert r3["kontrola"]["usuniete"] == 0 and aktywne() == {2, 3, 4}
    assert conn.execute("SELECT active FROM offers WHERE id = 5").fetchone()[0] == 1          # wyróżnionej kontrola nie rusza


def test_kontrola_znikniec_bezpiecznik(conn):
    """Lista bez połowy ofert z okna (zła odpowiedź OLX, błąd) – nic nie usuwamy."""
    oferty = [ad(i, 100 + i, created="2026-12-07T10:00:00+01:00") for i in range(1, 81)]
    pelny = dump(oferty, "2026-12-07T11:30:00.000Z")
    pelny["wersja"] = "3.30"
    importer.run_pipeline(conn, [(pelny, "pelny.json")], quiet=True)
    for ts in ("2026-12-07T12:30:00.000Z", "2026-12-07T13:30:00.000Z"):
        d = dump([], ts, complete=False, mode="quick")
        d["kontrola"] = {"od": "2026-12-07T08:00:00+00:00", "do": ts, "ids": list(range(1, 41))}
        r = importer.run_pipeline(conn, [(d, f"q{ts}.json")], quiet=True)[0]
        assert "bezpiecznik" in r["kontrola"]["pominieto"]
    assert conn.execute("SELECT COUNT(*) FROM offers WHERE active = 1").fetchone()[0] == 80


def test_porzucony_dzial_wylaczony(conn):
    """Oferty działu, którego nikt nie skanuje od tygodnia (np. laptopy), nie wiszą w Radarze jako aktywne."""
    laptop = ad(1, 100, title="Laptop Dell", cat=1199)
    importer.run_pipeline(conn, [(dump([laptop], "2026-11-01T10:00:00.000Z", complete=False, mode="quick", profil="laptopy"), "a.json")],
                          quiet=True)
    importer.run_pipeline(conn, [(dump([ad(2, 200)], "2026-12-07T10:00:00.000Z", complete=False, mode="quick"), "b.json")], quiet=True)
    assert {i for (i,) in conn.execute("SELECT id FROM offers WHERE active = 1")} == {2}
    assert not conn.execute("SELECT COUNT(*) FROM offer_events WHERE event = 'zniknela'").fetchone()[0]
