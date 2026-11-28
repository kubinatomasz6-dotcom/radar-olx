"""✉️ Wiadomość do sprzedawcy pisana przez AI (28.11) – zawsze celuje w niższą cenę.

Model (llm.settings(): DeepSeek albo Claude) dostaje WSZYSTKIE dane o ogłoszeniu (tytuł, opis, stan, cena, dostawa,
ile wisi, historia ceny) i o rynku z naszej bazy (realna cena sprzedaży, mediana ofert, ile tańszych ofert, najtańsza,
cena, przy której zakup się opłaca) i pisze krótką, naturalną wiadomość z konkretną kwotą poniżej ceny.

Argumenty WYŁĄCZNIE z podanych faktów – bez zmyślania wad, innych ofert czy kupców (zmyślone powody wychodzą przy
pierwszym pytaniu sprzedawcy i kończą negocjacje). Bez klucza / przy błędzie API -> szablon z src/wiadomosci.py.
"""
from __future__ import annotations

import json
import urllib.request

from . import llm

SYSTEM = """Jesteś kupującym na OLX, który skupuje używane podzespoły komputerowe. Piszesz do sprzedawcy wiadomość,
której JEDYNYM celem jest kupić taniej niż cena w ogłoszeniu – zawsze, niezależnie od tego, jak dobra jest cena.

Zasady:
- Zawsze zaproponuj KONKRETNĄ kwotę niższą od ceny (kwota startowa jest podana w danych – możesz zejść jeszcze niżej,
  nigdy wyżej), zaokrągloną do pełnych dziesiątek złotych.
- Uzasadnij obniżkę 2–3 najmocniejszymi argumentami wybranymi WYŁĄCZNIE z podanych faktów: realna cena, za jaką ten
  model się sprzedaje; tańsze oferty, które są teraz na OLX; długi czas wiszenia ogłoszenia; wcześniejsze obniżki;
  braki widoczne w opisie (brak gwarancji, pudełka, paragonu, testów, informacji o stanie); koszt wysyłki lub dojazdu;
  stan „używany”. Nie wymyślaj faktów: żadnych nieistniejących wad, ofert, innych kupców ani cen spoza danych.
- Daj sprzedawcy powód, żeby się zgodził: szybka decyzja, płatność od razu, odbiór lub wysyłka jeszcze dziś/jutro.
- Jeśli w opisie brakuje czegoś ważnego dla tego podzespołu (np. temperatury i praca w koparce dla karty, kondycja
  dysku, stan pinów procesora, testy RAM), dopisz JEDNO krótkie pytanie.
- Ton: uprzejmy, rzeczowy, jak zwykła osoba, po polsku, 4–7 zdań, bez emotek, bez nagłówków, bez wypunktowań.
  Nie wspominaj o botach, bazach danych, analizach ani o „zarobku”.
- Zwróć WYŁĄCZNIE treść wiadomości, gotową do wklejenia."""


def kwota_startowa(cena: float, docelowa: float | None, realna: float | None) -> int:
    """Od czego zacząć: niżej z ceny docelowej (przy której się opłaca) i 85% ceny; nie wyżej niż 95% ceny."""
    kandydaci = [cena * 0.85]
    if docelowa and docelowa < cena:
        kandydaci.append(docelowa * 0.95)
    if realna and realna < cena:
        kandydaci.append(realna * 0.85)
    k = min(min(kandydaci), cena * 0.95)
    return int(max(10, round(k / 10) * 10))


def dane_wiadomosci(o: dict, w: dict, m: dict | None) -> dict:
    """Wszystko, co model ma wiedzieć (z src/podglad.dane)."""
    cena = o.get("cena") or 0
    tansze = sorted(k["cena"] for k in (m or {}).get("konkurencja", []) if (k.get("cena") or 0) < cena) if m else []
    hist = o.get("historia_ceny") or []
    return {
        "ogloszenie": {"tytul": o.get("tytul"), "cena_zl": cena, "stan": o.get("stan"), "miasto": o.get("miasto"),
                       "przesylka_olx": bool(o.get("przesylka")), "dni_na_olx": o.get("dni_na_olx"),
                       "historia_ceny": [h.get("cena") for h in hist], "sprzedawca_firma": bool(o.get("firma")),
                       "opis": (o.get("opis") or "")[:2500], "rozpoznane_cechy": o.get("cechy") or {}},
        "rynek_z_naszej_bazy": {
            "model": (m or {}).get("nazwa"), "realna_cena_sprzedazy_zl": (m or {}).get("cena_sprzedazy"),
            "sprzedanych_w_60_dni": (m or {}).get("sprzedazy_60d"), "mediana_cen_ofert_zl": (m or {}).get("mediana_ofert"),
            "ile_tanszych_ofert_teraz": len(tansze), "najtansza_oferta_teraz_zl": tansze[0] if tansze else None,
            "dostawa_lub_dojazd": w.get("dostawa")},
        "kwota_startowa_zl": kwota_startowa(cena, w.get("cena_docelowa"), (m or {}).get("cena_sprzedazy")),
    }


def napisz(o: dict, w: dict, m: dict | None, timeout: float = 60) -> str:
    """Treść wiadomości od AI. Rzuca wyjątek, gdy brak klucza albo API odmówi (panel pokaże wtedy szablon)."""
    ok, why = llm.available()
    if not ok:
        raise RuntimeError(why)
    s = llm.settings()
    dane = json.dumps(dane_wiadomosci(o, w, m), ensure_ascii=False, default=str)
    if s["provider"] == "deepseek":
        payload = {"model": s["model"], "max_tokens": 3000, "temperature": 0.7,
                   "messages": [{"role": "system", "content": SYSTEM},
                                {"role": "user", "content": "Dane ogłoszenia i rynku (JSON):\n" + dane}]}
        r = llm._post_deepseek(payload, timeout)
        tekst = (r.get("choices") or [{}])[0].get("message", {}).get("content") or ""
    else:
        payload = {"model": s["model"], "max_tokens": 900, "system": SYSTEM,
                   "messages": [{"role": "user", "content": "Dane ogłoszenia i rynku (JSON):\n" + dane}]}
        req = urllib.request.Request(s["url"], data=json.dumps(payload).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json", "x-api-key": s["api_key"],
                                              "anthropic-version": "2023-06-01"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            r = json.loads(resp.read().decode("utf-8"))
        tekst = "".join(b.get("text", "") for b in r.get("content", []) if b.get("type") == "text")
    tekst = tekst.strip().strip('"').strip()
    if not tekst:
        raise RuntimeError("AI zwróciło pustą odpowiedź")
    return tekst
