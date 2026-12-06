"""Features + score for every offer that is its profile's target (a disk, a GPU, a CPU, ...).

Per offer: features from the title/description -> UPDATED with Claude's photo analysis (if any)
-> price per TB (disks only).
Then the VALUATION pass (src/wycena.py): market value of each offer from comparable offers (model -> family ->
type, with shrinkage, sold offers, condition), total cost with delivery -> vs_market_pct and score.
Disks without a valuation keep the zł/TB thresholds (config.yaml).
"""
import collections
import json
import re
import sqlite3
import statistics

from . import jakosc
from .profiles import PROFILES
from .score import load_config, score

COLS = ("is_ssd", "capacity_gb", "disk_type", "brand", "model", "health_pct", "hours",
        "tbw", "temperature_c", "part_number", "photos_own", "model_key", "extra")
# Te oferty nie wchodzą do mediany rynku (cena nie mówi o normalnym egzemplarzu).
NOT_FOR_MARKET = ("uszkodzony", "uszkodzony_opis", "karta_koparkowa", "karta_laptopowa", "podejrzana", "kilka_sztuk", "podrobka", "podrobka_wg_zdjec", "cena_za_komplet", "zuzyty", "wykluczona_recznie")


def _photo_facts(conn: sqlite3.Connection, offer_id: int | None = None) -> dict[int, dict]:
    """Latest Claude photo analysis per offer: the 'ze_zdjec' part (see src/llm.py)."""
    q = ("SELECT offer_id, text FROM llm_analyses a WHERE created_at = "
         "(SELECT MAX(created_at) FROM llm_analyses b WHERE b.offer_id = a.offer_id)")
    args = ()
    if offer_id is not None:
        q, args = q + " AND offer_id = ?", (offer_id,)
    out = {}
    for oid, text in conn.execute(q, args):
        try:
            out[oid] = json.loads(text).get("ze_zdjec") or {}
        except (ValueError, AttributeError):
            pass
    return out


def _features(prof, row, photo: dict | None, cfg: dict) -> tuple[tuple, str | None, list[str]]:
    cflags = json.loads(row["flags"] or "[]")
    f = prof.extract(row["title"], row["description"], row["kind"], cflags)
    changes = prof.apply_photo(f, photo, row["kind"]) if photo and hasattr(prof, "apply_photo") else []
    # sprzęt, którego nie chcemy: słabsza karta niż GTX 1060, stary i bardzo tani (src/jakosc.py)
    f["flags"] = list(f.get("flags") or [])
    if row["profile"] == "karty_graficzne" and not jakosc.gpu_ok(f.get("model")):
        f["flags"].append("slaba_karta")
    if jakosc.old_cheap(row["profile"], f, row["price"], cfg):
        f["flags"].append("stary_tani")
    max_zl = (cfg.get("swietne") or {}).get("max_cena_zl")
    if max_zl and (row["price"] or 0) > float(max_zl):
        f["flags"].append("za_drogi")                        # bardzo drogi sprzęt – nie szukamy (config: swietne)
    if getattr(prof, "per_tb", False):                       # dyski: zł/TB i progi z config.yaml
        per_tb, s, extra = score(row["price"], f, cflags, cfg)
    else:                                                     # reszta: ocena z porównania z rynkiem (niżej)
        per_tb, s, extra = None, None, []
    ex = f.get("extra")
    values = {**{c: f.get(c) for c in COLS}, "extra": json.dumps(ex, ensure_ascii=False) if ex else None,
              "pln_per_tb": per_tb, "score": s, "flags": json.dumps(f["flags"] + extra, ensure_ascii=False)}
    return (row["id"], *values.values()), s, changes


def _save(conn, values) -> None:
    cols = (*COLS, "pln_per_tb", "score", "flags")
    conn.execute(f"INSERT OR REPLACE INTO features (offer_id, {', '.join(cols)}) VALUES ({', '.join('?' * (len(cols) + 1))})",
                 values)


