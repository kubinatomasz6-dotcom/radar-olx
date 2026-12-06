"""Plik ocen ofert dla wtyczki na OLX (Radar na stronie OLX, 06.12): `oceny.json.gz` w prywatnym repo z danymi
(szuflada „oceny”). Wtyczka pobiera go co kilka minut i na liście ofert OLX pokazuje „Zsynchronizowane”, werdykt
i zarobek, a na stronie ogłoszenia: opłacalność, wycenę części (komputery) i te same części na OLX.

Zarobek i werdykt – DOKŁADNIE jak na stronie (src/werdykt.py). Tylko aktywne, właściwe oferty z wyceną (bez „brak wyceny”).
Format (klucze skrócone – plik idzie do przeglądarki):
  {"v": 1, "t": ISO, "o": {"<id>": {s, p, w, z, v, c, vs, pw, k, n, d, t, cena, m, u, fl, pc?}}, "sp": {klucz: [...]}}
  s = źródło ("o" OLX / "v" Vinted), p = dział, w = werdykt (k/na/n/x/p/b, src/werdykt.KOD), z = zarobek, v = sprzedamy
  za (komputery: suma części), c = koszt z dostawą, vs = % względem rynku, pw = pewność, k = pozycja cennika (te same
  części), n = sprzedanych w oknie, d = dni do sprzedaży, t = tytuł, cena, m = miasto, u = link (bez https://www.olx.pl),
  fl = flagi ryzyka; tylko „kupuj”: kat = dział OLX, f = zdjęcie, ts = data wystawienia/odświeżenia, st = stan; pc = komputer: części {cpu, gpu, ram_gb, dyski, czesci, wartosc_czesci, brakuje, rentownosc}.
  sp = ostatnie sprzedaże pozycji (do 3): [nazwa, cena, data, dni wystawienia]; fl (główny) = etykiety flag jak na stronie.

    python -m src.oceny            -> data/online/oceny.json.gz (+ rozmiar, liczba ofert)
"""
from __future__ import annotations

import gzip
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from . import db, jakosc, werdykt

TAG, ASSET = "oceny", "oceny.json.gz"
OLX = "https://www.olx.pl"
FLAGI = sorted(jakosc.HOT_BAD | {"sa_tansze"})        # do opisu na stronie oferty; reszta flag zbędna w przeglądarce

QUERY = """
SELECT o.id, o.profile, o.title, o.url, o.price, o.city, COALESCE(o.zrodlo, 'olx') AS zrodlo, o.category_id,
       COALESCE(o.refreshed_at, o.created_at) AS kiedy, o.condition,
       json_extract(o.raw_json, '$.photos[0].link') AS foto,
       o.is_business AS firma, o.olx_delivery AS dostawa,
       json_extract(o.raw_json, '$.location.city.normalized_name') AS lok_m,
       json_extract(o.raw_json, '$.location.region.normalized_name') AS lok_w,
       c.flags AS cflags, f.flags AS fflags, f.model_key, f.market_median, f.vs_market_pct, f.extra, f.total_cost,
       f.fair_conf, json_extract(f.wycena, '$.zysk_zl') AS wy_zysk, json_extract(f.wycena, '$.klucz') AS klucz,
       json_extract(f.wycena, '$.plynnosc.sprzedanych') AS n_sprz,
       json_extract(f.wycena, '$.plynnosc.dni_do_sprzedazy') AS dni
FROM offers o JOIN classification c ON c.offer_id = o.id JOIN features f ON f.offer_id = o.id
WHERE o.active = 1 AND c.is_target = 1
"""
PC_POLA = ("cpu", "cpu_key", "gpu", "gpu_key", "ram_gb", "ddr", "dyski", "czesci", "wartosc_czesci", "brakuje",
           "rentownosc_pct", "ocena_rent")


def _liczba(v, nd: int = 0):
    if v is None or pd.isna(v):
        return None
    return round(float(v), nd) if nd else int(round(float(v)))


