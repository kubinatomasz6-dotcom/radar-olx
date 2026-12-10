"""🔎 Szukaj – cechy do filtrowania każdego podzespołu (panel/szukaj.py).

Z tego, co bot już rozpoznał (features + extra), robi kolumny filtrów na dział. Braki uzupełnia z samego modelu:
gniazdo i generacja procesora (i5-12400F -> LGA1700, Ryzen 5 5600 -> AM4), seria karty (RTX 3060 -> „RTX 30”).
Brak cechy = None – panel pokazuje takie oferty po zaznaczeniu „pokaż też nierozpoznane”.
"""
from __future__ import annotations

import json
import re

import pandas as pd

INTEL_SOCKET = [(1, 1, "LGA1156"), (2, 3, "LGA1155"), (4, 5, "LGA1150"), (6, 9, "LGA1151"), (10, 11, "LGA1200"),
                (12, 14, "LGA1700")]
AMD_SOCKET = {1: "AM4", 2: "AM4", 3: "AM4", 4: "AM4", 5: "AM4", 7: "AM5", 8: "AM5", 9: "AM5"}


def cpu_info(model_key: str | None) -> tuple[str | None, str | None]:
    """'Intel i5-12400F' -> ('LGA1700', 'Intel 12. gen'); 'AMD Ryzen 5 5600X' -> ('AM4', 'Ryzen 5000').
    Platformy HEDT, mobilne, Xeon, Threadripper – (None, None): lepiej nie zgadywać."""
    k = (model_key or "").strip()
    m = re.search(r"\bi[3579]-(\d{3,5})([a-z]{0,2})\b", k, re.I)
    if m:
        num, suf = m.group(1), m.group(2).upper()
        if suf.startswith("X") or suf in ("U", "H", "HQ", "HK", "M", "Y"):
            return None, None
        gen = int(num[:2]) if len(num) == 5 else (int(num[0]) if len(num) == 4 else 1)
        sock = next((s for lo, hi, s in INTEL_SOCKET if lo <= gen <= hi), None)
        return sock, f"Intel {gen}. gen"
    if re.search(r"core ultra|ultra [579] \d{3}", k, re.I):
        return "LGA1851", "Intel Core Ultra"
    m = re.search(r"\b(?:pentium|celeron)\s+(?:gold\s+)?g(\d{3,4})\b", k, re.I)
    if m:
        n = int(m.group(1))
        sock = ("LGA1155" if n < 1000 or 1600 <= n < 2200 else "LGA1150" if 3200 <= n < 3500
                else "LGA1151" if 3900 <= n < 3999 or 4400 <= n < 5000 or 5400 <= n < 5700
                else "LGA1200" if 5900 <= n < 7000 else "LGA1700" if n >= 7000 else None)
        return sock, "Pentium / Celeron"
    if re.search(r"\bcore 2 (duo|quad)\b", k, re.I):
        return "LGA775", "Core 2"
    m = re.search(r"\bxeon e5-\d{4}\w* v(\d)\b", k, re.I)
    if m:
        return ("LGA2011-3" if m.group(1) in ("3", "4") else "LGA2011"), f"Xeon E5 v{m.group(1)}"
    if re.search(r"\bfx-\d{4}", k, re.I):
        return "AM3+", "AMD FX"
    if re.search(r"\bathlon (3000g|2\d0ge?|3\d0ge?)\b", k, re.I):
        return "AM4", "Athlon (AM4)"
    if re.search(r"\bphenom\b", k, re.I):
        return "AM3", "Phenom"
    m = re.search(r"\bryzen [3579] (\d)(\d{3})([a-z0-9]{0,3})\b", k, re.I)
    if m and "threadripper" not in k.lower():
        series, suf = int(m.group(1)), m.group(3).upper()
        if suf in ("U", "H", "HS", "HX"):
            return None, None
        return AMD_SOCKET.get(series), f"Ryzen {series}000"
    return None, None