SELECT = """SELECT o.id, o.profile, o.title, o.description, o.price, c.kind, c.flags
            FROM offers o JOIN classification c ON c.offer_id = o.id WHERE c.is_target = 1"""


def market_pass(conn: sqlite3.Connection, cfg: dict) -> None:
    """Wycena opłacalności (src/wycena.py: wartość rynkowa, koszt z dostawą, ocena), potem części komputerów."""
    from . import wycena
    parts = wycena.run(conn, cfg)
    _parts_value(conn, parts, cfg.get("market") or {})
    wycena.apply_ai(conn)                         # werdykt agenta AI koryguje opłacalność (na końcu – ma ostatnie słowo)


# Gotowce / handel: słowa typowe dla sklepów i "składaczy" na sprzedaż
DEALER_WORDS = re.compile(
    r"gwarancj|faktur|\bfv\b|\bvat\b|\braty\b|sklep|nowy\b|nowa\b|fabrycznie|gotow\w*\s+do\s+gr|zestaw\s+(gamingow|komputerow)"
    r"|z[lł]o[zż]ony\s+na\s+zam|konfigurac|od\s+r[eę]ki|win(dows)?\s?1[01]\s?(pro|home)?\s?(aktywow|licencj|orygin)")


def _unit_prices(conn) -> dict:
    """Do wyceny części komputera: RAM zł/GB per DDR (DIMM), dyski zł/TB per SSD/HDD – z cen SPRZEDAŻY (ogłoszenia
    zdjęte przed wygaśnięciem), a przy za małej liczbie sprzedaży z najtańszej ćwiartki ofert (jak src/wycena.py)."""
    from datetime import datetime, timezone
    from . import wycena
    s, now = wycena.settings(), datetime.now(timezone.utc)
    gone = dict(conn.execute("SELECT offer_id, MAX(run_ts) FROM offer_events WHERE event = 'zniknela' GROUP BY offer_id"))
    bad = ("uszkodzony", "podejrzana", "kilka_sztuk", "stary_tani", "z_dodatkami")

    def put(pools, k, oid, active, valid_to, value):
        if active:
            pools[k][1].append(value)
        elif wycena.likely_sold({"active": 0, "gone_ts": gone.get(oid), "valid_to": valid_to}, now, s):
            pools[k][0].append(value * (1 - s["haggle"]))

    ram = collections.defaultdict(lambda: ([], []))                    # (sprzedaże, ceny wystawienia)
    for oid, price, gb, ddr, key, fl, active, valid_to in conn.execute(
            """SELECT o.id, o.price, f.capacity_gb, f.disk_type, f.model_key, COALESCE(f.flags, '') || c.flags, o.active,
                      json_extract(o.raw_json, '$.valid_to_time')
               FROM features f JOIN offers o ON o.id = f.offer_id JOIN classification c ON c.offer_id = o.id
               WHERE o.profile = 'ram' AND f.capacity_gb > 0 AND o.price > 1 AND COALESCE(o.zrodlo, 'olx') = 'olx'"""):
        if key and " DIMM" in key and not any(b in fl for b in bad):
            put(ram, (ddr or "").replace("L", ""), oid, active, valid_to, price / gb)
    disk = collections.defaultdict(lambda: ([], []))
    for oid, per_tb, kind, fl, active, valid_to in conn.execute(
            """SELECT o.id, f.pln_per_tb, c.kind, COALESCE(f.flags, '') || c.flags, o.active,
                      json_extract(o.raw_json, '$.valid_to_time')
               FROM features f JOIN offers o ON o.id = f.offer_id JOIN classification c ON c.offer_id = o.id
               WHERE o.profile = 'dyski' AND f.pln_per_tb > 0 AND COALESCE(o.zrodlo, 'olx') = 'olx'"""):
        if not any(b in fl for b in bad):
            put(disk, kind.upper(), oid, active, valid_to, per_tb)
    return {"ram": {k: wycena.sold_or_ask(*v, s) for k, v in ram.items()},
            "disk": {k: wycena.sold_or_ask(*v, s) for k, v in disk.items()}}