def zbuduj(conn: sqlite3.Connection, now: datetime | None = None) -> dict:
    df = pd.read_sql(QUERY, conn)
    df["fl"] = [sorted(set(json.loads(a or "[]") + json.loads(b or "[]"))) for a, b in zip(df.cflags, df.fflags)]
    ex = [json.loads(x) if x else {} for x in df.extra]
    num = lambda xs: pd.to_numeric(pd.Series(xs, index=df.index, dtype="object"), errors="coerce")  # noqa: E731
    brutto = num([e.get("zysk_zl") if p == "komputery" else w for e, w, p in zip(ex, df.wy_zysk, df.profile)])
    df["wartosc"] = num([e.get("wartosc_czesci") if p == "komputery" and e.get("wartosc_czesci") is not None else m
                         for e, p, m in zip(ex, df.profile, df.market_median)])
    df["zysk"], grosze = werdykt.zysk(df.market_median, df.total_cost, df.price, df.profile, brutto)
    df.loc[grosze, "wartosc"] = float("nan")
    df["w"] = werdykt.werdykt_ui(df).map(werdykt.KOD)
    oferty = {}
    for r, e in zip(df.itertuples(index=False), ex):
        if r.w == "b":                                   # bez wyceny = bez wglądu statystycznego -> bez plakietki
            continue
        o = {"s": "v" if r.zrodlo == "vinted" else "o", "p": r.profile, "w": r.w, "z": _liczba(r.zysk),
             "v": _liczba(r.wartosc), "c": _liczba(r.total_cost), "vs": _liczba(r.vs_market_pct),
             "pw": r.fair_conf or None, "k": r.klucz or (r.model_key or None), "n": _liczba(r.n_sprz),
             "d": _liczba(r.dni), "t": (r.title or "")[:90], "cena": _liczba(r.price, 2), "m": r.city or None,
             "u": (r.url or "").removeprefix(OLX), "fl": [x for x in r.fl if x in FLAGI] or None}
        if r.w == "k":                                   # „Pokaż tylko opłacalne” we wtyczce: karta z dział, zdjęciem i datą
            o.update({"kat": _liczba(r.category_id), "f": r.foto or None, "ts": (r.kiedy or None), "st": r.condition or None,
                      # pod filtry OLX na liście (lokalizacja w adresie, prywatne/firmowe, przesyłka OLX)
                      "b": _liczba(r.firma), "dl": _liczba(r.dostawa), "lm": r.lok_m or None, "lw": r.lok_w or None})
        if r.profile == "komputery":
            o["pc"] = {k: e.get(k) for k in PC_POLA if e.get(k) not in (None, [], {})}
        oferty[str(r.id)] = {k: v for k, v in o.items() if v is not None}
    klucze = {o["k"] for o in oferty.values() if o.get("k")}
    sp: dict[str, list] = {}
    for kl, nazwa, cena, kiedy, dni in conn.execute(
            """SELECT klucz, nazwa, price, sold_at, dni_na_olx FROM sprzedaze
               WHERE do_ceny = 1 AND COALESCE(rodzaj, 'sprzedana') = 'sprzedana' ORDER BY sold_at DESC"""):
        if kl in klucze and len(sp.setdefault(kl, [])) < 3:
            sp[kl].append([nazwa, _liczba(cena), (kiedy or "")[:10], _liczba(dni)])
    now = now or datetime.now(timezone.utc)
    etykiety = {f: werdykt.FLAG_LABELS.get(f, f) for f in FLAGI}
    return {"v": 1, "t": now.isoformat(timespec="seconds"), "o": oferty, "sp": sp, "fl": etykiety}


def zapisz(dest: Path, src: Path | None = None) -> dict:
    """Plik ocen z bazy `src` (domyślnie bazy bota) -> dest (.json.gz). -> {"plik", "ofert", "kb_gz"}."""
    c = sqlite3.connect(f"file:{src or db.DB_PATH}?mode=ro", uri=True)
    try:
        d = zbuduj(c)
    finally:
        c.close()
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(dest, "wt", encoding="utf-8", compresslevel=9) as f:
        json.dump(d, f, ensure_ascii=False, separators=(",", ":"))
    return {"plik": str(dest), "ofert": len(d["o"]), "kb_gz": round(dest.stat().st_size / 1024)}


def wyslij(baza: Path, praca: Path) -> dict:
    """Zbuduj i podmień plik ocen w prywatnym repo (szuflada „oceny”)."""
    from . import github_dane as gh
    k = zapisz(Path(praca) / ASSET, src=baza)
    gh.wyslij_do(TAG, ASSET, Path(k["plik"]))
    return k


if __name__ == "__main__":
    print(zapisz(Path(db.DB_PATH).parent / "online" / ASSET))
