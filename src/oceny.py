"""Plik ocen ofert dla wtyczki na OLX (Radar na stronie OLX, 06.12): `oceny.json.gz` w prywatnym repo z danymi
(szuflada „oceny”). Wtyczka pobiera go co kilka minut i na liście ofert OLX pokazuje „Zsynchronizowane”, werdykt
i zarobek, a na stronie ogłoszenia: opłacalność, wycenę części (komputery) i te same części na OLX.

Zarobek i werdykt – DOKŁADNIE jak na stronie (src/werdykt.py). Tylko aktywne, właściwe oferty z wyceną (bez „brak wyceny”).
Format (klucze skrócone – plik idzie do przeglądarki):
  {"v": 1, "t": ISO, "o": {"<id>": {s, p, w, z, v, c, vs, pw, k, n, d, t, cena, m, u, fl, pc?}}, "sp": {klucz: [...]},
   "al": {klucz: [al_med, al_min, url, n]}, "al_t": ISO}
  s = źródło ("o" OLX / "v" Vinted; oferty Allegro Lokalnie nie trafiają do „o”), p = dział, w = werdykt (k/na/n/x/p/b, src/werdykt.KOD), z = zarobek, v = sprzedamy
  za (komputery: suma części), c = koszt z dostawą, vs = % względem rynku, pw = pewność, k = pozycja cennika (te same
  części), n = sprzedanych w oknie, d = dni do sprzedaży, t = tytuł, cena, m = miasto, u = link (bez https://www.olx.pl),
  fl = flagi ryzyka; tylko „kupuj”: kat = dział OLX, f = zdjęcie, ts = data wystawienia/odświeżenia, st = stan; pc = komputer: części {cpu, gpu, ram_gb, dyski, czesci, wartosc_czesci, brakuje, rentownosc}.
  sp = ostatnie sprzedaże pozycji (do 3): [nazwa, cena, data, dni wystawienia]; fl (główny) = etykiety flag jak na stronie.
  al = cena na Allegro Lokalnie dla pozycji k ofert z „o” (ceny_al niżej): al_med = mediana cen ofert AL (zł, „nowe”
  sprowadzone do używanych), al_min = najtańsza sensowna oferta (zł), url = pełny link do reprezentatywnego ogłoszenia
  AL, n = liczba ofert AL na użytym poziomie (n < 3 = mało danych); al_t = ostatnio widziana oferta AL.

    python -m src.oceny            -> data/online/oceny.json.gz (+ rozmiar, liczba ofert)
"""
from __future__ import annotations

import gzip
import json
import math
import sqlite3
import statistics
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from . import db, jakosc, werdykt

