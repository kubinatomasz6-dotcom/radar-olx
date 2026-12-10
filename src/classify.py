"""Run the right profile's classifier over every offer and store the result."""
import collections
import json
import sqlite3

import re

from .jakosc import damaged_in_text
from .profiles import PROFILES


def _param(raw: dict, key: str):
    for p in raw.get("params") or []:
        if p.get("key") == key:
            v = p.get("value")
            return v.get("label") if isinstance(v, dict) else v
    return None


HOMOGLYPHS = re.compile(r"[A-Za-z][Ѐ-ӿ]|[Ѐ-ӿ][A-Za-z]")
MINING = re.compile(r"\b(p10[246]|p102|cmp\s?\d{2,3}\s?hx|\d{2,3}hx)\b|bez\s+wyj[sś]\w*\s+(obrazu|video|hdmi)|kopark\w*\s+karta|karta\s+do\s+kopania")


# moduły graficzne z laptopów (MXM) – nie pasują do komputera stacjonarnego
MXM = re.compile(r"\bmxm\b|\bdo\s+laptopa\b|\blaptopow\w*\s+kart|\bz\s+laptopa\b")


# Ręczne decyzje z panelu (⚙️ Administracja → 🧹 Klasyfikacja) – wygrywają z regułami, zostają po przeliczeniu.
TARGET_KIND = {"karty_graficzne": "karta", "procesory": "procesor", "ram": "ram", "komputery": "komputer",
               "plyty_glowne": "plyta"}
SSD_WORDS = re.compile(r"ssd|nvme|m\.2|msata")
SELECT = "SELECT id, profile, title, description, category_id, condition, active, raw_json FROM offers"


def manual_decisions(conn: sqlite3.Connection) -> dict[int, tuple]:
    """offer_id -> (decyzja, kind, kto); decyzja: cel / nie_cel / podejrzana."""
    try:
        return {r[0]: (r[1], r[2], r[3]) for r in
                conn.execute("SELECT offer_id, decyzja, kind, kto FROM klasyfikacja_reczna")}
    except sqlite3.OperationalError:                 # starsza baza bez tabeli
        return {}


def apply_manual(profile: str, title: str, res: dict, m: tuple) -> dict:
    decyzja, kind, kto = m
    who = f" ({kto})" if kto else ""
    if decyzja == "nie_cel":
        return {**res, "is_target": 0, "kind": kind or "inne", "reason": f"decyzja ręczna{who}"}
    if decyzja == "cel":
        if not res["is_target"]:
            kind = TARGET_KIND.get(profile) or ("ssd" if SSD_WORDS.search((title or "").lower()) else "hdd")
            res = {**res, "kind": kind, "flags": []}
        return {**res, "is_target": 1, "reason": f"decyzja ręczna{who}: właściwa oferta"}
    if decyzja == "podejrzana" and res["is_target"]:
        return {**res, "flags": [*res["flags"], *(f for f in ("podejrzana", "podejrzana_recznie") if f not in res["flags"])],
                "reason": f"{res['reason']} · ręcznie oznaczona jako podejrzana{who}"}
    return res


def _classify_row(r, manual: dict) -> dict | None:
    module = PROFILES.get(r["profile"])
    if module is None:
        return None
    raw = json.loads(r["raw_json"])
    # Allegro Lokalnie: kategoria AL -> odpowiednik na OLX (reguły działów znają kategorie OLX, np. płyty 2188)
    cat = raw.get("kategoria_olx", r["category_id"]) if isinstance(raw, dict) else r["category_id"]
    res = module.classify(
        r["title"], r["description"], cat,
        _param(raw, "disktype_components_and_parts"), r["condition"],
    )
    res = {**res, "flags": list(res["flags"])}
    if r["id"] in manual:
        res = apply_manual(r["profile"], r["title"], res, manual[r["id"]])
    # uszkodzenie wspomniane dopiero w opisie ("nie działa HDMI", "26 realokowanych sektorów"...)
    if res["is_target"] and "uszkodzony" not in res["flags"] and damaged_in_text(r["title"]):
        res["flags"] = [*res["flags"], "uszkodzony"]           # tytuł: "do naprawy", "nietestowana", "wada"...
    if res["is_target"] and "uszkodzony" not in res["flags"] and damaged_in_text(r["description"]):
        res["flags"] = [*res["flags"], "uszkodzony_opis"]
    # cyrylica udająca łacinę w tytule ("АМD Rаdеоn") – typowe oszustwo omijające filtry OLX
    if res["is_target"] and HOMOGLYPHS.search(r["title"] or "") and "podejrzana" not in res["flags"]:
        res["flags"] = [*res["flags"], "podejrzana", "cyrylica_w_tytule"]
    # karty do kopania bez wyjść obrazu (P106, P104, CMP...) – nie do grania
    if r["profile"] == "karty_graficzne" and res["is_target"] and MINING.search((r["title"] or "").lower()):
        res["flags"] = [*res["flags"], "karta_koparkowa"]
    if r["profile"] == "karty_graficzne" and res["is_target"] and MXM.search((r["title"] or "").lower()):
        res["flags"] = [*res["flags"], "karta_laptopowa"]
    return res


def _save(conn, r, res) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO classification (offer_id, profile, kind, is_target, reason, flags) VALUES (?, ?, ?, ?, ?, ?)",
        (r["id"], r["profile"], res["kind"], res["is_target"], res["reason"], json.dumps(res["flags"], ensure_ascii=False)),
    )


def classify_all(conn: sqlite3.Connection) -> collections.Counter:
    """(Re)classify all offers. Returns counts per (profile, kind) for active offers."""
    stats = collections.Counter()
    rows = conn.execute(SELECT).fetchall()
    manual = manual_decisions(conn)
    conn.execute("DELETE FROM classification")
    for r in rows:
        res = _classify_row(r, manual)
        if res is None:
            continue
        _save(conn, r, res)
        if r["active"]:
            stats[(r["profile"], res["kind"])] += 1
    # model "do serwisu?" (src/ml.py): może potwierdzić albo przegłosować reguły uszkodzeń
    try:
        from .ml import score_all
        score_all(conn)
    except Exception as e:                       # noqa: BLE001 – bez modelu działają same reguły
        print(f"  model ML pominięty: {e.__class__.__name__}: {e}")
    return stats


def classify_one(conn: sqlite3.Connection, offer_id: int) -> dict | None:
    """Przelicz jedną ofertę (po ręcznej decyzji w panelu) – bez modelu ML; pełne przeliczenie przy aktualizacji."""
    r = conn.execute(SELECT + " WHERE id = ?", (offer_id,)).fetchone()
    if r is None:
        return None
    res = _classify_row(r, manual_decisions(conn))
    if res is not None:
        _save(conn, r, res)
    return res
