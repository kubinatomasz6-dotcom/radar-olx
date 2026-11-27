"""DeepSeek jako dostawca analizy AI + automatyczne sprawdzanie możliwie opłacalnych (bez prawdziwego API)."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from src import llm, powiadomienia, sprawdzanie
from test_aktualizacje import ad, conn, dump, run  # noqa: F401 – fixture conn wycisza Discord

ANSWER = {"ze_zdjec": {"zdjecia_wlasne": "tak", "marka": "Samsung", "pojemnosc_gb": 1000, "kondycja_proc": 98},
          "ocena_ceny": "Tanio.", "zgodnosc_z_ogloszeniem": "Zgodne.", "ryzyka": ["brak paragonu"], "werdykt": "NEGOCJUJ", "proponowana_cena_zl": "230",
          "uzasadnienie": "Dobra cena, zdjęcia własne."}


def fake_deepseek(monkeypatch, answer=ANSWER):
    got = {}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def do_POST(self):
            got["auth"] = self.headers["Authorization"]
            got["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            out = json.dumps({"model": "deepseek-flash", "choices": [{"message": {"content": json.dumps(answer)}}],
                              "usage": {"prompt_tokens": 8000, "completion_tokens": 600}}).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(out))); self.end_headers()
            self.wfile.write(out)

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("AI_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test")
    monkeypatch.setenv("DEEPSEEK_API_URL", f"http://127.0.0.1:{srv.server_port}/chat/completions")
    return got, srv


def test_to_deepseek_format(conn, monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "deepseek")
    a = ad(1, 300)
    a["photos"] = [{"link": "https://x.olxcdn.com/{width}x{height}.jpg", "width": 2000, "height": 1000}]
    run(conn, dump([a], "2026-11-04T10:00:00+00:00"), "a")
    p = llm.to_deepseek(llm.build_request(conn, 1))
    assert p["model"] == "deepseek-flash" and p["response_format"] == {"type": "json_object"}
    assert p["messages"][0]["role"] == "system" and "json" in p["messages"][0]["content"].lower()
    user = p["messages"][1]["content"]
    assert user[0] == {"type": "image_url", "image_url": {"url": "https://x.olxcdn.com/1568x784.jpg"}}
    assert user[-1]["type"] == "text" and "OPIS SPRZEDAWCY" in user[-1]["text"]


def test_analyze_with_deepseek(conn, monkeypatch):
    run(conn, dump([ad(1, 300)], "2026-11-04T10:00:00+00:00"), "a")
    got, srv = fake_deepseek(monkeypatch)
    out = llm.analyze(conn, 1)
    srv.shutdown()
    assert got["auth"] == "Bearer sk-test"
    d = out["data"]
    assert d["werdykt"] == "NEGOCJUJ" and d["proponowana_cena_zl"] == 230           # "230" -> 230
    assert d["ze_zdjec"]["godziny_pracy"] is None and d["pytania_do_sprzedawcy"] == []   # brakujące pola uzupełnione
    assert out["cost_usd"] == round((8000 * 0.30 + 600 * 1.20) / 1e6, 4)
    assert llm.last_analysis(conn, 1)["data"]["uzasadnienie"].startswith("Dobra cena")


def test_profile_prompt():
    assert "koparce" in llm.system_prompt("karty_graficzne") and "CrystalDiskInfo" in llm.system_prompt("dyski")


def test_check_and_post_only_kupuj_to_hot(conn, monkeypatch):
    """Na 🔥 tylko KUPUJ (osobna wiadomość); NEGOCJUJ – jedna krótka linijka na kanale agenta."""
    run(conn, dump([ad(1, 300), ad(2, 250)], "2026-11-04T10:00:00+00:00"), "a")
    sent, calls = [], []
    monkeypatch.setattr(powiadomienia, "send_discord", lambda text, kanal="stan": sent.append((kanal, text)) or True)
    monkeypatch.setattr(powiadomienia, "send_discord_embed", lambda *a, **k: True)
    verdicts = {1: dict(ANSWER, werdykt="KUPUJ"), 2: dict(ANSWER, werdykt="NEGOCJUJ", proponowana_cena_zl=230,
                                                          uzasadnienie="Brak SMART, cena za wysoka.")}
    monkeypatch.setattr(llm, "analyze", lambda c, oid, **k: calls.append(oid) or {"data": verdicts[oid]})
    offers = [{"id": i, "event": "nowa", "title": f"Dysk {i}", "url": f"https://olx/x-{i}", "price": 300.0, "old": None,
               "per_tb": 300.0, "vs": None, "deliv": 1, "city": "Kraków", "local": False, "prof": "dyski"} for i in (1, 2)]
    sprawdzanie.check_and_post(offers, "dzial_dyski_swietne")
    hot = [t for k, t in sent if k == "dzial_dyski_swietne"]
    agent = [t for k, t in sent if k == "dzial_dyski_analizy"]
    assert calls == [1, 2] and len(hot) == 1 and hot[0].startswith("🟢 **KUPUJ**")
    rejected = next(t for t in agent if t.startswith("🔻"))
    assert "x-2)" in rejected and "opłacalne dopiero za ≤ 230 zł" in rejected and "Brak SMART" in rejected
    assert len(rejected.splitlines()) == 2                                  # nagłówek + 1 krótka linijka


def test_sections_use_ai_when_enabled(conn, monkeypatch):
    """Z włączonym AI dział idzie przez ranking: selekcja listy i pełne analizy (ranking.pipeline_async)."""
    from src import ranking
    queued = []
    monkeypatch.setattr(powiadomienia, "send_discord", lambda *a, **k: True)
    monkeypatch.setattr(powiadomienia, "send_discord_image", lambda *a, **k: True)
    monkeypatch.setattr(sprawdzanie, "enabled", lambda: True)
    monkeypatch.setattr(ranking, "pipeline_async", lambda prof: queued.append(prof))
    monkeypatch.setenv("DISCORD_WEBHOOK_DZIAL_DYSKI_STAN", "https://example.invalid/a")
    monkeypatch.setattr(powiadomienia, "pref_city", lambda: "Kraków")
    run(conn, dump([ad(1, 300), ad(2, 400)], "2026-11-04T10:00:00+00:00"), "a")
    assert queued == ["dyski"]


def test_ranking_triage_and_deep_queue(conn, monkeypatch):
    """Kandydaci wg zysku -> selekcja (1 zapytanie) -> NIE wypada z rankingu, TAK idzie do pełnej analizy."""
    from src import ranking, wycena
    monkeypatch.setattr(powiadomienia, "pref_city", lambda: "Kraków")
    ads = [ad(i, 500) for i in range(1, 11)] + [ad(11, 300, "Dysk SSD Samsung 870 EVO 1TB okazja"),
                                                  ad(12, 350, "Dysk SSD Samsung 870 EVO 1TB tanio")]
    run(conn, dump(ads, "2026-11-04T10:00:00+00:00"), "a")
    c = ranking.candidates(conn, "dyski")
    assert [o["id"] for o in c] == [11, 12] and c[0]["zysk"] > c[1]["zysk"]          # wg zysku w zł
    asked = []

    def fake_post(payload, timeout):
        asked.append(payload)
        ans = {"oceny": [{"id": 11, "decyzja": "TAK", "powod": "dobra cena"},
                         {"id": 12, "decyzja": "NIE", "powod": "podejrzany opis"}]}
        return {"model": "deepseek-flash", "choices": [{"message": {"content": json.dumps(ans)}}],
                "usage": {"prompt_tokens": 1000, "completion_tokens": 200}}

    monkeypatch.setenv("AI_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test")
    monkeypatch.setattr(llm, "_post_deepseek", fake_post)
    tri = ranking.to_triage(conn, "dyski", 20)
    llm.triage(conn, tri)
    wycena.apply_ai(conn)
    assert len(asked) == 1 and '"id": 12' in asked[0]["messages"][1]["content"]       # jedna lista, jedno zapytanie
    assert [o["id"] for o in ranking.candidates(conn, "dyski")] == [11]                # NIE wypada
    assert [o["id"] for o in ranking.to_check(conn, "dyski", 10)] == [11]              # TAK -> pełna analiza
    assert ranking.to_triage(conn, "dyski", 20) == []                                   # nie pytamy drugi raz
    msg = ranking.message(conn, "dyski")
    assert "1. ✅ [Dysk SSD Samsung 870 EVO 1TB okazja]" in msg and "zysk **+" in msg
    assert sprawdzanie.spent_today(conn) > 0                                            # koszt selekcji w limicie

def test_agent_channel_cards_and_summary(conn, monkeypatch):
    """Pełna karta tylko dla KUPUJ; ODPUŚĆ krótko; na koniec podsumowanie porcji."""
    run(conn, dump([ad(1, 300), ad(2, 250)], "2026-11-04T10:00:00+00:00"), "a")
    sent, cards = [], []
    monkeypatch.setattr(powiadomienia, "send_discord", lambda text, kanal="stan": sent.append((kanal, text)) or True)
    monkeypatch.setattr(powiadomienia, "send_discord_embed",
                        lambda embeds, kanal, content="": cards.append((kanal, embeds[0])) or True)
    answers = {1: dict(ANSWER, werdykt="KUPUJ"), 2: dict(ANSWER, werdykt="ODPUŚĆ", uzasadnienie="Podróbka.")}
    monkeypatch.setattr(llm, "analyze", lambda c, oid, **k: {"data": answers[oid], "model": "deepseek-flash",
                                                             "cost_usd": 0.004})
    offers = [{"id": i, "event": "nowa", "title": f"Dysk {i}", "url": f"https://olx/x-{i}", "price": 300.0, "old": None,
               "per_tb": 300.0, "vs": -20.0, "deliv": 1, "city": "Kraków", "local": False, "prof": "dyski"} for i in (1, 2)]
    sprawdzanie.check_and_post(offers, "dzial_dyski_swietne")
    assert [k for k, _ in cards] == ["dzial_dyski_analizy"]                 # karta tylko dla KUPUJ
    e = cards[0][1]
    assert e["color"] == sprawdzanie.COLORS["KUPUJ"] and e["url"].endswith("x-1.html")
    assert all(len(f["value"]) <= 1024 for f in e["fields"])
    agent = [t for k, t in sent if k == "dzial_dyski_analizy"]
    assert any(t.startswith("🔻") and "🔴 [Dysk 2]" in t and "Podróbka." in t for t in agent)
    summary = [t for t in agent if t.startswith("📋")]
    assert len(summary) == 1 and "🟢 1" in summary[0] and "🔴 1" in summary[0]


def test_ai_verdict_corrects_profitability(conn):
    """NEGOCJUJ/ODPUŚĆ zdejmują opłacalność (ocena droga, flaga, cena docelowa); po zmianie ceny werdykt nie działa."""
    import json as _j
    from src import db, extract, jakosc
    from test_aktualizacje import sold_history
    sold_history(conn)                                                       # wartość z cen sprzedaży: 300 zł
    run(conn, dump([ad(i, 300) for i in range(1, 11)] + [ad(11, 200, "Dysk SSD Samsung 870 EVO 1TB okazja")],
                   "2026-11-04T10:00:00+00:00"), "a")
    assert conn.execute("SELECT score FROM features WHERE offer_id = 11").fetchone()[0] == "swietna"
    neg = dict(ANSWER, werdykt="NEGOCJUJ", proponowana_cena_zl=150, _meta={"cena": 200})
    conn.execute("INSERT INTO llm_analyses VALUES (11, ?, 'deepseek-flash', ?)", (db.now_iso(), _j.dumps(neg)))
    extract.market_pass(conn, extract.load_config())
    score, flags, target = conn.execute("SELECT score, flags, target_price FROM features WHERE offer_id = 11").fetchone()
    assert score == "droga" and "ai_negocjuj" in flags and target == 150 and "ai_negocjuj" in jakosc.HOT_BAD
    conn.execute("UPDATE offers SET price = 140 WHERE id = 11")            # obniżka -> stary werdykt nieaktualny
    extract.market_pass(conn, extract.load_config())
    score, flags = conn.execute("SELECT score, flags FROM features WHERE offer_id = 11").fetchone()
    assert "ai_" not in flags and score == "swietna"


def test_fix_keys_typos():
    d = llm._fix_keys({"ocena_cena": "tanio", "werdykt": "KUPUJ", "smiec": 1,
                       "ze_zdjec": {"kondycja_procent": 98, "marka": "X"}}, llm.SCHEMA)
    assert d["ocena_ceny"] == "tanio" and "smiec" not in d and d["ze_zdjec"]["kondycja_proc"] == 98


def test_deepseek_retry_when_fields_missing(conn, monkeypatch):
    """Pierwsza odpowiedź bez oceny ceny -> druga szansa z listą brakujących pól; koszt liczy oba zapytania."""
    run(conn, dump([ad(1, 300)], "2026-11-04T10:00:00+00:00"), "a")
    first = {k: v for k, v in ANSWER.items() if k != "ocena_ceny"}
    calls = []

    def fake(payload, timeout):
        calls.append(payload)
        ans = first if len(calls) == 1 else ANSWER
        return {"model": "deepseek-flash", "choices": [{"message": {"content": json.dumps(ans)}}],
                "usage": {"prompt_tokens": 1000, "completion_tokens": 100}}

    monkeypatch.setenv("AI_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test")
    monkeypatch.setattr(llm, "_post_deepseek", fake)
    out = llm.analyze(conn, 1)
    assert len(calls) == 2 and "ocena_ceny" in calls[1]["messages"][-1]["content"]
    assert out["data"]["ocena_ceny"] == "Tanio." and out["data"]["_meta"]["input_tokens"] == 2000
    assert '"ocena_ceny"' in calls[0]["messages"][0]["content"]          # wzór z dokładnymi kluczami w prompcie