def _parts_value(conn: sqlite3.Connection, parts_db: dict, m: dict) -> None:
    """Komputery: wartość części na OLX (procesor + karta + RAM + dyski + reszta) -> zysk, rentowność, ocena;
    plus flaga "handlarz" (nowy / gotowiec / firma / seryjny sprzedawca / totalnie nieopłacalny)."""
    pc = (load_config().get("komputery") or {})
    fee = pc.get("koszt_sprzedazy_pct", 10) / 100
    unit = _unit_prices(conn)
    sellers = dict(conn.execute("SELECT seller_id, COUNT(*) FROM offers WHERE profile = 'komputery' AND active = 1 "
                                "AND seller_id IS NOT NULL GROUP BY seller_id").fetchall())
    min_price, sus_pct = pc.get("min_cena_zl", 300), pc.get("podejrzany_pct", 150)
    from . import lokalizacja, wycena
    s_w, loc = wycena.settings(), lokalizacja.settings()          # koszt zakupu z dostawą / dojazdem (Z-4.1, DA-09)
    for (oid, price, extra, score_now, flags, title, cond, biz, seller, target, city, olx_delivery, desc, lat,
         lon) in conn.execute(
            """SELECT o.id, o.price, f.extra, f.score, f.flags, o.title, o.condition, o.is_business, o.seller_id,
                      COALESCE(c.is_target, 1), o.city, o.olx_delivery, o.description,
                      json_extract(o.raw_json, '$.map.lat'), json_extract(o.raw_json, '$.map.lon')
               FROM features f JOIN offers o ON o.id = f.offer_id LEFT JOIN classification c ON c.offer_id = o.id
               WHERE o.profile = 'komputery' AND f.extra IS NOT NULL""").fetchall():
        ex = json.loads(extra)
        fl = json.loads(flags or "[]")
        parts, missing = {}, []
        from .wycena import part_lookup                  # model, a gdy go brak: rodzina / układ
        cpu = part_lookup(parts_db, "procesory", ex.get("cpu_key"))
        if cpu:
            parts["procesor"] = round(cpu[1])
        else:
            missing.append("procesor")
        if ex.get("gpu_key"):
            gpu = part_lookup(parts_db, "karty_graficzne", ex.get("gpu_key"))
            if gpu:
                parts["karta"] = round(gpu[1])
            else:
                missing.append("karta")
        if ex.get("ram_gb"):
            per_gb = unit["ram"].get(ex.get("ddr") or "DDR4")
            if per_gb:
                parts["RAM"] = round(min(ex["ram_gb"], 64) * per_gb)   # >64 GB = serwerowy ECC, tańszy za GB
        disks = 0
        for d in ex.get("dyski") or []:
            per_tb = unit["disk"].get(d.get("typ", "SSD"))
            if per_tb:
                disks += d["gb"] / 1000 * per_tb
        if disks:
            parts["dyski"] = round(disks)
        parts["reszta"] = int(pc.get("reszta_zl", 200))
        reasons = []
        if (cond or "").lower().startswith("now"):
            reasons.append("nowy komputer")
        if biz:
            reasons.append("firma")
        if seller and sellers.get(seller, 0) >= pc.get("handlarz_min_ofert", 5):
            reasons.append(f"sprzedawca ma {sellers[seller]} komputerów")
        if DEALER_WORDS.search((title or "").lower()):
            reasons.append("gotowiec (gwarancja/faktura/zestaw/nowy)")
        s = score_now
        # wycena ostrożna: brakująca część (za mało ofert tego modelu w bazie) liczy się jako 0 zł –
        # zysk może wyjść tylko NIŻSZY niż w rzeczywistości, nigdy wyższy
        for k in ("wartosc_czesci", "cena_vs_czesci_pct", "zysk_zl", "rentownosc_pct", "uwaga_wyceny", "koszt_zl",
                  "dostawa"):
            ex.pop(k, None)                                          # stara wycena nie może zostać
        # adaptery / kable / "od 100 zł" za komputery – zbyt tanie, żeby to był cały komputer
        if target and ("procesor" in parts or "karta" in parts) and price and price >= min_price:
            value = sum(parts.values())
            # Z-4.1 (DA-09): zarobek od kosztu zakupu z dostawą albo dojazdem (jak w innych działach), nie od samej ceny
            cost, how = wycena.total_cost({"price": price, "city": city, "olx_delivery": olx_delivery, "title": title,
                                           "description": desc, "lat": lat, "lon": lon}, s_w, loc)
            zysk = value * (1 - fee) - cost
            pct = zysk / cost * 100
            ok = zysk >= pc.get("oplacalny_min_zl", 150) and pct >= pc.get("oplacalny_min_pct", 15)
            rating = "oplacalny" if ok else "na_styk" if zysk >= 0 else "nieoplacalny"
            s = "swietna" if ok and pct >= pc.get("swietny_pct", 35) else "dobra" if ok else "droga"
            if pct > sus_pct:
                # części warte > 2,5× ceny to prawie zawsze błąd odczytu tytułu (albo oszustwo) – nie na zielono
                rating, s = "podejrzana", score_now if score_now != "swietna" else None
                ex["uwaga_wyceny"] = "wycena nierealnie wysoka – sprawdź ręcznie, co jest w środku"
            if pct <= pc.get("handlarz_strata_pct", -25) and not missing:   # niepełna wycena nie przesądza
                reasons.append(f"totalnie nieopłacalny ({pct:+.0f}%)")
            ex.update(wartosc_czesci=round(value), cena_vs_czesci_pct=round((price / value - 1) * 100, 1),
                      zysk_zl=round(zysk), rentownosc_pct=round(pct, 1), ocena_rent=rating, brakuje=missing,
                      koszt_zl=round(cost), dostawa=how)
        else:
            ex.update(ocena_rent="brak_wyceny", brakuje=missing)
        ex.update(czesci=parts, handlarz=reasons)
        fl = [f for f in fl if f != "handlarz"] + (["handlarz"] if reasons else [])
        conn.execute("UPDATE features SET extra = ?, score = ?, flags = ? WHERE offer_id = ?",
                     (json.dumps(ex, ensure_ascii=False), s, json.dumps(fl, ensure_ascii=False), oid))


