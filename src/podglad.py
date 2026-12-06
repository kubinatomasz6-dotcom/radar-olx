"""🔍 Podgląd produktu (panel/podglad.py, adres /oferta?id=…): wszystko o jednym ogłoszeniu na tle NASZEJ bazy.

dane(conn, id) zbiera:
  oferta    – tytuł, cena, zdjęcia, opis, stan, dostawa, sprzedawca (ile ma ofert), historia ceny, flagi
  werdykt   – okazja / dobra cena / uczciwa / za drogo (koszt z dostawą vs realna cena sprzedaży), zarobek ostrożny,
              ROI, pewność wyceny, ryzyka prostym językiem
  model     – pozycja cennika (ten sam model): cena sprzedaży, sprzedaży w 60 dni, jak szybko schodzi, ile ofert teraz,
              gdzie ta cena wypada na tle sprzedaży i ofert (percentyle), trend ceny w czasie, ostatnie sprzedaże,
              konkurencyjne aktywne oferty (najtańsze)
  ai        – analiza agenta AI (jeśli była)
Liczby tylko z bazy bota – nic zgadywanego.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from . import okazje

FLAGI_RYZYKA = {
    "uszkodzony": "w tytule wspomniane uszkodzenie", "uszkodzony_opis": "w opisie wspomniane uszkodzenie",
    "podejrzana": "cena podejrzanie niska – możliwe oszustwo albo coś innego niż w tytule",
    "podrobka": "wygląda na podróbkę / zamiennik", "kilka_sztuk": "kilka sztuk w jednym ogłoszeniu – cena może być za sztukę",
    "cena_za_komplet": "cena za komplet", "karta_koparkowa": "karta z koparki (bez wyjść obrazu albo zajeżdżona)",
    "karta_laptopowa": "moduł z laptopa – nie pasuje do PC", "handlarz": "handlarz / sklep (ceny zwykle sztywne)",
    "sa_tansze": "ten sam model jest taniej w innych ogłoszeniach", "zuzyty": "zużyty (niska kondycja)",
    "stary_tani": "stary, tani sprzęt – mała wartość", "slaba_karta": "słaba karta (poniżej GTX 1060)",
    "niekompletny": "niekompletny zestaw", "z_dodatkami": "w cenie są dodatki (cena nie tylko za sam produkt)",
    "ai_odpusc": "agent AI odradza zakup (szczegóły niżej)", "ai_negocjuj": "agent AI: opłaca się tylko po negocjacji",
}


def klucz_cennika(conn, oid: int) -> str | None:
    """Najbardziej szczegółowa pozycja cennika oferty (dyski: typ + pojemność, karty: model…) – jak w panelu."""
    from . import wycena
    r = conn.execute("""SELECT o.profile, o.title, f.model_key, f.capacity_gb, f.disk_type, f.is_ssd, f.extra,
                               COALESCE(f.flags, '[]'), COALESCE(c.flags, '[]')
                        FROM offers o JOIN features f ON f.offer_id = o.id JOIN classification c ON c.offer_id = o.id
                        WHERE o.id = ?""", (oid,)).fetchone()
    if not r:
        return None
    prof, title, mk, cap, typ, ssd, extra, ff, cf = tuple(r)
    o = {"profile": prof, "title": title, "model_key": mk, "capacity_gb": cap, "disk_type": typ, "is_ssd": ssd,
         "extra_d": json.loads(extra or "{}") or {}, "flags": set(json.loads(ff)) | set(json.loads(cf))}
    lv = [x for x in wycena.levels(o) if x[1][1] in wycena.PRICED_KINDS]
    return wycena.key_str(lv[-1][1]) if lv else None


def _ts(s):
    if not s:
        return None
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _pct_below(vals: list[float], x: float) -> int | None:
    vals = [v for v in vals if v is not None]
    return round(100 * sum(v < x for v in vals) / len(vals)) if vals and x is not None else None


def werdykt(koszt: float | None, wartosc: float | None, ryzyka: list[str]) -> tuple[str, str]:
    """-> (etykieta, kolor) dla koszt z dostawą vs realna cena sprzedaży."""
    if not koszt or not wartosc:
        return "❔ Brak wyceny", "gray"
    vs = (koszt / wartosc - 1) * 100
    if vs <= -25:
        e, k = "🟢 Okazja", "green"
    elif vs <= -10:
        e, k = "🟡 Dobra cena", "orange"
    elif vs <= 5:
        e, k = "⚪ Uczciwa cena", "gray"
    else:
        e, k = "🔴 Za drogo", "red"
    if ryzyka and k in ("green", "orange"):
        e += " – ale z ryzykiem"
    return e, k


def czysc_opis(desc: str | None) -> str:
    """Opis sprzedawcy do pokazania: OLX zamienia punktory list na słowo „Punktor” – oddajemy „•”."""
    return re.sub(r"\bPunktor\b\s*", "• ", desc or "")


def sprzedanych(pl: dict) -> int | None:
    """Liczba sprzedanych z `plynnosc` wyceny – nowy klucz „sprzedanych” albo stary „sprzedanych_30d” (Z-4.6:
    JSON zapisany przed zmianą, aż do najbliższej wyceny)."""
    pl = pl or {}
    return pl.get("sprzedanych", pl.get("sprzedanych_30d"))


def rejestr_od(conn) -> str | None:
    """Data pierwszego wpisu w rejestrze zniknięć z OLX – gdy rejestr jest krótszy niż okno wyceny,
    panel pisze „od dd.mm” zamiast „w 60 dni”."""
    r = conn.execute("SELECT MIN(sold_at) FROM sprzedaze WHERE zrodlo = 'olx_znikniecie'").fetchone()
    return r[0] if r else None


def dane(conn, offer_id: int, now: datetime | None = None) -> dict | None:
    now = now or datetime.now(timezone.utc)
    r = conn.execute("""SELECT o.id, o.profile, o.title, o.url, o.price, o.city, o.olx_delivery, o.condition, o.description,
                               o.created_at, o.last_seen, o.active, o.seller_id, o.seller_name, o.is_business, o.raw_json,
                               f.market_median, f.total_cost, f.vs_market_pct, f.target_price, f.fair_conf, f.wycena,
                               f.model_key, f.flags, c.flags, f.extra, c.kind, c.is_target
                        FROM offers o LEFT JOIN features f ON f.offer_id = o.id
                        LEFT JOIN classification c ON c.offer_id = o.id WHERE o.id = ?""", (int(offer_id),)).fetchone()
    if r is None:
        return None
    (oid, prof, title, url, price, city, deliv, cond, desc, created, last_seen, active, seller, seller_name, biz, raw,
     val, cost, vs, target, conf, wyc, mk, ff, cf, extra, kind, is_target) = tuple(r)
    raw = json.loads(raw or "{}") if raw else {}
    w = json.loads(wyc or "{}") if wyc else {}
    ex = json.loads(extra or "{}") if extra else {}
    flags = set(json.loads(ff or "[]")) | set(json.loads(cf or "[]"))
    klucz = klucz_cennika(conn, oid) or w.get("klucz")
    cost = cost or price
    ostr = okazje.zarobek(val if val and cost else None, cost, prof, ex.get("zysk_zl"))   # jeden „Zarobek” (D-1)
    ryzyka = [t for f, t in FLAGI_RYZYKA.items() if f in flags]
    created_at = _ts(created)
    dni = (now - created_at).days if created_at else None
    if dni is not None and dni >= 14 and vs is not None and vs <= -10:
        ryzyka.append(f"wisi {dni} dni mimo dobrej ceny – sprawdź, czy nie ma haczyka")
    e, kol = werdykt(cost, val, ryzyka)
    photos = [p.get("link") for p in (raw.get("photos") or []) if p.get("link")][:10] or         [x for x in [(raw.get("photo") or {}).get("url")] if x]                        # Vinted: zdjęcie z listy
    n_seller = conn.execute("SELECT COUNT(*) FROM offers WHERE seller_id = ? AND active = 1", (seller,)).fetchone()[0] \
        if seller else None
    hist = [{"kiedy": t, "cena": p} for t, p in conn.execute(
        "SELECT seen_at, price FROM price_history WHERE offer_id = ? ORDER BY seen_at", (oid,))]
    pl = w.get("plynnosc") or {}
    out = {
        "oferta": {"id": oid, "dzial": prof, "tytul": title, "link": url, "serwis": okazje.serwis(url), "cena": price, "miasto": city,
                   "przesylka": bool(deliv), "stan": cond, "opis": czysc_opis(desc), "zdjecia": photos, "aktywna": bool(active),
                   "dni_na_olx": dni, "widziana": last_seen, "sprzedawca": seller_name, "firma": bool(biz),
                   "ofert_sprzedawcy": n_seller, "historia_ceny": hist, "rodzaj": kind, "wlasciwa": bool(is_target),
                   "model": mk, "cechy": {k: v for k, v in ex.items() if isinstance(v, (str, int, float)) and v not in ("",)
                                          and k not in ("ocena_rent", "zysk_zl", "rentownosc_pct", "cena_vs_czesci_pct")}},
        "werdykt": {"etykieta": e, "kolor": kol, "wartosc": val, "koszt_z_dostawa": cost, "dostawa": w.get("dostawa"),
                    "vs_proc": vs, "zarobek": ostr, "roi_proc": round(100 * ostr / cost, 1) if ostr is not None and cost
                    else None, "cena_docelowa": target, "pewnosc": conf or w.get("pewnosc"), "zrodlo": w.get("zrodlo"),
                    "poziomy": w.get("poziomy") or [], "korekty": w.get("korekty") or [], "ryzyka": ryzyka,
                    "sprzedanych": sprzedanych(pl), "okno_dni": pl.get("okno_dni"),
                    "rejestr_od": rejestr_od(conn), "dni_do_sprzedazy": pl.get("dni_do_sprzedazy")},
        "model": None, "ai": None,
    }
    if klucz:
        out["model"] = model(conn, klucz, price, oid, w.get("klucz"))
    try:
        from .llm import last_analysis
        a = last_analysis(conn, oid)
        if a:
            d = a["data"]
            out["ai"] = {k: d.get(k) for k in ("werdykt", "uzasadnienie", "ryzyka", "pytania_do_sprzedawcy",
                                               "proponowana_cena_zl", "wady") if d.get(k)}
            out["ai"]["kiedy"] = a.get("created_at")
    except Exception:          # noqa: BLE001 – podgląd bez analizy AI
        pass
    return out


def produkt(conn, klucz: str) -> dict | None:
    """📦 Profil produktu (pozycja cennika, np. „karty_graficzne|model|RTX 4060 8GB”): model() + wszystkie aktywne oferty
    z zarobkiem i najtańszą ofertą."""
    from .wycena import PRICED_KINDS
    parts = klucz.split("|")
    if len(parts) < 3 or parts[1] not in PRICED_KINDS:
        return None
    kw = conn.execute("""SELECT json_extract(f.wycena, '$.klucz') k, COUNT(*) n FROM features f
                         JOIN offers o ON o.id = f.offer_id WHERE o.active = 1 AND o.profile = ? AND f.wycena IS NOT NULL
                         AND (f.model_key = ? OR json_extract(f.wycena, '$.klucz') = ?)
                         GROUP BY k ORDER BY n DESC LIMIT 1""", (parts[0], parts[-1], klucz)).fetchone()
    m = model(conn, klucz, None, None, kw[0] if kw else klucz, limit=500)
    m["dzial"] = parts[0]
    ids = [a["id"] for a in m["konkurencja"]]
    zar = {}
    for k in range(0, len(ids), 900):
        part = ids[k:k + 900]
        for oid, val, cost in conn.execute(f"""SELECT offer_id, market_median, total_cost FROM features
                                               WHERE offer_id IN ({','.join('?' * len(part))})""", part):
            if val and cost:
                zar[oid] = okazje.zarobek(val, cost)
    for a in m["konkurencja"]:
        a["zarobek"] = zar.get(a["id"])
    return m


def model(conn, klucz: str, price: float | None, oid: int | None = None, klucz_wyceny: str | None = None,
          limit: int = 12) -> dict:
    """Ten sam produkt (pozycja cennika) w naszej bazie."""
    from .wycena import key_name
    parts = klucz.split("|")
    try:
        nazwa = key_name(tuple(int(x) if x.isdigit() else x for x in parts))
    except Exception:          # noqa: BLE001
        nazwa = parts[-1]
    # „wykryto” = przebieg, który zauważył zniknięcie (sold_at = ostatnio widziana, Z-4.2) – w Podglądzie przedział
    rows = conn.execute("""SELECT price, sold_at, CASE WHEN zrodlo = 'olx_znikniecie' THEN offer_id END, dni_na_olx,
                                  obnizki, stan, COALESCE(do_ceny, 1), url FROM sprzedaze
                           WHERE COALESCE(rodzaj, 'sprzedana') = 'sprzedana' AND (klucz = ? OR klucze LIKE ?)
                           ORDER BY sold_at DESC LIMIT 300""", (klucz, f"%;{klucz};%")).fetchall()
    ids = [r[2] for r in rows if r[2] is not None]
    wykryto = dict(conn.execute(f"""SELECT offer_id, MAX(run_ts) FROM offer_events WHERE event = 'zniknela'
                                    AND offer_id IN ({','.join('?' * len(ids))}) GROUP BY offer_id""", ids)) if ids else {}
    sales = [{"cena": p, "kiedy": s, "wykryto": wykryto.get(oid), "dni_na_olx": d, "obnizki": ob, "stan": st,
              "do_ceny": bool(dc), "link": u} for p, s, oid, d, ob, st, dc, u in rows]
    clean = [s["cena"] for s in sales if s["do_ceny"]]
    akt = [{"id": i, "tytul": t, "cena": p, "link": u, "przesylka": bool(dv), "miasto": c}
           for i, t, p, u, dv, c in conn.execute(
               """SELECT o.id, o.title, o.price, o.url, o.olx_delivery, o.city FROM offers o
                  JOIN features f ON f.offer_id = o.id JOIN classification c ON c.offer_id = o.id
                  WHERE o.active = 1 AND c.is_target = 1 AND json_extract(f.wycena, '$.klucz') = ? AND o.price > 1
                  ORDER BY o.price""", (klucz_wyceny or klucz,))]      # oferty z tej samej grupy wyceny
    trend = [{"dzien": d, "cena": c, "med_sprzedazy": ms, "p25_ofert": p25, "med_ofert": mo, "n_ofert": n, "n_sprzedazy": ns}
             for d, c, ms, p25, mo, n, ns in conn.execute(
                 """SELECT dzien, cena, med_sprzedazy, p25_ofert, med_ofert, n_ofert, n_sprzedazy FROM cennik_dzienny
                    WHERE klucz = ? ORDER BY dzien""", (klucz,))]
    last = trend[-1] if trend else {}
    dni = sorted(s["dni_na_olx"] for s in sales if s["dni_na_olx"] is not None)
    ceny_akt = [a["cena"] for a in akt if a["id"] != oid]
    return {"klucz": klucz, "nazwa": nazwa, "cena_sprzedazy": last.get("cena"), "sprzedazy_60d": last.get("n_sprzedazy"),
            "ofert_teraz": len(akt), "mediana_ofert": last.get("med_ofert"), "p25_ofert": last.get("p25_ofert"),
            "sprzedaze": sales[:30], "sprzedaze_wszystkie": sales, "ceny_sprzedazy": clean, "ceny_ofert": ceny_akt,
            "mediana_dni_do_sprzedazy": dni[len(dni) // 2] if dni else None,
            "taniej_sprzedanych_proc": _pct_below(clean, price), "taniej_ofert": sum(1 for x in ceny_akt if x < (price or 0)),
            "konkurencja": [a for a in akt if a["id"] != oid][:limit], "trend": trend}