def gpu_seria(model_key: str | None) -> str | None:
    """'RTX 3060 Ti 8GB' -> 'RTX 30'; 'GTX 1660 Super' -> 'GTX 16'; 'RX 6700 XT' -> 'RX 6000'; 'Arc A770' -> 'Arc'."""
    k = (model_key or "").upper()
    m = re.search(r"\bRTX (\d{2})\d{2}\b", k)
    if m:
        return f"RTX {m.group(1)}"
    m = re.search(r"\bGTX (\d{3,4})\b", k)
    if m:
        n = m.group(1)
        return f"GTX {n[:2]}" if len(n) == 4 else "GTX 900 i starsze"
    m = re.search(r"\bRX (\d)(\d{2,3})\b", k)
    if m:
        return f"RX {m.group(1)}000" if len(m.group(1) + m.group(2)) == 4 else "RX 400/500"
    if "ARC" in k:
        return "Arc"
    if re.search(r"\bVEGA|RADEON VII", k):
        return "Vega / Radeon VII"
    if re.search(r"\bQUADRO|TESLA|RTX A\d", k):
        return "Profesjonalne"
    if k.startswith("RETRO"):
        return "retro"
    if re.search(r"\bGT \d{3,4}\b", k):
        return "GT (budżetowe)"
    if re.search(r"\bR[579] \d{3}", k):
        return "Radeon R5/R7/R9"
    if re.search(r"\bHD \d{4}", k):
        return "Radeon HD"
    if re.search(r"GEFORCE|\bGTS\b", k):
        return "GeForce (starsze)"
    return "starsze" if k else None


def _extra(s) -> dict:
    if isinstance(s, dict):
        return s
    try:
        return json.loads(s or "{}") or {}
    except (TypeError, ValueError):
        return {}


def atrybuty(conn, df: pd.DataFrame) -> pd.DataFrame:
    """df = aktywne oferty panelu (C.load_offers). Dokłada kolumny f_* (cechy filtrów) i foto (pierwsze zdjęcie)."""
    ids = [int(i) for i in df.id]
    ex, foto = {}, {}
    for k in range(0, len(ids), 900):
        part = ids[k:k + 900]
        q = ",".join("?" * len(part))
        for oid, extra, ph in conn.execute(
                f"""SELECT o.id, f.extra, COALESCE(json_extract(o.raw_json, '$.photos[0].link'), json_extract(o.raw_json, '$.photo.url')) FROM offers o
                    LEFT JOIN features f ON f.offer_id = o.id WHERE o.id IN ({q})""", part):
            ex[oid], foto[oid] = _extra(extra), ph
    d = df.copy()
    e = d.id.map(lambda i: ex.get(i, {}))
    d["foto"] = d.id.map(foto)
    g = lambda key: e.map(lambda x: x.get(key))                       # noqa: E731
    prof = d.profile
    # karty
    d["f_producent_ukladu"] = g("producent_ukladu").replace({"ATI/AMD": "AMD", "ATI": "AMD"})
    d["f_seria"] = d.model_key.map(gpu_seria).where(prof == "karty_graficzne")
    d["f_vram"] = g("vram_gb")
    # procesory
    ci = d.model_key.map(cpu_info)
    d["f_socket"] = g("socket").fillna(ci.map(lambda t: t[0])).where(prof == "procesory", g("socket"))
    d["f_generacja"] = ci.map(lambda t: t[1]).where(prof == "procesory")
    d["f_opakowanie"] = g("opakowanie")
    # RAM
    d["f_ddr"] = g("typ").where(prof == "ram", g("ddr"))
    d["f_format"] = g("format")
    d["f_konfiguracja"] = [f"{int(m)}×{int(gb)} GB" if pd.notna(m) and pd.notna(gb) and m and gb else None
                           for m, gb in zip(g("moduly"), g("modul_gb"))]
    d["f_mhz"] = pd.to_numeric(g("mhz"), errors="coerce")
    d["f_ecc"] = g("ecc")
    # dyski
    d["f_typ_dysku"] = d.disk_type.where(prof == "dyski")
    d["f_pojemnosc"] = pd.to_numeric(d.capacity_gb, errors="coerce")
    d["f_kondycja"] = pd.to_numeric(d.health_pct, errors="coerce")
    # komputery
    d["f_cpu"] = g("cpu_key")
    gpu = g("gpu_key")
    bez = d.model_key.fillna("").str.contains("bez dedykowanej karty", regex=False)
    d["f_gpu"] = gpu.where(~bez, "bez karty")
    d["f_ram_gb"] = pd.to_numeric(g("ram_gb"), errors="coerce")
    d["f_dysk_gb"] = pd.to_numeric(g("dyski_gb"), errors="coerce")
    d["f_rozebrac"] = pd.to_numeric(g("rentownosc_pct"), errors="coerce")
    d["f_marka"] = d.brand
    # płyty główne
    d["f_chipset"] = g("chipset").where(prof == "plyty_glowne")
    d["f_seria_plyty"] = g("series").where(prof == "plyty_glowne")
    d["f_rodzaj_plyty"] = g("rodzaj").map(lambda r: {"desktop": "desktop", "oem": "OEM", "serwer": "serwerowa", "retro": "retro",
                                                     "chinska": "chińska", "hedt_workstation": "HEDT"}.get(r, r)
                                          if isinstance(r, str) else None).where(prof == "plyty_glowne")
    d["f_wifi"] = g("wifi")
    return d


