"""✉️ Wiadomość do sprzedawcy pisana przez AI (28.11) – zawsze celuje w niższą cenę.

Model (llm.settings(): DeepSeek albo Claude) dostaje WSZYSTKIE dane o ogłoszeniu (tytuł, opis, stan, cena, dostawa,
ile wisi, historia ceny) i o rynku z naszej bazy (realna cena sprzedaży, mediana ofert, ile tańszych ofert, najtańsza,
cena, przy której zakup się opłaca) i pisze krótką, naturalną wiadomość z konkretną kwotą poniżej ceny.

Argumenty WYŁĄCZNIE z podanych faktów – bez zmyślania wad, innych ofert czy kupców (zmyślone powody wychodzą przy
pierwszym pytaniu sprzedawcy i kończą negocjacje). Bez klucza / przy błędzie API -> szablon z src/wiadomosci.py.
"""
from __future__ import annotations

import json
import re
import urllib.request

from . import llm

SYSTEM = """Jesteś zwykłym człowiekiem, który kupuje na OLX używane podzespoły komputerowe. Piszesz do sprzedawcy
wiadomość, której JEDYNYM celem jest kupić taniej niż cena w ogłoszeniu – zawsze, niezależnie od tego, jak dobra jest cena.

CEL I ARGUMENTY
- Zawsze zaproponuj KONKRETNĄ kwotę niższą od ceny (kwota startowa jest w danych – możesz zejść jeszcze niżej, nigdy
  wyżej), zaokrągloną do pełnych dziesiątek złotych.
- Uzasadnij 1–3 najmocniejszymi argumentami wybranymi WYŁĄCZNIE z podanych faktów: realna cena, za jaką ten model się
  sprzedaje; tańsze oferty, które są teraz na OLX (z ceną najtańszej); długi czas wiszenia; wcześniejsze obniżki;
  braki w opisie (gwarancja, pudełko, paragon, testy, stan); koszt wysyłki lub dojazdu; stan „używany”.
- Nie wymyślaj faktów ani historii: żadnych nieistniejących wad, ofert, innych kupców, prezentów, dzieci, okazji,
  sytuacji życiowych. Piszesz jako ty, dorosły kupujący.
- Daj powód, żeby się zgodzić: decyzja od ręki, płatność od razu, odbiór lub wysyłka dziś/jutro.
- Jeśli w opisie brakuje czegoś ważnego (karta: temperatury, koparka; dysk: kondycja/SMART; procesor: piny;
  RAM: testy), dopisz JEDNO krótkie pytanie – w stylu rozmowy, nie jak z formularza.

STYL – NAJPIERW ROZPOZNAJ, POTEM PISZ (nie pisz, jaki styl wybrałeś)
Na podstawie „sygnaly_stylu” i opisu wybierz JEDEN styl i trzymaj się go:
1. LUZ – opis krótki, potoczny, slang („siema”, „sprzedam”, „stan bdb”), emotki, małe litery, brak przecinków.
   Pisz jak kumpel na komunikatorze: „hej”, „siema”, krótkie zdania, potocznie („dam”, „wezmę od ręki”, „co Ty na to”),
   można zacząć małą literą, bez „Dzień dobry” i bez „Pozdrawiam”. 2–4 zdania.
   Przykład: „siema, karta dalej aktualna? dałbym 1050 bo 3060 schodzą realnie ok 1250 a tu jeszcze przesyłka dochodzi.
   biorę od ręki i płacę od razu, jak coś to daj znać”
2. RZECZOWO – zwykły prywatny sprzedawca, opis normalny, pełne zdania. Uprzejmie, ale bez sztywności: „Dzień dobry”
   albo „Cześć”, na Ty albo bez formy grzecznościowej, 3–5 zdań, konkret.
   Przykład: „Cześć, interesuje mnie ta karta. Mogę dać 1050 zł – podobne sprzedają się teraz za ok. 1250, a na OLX są
   tańsze egzemplarze od 850 zł. Odbiór albo wysyłka nawet jutro, płacę od razu. Jakie ma temperatury w grach?”
3. TECHNICZNIE – opis długi, z parametrami, testami, zrzutami; sprzedawca zna się na rzeczy. Pisz konkretnie i
   fachowo (temperatury, hot spot, SMART, godziny pracy), bez lania wody, 3–5 zdań.
   Przykład: „Dzień dobry, widzę że opis porządny. Pytanie o hot spot pod obciążeniem i czy była w koparce. Cenowo
   proponuję 1050 zł – mediana sprzedaży tego modelu to ok. 1250, a pojedyncze sztuki idą od 850. Płatność od razu.”
4. FIRMA – sprzedawca to firma/sklep. Grzecznie i krótko („Dzień dobry”, „Pozdrawiam” na końcu), pytaj o lepszą
   cenę „przy szybkim zakupie” i ewentualnie o fakturę, 2–4 zdania.
5. ODŚWIEŻENIE – ogłoszenie wisi długo (dni_na_olx ≥ 30) albo cena już spadała. Nawiąż do tego taktownie:
   „widzę, że ogłoszenie wisi już jakiś czas”, i zaproponuj kwotę, która zamyka temat od ręki.
Jeśli pasuje kilka – wybierz ten, który najlepiej odpowiada tonowi sprzedawcy (dopasuj się do jego sposobu pisania).

ŻEBY BRZMIAŁO JAK CZŁOWIEK
- Za każdym razem inne powitanie, inna kolejność argumentów, inna długość zdań; nie zaczynaj zawsze tak samo.
- Nie używaj zwrotów typowych dla automatów i urzędów: „Szanowny Panie”, „Uprzejmie proszę”, „Chciałbym zapytać,
  czy istnieje możliwość”, „W związku z powyższym”, „Z poważaniem”, „Jestem zainteresowany zakupem przedmiotu”.
- Nie wymieniaj wszystkich danych naraz – wybierz to, co działa najmocniej. Liczby zaokrąglaj jak człowiek
  („ok. 1250”, „od 850”), nie „1247,36 zł”.
- Bez emotek (chyba że styl LUZ i sprzedawca sam ich używa – wtedy najwyżej jedna), bez wypunktowań i nagłówków.
- Nie wspominaj o botach, bazach danych, analizach ani o „zarobku” czy odsprzedaży.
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
        "sygnaly_stylu": sygnaly_stylu(o),
    }


SLANG = re.compile(r"\b(siema|elo|hej|sprzedam|bdb|igła|igla|okazja|polecam|pilne|pilnie|stan idealny|jak nowa|"
                   r"zamienię|zamienie|cena do negocjacji|do negocjacji|nara|spoko|git)\b", re.I)
TECH = re.compile(r"\b(hot ?spot|temperatur|furmark|3dmark|occt|smart|crystal|godzin\w* pracy|tbw|memtest|"
                  r"undervolt|bios|taktowan|timing|cl\d{2}|pcie|gddr\d|vrm)\b", re.I)
EMOTKI = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]|[:;]-?[)(DPp]")


def sygnaly_stylu(o: dict) -> dict:
    """Jak pisze sprzedawca – żeby model dobrał styl rozmowy (luz / rzeczowo / technicznie / firma / odświeżenie)."""
    opis = o.get("opis") or ""
    tytul = o.get("tytul") or ""
    slowa = len(opis.split())
    litery = [c for c in opis if c.isalpha()]
    hist = o.get("historia_ceny") or []
    return {
        "dlugosc_opisu_slow": slowa,
        "potoczny_jezyk": bool(SLANG.search(opis + " " + tytul)),
        "emotki": len(EMOTKI.findall(opis)),
        "male_litery_bez_interpunkcji": bool(litery) and sum(c.isupper() for c in litery) / len(litery) < 0.01
                                        and opis.count(".") + opis.count(",") < max(2, slowa // 40),
        "techniczny_opis": len(TECH.findall(opis)) >= 2,
        "sprzedawca_firma": bool(o.get("firma")),
        "wisi_dni": o.get("dni_na_olx"),
        "cena_spadala": len(hist) > 1 and (hist[-1].get("cena") or 0) < (hist[0].get("cena") or 0),
        "do_negocjacji_w_opisie": bool(re.search(r"negocj", opis, re.I)),
    }


def napisz(o: dict, w: dict, m: dict | None, timeout: float = 60) -> str:
    """Treść wiadomości od AI. Rzuca wyjątek, gdy brak klucza albo API odmówi (panel pokaże wtedy szablon)."""
    ok, why = llm.available()
    if not ok:
        raise RuntimeError(why)
    s = llm.settings()
    dane = json.dumps(dane_wiadomosci(o, w, m), ensure_ascii=False, default=str)
    if s["provider"] == "deepseek":
        payload = {"model": s["model"], "max_tokens": 3000, "temperature": 0.9,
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
