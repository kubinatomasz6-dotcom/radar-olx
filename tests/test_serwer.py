"""Serwer online: odbiornik za Caddy wymaga klucza X-Radar-Token, panel na tym samym serwerze – nie."""
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from src import odbiornik
from test_aktualizacje import conn  # noqa: F401


@pytest.fixture
def base(conn, monkeypatch):
    monkeypatch.setenv("RADAR_TOKEN", "tajny-klucz")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), odbiornik.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def _get(url, **headers):
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=10)


def test_internet_request_needs_token(base):
    with pytest.raises(urllib.error.HTTPError) as e:
        _get(base + "/status", **{"X-Forwarded-For": "1.2.3.4"})
    assert e.value.code == 401
    with pytest.raises(urllib.error.HTTPError):
        _get(base + "/status", **{"X-Forwarded-For": "1.2.3.4", "X-Radar-Token": "zly"})
    ok = json.loads(_get(base + "/status", **{"X-Forwarded-For": "1.2.3.4", "X-Radar-Token": "tajny-klucz"}).read())
    assert ok["ok"]


def test_local_panel_needs_no_token(base):
    assert json.loads(_get(base + "/status?panel=1").read())["ok"]


def test_async_import_answers_at_once_and_imports_in_background(base, conn):
    from test_aktualizacje import ad, dump
    body = {"id": "x1", "part": 0, "parts": 1, "async": True,
            "meta": {**dump([], "2026-11-04T10:00:00+00:00"), "ads": []}, "ads": [ad(1, 300), ad(2, 400)]}
    req = urllib.request.Request(base + "/import-part", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    res = json.loads(urllib.request.urlopen(req, timeout=10).read())
    assert res["przyjeto"] and res["ofert_w_pliku"] == 2 and "nowe" not in res
    odbiornik.KOLEJKA.join()                                   # wątek w tle skończył import
    assert conn.execute("SELECT COUNT(*) FROM offers WHERE active = 1").fetchone()[0] == 2
    st = json.loads(_get(base + "/status?panel=1").read())
    assert st["w_tle"]["zrobione"] >= 1 and st["w_tle"]["w_kolejce"] == 0


def test_wal_mode(conn):
    assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"


def test_post_also_protected(base):
    req = urllib.request.Request(base + "/import", data=b"{}", method="POST",
                                 headers={"Content-Type": "application/json", "X-Forwarded-For": "1.2.3.4"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req, timeout=10)
    assert e.value.code == 401