# Opis filtrów na dział: (kolumna, etykieta, rodzaj) – rodzaj: "lista" (wiele wartości), "od" (minimum), "tak"
FILTRY = {
    "karty_graficzne": [("f_producent_ukladu", "Producent układu", "lista"), ("f_seria", "Seria", "lista"),
                        ("model_key", "Model", "lista"), ("f_vram", "Pamięć (VRAM, GB)", "lista"),
                        ("f_marka", "Producent karty", "lista")],
    "procesory": [("f_marka", "Marka", "lista"), ("f_generacja", "Generacja", "lista"), ("f_socket", "Gniazdo", "lista"),
                  ("model_key", "Model", "lista"), ("f_opakowanie", "Box / tray", "lista")],
    "ram": [("f_ddr", "Typ", "lista"), ("f_format", "Format (DIMM = PC, SO-DIMM = laptop)", "lista"),
            ("f_pojemnosc", "Pojemność razem (GB)", "lista"), ("f_konfiguracja", "Kości", "lista"),
            ("f_mhz", "Taktowanie od (MHz)", "od"), ("f_ecc", "ECC (serwerowe)", "tak")],
    "dyski": [("f_typ_dysku", "Typ", "lista"), ("f_pojemnosc", "Pojemność (GB)", "lista"), ("f_marka", "Marka", "lista"),
              ("f_kondycja", "Kondycja od (%)", "od")],
    "komputery": [("f_cpu", "Procesor", "lista"), ("f_gpu", "Karta graficzna", "lista"), ("f_ram_gb", "RAM od (GB)", "od"),
                  ("f_ddr", "Typ RAM", "lista"), ("f_dysk_gb", "Dyski razem od (GB)", "od"),
                  ("f_rozebrac", "Opłaca się rozebrać na części", "tak")],
    "plyty_glowne": [("f_socket", "Gniazdo", "lista"), ("f_chipset", "Chipset", "lista"), ("f_format", "Format", "lista"),
                     ("f_ddr", "Typ RAM", "lista"), ("f_marka", "Producent", "lista"), ("f_seria_plyty", "Seria", "lista"),
                     ("f_rodzaj_plyty", "Rodzaj", "lista"), ("f_wifi", "Wi-Fi", "tak")],
}


def zastosuj(d: pd.DataFrame, profile: str, wybory: dict, nierozpoznane: bool) -> pd.DataFrame:
    """wybory: kolumna -> lista wartości / minimum / True. nierozpoznane=True zostawia oferty bez danej cechy."""
    for col, _, rodzaj in FILTRY.get(profile, []):
        v = wybory.get(col)
        if v in (None, [], False, 0, ""):
            continue
        s = d[col]
        if rodzaj == "lista":
            ok = s.isin(v)
        elif rodzaj == "od":
            ok = s >= v
        elif col == "f_rozebrac":
            ok = s > 0
        else:
            ok = s.astype(object).isin([True, 1])
        d = d[ok | (s.isna() if nierozpoznane else False)]
    return d
