"""Wejście na ogłoszenie OLX: skrypt pyta odbiornik o ofertę po numerze z adresu i odsyła wynik sprawdzenia."""
from src import odbiornik
from test_aktualizacje import ad, conn, dump, run  # noqa: F401 – fixture conn wycisza Discord i klucze AI


def _token(conn, oid):
    url = conn.execute("SELECT url FROM offers WHERE id = ?", (oid,)).fetchone()[0]
    return url.rsplit("-ID", 1)[1].removesuffix(".html")


def _with_token(i, price):
    a = ad(i, price)
    a["url"] = f"https://www.olx.pl/d/oferta/dysk-ssd-samsung-CID99-IDab{i}Cd.html"
    return a


def test_lookup_by_url_token_is_exact(conn):
    run(conn, dump([_with_token(1, 300), _with_token(2, 400)], "2026-11-04T10:00:00+00:00"), "a")
    assert odbiornik.offer_by_token("ab1Cd") == {"id": 1, "active": True}
    assert odbiornik.offer_by_token("AB1CD") == {"id": None}            # wielkość liter ma znaczenie
    assert odbiornik.offer_by_token("ab*") == {"id": None}              # bez znaków wzorca
    assert odbiornik.offer_by_token("zzz") == {"id": None}


def test_visit_gone_marks_inactive_and_logs_event(conn):
    run(conn, dump([_with_token(1, 300), _with_token(2, 400)], "2026-11-04T10:00:00+00:00"), "a")
    out = odbiornik.visit_results({"results": [{"id": 1, "status": "gone"}]})
    assert "zniknęło" in out["zmiana"]
    assert conn.execute("SELECT active FROM offers WHERE id = 1").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM offer_events WHERE offer_id = 1 AND event = 'zniknela'").fetchone()[0] == 1
    assert odbiornik.visit_results({"results": [{"id": 1, "status": "gone"}]})["zmiana"] == ""   # drugi raz bez zmian


def test_visit_price_change_and_unknown_ignored(conn):
    run(conn, dump([_with_token(2, 400)], "2026-11-04T10:00:00+00:00"), "a")
    out = odbiornik.visit_results({"results": [{"id": 2, "status": "active", "price": 350}]})
    assert "400 → 350" in out["zmiana"]
    assert conn.execute("SELECT price FROM offers WHERE id = 2").fetchone()[0] == 350
    assert odbiornik.visit_results({"results": [{"id": 2, "status": "unknown"}]})["zmiana"] == ""


def test_http_routes(conn):
    import json
    import threading
    import urllib.request
    from http.server import ThreadingHTTPServer
    run(conn, dump([_with_token(1, 300)], "2026-11-04T10:00:00+00:00"), "a")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), odbiornik.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        got = json.loads(urllib.request.urlopen(base + "/oferta?token=ab1Cd").read())
        assert got == {"id": 1, "active": True}
        req = urllib.request.Request(base + "/odwiedzone", data=json.dumps({"results": [{"id": 1, "status": "gone"}]})
                                     .encode(), headers={"Content-Type": "application/json"}, method="POST")
        assert "zniknęło" in json.loads(urllib.request.urlopen(req).read())["zmiana"]
    finally:
        srv.shutdown()
