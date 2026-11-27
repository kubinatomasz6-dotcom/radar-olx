"""Kosztorys AI na żądanie (zaznaczone komputery w panelu) – bez prawdziwego API."""
import json

import pytest

from src import llm, sprawdzanie
from test_aktualizacje import ad, conn, dump, run  # noqa: F401 – fixture conn wycisza Discord i klucze AI

PC = "Komputer Ryzen 5 5600 RTX 3060 12GB 16GB RAM DDR4 1TB SSD nr {}"


def _offers(conn):
    run(conn, dump([ad(500 + i, 1500, PC.format(i), cat=1197) for i in range(7)], "2026-11-04T10:00:00+00:00",
                   profil="komputery"), "pc")
    run(conn, dump([ad(1, 300)], "2026-11-04T10:00:00+00:00"), "d")            # dysk – inny dział


def _answer(ids, skip=()):
    return {"komputery": [{"id": i, "kosztorys": [{"czesc": "karta", "model": "RTX 3060 12GB", "wartosc_zl": "900"},
                                                  {"czesc": "procesor", "model": "Ryzen 5 5600", "wartosc_zl": 350},
                                                  {"czesc": "reszta", "model": "płyta, zasilacz, obudowa",
                                                   "wartosc_zl": 400.0}],
                           "pewnosc": "Średnia", "uwagi": "brak modelu zasilacza"} for i in ids if i not in skip]}


def _deepseek(monkeypatch, fake):
    monkeypatch.setenv("AI_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test")
    monkeypatch.setattr(llm, "_post_deepseek", fake)


def _ids(payload):
    return [i["id"] for i in json.loads(payload["messages"][1]["content"].split("LISTA:\n", 1)[1])]


def test_kosztorys_batches_saves_and_counts_cost(conn, monkeypatch):
    _offers(conn)
    calls = []

    def fake(payload, timeout):
        ids = _ids(payload)
        calls.append(ids)
        assert payload["messages"][0]["content"] == llm.KOSZTORYS_SYSTEM and payload["response_format"]
        return {"model": "deepseek-flash", "choices": [{"message": {"content": json.dumps(_answer(ids, skip=(506,)))}}],
                "usage": {"prompt_tokens": 3000, "completion_tokens": 5000}}

    _deepseek(monkeypatch, fake)
    res = llm.kosztorys(conn, list(range(500, 507)) + [1, 999, 500])
    assert sorted(len(c) for c in calls) == [2, 5]                                  # paczki po 5, tylko komputery
    assert sorted(sum(calls, [])) == list(range(500, 507))
    assert set(res["wyniki"]) == set(range(500, 506)) and res["pominiete"] == [1, 999]
    assert any("506" in e for e in res["bledy"])                                     # brak odpowiedzi = błąd, nie zgadujemy
    r = res["wyniki"][500]
    assert r["pewnosc"] == "srednia" and [p["wartosc_zl"] for p in r["kosztorys"]] == [900, 350, 400]
    assert r["_kosztorys"]["suma"] == 1650 and r["_kosztorys"]["zysk"] < 1650 * 0.9  # rachunek liczy kod
    assert res["koszt_usd"] == round(2 * (3000 * 0.30 + 5000 * 1.20) / 1e6, 4)
    last = llm.last_kosztorys(conn, 500)
    assert last["data"]["uwagi"] == "brak modelu zasilacza" and last["price"] == 1500
    assert llm.last_kosztorys(conn, 506) is None
    assert abs(sprawdzanie.spent_today(conn) - res["koszt_usd"]) < 1e-4               # wlicza się do kosztu AI dziś


def test_kosztorys_retries_bad_json_and_needs_key(conn, monkeypatch):
    _offers(conn)
    answers = ["   ", None]

    def fake(payload, timeout):
        text = answers.pop(0) or json.dumps(_answer(_ids(payload)))
        return {"model": "deepseek-flash", "choices": [{"message": {"content": text}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 100}}

    _deepseek(monkeypatch, fake)
    res = llm.kosztorys(conn, [500])
    assert list(res["wyniki"]) == [500] and not res["bledy"] and not answers        # druga próba po pustym JSON-ie
    monkeypatch.setenv("DEEPSEEK_API_KEY", "")
    with pytest.raises(RuntimeError):
        llm.kosztorys(conn, [501])                                                   # bez klucza nic nie wysyłamy
