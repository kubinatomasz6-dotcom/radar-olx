"""Sprawozdanie rynkowe (src/sprawozdanie.py) – fakty z kodu, tekst AI tylko z liczb z faktów. Bez prawdziwego API."""
import json

import pandas as pd

from src import llm, raport, sprawdzanie, sprawozdanie
from test_aktualizacje import conn, sold_history  # noqa: F401 – fixture conn wycisza Discord i klucze AI

NOW = pd.Timestamp("2026-11-05 12:00", tz="Europe/Warsaw")


def _deepseek(monkeypatch, answer, calls):
    monkeypatch.setenv("AI_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test")

    def fake(payload, timeout):
        calls.append(payload)
        facts = json.loads(payload["messages"][1]["content"].split("FAKTY (JSON):\n", 1)[1].split("\n\n", 1)[0])
        return {"model": payload["model"], "usage": {"prompt_tokens": 3000, "completion_tokens": 500},
                "choices": [{"message": {"content": json.dumps(answer(facts, len(calls)), ensure_ascii=False)}}]}
    monkeypatch.setattr(llm, "_post_deepseek", fake)


def _good(f, _n):
    t = f["ten_tydzien"]
    top = f["najczesciej_sprzedawane"][0]
    return {"najwazniejsze": [f"Sprzedało się {t['sprzedane']} dysków.",
                              f"Najczęściej {top['model']}: {top['sprzedanych']} szt. po {top['mediana_ceny']} zł.",
                              f"Historia w bazie obejmuje {f['dni_historii_w_bazie']} dni."],
            "sprzedaz": f"{top['model']} – {top['sprzedanych']} sprzedanych.", "ceny": "Brak porównania z poprzednim tygodniem.",
            "podaz": "Brak danych.", "obnizki": f"Obniżek: {f['ten_tydzien']['obnizki']}.", "nasze": "Brak transakcji.",
            "jakosc": "Bez uwag."}


def test_facts_from_sales_registry(conn):
    sold_history(conn, n=10, price=300)
    f = sprawozdanie.facts(conn, "dyski", NOW)
    assert f["dzial"] == "Dyski" and f["okres"] == {"od": "30.10.2026", "do": "05.11.2026", "dni": 7}
    assert f["ten_tydzien"]["sprzedane"] == 10
    assert f["najczesciej_sprzedawane"][0]["sprzedanych"] == 10
    assert f["najczesciej_sprzedawane"][0]["mediana_ceny"] == 300
    assert f["poprzedni_tydzien"] is None and f["zmiany_cen_tydzien_do_tygodnia"] == []
    json.dumps(f)                                                   # musi dać się zapisać


def test_bad_numbers_ignores_models_dates_and_rounding():
    f = {"okres": {"od": "30.10.2026", "do": "05.11.2026"}, "x": [{"model": "RTX 3060 12GB", "mediana_ceny": 1195},
                                                                 {"model": "B", "zmiana_proc": -4.3}]}
    ok = {"najwazniejsze": ["RTX 3060 12GB po 1 195 zł (30.10–05.11), spadek o 4,3%."], "ceny": "2 modele."}
    assert sprawozdanie.bad_numbers(ok, f) == []
    assert sprawozdanie.bad_numbers({"najwazniejsze": ["średnio 1300 zł, razem 7 szt."]}, f) == ["1300", "7"]


def test_generate_ok_saved_and_counted(conn, monkeypatch):
    sold_history(conn, n=10, price=300)
    calls = []
    _deepseek(monkeypatch, _good, calls)
    rep = sprawozdanie.generate(conn, "dyski", NOW)
    assert rep["status"] == "ok" and rep["bledne"] == [] and len(calls) == 1
    assert "hipotez" in calls[0]["messages"][0]["content"] and "rekomendacji" in calls[0]["messages"][0]["content"]
    assert rep["koszt_usd"] > 0
    row = conn.execute("SELECT status, profile, okres_od FROM sprawozdania").fetchone()
    assert tuple(row) == ("ok", "dyski", "30.10.2026")
    assert sprawdzanie.spent_today(conn) >= rep["koszt_usd"]
    assert sprawozdanie.latest(conn, "dyski")["id"] == rep["id"]
    assert sprawozdanie.short(rep).startswith("📰 **Sprawozdanie rynkowe · Dyski**")


def test_generate_rejects_invented_numbers_after_one_retry(conn, monkeypatch):
    sold_history(conn, n=10, price=300)
    calls = []
    _deepseek(monkeypatch, lambda f, n: {**_good(f, n), "ceny": "Ceny spadły średnio o 17%."}, calls)
    rep = sprawozdanie.generate(conn, "dyski", NOW)
    assert len(calls) == 2 and "17" in calls[1]["messages"][-1]["content"]          # prośba o poprawkę
    assert rep["status"] == "odrzucone" and rep["bledne"] == ["17"]
    assert sprawozdanie.latest(conn, "dyski") is None                              # odrzucone nie jest sprawozdaniem


def test_generate_retry_fixes_numbers(conn, monkeypatch):
    sold_history(conn, n=10, price=300)
    calls = []
    _deepseek(monkeypatch, lambda f, n: {**_good(f, n), "ceny": "Spadek o 17%."} if n == 1 else _good(f, n), calls)
    assert sprawozdanie.generate(conn, "dyski", NOW)["status"] == "ok" and len(calls) == 2


def test_weekly_reuses_recent_report_and_sends_short_text(conn, monkeypatch):
    sold_history(conn, n=10, price=300)
    calls, sent = [], []
    _deepseek(monkeypatch, _good, calls)
    sprawozdanie.generate(conn, "dyski", NOW)                                     # stała data (test zależał od dziś)
    monkeypatch.setattr(raport, "due", lambda p, now=None: True)
    monkeypatch.setattr(raport, "maybe_send", lambda c, p, send: send(b"png"))
    sprawozdanie.weekly("dyski", lambda txt, png: sent.append((txt, png)) or True)
    assert len(calls) == 1                                                         # nie zapłacił drugi raz
    assert sent and sent[0][0].startswith("📰") and sent[0][1] == b"png"


def test_weekly_without_key_sends_charts_only(conn, monkeypatch):
    sent = []
    monkeypatch.setattr(raport, "due", lambda p, now=None: True)
    monkeypatch.setattr(raport, "maybe_send", lambda c, p, send: send(b"png"))
    sprawozdanie.weekly("dyski", lambda txt, png: sent.append(txt) or True)
    assert sent == [""]
