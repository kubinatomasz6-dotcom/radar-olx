"""Okazje TERAZ – lista ofert, na których da się zarobić (agent 🤖 Filtracja Agenta + automatyczne sprawdzanie
aktualności). Jedna definicja dla obu miejsc.

Dwa poziomy:
  kupuj    – kandydaci rankingu (te same reguły co ranking.candidates: ocena dobra/świetna, bez flag jakosc.HOT_BAD,
             z Przesyłką OLX albo z mojego miasta, bez dalekiego „tylko odbiór”, od swietne.min_cena_zl),
  negocjuj – te same filtry, ale cena za wysoka: opłacalna po zbiciu o najwyżej max_negocjacja_pct (cena docelowa
             = features.target_price, czyli cena, przy której oferta byłaby „dobra”) albo werdykt agenta NEGOCJUJ.

Do każdej oferty: kiedy ostatnio widziana jako aktywna (last_seen – pełny skan, szybka aktualizacja albo sprawdzenie
aktualności). Okazje znikają z OLX w godzinę-dwie, a pełny skan jest co 12 h – dlatego aktualnosc.py co pół godziny
sam wrzuca tę listę do sprawdzenia, gdy karta OLX ze skryptem jest otwarta.

„Zysk ostrożny” (nie komputery): wartość × (1 − RABAT) × (1 − PROWIZJA) − koszt z dostawą. RABAT i PROWIZJA z 16
transakcji firmy (lipiec–wrzesień 2026: sprzedaż średnio 7,7% poniżej ceny wystawienia, prowizje 2% sprzedaży).
To założenie do pokazania obok zwykłego zysku, NIE zmienia wyceny bota. Komputery: zysk z części już zawiera 10% kosztów
sprzedaży (config komputery.koszt_sprzedazy_pct) – bez dodatkowej korekty.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

RABAT_SPRZEDAZY = 0.077
PROWIZJA = 0.02
POTWIERDZONA_MIN = 90
PODEJRZANIE_TANIO = -65          # jak agent_czat: taniej o ponad 65% = zwykle część, akcesorium albo oszustwo            # widziana jako aktywna w ostatnich tylu minutach = „potwierdzona”
MAX_NEGOCJACJA_PCT = 10
NEGOCJUJ_MAX_DNI = 30            # dłużej wiszące za tę cenę: rynek już powiedział „nie” (chyba że agent dał NEGOCJUJ)
NEGOCJUJ_OK = {"ai_negocjuj"}    # jedyna flaga HOT_BAD, która przy poziomie „negocjuj” nie wyklucza („są tańsze” – tak)
CONF_W = {"wysoka": 1.0, "srednia": 0.8, "niska": 0.5}



def serwis(url) -> str:
    """Skąd ogłoszenie (Etap 3): „Vinted”, „Allegro Lokalnie” albo „OLX” – po linku, działa wszędzie, gdzie jest url."""
    u = str(url or "")
    return "Vinted" if "vinted." in u else "Allegro Lokalnie" if "allegrolokalnie." in u else "OLX"

def zarobek(wartosc, koszt, profil=None, zysk_pc=None):
    """Jeden „Zarobek” całego panelu (D-1 = A, 29.11): ostrożny – wartość × (1 − RABAT) × (1 − PROWIZJA) − koszt
    z dostawą, zaokrąglony do złotówki; komputery – zysk z części (`extra.zysk_zl`, już po kosztach sprzedaży).
    Działa na liczbach (brak wartości -> None) i na kolumnach pandas (profil, zysk_pc też kolumny; brak -> NaN)."""
    k = (1 - RABAT_SPRZEDAZY) * (1 - PROWIZJA)
    if hasattr(wartosc, "where"):                              # pandas.Series
        z = (wartosc * k - koszt).round()
        if profil is not None:
            z = z.where(profil != "komputery", zysk_pc.round() if hasattr(zysk_pc, "round") else zysk_pc)
        return z
    if profil == "komputery":
        return None if zysk_pc is None or zysk_pc != zysk_pc else round(zysk_pc)
    if wartosc is None or koszt is None or wartosc != wartosc or koszt != koszt:
        return None
    return round(wartosc * k - koszt)


def _ts(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def dane_z(conn) -> dict:
    """Dział -> czas ostatniej aktualizacji (ISO)."""
    return {p: ts for p, ts in conn.execute("SELECT profile, MAX(run_ts) FROM run_stats GROUP BY profile") if p}


# Tryb szeroki (🏠 Dziś, 27.11): więcej okazji – twarde wykluczenia zostają (uszkodzone, podróbki, koparki, podejrzane,
# kilka sztuk, handlarze, odrzucone przez agenta, stary tani złom, słabe karty), miękkie nie: „mały zysk” (próg ustawia
# użytkownik), „są tańsze” (oznaczone w uwagach), „za drogi” (jest filtr budżetu).
MIEKKIE = {"maly_zysk", "sa_tansze", "za_drogi"}


def lista(conn, profile: str | None = None, budzet: float | None = None, max_negocjacja_pct: float = MAX_NEGOCJACJA_PCT,
          now: datetime | None = None, szeroko: bool = False, min_zarobek: float | None = None,
          profile_in: tuple | None = None, z_odbiorem: bool = False) -> dict:
    """{"oferty": [...], "pominieto": {...}, "dane_z": {...}} – oferty posortowane wg zysku ostrożnego."""
    from . import jakosc, lokalizacja
    from .powiadomienia import hot_min_price, pref_city
    from .score import load_config
    from .wycena import RAM_BUCKETS
    now = now or datetime.now(timezone.utc)
    cfg = load_config()
    max_cena = float((cfg.get("swietne") or {}).get("max_cena_zl") or 10**9)
    cap = min(max_cena, float(budzet)) if budzet else max_cena
    mz = (cfg.get("wycena") or {}).get("min_zysk_zl") or {}
    min_zysk = float(mz.get("domyslnie", 80) if isinstance(mz, dict) else mz)
    home, loc = pref_city().lower(), lokalizacja.settings()
    q = """SELECT o.id, o.profile, o.title, o.url, o.price, o.city, o.olx_delivery, o.description, o.seller_id,
                  o.created_at, o.last_seen,
                  json_extract(o.raw_json, '$.map.lat'), json_extract(o.raw_json, '$.map.lon'),
                  COALESCE(f.flags, '[]'), COALESCE(c.flags, '[]'), f.score, f.vs_market_pct, f.market_median,
                  f.extra, f.wycena, f.total_cost, f.target_price, f.model_key, f.capacity_gb
           FROM offers o JOIN features f ON f.offer_id = o.id JOIN classification c ON c.offer_id = o.id
           WHERE o.active = 1 AND c.is_target = 1 AND f.score IS NOT NULL AND COALESCE(o.price, 0) >= ?
             AND COALESCE(o.zrodlo, 'olx') != 'allegro_lokalnie'"""        # AL na razie tylko jako cena odniesienia
    args: list = [hot_min_price()]
    if profile:
        q, args = q + " AND o.profile = ?", [*args, profile]
    if profile_in:
        q, args = q + f" AND o.profile IN ({','.join('?' * len(profile_in))})", [*args, *profile_in]
    if szeroko and min_zarobek is not None:
        min_zysk = float(min_zarobek)
    twarde = jakosc.HOT_BAD - MIEKKIE if szeroko else jakosc.HOT_BAD
    skip = {"flagi": 0, "dostawa_daleko": 0, "ponad_budzet": 0, "duplikaty": 0, "podejrzanie_tanie": 0}
    seen: dict[tuple, dict] = {}
    for (oid, prof, title, url, price, city, deliv, desc, seller, created, last_seen, lat, lon, ff, cf, score, vs, val,
         extra, info, cost, target, model_key, cap_gb) in conn.execute(q, args):
        fl = set(json.loads(ff)) | set(json.loads(cf))
        ex = json.loads(extra or "{}") or {}
        w = json.loads(info or "{}") or {}
        gain = ex.get("zysk_zl") if prof == "komputery" else w.get("zysk_zl")
        if gain is None:
            continue
        if szeroko and vs is not None and vs <= PODEJRZANIE_TANIO:   # ponad 65% taniej: zwykle część/oszustwo
            skip["podejrzanie_tanie"] += 1
            continue
        szer_ok = False
        if szeroko and not (fl & twarde) and val:
            k0 = (cost or price)
            o0 = zarobek(val, k0, prof, gain)
            szer_ok = o0 >= min_zysk
        if szer_ok if szeroko else (score in ("swietna", "dobra") and not (fl & twarde)):
            poziom, cel = "kupuj", None
        else:
            # „negocjuj”: za droga teraz, ale opłacalna po zbiciu ceny o ≤ max_negocjacja_pct (albo werdykt NEGOCJUJ)
            bad = fl & (twarde - NEGOCJUJ_OK)
            cel = target if target and target > 0 else None
            stare = bool(_ts(created)) and (now - _ts(created)).days > NEGOCJUJ_MAX_DNI
            za_daleko = cel is None or price <= cel or cel < price * (1 - max_negocjacja_pct / 100)
            if bad or za_daleko or (stare and "ai_negocjuj" not in fl):
                if fl & twarde and score in ("swietna", "dobra"):
                    skip["flagi"] += 1
                continue
            poziom = "negocjuj"
        local = (city or "").strip().lower() == home
        km = lokalizacja.distance_km(lat, lon, loc["home"])
        daleko = not (deliv or local) or lokalizacja.far_pickup(lokalizacja.pickup_only(title, desc), km, city, loc,
                                                                 f"{title} {desc or ''}")
        if daleko and not z_odbiorem:                    # z_odbiorem (🏠 Dziś): pokaż, ale opisz jako odbiór osobisty
            skip["dostawa_daleko"] += 1
            continue
        pay = cel if poziom == "negocjuj" else price
        if pay > cap:
            skip["ponad_budzet"] += 1
            continue
        extra_cost = (cost or price) - price                     # dostawa / dojazd
        koszt = pay + extra_cost
        zysk = gain + (price - pay)                               # komputery: z części, już po kosztach sprzedaży
        ostrozny = zarobek(val or 0, koszt, prof, zysk)
        if poziom == "negocjuj" and ostrozny < min_zysk:                # po zbiciu ceny i tak za mało
            continue
        seen_at = _ts(last_seen)
        mins = round((now - seen_at).total_seconds() / 60) if seen_at else None
        created_at = _ts(created)
        pl = w.get("plynnosc") or {}
        uwagi = []
        if poziom == "kupuj" and ostrozny < min_zysk:
            uwagi.append(f"licząc ostrożnie (rabat przy sprzedaży, prowizja) zysk tylko {round(ostrozny)} zł")
        if vs is not None and vs <= -45:
            uwagi.append(f"{-vs:.0f}% taniej niż zwykle – upewnij się, że to nie oszustwo ani sama część")
        if "sa_tansze" in fl:
            uwagi.append("ten sam model jest taniej w innym ogłoszeniu")
        if prof == "ram" and ex.get("ecc"):
            uwagi.append("pamięć serwerowa (ECC/RDIMM) – wąski rynek (Xeon/EPYC), schodzi wolno; wycena osobna")
        if w.get("pewnosc") == "niska":
            uwagi.append("pewność wyceny niska – mało sprzedaży tego modelu, cena sprzedaży może być zawyżona")
        if prof == "ram" and cap_gb and cap_gb not in RAM_BUCKETS:
            uwagi.append(f"pojemność {cap_gb} GB spoza cennika – wycena niepewna")
        if prof == "komputery" and "ai_kupuj" not in fl:
            uwagi.append("zysk z części niezweryfikowany przez agenta (komputery bywają przeszacowane)")
        if created_at and (now - created_at).days >= 14:
            uwagi.append(f"wisi {(now - created_at).days} dni – skoro nikt nie kupił, sprawdź, czy nie ma haczyka")
        o = {"id": oid, "dzial": prof, "poziom": poziom, "tytul": title, "link": url, "cena": price,
             "cena_docelowa": round(cel) if cel else None, "wartosc": round(val) if val else None,
             "koszt_z_dostawa": round(koszt), "zysk": round(zysk), "zysk_ostrozny": round(ostrozny),
             "roi_proc": round(100 * ostrozny / koszt, 1) if koszt else None,
             "pewnosc_wyceny": w.get("pewnosc") or ("z części" if prof == "komputery" else None),
             "sprzedanych_modelu": pl.get("sprzedanych", pl.get("sprzedanych_30d")), "okno_dni": pl.get("okno_dni"),
             "dni_do_sprzedazy_modelu": pl.get("dni_do_sprzedazy"),
             "dostawa": ("Przesyłka Vinted" if serwis(url) == "Vinted" else "Przesyłka OLX") if deliv
             else "odbiór w moim mieście" if local else "tylko odbiór osobisty",
             "serwis": serwis(url),
             "miasto": city,
             "km": round(km) if km is not None else None,
             "dni_na_olx": (now - created_at).days if created_at else None,
             "widziana_aktywna_min_temu": mins, "potwierdzona": mins is not None and mins <= POTWIERDZONA_MIN,
             "werdykt_ai": "KUPUJ" if "ai_kupuj" in fl else "NEGOCJUJ" if "ai_negocjuj" in fl
             else "wstępnie TAK" if "ai_wstepnie_tak" in fl else None,
             "uwagi": uwagi, "_klucz": w.get("klucz") or model_key, "_seller": seller}
        key = (seller, re.sub(r"\W+", " ", (title or "").lower()).strip(), price)
        if key in seen:                                          # to samo ogłoszenie wystawione 2 razy
            skip["duplikaty"] += 1
            if (o["dni_na_olx"] or 0) >= (seen[key]["dni_na_olx"] or 0):
                continue
        seen[key] = o
    def waga(o):                                                # świeże i pewnie wycenione wyżej
        d = o["dni_na_olx"] if o["dni_na_olx"] is not None else 99
        return o["zysk_ostrozny"] * CONF_W.get(o["pewnosc_wyceny"], 0.7) * (1.0 if d <= 3 else 0.85 if d <= 14 else 0.6)
    # priorytet (28.11): w każdym poziomie najpierw Warszawa (moje miasto) i Przesyłka OLX, potem „tylko odbiór”
    out = sorted(seen.values(), key=lambda o: (o["poziom"] != "kupuj", o["dostawa"] == "tylko odbiór osobisty",
                                               -waga(o), o["cena"]))
    return {"oferty": out, "pominieto": skip, "dane_z": dane_z(conn), "budzet": cap if budzet else None,
            "max_cena": max_cena}