TAG, ASSET = "oceny", "oceny.json.gz"
AL = "allegro_lokalnie"
ZRODLO_KOD = {"olx": "o", "vinted": "v", AL: "a"}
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
        if r.zrodlo == AL:                               # nakładka działa na olx.pl – id ofert AL nic tam nie znaczy
            continue
        o = {"s": ZRODLO_KOD.get(r.zrodlo, "o"), "p": r.profile, "w": r.w, "z": _liczba(r.zysk),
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
    czesci_pc = set()                                  # v3.37: procesor i karta z zestawów – cena AL obok wyceny części
    for o in oferty.values():
        pc = o.get("pc") or {}
        if pc.get("cpu_key"):
            czesci_pc.add("procesory|model|" + pc["cpu_key"])
        if pc.get("gpu_key"):
            czesci_pc.add("karty_graficzne|model|" + pc["gpu_key"])
    sp: dict[str, list] = {}
    for kl, nazwa, cena, kiedy, dni in conn.execute(
            """SELECT klucz, nazwa, price, sold_at, dni_na_olx FROM sprzedaze
               WHERE do_ceny = 1 AND COALESCE(rodzaj, 'sprzedana') = 'sprzedana' ORDER BY sold_at DESC"""):
        if kl in klucze and len(sp.setdefault(kl, [])) < 3:
            sp[kl].append([nazwa, _liczba(cena), (kiedy or "")[:10], _liczba(dni)])
    now = now or datetime.now(timezone.utc)
    etykiety = {f: werdykt.FLAG_LABELS.get(f, f) for f in FLAGI}
    olx_cena: dict[str, list] = {}                     # cena OLX pozycji (wartość rynkowa) – do progu al_min
    for r in df.itertuples(index=False):
        k = r.klucz or r.model_key
        if k in klucze and r.zrodlo == "olx" and str(r.id) in oferty and _liczba(r.market_median):
            olx_cena.setdefault(k, []).append(float(r.market_median))
    al, al_t = ceny_al(conn, {k: (statistics.median(olx_cena[k]) if k in olx_cena else None) for k in klucze | czesci_pc})
    out = {"v": 1, "t": now.isoformat(timespec="seconds"), "o": oferty, "sp": sp, "fl": etykiety, "al": al}
    if al_t:
        out["al_t"] = al_t
    return out


# ------------------------------------------------------------------------------- cena na Allegro Lokalnie (10.12)
AL_MIN_N = 3                     # poziom (model -> układ / rodzina / typ+pojemność) brany od n ofert AL
AL_SENSOWNA = 0.6                # al_min: najtańsza oferta ≥ 0,6 × max(mediana AL, cena OLX pozycji) – bez przynęt „1 zł”
AL_TYPY = ("kup_teraz", "ogloszenie")      # licytacje: bieżąca oferta to nie cena – poza ceną AL
AL_QUERY = """
SELECT o.id, o.profile, o.price, o.condition, o.title, o.url, o.is_business, o.olx_delivery, o.last_seen,
       COALESCE(o.created_at, o.first_seen) AS kiedy, COALESCE(o.zrodlo, 'olx') AS zrodlo, 1 AS active,
       CASE WHEN o.zrodlo = 'allegro_lokalnie' THEN json_extract(o.raw_json, '$.typ') END AS al_typ,
       f.model_key, f.capacity_gb, f.disk_type, f.is_ssd, f.extra,
       COALESCE(f.flags, '[]') AS fflags, COALESCE(c.flags, '[]') AS cflags
FROM offers o JOIN classification c ON c.offer_id = o.id JOIN features f ON f.offer_id = o.id
WHERE o.active = 1 AND c.is_target = 1
"""


def _epoka(ts) -> float:
    try:
        d = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return 0.0
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()


def ceny_al(conn: sqlite3.Connection, klucze: dict) -> tuple[dict, str | None]:
    """Cena Allegro Lokalnie dla pozycji cennika OLX. klucze: {klucz pozycji: cena OLX (wartość rynkowa) albo None}.
    -> ({klucz: [al_med, al_min, url, n]}, czas ostatnio widzianej oferty AL).

    Pula (jak cennik OLX, ale osobno – AL nie miesza się z wyceną OLX): aktywne właściwe oferty AL, typ Kup teraz /
    Ogłoszenie (bez licytacji), bez flag wykluczających z ceny (wycena.EXCLUDE: uszkodzone, koparkowe, podróbki…) i bez
    stanu „Uszkodzone”; „Nowe” dzielone mnożnikiem nowe/używane działu (jak w wycenie), żeby porównywać z ceną używanego;
    przy ≥ 5 ofertach odstające ponad odrzuc_odstajace_x (2,5×) od mediany precz (jak Engine._trim).
    Poziom: najbardziej szczegółowy z łańcucha pozycji (model -> układ / rodzina / typ+pojemność) z n ≥ AL_MIN_N;
    gdy żaden nie ma 3 ofert – najbardziej szczegółowy z jakąkolwiek ofertą (n mówi, że to mało danych).
    al_min = cena (faktyczna, zł) najtańszej oferty, której cena „jak używany” ≥ 0,6 × max(al_med, cena OLX).
    Reprezentatywne ogłoszenie: najbliższe mediany (remis: najnowsze, osoba prywatna, z wysyłką); przy n < 3 – najtańsze
    sensowne."""
    from . import wycena
    if not klucze:
        return {}, None
    s = wycena.settings()
    cols = [d[0] for d in conn.execute(AL_QUERY + " LIMIT 0").description]
    rows = []
    for r in conn.execute(AL_QUERY):
        o = dict(zip(cols, r))
        o["flags"] = set(json.loads(o.pop("fflags"))) | set(json.loads(o.pop("cflags")))
        try:
            o["extra_d"] = json.loads(o["extra"] or "{}") or {}
        except ValueError:
            o["extra_d"] = {}
        rows.append(o)
    aly = [o for o in rows if o["zrodlo"] == AL]
    if not aly:
        return {}, None
    al_t = max((o["last_seen"] for o in aly if o["last_seen"]), default=None)

    def poz(o):                                       # klucze poziomów z ceną wprost (bez krzywych zł/TB), od ogólnego
        return [wycena.key_str(key) for _, key, _, curve in wycena.levels(o) if curve is None]

    lancuch: dict[str, list[str]] = {}                # pozycja OLX -> [ogólniejsze…, ona]
    for o in rows:
        if o["zrodlo"] == AL:
            continue
        ch = poz(o)
        for i, k in enumerate(ch):
            if k in klucze and k not in lancuch:
                lancuch[k] = ch[:i + 1]
    new_x = wycena.Engine._new_factor(None, rows)     # ten sam mnożnik nowe/używane co wycena (z ofert OLX)
    excl = set(wycena.EXCLUDE)
    pula: dict[str, list] = {}
    for o in aly:
        low = s.get("pc_min", 300) if o["profile"] == "komputery" else 1
        if (o["al_typ"] not in AL_TYPY or not o["price"] or o["price"] <= low or o["flags"] & excl
                or (o["condition"] or "").startswith("Usz")):
            continue
        x = new_x.get(o["profile"], s["new_default"]) if (o["condition"] or "").startswith("Now") else 1.0
        for k in poz(o):
            pula.setdefault(k, []).append((o["price"] / x, o))
    lim = math.log(s["outlier_x"])
    grupy: dict[str, list] = {}
    for k, items in pula.items():
        if len(items) >= 5:
            m = math.log(statistics.median(v for v, _ in items))
            items = [it for it in items if abs(math.log(it[0]) - m) <= lim]
        if items:
            grupy[k] = sorted(items, key=lambda it: it[0])
    out = {}
    for k, cena_olx in klucze.items():
        ch = [x for x in lancuch.get(k, [k]) if x in grupy]
        if not ch:
            continue
        poziom = next((x for x in reversed(ch) if len(grupy[x]) >= AL_MIN_N), ch[-1])
        items = grupy[poziom]
        med = statistics.median(v for v, _ in items)
        prog = AL_SENSOWNA * max(med, cena_olx or 0)
        sensowne = [it for it in items if it[0] >= prog]
        tania = min(sensowne, key=lambda it: (it[1]["price"], -_epoka(it[1]["kiedy"]))) if sensowne else None
        if len(items) < AL_MIN_N and tania:
            repr_ = tania
        else:
            repr_ = min(items, key=lambda it: (abs(it[0] - med), -_epoka(it[1]["kiedy"]), it[1]["is_business"] or 0,
                                               -(it[1]["olx_delivery"] or 0)))
        najt = tania[1]["price"] if tania else None
        if najt is not None and najt > med:            # „najtaniej” to cena nowej sztuki (mediana jest sprowadzona do
            najt = None                                # używanych) – nie pokazujemy „najtaniej” wyżej niż mediana
        out[k] = [_liczba(med), _liczba(najt), repr_[1]["url"], len(items)]
    return out, al_t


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