def extract_all(conn: sqlite3.Connection) -> collections.Counter:
    cfg = load_config()
    photos = _photo_facts(conn)
    conn.execute("DELETE FROM features")
    for r in conn.execute(SELECT).fetchall():
        prof = PROFILES.get(r["profile"])
        if prof is None or not hasattr(prof, "extract"):
            continue
        values, _, _ = _features(prof, r, photos.get(r["id"]), cfg)
        _save(conn, values)
    market_pass(conn, cfg)
    return collections.Counter(dict(conn.execute(
        "SELECT COALESCE(score, 'brak_oceny'), COUNT(*) FROM features GROUP BY 1").fetchall()))


def refresh_offer(conn: sqlite3.Connection, offer_id: int, market: bool = True) -> list[str]:
    """Recompute one offer after a new Claude analysis. Returns what changed thanks to the photos."""
    r = conn.execute(SELECT + " AND o.id = ?", (offer_id,)).fetchone()
    prof = PROFILES.get(r["profile"]) if r else None
    if prof is None:
        return []
    cfg = load_config()
    old = conn.execute("SELECT pln_per_tb, score FROM features WHERE offer_id = ?", (offer_id,)).fetchone()
    values, s, changes = _features(prof, r, _photo_facts(conn, offer_id).get(offer_id), cfg)
    _save(conn, values)
    if not market:                                # seria analiz: pełna wycena raz, na końcu (sprawdzanie.py)
        conn.commit()
        return changes
    market_pass(conn, cfg)
    conn.commit()
    new = conn.execute("SELECT pln_per_tb, score FROM features WHERE offer_id = ?", (offer_id,)).fetchone()
    if old and (old[0] != new[0] or old[1] != new[1]):
        changes.append(f"zł/TB: {old[0] or '–'} → {new[0] or '–'}, ocena: {old[1] or '–'} → {new[1] or '–'}")
    return changes
