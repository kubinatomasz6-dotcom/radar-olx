"""Wycena opłacalności: ile oferta jest NAPRAWDĘ warta i ile kosztuje Cię naprawdę.

Dla każdej właściwej oferty (dysk, karta, procesor, RAM, komputer) liczymy:

1. WARTOŚĆ RYNKOWĄ (features.market_median) – czego można się spodziewać za taki egzemplarz:
   - porównywalne oferty z kilku poziomów, od najbardziej konkretnego do ogólnego, np. dla dysku:
       typ + pojemność (NVMe Gen4, 1 TB) -> typ (NVMe Gen4, zł/TB z krzywą pojemności) – bez konkretnego modelu,
     dla procesora: model -> rodzina ("Intel i5, 7. gen."), dla karty: model z VRAM -> układ ("RTX 3060"),
     dla RAM: konfiguracja -> typ + format + pojemność (zł/GB) -> typ + format (zł/GB z krzywą pojemności);
   - poziomy łączone "z przyciąganiem" (shrinkage): mało ofert konkretnego modelu -> wynik bliżej poziomu ogólniejszego,
     dużo ofert -> liczy się sam model. Dzięki temu wyceniamy też rzadkie modele, a pojedyncza dziwna cena nie psuje wyniku;
   - źródła cen: aktywne ogłoszenia (ogłoszenia wiszące > 21 dni ważą mniej – nikt ich nie kupuje) i ZNIKNIĘTE
     ogłoszenia z ostatnich 30 dni (przybliżenie ceny, za którą rzeczy się SPRZEDAJĄ) – waga 1 (config: waga_sprzedanych);
   - ceny sprowadzone do "używany": oferty "Nowe" dzielone przez mnożnik nowe/używane wyliczony z danych;
   - odrzucone wartości odstające (2,5× od mediany), uszkodzone, podróbki, komplety, podejrzane;
   - oferta nie wpływa na własną wycenę (leave-one-out).
   Na koniec korekta na ten egzemplarz: nowy (× mnożnik), kondycja dysku < 90% / < 80%, HDD po > 30 000 h.

2. KOSZT CAŁKOWITY (features.total_cost): cena + dostawa (Przesyłka OLX) albo dojazd (tylko odbiór osobisty, km × 2).

3. OCENĘ: vs_market_pct = koszt całkowity (z dostawą) vs wartość rynkowa. świetna ≤ -25%, dobra ≤ -10%
   (config.yaml: wycena). Zysk w zł (wartość - koszt) poniżej min_zysk_zl -> flaga "maly_zysk": tani sprzęt
   z małym zyskiem odpada przed możliwie opłacalnymi (i przed analizą AI).
   "świetna" tylko przy pewności co najmniej średniej; przy niskiej najwyżej "dobra". ≤ -60% -> flaga "podejrzana".

4. DODATKI (features.wycena, JSON): poziomy wyceny i liczby ofert, pewność, płynność (ile się sprzedaje i jak szybko),
   dni na OLX, obniżki, CENA DOCELOWA (target_price) – cena, przy której oferta staje się "dobra" (do negocjacji).

Raport porównawczy:  python -m src.wycena --raport   (pokrycie, trafność wyceny na sprzedanych, skuteczność ocen)
"""
import argparse
import bisect
import collections
import json
import math
import sqlite3
import statistics
import sys
from datetime import datetime, timezone

from . import lokalizacja
from .score import load_config

EXCLUDE = ("uszkodzony", "uszkodzony_opis", "karta_koparkowa", "karta_laptopowa", "podejrzana", "kilka_sztuk",
           "podrobka", "podrobka_wg_zdjec", "cena_za_komplet", "zuzyty", "wykluczona_recznie")
CONF_ORDER = {"niska": 0, "srednia": 1, "wysoka": 2}
DISK_BUCKETS = [32, 64, 128, 256, 512, 1000, 2000, 4000, 8000, 12000, 16000, 20000]
RAM_BUCKETS = [1, 2, 4, 8, 16, 32, 64, 128, 256]


# ---------- ustawienia ----------------------------------------------------------------------------------------

def settings(cfg: dict | None = None) -> dict:
    cfg = cfg if cfg is not None else load_config()
    w, m, d = cfg.get("wycena") or {}, cfg.get("market") or {}, cfg.get("dostawa") or {}
    k = w.get("kondycja") or {}
    return {
        "sold_days": float(w.get("okno_sprzedanych_dni", 60)),
        "min_sold": float(w.get("min_sprzedanych", 5)),
        "ask_q": float(w.get("kwantyl_ofert_gdy_brak_sprzedazy", 0.25)),
        "haggle": float(w.get("rabat_negocjacji_pct", 0)) / 100,
        "manual_weight": float(w.get("waga_recznych_sprzedazy", 2)),
        "expiry_margin": float(w.get("wygasniecie_margines_dni", 2)),
        "cheaper_max": int(w.get("odrzuc_gdy_tanszych", 3)),
        "pc_min": float((cfg.get("komputery") or {}).get("min_cena_zl", 300)),   # tańsze "komputery" = akcesoria
        "stale_days": float(w.get("stare_po_dniach", 21)),
        "stale_weight": float(w.get("waga_starych_ogloszen", 0.5)),
        "shrink": float(w.get("sila_przyciagania", 4)),
        "outlier_x": float(w.get("odrzuc_odstajace_x", 2.5)),
        "min_alone": float(w.get("min_ofert_bez_poziomu_wyzej", 3)),
        "new_default": float(w.get("nowe_mnoznik_domyslny", 1.15)),
        "health_90": float(k.get("ponizej_90", 0.9)), "health_80": float(k.get("ponizej_80", 0.75)),
        "hdd_hours": float(w.get("hdd_godziny_powyzej", 30000)), "hdd_hours_x": float(w.get("hdd_godziny_mnoznik", 0.9)),
        "great": float(w.get("swietna_pct", m.get("great_pct", -25))),
        "good": float(w.get("dobra_pct", m.get("good_pct", -10))),
        "sus": float(w.get("podejrzana_pct", m.get("suspicious_pct", -60))),
        "great_min_conf": str(w.get("swietna_min_pewnosc", "srednia")),
        "min_gain": w.get("min_zysk_zl", 80),               # liczba albo {domyslnie: .., dział: ..}
        "ship": float(d.get("przesylka_olx_zl", 15)),
        "per_km": float(d.get("zl_za_km", 0.6)),
    }


# ---------- pomocnicze ----------------------------------------------------------------------------------------

def _parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        d = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _snap(x: float, buckets: list[int]) -> int:
    """Najbliższa standardowa pojemność (w skali logarytmicznej): 960 GB -> 1000, 480 -> 512, 3 TB -> 4000 lub 2000."""
    return min(buckets, key=lambda b: abs(math.log(x / b)))


def wquantile(items: list[tuple[float, float]], q: float) -> float | None:
    """Kwantyl ważony [(wartość, waga)] – wartości posortowane rosnąco (q = 0,5 -> mediana)."""
    total = sum(w for _, w in items)
    if total <= 0:
        return None
    acc = 0.0
    for v, w in items:
        acc += w
        if acc >= total * q - 1e-9:
            return v
    return items[-1][0]


def wmedian(items: list[tuple[float, float]]) -> float | None:
    """Mediana ważona [(wartość, waga)] – wartości posortowane rosnąco."""
    return wquantile(items, 0.5)


def sold_ts(o: dict) -> str | None:
    """Kiedy ogłoszenie naprawdę zniknęło (Z-4.2, DA-04): ostatnio widziane aktywne (last_seen), nie przebieg, który
    zauważył brak (gone_ts) – między pełnymi skanami bywa kilka dni przerwy (27.11: 4 850 „sprzedaży” z 19–20.11).
    Bez last_seen (albo gdy późniejsze niż wykrycie) – gone_ts."""
    gone, seen = o.get("gone_ts"), o.get("last_seen")
    g, l_ = _parse(gone), _parse(seen)
    return seen if l_ and (g is None or l_ <= g) else gone


def likely_sold(o: dict, now: datetime, s: dict, window: bool = True) -> bool:
    """Ogłoszenie zniknęło z OLX PRZED końcem ważności = sprzedawca je zdjął (zwykle po sprzedaży). Wygasłe
    (zniknęło w ostatnich dniach ważności) się nie liczą. window=False: bez okna czasu (rejestr sprzedaży).
    Okno czasu liczone od daty sprzedaży (sold_ts), koniec ważności – od wykrycia (ostrożnie: wątpliwe = wygasło)."""
    if o["active"] or not o.get("gone_ts"):
        return False
    gone = _parse(o["gone_ts"])
    sold = _parse(sold_ts(o)) or gone
    if not gone or (window and (now - sold).days > s["sold_days"]):
        return False
    vt = _parse(o.get("valid_to"))
    return not (vt and (vt - gone).total_seconds() < s["expiry_margin"] * 86400)


def sold_or_ask(sold: list[float], ask: list[float], s: dict) -> float | None:
    """Prosta wersja zasady wyceny (części komputera: zł/GB, zł/TB): mediana sprzedaży, gdy jest ich dość,
    inaczej najtańsza ćwiartka cen wystawienia."""
    if len(sold) >= s["min_sold"]:
        return statistics.median(sold)
    if len(ask) >= 5:
        return sorted(ask)[int(len(ask) * s["ask_q"])]
    return None


def cpu_family(model_key: str | None) -> str | None:
    """'Intel i5-7400' -> 'Intel i5 gen7', 'Intel i5-12400F' -> 'Intel i5 gen12', 'AMD Ryzen 5 2600' -> 'AMD Ryzen 5 2xxx'."""
    import re
    k = model_key or ""
    m = re.search(r"\bi([3579])-(\d{4,5})", k)
    if m:
        num = m.group(2)
        gen = num[:2] if len(num) == 5 else num[0]
        return f"Intel i{m.group(1)} gen{gen}"
    m = re.search(r"Ryzen\s+(\d)\s+(?:PRO\s+)?(\d)\d{3}", k, re.I)
    if m:
        return f"AMD Ryzen {m.group(1)} {m.group(2)}xxx"
    m = re.search(r"Xeon\s+(E\d)-(\d{2})\d{2}\w*\s*(v\d)?", k, re.I)
    if m:
        return f"Intel Xeon {m.group(1)}-{m.group(2)}xx {m.group(3) or 'v1'}"
    return None


def gpu_chip(model_key: str | None) -> str | None:
    """'RTX 3060 12GB' -> 'RTX 3060' (układ bez pamięci)."""
    import re
    if not model_key:
        return None
    chip = re.sub(r"\s*\d+\s*GB\b.*$", "", model_key).strip()
    return chip or None


# ---------- poziomy wyceny dla każdego działu ------------------------------------------------------------------
# poziom: (nazwa, klucz grupy, jednostki) – jednostki = None (cena wprost) albo liczba TB / GB (cena za jednostkę).
# Kolejność: od NAJOGÓLNIEJSZEGO do najbardziej konkretnego (tak liczymy przyciąganie).

def rynek_olx(o: dict) -> bool:
    """Oferta z rynku OLX (cennik, sprzedaże, statystyki). Vinted i Allegro Lokalnie są tylko wyceniane względem OLX."""
    return (o.get("zrodlo") or "olx") == "olx"


def levels(o: dict) -> list[tuple]:
    p, key = o["profile"], o["model_key"]
    out = []
    if p == "dyski":
        cap, typ = o["capacity_gb"], o["disk_type"]
        if cap and typ and cap > 0:
            tb, b = cap / 1000, _snap(cap, DISK_BUCKETS)
            out.append(("typ", ("dyski", "typ", typ), tb, ("krzywa", "ssd" if o["is_ssd"] else "hdd", b)))
            out.append(("typ+pojemność", ("dyski", "typ_poj", typ, b), tb, None))
        # bez poziomu "model": dyski tego samego typu i pojemności to towar wymienny, a klucze modeli są zaszumione –
        # sprawdzone na danych (AUC zniknięć 05.11): z modelem 0,706, bez modelu 0,722
    elif p == "ram":
        gb, ex = o["capacity_gb"], o["extra_d"]
        typ, fmt = ex.get("typ") or o["disk_type"], ex.get("format")
        if fmt and ex.get("ecc"):
            # pamięć serwerowa (ECC / RDIMM / LRDIMM) to osobny, wąski rynek (Xeon / EPYC) – sprzedaje się dużo taniej
            # niż desktopowa tej samej pojemności; wspólna wycena dawała fałszywe „okazje” (np. 64 GB RDIMM jak UDIMM)
            fmt = f"{fmt} ECC"
        if gb and gb > 0 and typ and fmt:
            b = _snap(gb, RAM_BUCKETS)
            out.append(("typ+format", ("ram", "typ", typ, fmt), gb, ("krzywa", f"{typ} {fmt}", b)))
            out.append(("typ+format+pojemność", ("ram", "typ_poj", typ, fmt, b), gb, None))
        if key:
            out.append(("konfiguracja", ("ram", "model", key), None, None))
    elif p == "karty_graficzne":
        chip = gpu_chip(key)
        if chip:
            out.append(("układ", ("karty_graficzne", "chip", chip), None, None))
        if key:
            out.append(("model", ("karty_graficzne", "model", key), None, None))
    elif p == "procesory":
        fam = cpu_family(key)
        if fam:
            out.append(("rodzina", ("procesory", "rodzina", fam), None, None))
        if key:
            out.append(("model", ("procesory", "model", key), None, None))
    elif p == "komputery":
        # Ceny ZESTAWÓW (cennik komputerów; zysk z części liczy extract.py): komputery z rozpoznanym procesorem,
        # także od handlarzy (decyzja użytkownika: ich sprzedaże też pokazują prawdziwą cenę), bez niekompletnych
        # i bez monitora w cenie; "Nowe" sprowadzane do używanych mnożnikiem jak w innych działach.
        ex = o["extra_d"]
        if ex.get("cpu_key") and key and pc_comparable(o):
            out.append(("klasa", (p, "klasa", pc_class(key)), None, None))
            out.append(("konfiguracja", (p, "model", key), None, None))
            if ex.get("ram_gb"):
                out.append(("konfiguracja+RAM", (p, "pelna", key, int(ex["ram_gb"])), None, None))
    elif p == "plyty_glowne":
        # Płyty (badanie 10.12, 1017 ofert): samo gniazdo za grube (LGA1700: 190–1400 zł), chipset dzieli ceny ~2×,
        # seria/format dalej (Z790 UD ~400, Aorus Elite ~600, Hero ~1400; ITX +40–60%). Rodzaje nie-desktopowe
        # (OEM, serwer, retro, chińskie, HEDT) mają osobne koszyki – inaczej zaniżają / zawyżają ceny desktopu.
        ex = o["extra_d"]
        rodz, sock = ex.get("rodzaj") or "desktop", ex.get("socket") or o["disk_type"]
        dop = "" if rodz == "desktop" else f" · {RODZAJ_PLYTY.get(rodz, rodz)}"
        if sock:
            out.append(("gniazdo", (p, "gniazdo", f"{sock}{dop}"), None, None))
        if key:
            out.append(("chipset", (p, "chip", f"{key}{dop}"), None, None))
            det = " ".join(x for x in (ex.get("series"), ex.get("format") if ex.get("format") not in (None, "ATX") else None) if x)
            if det:
                out.append(("model", (p, "model", f"{key} {det}{dop}"), None, None))
    elif key:
        out.append(("konfiguracja", (p, "model", key), None, None))
    return out


RODZAJ_PLYTY = {"oem": "OEM", "serwer": "serwerowa", "retro": "retro", "chinska": "chińska", "hedt_workstation": "HEDT"}


PC_NOT_COMPARABLE = {"niekompletny"}
PC_EXTRAS = __import__("re").compile(r"(?<!bez )monitor|\+\s*klawiatur|zestaw z (monitor|klawiatur)")


def pc_parts(model_key: str) -> tuple[str | None, str | None]:
    """"i5-7400 + GTX 1050 Ti 4GB" -> ("i5-7400", "GTX 1050 Ti 4GB"); "i5-6500 (bez dedykowanej karty)" -> (.., None)."""
    k = model_key or ""
    if k.endswith("(procesor ?)"):
        return None, k.replace("(procesor ?)", "").strip() or None
    if " + " in k:
        cpu, gpu = k.split(" + ", 1)
        return cpu.strip(), gpu.strip()
    return k.replace("(bez dedykowanej karty)", "").strip() or None, None


def pc_class(model_key: str) -> str:
    """Klasa zestawu: generacja procesora + układ karty, np. "Intel i5 gen7 · GTX 1050 Ti", "Intel i5 gen6 · bez karty"."""
    cpu, gpu = pc_parts(model_key)
    return f"{cpu_family(cpu) or cpu} · {gpu_chip(gpu) if gpu else 'bez karty'}"


def pc_comparable(o: dict) -> bool:
    """Komputer porównywalny do cennika zestawów: kompletny, bez monitora w cenie (handlarze też się liczą)."""
    return not (o["flags"] & PC_NOT_COMPARABLE or PC_EXTRAS.search((o["title"] or "").lower()))


# ---------- wczytanie ofert -----------------------------------------------------------------------------------

QUERY = """SELECT o.id, o.profile, o.price, o.active, o.condition, o.olx_delivery, o.city, o.title, o.description,
                  o.created_at, o.first_seen, o.last_seen, o.url, o.is_business,
                  json_extract(o.raw_json, '$.map.lat') AS lat, json_extract(o.raw_json, '$.map.lon') AS lon,
                  json_extract(o.raw_json, '$.valid_to_time') AS valid_to,
                  COALESCE(o.zrodlo, 'olx') AS zrodlo, json_extract(o.raw_json, '$.total_item_price.amount') AS vt_total,
                  json_extract(o.raw_json, '$.szczegoly.wysylka_zl') AS vt_wysylka,
                  f.model_key, f.capacity_gb, f.disk_type, f.is_ssd, f.health_pct, f.hours, f.extra,
                  COALESCE(f.flags, '[]') AS fflags, COALESCE(c.flags, '[]') AS cflags
           FROM features f JOIN offers o ON o.id = f.offer_id JOIN classification c ON c.offer_id = o.id
           WHERE c.is_target = 1"""


def load(conn: sqlite3.Connection) -> list[dict]:
    rows = []
    cols = [d[0] for d in conn.execute(QUERY + " LIMIT 0").description]
    gone = {oid: ts for oid, ts in conn.execute(
        "SELECT offer_id, MAX(run_ts) FROM offer_events WHERE event = 'zniknela' GROUP BY offer_id")}
    drops = dict(conn.execute("SELECT offer_id, COUNT(*) FROM offer_events WHERE event = 'obnizka' GROUP BY offer_id"))
    try:                                                                 # ⚙️ Administracja: „nie licz do ceny”
        excluded = {r[0] for r in conn.execute("SELECT offer_id FROM cena_wykluczone")}
    except sqlite3.OperationalError:
        excluded = set()
    for r in conn.execute(QUERY):
        o = dict(zip(cols, r))
        o["fflags_list"] = json.loads(o.pop("fflags"))                  # flagi cech (zapisywane z powrotem)
        o["flags"] = set(o["fflags_list"]) | set(json.loads(o.pop("cflags")))
        if o["id"] in excluded:
            o["flags"].add("wykluczona_recznie")
        try:
            o["extra_d"] = json.loads(o["extra"] or "{}") or {}
        except ValueError:
            o["extra_d"] = {}
        o["gone_ts"] = gone.get(o["id"])
        o["drops"] = drops.get(o["id"], 0)
        rows.append(o)
    return rows


# ---------- silnik ---------------------------------------------------------------------------------------------

class Group:
    """Posortowane wartości grupy z sumami wag: mediana ważona i mediana BEZ jednej oferty w O(log n)."""

    def __init__(self, items: list[tuple[float, float, int]]):
        items = sorted(items)
        self.v = [x[0] for x in items]
        self.cum, acc = [], 0.0
        for _, w, _ in items:
            acc += w
            self.cum.append(acc)
        self.pos = {oid: (i, w) for i, (_, w, oid) in enumerate(items)}
        self.total = acc

    def quantile(self, q: float, skip_id: int | None = None) -> tuple[float | None, float]:
        """(kwantyl ważony, suma wag) – bez oferty skip_id."""
        if not self.v:
            return None, 0.0
        i, w = self.pos.get(skip_id, (None, 0.0))
        total = self.total - w
        if total <= 1e-9:
            return None, 0.0
        t = total * q
        j = bisect.bisect_left(self.cum, t - 1e-9)
        if i is None or j < i:
            return self.v[min(j, len(self.v) - 1)], total
        j = bisect.bisect_left(self.cum, t + w - 1e-9)         # po usunięciu i-tej: sumy od i w górę mniejsze o w
        return self.v[min(j, len(self.v) - 1)], total

    def median(self, skip_id: int | None = None) -> tuple[float | None, float]:
        return self.quantile(0.5, skip_id)


def now_of(offers: list[dict]) -> datetime:
    return max((_parse(o["last_seen"]) for o in offers if o["last_seen"]), default=datetime.now(timezone.utc))


def key_str(key: tuple) -> str:
    """Klucz pozycji cennika jako tekst: ("karty_graficzne", "model", "GTX 1050 Ti 4GB") -> "karty_graficzne|model|..."."""
    return "|".join(str(x) for x in key)


LEVEL_NAMES = {"model": "model", "chip": "układ", "rodzina": "rodzina", "typ_poj": "typ+pojemność", "typ": "typ",
               "klasa": "klasa", "pelna": "konfiguracja+RAM", "gniazdo": "gniazdo"}


def level_name(key: tuple) -> str:
    if key[0] == "plyty_glowne" and key[1] in ("chip", "model"):
        return "chipset" if key[1] == "chip" else "chipset+seria"
    if key[1] == "model" and key[0] in ("ram", "komputery"):
        return "konfiguracja"
    return LEVEL_NAMES.get(key[1], key[1])


def key_name(key: tuple) -> str:
    """Czytelna nazwa pozycji cennika."""
    p, kind = key[0], key[1]
    if kind == "pelna":
        return f"{key[2]} · {key[3]} GB RAM"
    if kind == "klasa":
        return str(key[2])
    if kind == "typ_poj" and p == "dyski":
        return f"{key[2]} {key[3]} GB"
    if kind == "typ_poj" and p == "ram":
        return f"{key[2]} {key[3]} {key[4]} GB"
    if kind == "typ" and p == "ram" and len(key) > 3:          # Z-4.8: „DDR3L SO-DIMM”, nie samo „DDR3L”
        return f"{key[2]} {key[3]}"
    if kind == "chip" and p == "plyty_glowne":
        return str(key[2])
    if kind == "gniazdo":
        return f"gniazdo {key[2]}"
    if kind == "chip":
        return f"{key[2]} (wszystkie wersje)"
    if kind == "rodzina":
        return f"{key[2]} (rodzina)"
    return str(key[2])


def key_units(key: tuple) -> float:
    """Pozycje "typ+pojemność" mają w grupach cenę za TB (dyski) / GB (RAM) – cena sztuki = × pojemność koszyka."""
    if key[1] == "typ_poj":
        return key[-1] / 1000 if key[0] == "dyski" else float(key[-1])
    return 1.0


PRICED_KINDS = ("model", "chip", "rodzina", "typ_poj", "klasa", "pelna", "gniazdo")   # pozycje cennika ("typ" = tylko krzywe)


class Engine:
    """Wartość = CENA SPRZEDAŻY: mediana sprzedaży (zniknięte przed wygaśnięciem + wpisane ręcznie). Mniej niż
    min_sprzedanych -> tymczasowo najtańsza ćwiartka cen wystawienia (pewność niska). Cena ustalona w cenniku
    (manual_prices) ma pierwszeństwo."""

    def __init__(self, offers: list[dict], s: dict, now: datetime | None = None, manual_sales: list[dict] = (),
                 manual_prices: dict | None = None):
        self.s = s
        self.now = now or now_of(offers)
        self.new_x = self._new_factor(offers)
        self.manual = manual_prices or {}                                   # klucz -> cena ustalona przez zespół
        self.sold: dict[tuple, list] = collections.defaultdict(list)        # klucz -> [(log ceny, waga, id)]
        self.ask: dict[tuple, list] = collections.defaultdict(list)         # ceny wystawienia (aktywne)
        self.groups: dict[tuple, list] = collections.defaultdict(list)      # wszystko – tylko do krzywych pojemności
        self.lifetimes: dict[tuple, list] = collections.defaultdict(list)   # klucz -> dni do zniknięcia
        self.active_n: dict[tuple, int] = collections.Counter()
        self.sold_n: dict[tuple, int] = collections.Counter()
        for o in offers:
            self._add(o)
        for k, sale in enumerate(manual_sales):
            self._add_manual(sale, -(k + 1))
        self.sold_ix = {k: Group(self._trim(v)) for k, v in self.sold.items()}
        self.ask_ix = {k: Group(self._trim(v)) for k, v in self.ask.items()}
        self.clean = {k: self._trim(v) for k, v in self.groups.items()}
        self.curve = self._curves()

    # --- źródła cen ---
    def ok(self, o: dict) -> bool:
        low = self.s.get("pc_min", 300) if o["profile"] == "komputery" else 1
        return bool(o["price"] and o["price"] > low and not o["flags"] & set(EXCLUDE)
                    and not (o["condition"] or "").startswith("Usz"))

    def _used_price(self, o: dict) -> float:
        return o["price"] / (self.new_x.get(o["profile"], self.s["new_default"]) if (o["condition"] or "").startswith("Now") else 1.0)

    def _new_factor(self, offers: list[dict]) -> dict[str, float]:
        """Mnożnik nowe / używane per dział – z modeli, które mają ≥3 nowe i ≥3 używane aktywne oferty."""
        by = collections.defaultdict(lambda: ([], []))
        for o in offers:
            if (o["active"] and o["model_key"] and o["price"] and o["price"] > 1 and not o["flags"] & set(EXCLUDE)
                    and rynek_olx(o)):
                c = o["condition"] or ""
                if c.startswith("Now"):
                    by[(o["profile"], o["model_key"])][0].append(o["price"])
                elif c.startswith("Uży"):
                    by[(o["profile"], o["model_key"])][1].append(o["price"])
        ratios = collections.defaultdict(list)
        for (p, _), (new, used) in by.items():
            if len(new) >= 3 and len(used) >= 3:
                ratios[p].append(statistics.median(new) / statistics.median(used))
        return {p: min(1.6, max(1.0, statistics.median(r))) for p, r in ratios.items() if len(r) >= 3}

    def _add(self, o: dict) -> None:
        if not rynek_olx(o) or not self.ok(o):      # Etap 3: rynek = OLX; Vinted / Allegro Lokalnie tylko wyceniane względem niego
            return
        price = self._used_price(o)
        if o["active"]:
            created = _parse(o["created_at"])
            age = (self.now - created).days if created else 0
            w, pool = (self.s["stale_weight"] if age > self.s["stale_days"] else 1.0), self.ask
        elif likely_sold(o, self.now, self.s):
            w, pool = 1.0, self.sold
            price *= 1 - self.s["haggle"]                                   # negocjacje (config, domyślnie 0%)
        else:
            return                                                          # wygasłe / dawno zniknięte
        for _, key, units, _ in levels(o):
            v = price / units if units else price
            if v > 0:
                item = (math.log(v), w, o["id"])
                pool[key].append(item)
                self.groups[key].append(item)
                if o["active"]:
                    self.active_n[key] += 1
                else:
                    self.sold_n[key] += 1
                    start = _parse(o["created_at"]) or _parse(o["first_seen"])
                    end = _parse(sold_ts(o))                        # do ostatnio widzianej (Z-4.2)
                    if start and end:
                        self.lifetimes[key].append(max(0.0, (end - start).total_seconds() / 86400))

    def _add_manual(self, sale: dict, fake_id: int) -> None:
        """Sprzedaż wpisana ręcznie (nasza / zaobserwowana) – waży waga_recznych_sprzedazy. sale: {tpl, price, new}."""
        tpl, price = sale["tpl"], sale["price"]
        if sale.get("new"):
            price /= self.new_x.get(tpl["profile"], self.s["new_default"])
        for _, key, units, _ in levels(tpl):
            v = price / units if units else price
            if v > 0:
                item = (math.log(v), self.s["manual_weight"], fake_id)
                self.sold[key].append(item)
                self.groups[key].append(item)
                self.sold_n[key] += 1

    def _trim(self, items: list) -> list:
        items = sorted(items)
        m = wmedian([(v, w) for v, w, _ in items])
        if m is None or len(items) < 5:
            return items
        lim = math.log(self.s["outlier_x"])
        return [x for x in items if abs(x[0] - m) <= lim]

    @staticmethod
    def _q(ix: dict, key: tuple, q: float, skip_id: int | None = None) -> tuple[float | None, float]:
        """(log kwantyla ważonego, suma wag) grupy – bez oferty skip_id (dokładne leave-one-out)."""
        g = ix.get(key)
        return g.quantile(q, skip_id) if g else (None, 0.0)

    def position(self, key: tuple) -> dict:
        """Pozycja cennika (sama, bez przyciągania): cena sztuki i z czego – ręczna > sprzedaże > ceny wystawienia."""
        u = key_units(key)
        out = {"cena": None, "zrodlo": None, "n_sprzedazy": 0.0, "med_sprzedazy": None, "min_sprzedazy": None,
               "max_sprzedazy": None, "n_ofert": 0, "p25_ofert": None, "med_ofert": None}
        g = self.sold_ix.get(key)
        if g and g.v:
            m, n = g.median()
            out.update(n_sprzedazy=round(n, 1), med_sprzedazy=round(math.exp(m) * u),
                       min_sprzedazy=round(math.exp(g.v[0]) * u), max_sprzedazy=round(math.exp(g.v[-1]) * u))
        a = self.ask_ix.get(key)
        if a and a.v:
            out.update(n_ofert=len(a.v), p25_ofert=round(math.exp(a.quantile(self.s["ask_q"])[0]) * u),
                       med_ofert=round(math.exp(a.median()[0]) * u))
        if key in self.manual:
            out.update(cena=round(self.manual[key]), zrodlo="reczna")
        elif out["n_sprzedazy"] >= self.s["min_sold"]:
            out.update(cena=out["med_sprzedazy"], zrodlo="sprzedaz")
        elif out["n_ofert"] >= self.s["min_alone"]:
            out.update(cena=out["p25_ofert"], zrodlo="oferty")
        return out

    def _curves(self) -> dict:
        """Krzywa pojemności: zł/TB (zł/GB) danej pojemności względem całej klasy (SSD/HDD, typ RAM)."""
        per = collections.defaultdict(list)
        for o_key, items in self.clean.items():
            if o_key[1] == "typ_poj":
                cls = ("ssd" if o_key[2] in SSD_TYPES else "hdd") if o_key[0] == "dyski" else f"{o_key[2]} {o_key[3]}"
                per[cls].extend((v, w, o_key[-1]) for v, w, _ in items)
        out = {}
        for cls, items in per.items():
            base = wmedian(sorted((v, w) for v, w, _ in items))
            by_b = collections.defaultdict(list)
            for v, w, b in items:
                by_b[b].append((v, w))
            for b, xs in by_b.items():
                if sum(w for _, w in xs) >= 5:
                    out[(cls, b)] = wmedian(sorted(xs)) - base          # różnica logów = mnożnik
        return out

    # --- wycena jednej oferty ---
    def _chain(self, o: dict, lv: list, ix: dict, q: float, min_start: float):
        """Poziomy od ogólnego do konkretnego, z przyciąganiem rzadkiego modelu do poziomu ogólniejszego."""
        est, used, detail = None, None, []
        k = self.s["shrink"]
        for name, key, units, curve in lv:
            m, n = self._q(ix, key, q, o["id"])
            if m is None or n <= 0:
                continue
            if curve is not None:                                       # poziom ogólny z krzywą pojemności
                if (curve[1], curve[2]) not in self.curve:
                    continue        # brak danych dla tej pojemności – nie ekstrapolujemy (np. RAM 192 GB z cen 8 GB)
                m += self.curve[(curve[1], curve[2])]
            log_price = m + (math.log(units) if units else 0.0)
            if est is None:
                if n < min_start:
                    continue                                            # za mało, a nie ma poziomu wyżej
                est = log_price
            else:
                est = (n * log_price + k * est) / (n + k)               # przyciąganie do poziomu ogólniejszego
            used = (name, key, n)
            detail.append({"poziom": name, "ofert": round(n, 1), "wartosc": round(math.exp(log_price))})
        return est, used, detail

    def value(self, o: dict) -> dict | None:
        lv = levels(o)
        if not lv or "kilka_sztuk" in o["flags"] or "cena_za_komplet" in o["flags"]:
            return None
        manual = next(((name, key) for name, key, _, curve in reversed(lv) if curve is None and key in self.manual), None)
        if manual:                                                      # cena ustalona przez zespół
            name, key = manual
            value, src, conf = float(self.manual[key]), "reczna", "wysoka"
            conf_dane = conf
            used, detail = (name, key, 0.0), [{"poziom": name, "ofert": 0, "wartosc": round(self.manual[key])}]
        else:
            est, used, detail = self._chain(o, lv, self.sold_ix, 0.5, self.s["min_sold"])
            src = "sprzedaz"
            if est is None:                                             # za mało sprzedaży: najtańsza ćwiartka ofert
                est, used, detail = self._chain(o, lv, self.ask_ix, self.s["ask_q"], self.s["min_alone"])
                src = "oferty"
            if est is None:
                return None
            value = math.exp(est)
            n_model = next((d["ofert"] for d in detail if d["poziom"] in ("model", "konfiguracja", "chipset+seria")), 0)
            n_mid = next((d["ofert"] for d in detail if d["poziom"] in ("typ+pojemność", "typ+format+pojemność",
                                                                        "układ", "rodzina", "klasa", "chipset")), 0)
            conf = ("niska" if src == "oferty" else
                    "wysoka" if n_model >= 8 or n_mid >= 20 else "srednia")
            conf_dane = conf                                            # pewność danych poziomu (reguła „podejrzana”)
            if src == "sprzedaz" and used[2] < self.s["min_sold"]:
                conf = "niska"          # Z-4.4 (DA-11): na użytym poziomie < min_sprzedanych – reszta z poziomu wyżej
        # korekta na ten egzemplarz
        adj = []
        if (o["condition"] or "").startswith("Now"):
            x = self.new_x.get(o["profile"], self.s["new_default"])
            value *= x
            adj.append(f"nowy ×{x:.2f}")
        h = o["health_pct"]
        if o["profile"] == "dyski" and h is not None:
            if h < 80:
                value *= self.s["health_80"]; adj.append(f"kondycja {h}% ×{self.s['health_80']}")
            elif h < 90:
                value *= self.s["health_90"]; adj.append(f"kondycja {h}% ×{self.s['health_90']}")
        if o["profile"] == "dyski" and not o["is_ssd"] and (o["hours"] or 0) > self.s["hdd_hours"]:
            value *= self.s["hdd_hours_x"]; adj.append(f"{o['hours']} h ×{self.s['hdd_hours_x']}")
        name, key, n = used
        sold = self.sold_n.get(key, 0)
        life = self.lifetimes.get(key) or []
        return {"value": value, "conf": conf, "conf_dane": conf_dane, "level": name, "n": round(n, 1), "detail": detail, "adj": adj,
                "zrodlo": src, "klucz": key_str(key),
                # Z-4.6 (DA-06): liczba z okna okno_sprzedanych_dni (60), nie z 30 dni – stąd bez „_30d” w nazwie
                "liq": {"sprzedanych": sold, "okno_dni": round(self.s["sold_days"]),
                        "aktywnych": self.active_n.get(key, 0),
                        "dni_do_sprzedazy": round(statistics.median(life), 1) if life else None}}


SSD_TYPES = {"nvme_gen5", "nvme_gen4", "nvme_gen3", "nvme", "m2_sata", "sata_25", "ssd", "zewnetrzny_ssd", "sas_ssd"}


def _liczba(v) -> float | None:
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def total_cost(o: dict, s: dict, loc: dict) -> tuple[float, str]:
    """Cena + dostawa: Przesyłka OLX, moje miasto (0), tylko odbiór -> dojazd w obie strony, reszta -> wysyłka.
    Vinted: cena z opłatą za ochronę kupującego (z listy Vinted; brak -> 5% + 0,70 zł) + wysyłka ze strony ogłoszenia."""
    price = o["price"]
    if o.get("zrodlo") == "vinted":
        z_oplata = _liczba(o.get("vt_total")) or round(price * 1.05 + 0.70, 2)
        wys = _liczba(o.get("vt_wysylka")) or s["ship"]
        return z_oplata + wys, f"Vinted: ochrona kupującego +{z_oplata - price:.0f} zł, wysyłka +{wys:.0f} zł"
    if o.get("zrodlo") == "allegro_lokalnie":                  # lista nie podaje ceny wysyłki – odbiór albo typowa wysyłka
        if (o["city"] or "").strip().lower() == loc["miasto"].lower():
            return price, "Allegro Lokalnie: odbiór w moim mieście"
        return price + s["ship"], f"Allegro Lokalnie: wysyłka ~{s['ship']:.0f} zł"
    if (o["city"] or "").strip().lower() == loc["miasto"].lower():
        return price, "odbiór w moim mieście"
    if o["olx_delivery"]:
        return price + s["ship"], f"Przesyłka OLX +{s['ship']:.0f} zł"
    km = lokalizacja.distance_km(o["lat"], o["lon"], loc["home"])
    if lokalizacja.pickup_only(o["title"], o["description"]) and km is not None:
        cost = round(km * 2 * s["per_km"])
        return price + cost, f"dojazd {km:.0f} km +{cost} zł"
    return price + s["ship"], f"wysyłka ~{s['ship']:.0f} zł"


def _templates(offers: list[dict]) -> tuple[dict, dict]:
    """klucz tekstowy pozycji -> (oferta-wzór do poziomów, klucz krotka) – dla sprzedaży i cen wpisanych ręcznie."""
    tpl, keys = {}, {}
    for o in offers:
        for _, key, _, curve in levels(o):
            if curve is None and key[1] in PRICED_KINDS:
                ks = key_str(key)
                tpl.setdefault(ks, o)
                keys.setdefault(ks, key)
    return tpl, keys


def _manual(conn: sqlite3.Connection, tpl: dict, keys: dict, s: dict, now: datetime) -> tuple[list, dict]:
    """Sprzedaże wpisane w panelu (z okna czasu) i ceny ustalone w cenniku."""
    sales, prices = [], {}
    try:
        for klucz, price, stan, sold_at in conn.execute(
                "SELECT klucz, price, stan, sold_at FROM sprzedaze WHERE zrodlo != 'olx_znikniecie'"):
            d = _parse(sold_at)
            if klucz in tpl and price and price > 1 and d and (now - d).days <= s["sold_days"]:
                sales.append({"tpl": tpl[klucz], "price": float(price), "new": (stan or "").startswith("Now")})
        for klucz, cena in conn.execute("SELECT klucz, cena_reczna FROM cennik WHERE cena_reczna > 0"):
            if klucz in keys:
                prices[keys[klucz]] = float(cena)
    except sqlite3.OperationalError:                          # starsza baza bez tabel cennika
        pass
    return sales, prices


SKIP_REASONS = (("uszkodzony", "uszkodzony"), ("uszkodzony_opis", "uszkodzony (opis)"), ("kilka_sztuk", "kilka sztuk"),
                ("cena_za_komplet", "cena za komplet"), ("podejrzana", "podejrzanie tanio"), ("podrobka", "podróbka"),
                ("podrobka_wg_zdjec", "podróbka (zdjęcia)"), ("zuzyty", "zużyty"), ("karta_koparkowa", "karta z koparki"),
                ("karta_laptopowa", "karta laptopowa"), ("wykluczona_recznie", "wykluczone ręcznie"))


def skip_reason(o: dict, eng: "Engine", has_level: bool) -> str | None:
    """Dlaczego sprzedaż NIE liczy się do ceny pozycji (None = liczy się). Statystyki liczą ją zawsze."""
    for flag, why in SKIP_REASONS:
        if flag in o["flags"]:
            return why
    if (o["condition"] or "").startswith("Usz"):
        return "uszkodzony (stan na OLX)"
    if not o["price"] or o["price"] <= 1:
        return "brak ceny"
    if o["profile"] == "komputery" and o["price"] <= eng.s.get("pc_min", 300):
        return f"poniżej {eng.s.get('pc_min', 300):.0f} zł (akcesoria?)"
    if not has_level:
        if o["profile"] != "komputery":
            return "nierozpoznany model"
        return "nierozpoznany procesor" if not o["extra_d"].get("cpu_key") else "monitor w cenie / niekompletny"
    return None


def sync_sales(conn: sqlite3.Connection, offers: list[dict], eng: "Engine") -> int:
    """Rejestr sprzedaży (tabela sprzedaze) = WSZYSTKIE zniknięcia właściwych ofert, z ostatnią ceną. rodzaj: "sprzedana"
    (zdjęte przed wygaśnięciem) albo "wygasla"; do_ceny = 1 tylko czyste sprzedaże rozpoznanych pozycji (te same, z których
    liczy Engine), reszta z powodem. Historia zostaje (bez okna czasu); oferta, która wróciła na OLX, wypada z rejestru."""
    rows = {}
    for o in offers:
        if o["active"] or not o.get("gone_ts") or not rynek_olx(o):     # rejestr sprzedaży = rynek OLX
            continue
        sold = likely_sold(o, eng.now, eng.s, window=False)
        lv = [x for x in levels(o) if x[3] is None and x[1][1] in PRICED_KINDS]
        why = skip_reason(o, eng, bool(lv)) if sold else "wygasło (koniec ważności ogłoszenia)"
        key = lv[-1][1] if lv else None                        # najbardziej konkretna pozycja
        klucz = key_str(key) if key else f"{o['profile']}|nierozpoznane"
        klucze = ";" + ";".join(key_str(x[1]) for x in lv) + ";" if lv else f";{klucz};"
        nazwa = key_name(key) if key else "❓ " + " ".join((o["title"] or "").split())[:70]
        # Z-4.2 (DA-04): data sprzedaży = ostatnio widziana aktywna; „wisiała N dni” do tej samej chwili
        kiedy = sold_ts(o)
        start, end = _parse(o["created_at"]) or _parse(o["first_seen"]), _parse(kiedy)
        rows[o["id"]] = (klucz, klucze, o["profile"], nazwa, o["price"] or 0, kiedy, o["id"], o["condition"],
                         round((end - start).total_seconds() / 86400, 1) if start and end else None, o["drops"],
                         o.get("url"), "sprzedana" if sold else "wygasla", 0 if why else 1, why)
    try:
        old = {r[0] for r in conn.execute("SELECT offer_id FROM sprzedaze WHERE zrodlo = 'olx_znikniecie'")}
    except sqlite3.OperationalError:
        return 0
    drop = list(old - rows.keys())
    for k in range(0, len(drop), 500):
        part = drop[k:k + 500]
        conn.execute(f"DELETE FROM sprzedaze WHERE zrodlo = 'olx_znikniecie' AND offer_id IN ({','.join('?' * len(part))})",
                     part)
    from .db import now_iso
    now = now_iso()
    conn.executemany(
        """INSERT INTO sprzedaze (klucz, klucze, profile, nazwa, price, sold_at, zrodlo, offer_id, stan, dni_na_olx,
                                  obnizki, url, rodzaj, do_ceny, powod, pewna, created_at)
           VALUES (?, ?, ?, ?, ?, ?, 'olx_znikniecie', ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
           ON CONFLICT (zrodlo, offer_id) WHERE offer_id IS NOT NULL DO UPDATE SET
           klucz = excluded.klucz, klucze = excluded.klucze, profile = excluded.profile, nazwa = excluded.nazwa,
           price = excluded.price, sold_at = excluded.sold_at, stan = excluded.stan, dni_na_olx = excluded.dni_na_olx,
           obnizki = excluded.obnizki, url = excluded.url, rodzaj = excluded.rodzaj, do_ceny = excluded.do_ceny,
           powod = excluded.powod""",
        [(*r, now) for r in rows.values()])
    return len(rows)


def snapshot(conn: sqlite3.Connection, eng: "Engine") -> int:
    """Zdjęcie cennika (cennik_dzienny, ostatnie w danym dniu) – lista do panelu 💰 Cennik i trend cen."""
    keys = {k for k in (*eng.sold_ix, *eng.ask_ix, *eng.manual) if k[1] in PRICED_KINDS}
    day = eng.now.date().isoformat()
    out = []
    for key in keys:
        p = eng.position(key)
        out.append((day, key_str(key), key[0], level_name(key), key_name(key), p["cena"], p["zrodlo"], p["n_sprzedazy"],
                    p["med_sprzedazy"], p["min_sprzedazy"], p["max_sprzedazy"], p["n_ofert"], p["p25_ofert"],
                    p["med_ofert"]))
    try:
        conn.execute("DELETE FROM cennik_dzienny WHERE dzien = ?", (day,))
        conn.executemany("INSERT INTO cennik_dzienny VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", out)
    except sqlite3.OperationalError:
        return 0
    return len(out)


def _cheaper_index(offers: list[dict], eng: "Engine", s: dict, loc: dict) -> dict:
    """Reguła "są tańsze": koszty (z dostawą) aktywnych ogłoszeń tego samego modelu z Przesyłką OLX albo z mojego
    miasta, nieuszkodzonych -> posortowane listy per najbardziej konkretna pozycja."""
    out = collections.defaultdict(list)
    home = loc["miasto"].strip().lower()
    for o in offers:
        if (o["active"] and o["profile"] != "komputery" and eng.ok(o)
                and (o["olx_delivery"] or (o["city"] or "").strip().lower() == home)):
            lv = levels(o)
            if lv:
                out[lv[-1][1]].append(total_cost(o, s, loc)[0])
    return {k: sorted(v) for k, v in out.items()}


def run(conn: sqlite3.Connection, cfg: dict | None = None) -> dict:
    """Wycena wszystkich właściwych ofert -> features (+ rejestr sprzedaży, zdjęcie cennika). Zwraca
    {(profil, rodzaj, klucz): (n, wartość używanego)} dla wyceny części komputerów (extract._parts_value)."""
    cfg = cfg if cfg is not None else load_config()
    s, loc = settings(cfg), lokalizacja.settings()
    offers = load(conn)
    now = now_of(offers)
    tpl, keys = _templates(offers)
    sales, prices = _manual(conn, tpl, keys, s, now)
    eng = Engine(offers, s, now=now, manual_sales=sales, manual_prices=prices)
    sync_sales(conn, offers, eng)
    cheaper = _cheaper_index(offers, eng, s, loc)
    updates = []
    for o in offers:
        if not o["price"] or o["price"] <= 1:
            continue
        v = eng.value(o)
        if v is None:
            continue
        cost, how = total_cost(o, s, loc)
        # pełny koszt (z dostawą) vs wartość przedmiotu: dostawa obciąża zakup w całości – 20 zł RAM + 15 zł wysyłki
        # to zły zakup. Sprawdzone na danych (AUC zniknięć 05.11): lepiej niż porównanie z "wartość + typowa wysyłka".
        pct = round((cost / v["value"] - 1) * 100, 1)
        score = "swietna" if pct <= s["great"] else "dobra" if pct <= s["good"] else "droga"
        if score == "swietna" and CONF_ORDER[v["conf"]] < CONF_ORDER.get(s["great_min_conf"], 1):
            score = "dobra"                                       # za mało porównań na "świetną"
        fl = [f for f in o["fflags_list"] if not f.startswith("ai_")]   # flagi agenta nakłada od nowa apply_ai()
        gain = round(v["value"] - cost)                           # ile zł taniej niż wartość (z dostawą)
        mg = s["min_gain"]
        mg = float(mg.get(o["profile"], mg.get("domyslnie", 80)) if isinstance(mg, dict) else mg)
        if score in ("swietna", "dobra") and gain < mg and o["profile"] != "komputery":   # komputery: progi części
            fl.append("maly_zysk")                                # tani sprzęt z małym zyskiem – nie warto
        if pct <= s["sus"] and v["conf_dane"] != "niska" and "podejrzana" not in fl:   # jak przed Z-4.4
            fl.append("podejrzana")                               # za tanio, żeby było prawdziwe
        n_cheaper = None
        lv = levels(o)
        if o["active"] and o["profile"] != "komputery" and lv:   # ten sam model taniej na OLX = to nie okazja
            n_cheaper = bisect.bisect_left(cheaper.get(lv[-1][1], []), cost)
            if n_cheaper >= s["cheaper_max"] and score in ("swietna", "dobra"):
                fl.append("sa_tansze")
        target = round(v["value"] * (1 + s["good"] / 100) - (cost - o["price"]))   # cena, przy której "dobra"
        created = _parse(o["created_at"])
        info = {"poziom": v["level"], "pewnosc": v["conf"], "ofert": v["n"], "poziomy": v["detail"],
                "korekty": v["adj"], "dostawa": how, "plynnosc": v["liq"], "zysk_zl": gain, "zrodlo": v["zrodlo"],
                "klucz": v["klucz"], "tanszych": n_cheaper,
                "dni_na_olx": (eng.now - created).days if created else None, "obnizki": o["drops"]}
        updates.append((round(v["n"]), round(v["value"], 2), pct, json.dumps(fl, ensure_ascii=False), score,
                        round(cost, 2), max(0, target), v["conf"], json.dumps(info, ensure_ascii=False),
                        o["id"]))
    conn.execute("UPDATE features SET market_n = NULL, market_median = NULL, vs_market_pct = NULL, total_cost = NULL, "
                 "target_price = NULL, fair_conf = NULL, wycena = NULL")
    for n, val, pct, fl, score, cost, target, conf, info, oid in updates:
        conn.execute("UPDATE features SET market_n = ?, market_median = ?, vs_market_pct = ?, flags = ?, score = ?, "
                     "total_cost = ?, target_price = ?, fair_conf = ?, wycena = ? WHERE offer_id = ?",
                     (n, val, pct, fl, score, cost, target, conf, info, oid))
    snapshot(conn, eng)
    try:                                                    # statystyki dzienne (panel 📊 Statystyki) – nie blokują wyceny
        from . import staty
        staty.update(conn, offers, eng)
    except Exception as e:                                  # noqa: BLE001
        print(f"  statystyki dzienne pominięte ({e.__class__.__name__}: {e})")
    return part_values(eng)


def ai_verdicts(conn: sqlite3.Connection) -> dict[int, dict]:
    """Ostatnia analiza AI każdej oferty – tylko gdy dotyczy OBECNEJ ceny (po zmianie ceny werdykt jest nieaktualny)."""
    out = {}
    for oid, text, price in conn.execute(
            """SELECT l.offer_id, l.text, o.price FROM llm_analyses l JOIN offers o ON o.id = l.offer_id
               WHERE l.created_at = (SELECT MAX(created_at) FROM llm_analyses b WHERE b.offer_id = l.offer_id)"""):
        try:
            d = json.loads(text) or {}
        except ValueError:
            continue
        cena = (d.get("_meta") or {}).get("cena")
        if cena is not None and price is not None and abs(cena - price) > 0.5:
            continue
        out[oid] = d
    return out


def triage_decisions(conn: sqlite3.Connection) -> dict[int, tuple[str, str]]:
    """Ostatnia wstępna selekcja każdej oferty – tylko przy obecnej cenie."""
    out = {}
    try:
        rows = conn.execute("""SELECT t.offer_id, t.decyzja, t.powod, t.price, o.price FROM ai_triage t
                               JOIN offers o ON o.id = t.offer_id
                               WHERE t.created_at = (SELECT MAX(created_at) FROM ai_triage b WHERE b.offer_id = t.offer_id)""")
    except sqlite3.OperationalError:
        return out
    for oid, dec, why, p0, p in rows:
        if p0 is None or p is None or abs(p0 - p) <= 0.5:
            out[oid] = (dec, why)
    return out


def apply_ai(conn: sqlite3.Connection) -> int:
    """KOREKTA OPŁACALNOŚCI wg agenta AI: opłacalna zostaje tylko oferta z werdyktem KUPUJ.
    NEGOCJUJ -> "droga" + cena docelowa = proponowana przez agenta; ODPUŚĆ -> "droga". Flagi ai_kupuj / ai_negocjuj /
    ai_odpusc (jakosc.HOT_BAD wyklucza dwie ostatnie z możliwie opłacalnych, kanału 🔥 i liczników)."""
    n = 0
    deep = ai_verdicts(conn)
    for oid, dec in triage_decisions(conn).items():          # wstępna selekcja – gdy nie ma pełnej analizy
        if oid in deep:
            continue
        r = conn.execute("SELECT COALESCE(flags, '[]') FROM features WHERE offer_id = ?", (oid,)).fetchone()
        if r is None:
            continue
        fl = [f for f in json.loads(r[0]) if not f.startswith("ai_")]
        fl.append("ai_wstepnie_tak" if dec[0] == "TAK" else "ai_wstepnie_nie")
        conn.execute("UPDATE features SET flags = ? WHERE offer_id = ?", (json.dumps(fl, ensure_ascii=False), oid))
    for oid, d in deep.items():
        r = conn.execute("SELECT score, COALESCE(flags, '[]'), target_price, wycena FROM features WHERE offer_id = ?",
                         (oid,)).fetchone()
        if r is None:
            continue
        score, flags, target, info = r
        fl = [f for f in json.loads(flags) if not f.startswith("ai_")]
        v = d.get("werdykt")
        if v == "KUPUJ":
            fl.append("ai_kupuj")
        elif v in ("NEGOCJUJ", "ODPUŚĆ"):
            fl.append("ai_negocjuj" if v == "NEGOCJUJ" else "ai_odpusc")
            if score in ("swietna", "dobra"):
                score = "droga"
            if v == "NEGOCJUJ" and d.get("proponowana_cena_zl"):
                target = min(target or 10 ** 9, int(d["proponowana_cena_zl"]))
        else:
            continue
        w = json.loads(info) if info else {}
        w["agent"] = {"werdykt": v, "powod": (d.get("uzasadnienie") or "")[:200],
                      "proponowana_cena_zl": d.get("proponowana_cena_zl")}
        conn.execute("UPDATE features SET score = ?, flags = ?, target_price = ?, wycena = ? WHERE offer_id = ?",
                     (score, json.dumps(fl, ensure_ascii=False), target, json.dumps(w, ensure_ascii=False), oid))
        n += 1
    return n


def part_values(eng: Engine) -> dict:
    """Wartość części (używanych) dla komputerów – ta sama zasada co cennik (ręczna > sprzedaże > najtańsza
    ćwiartka ofert): model -> (n, wartość); brak modelu -> układ / rodzina."""
    out = {}
    for key in {*eng.sold_ix, *eng.ask_ix, *eng.manual}:
        prof, kind = key[0], key[1]
        if prof in ("procesory", "karty_graficzne") and kind in ("model", "chip", "rodzina"):
            p = eng.position(key)
            if p["cena"]:
                out[(prof, kind, key[2])] = (max(p["n_sprzedazy"], p["n_ofert"]), float(p["cena"]))
    return out


def part_lookup(values: dict, profile: str, key: str | None) -> tuple[float, float] | None:
    """Wartość części do komputera: najpierw dokładny model, potem układ (karty) / rodzina (procesory)."""
    if not key:
        return None
    if (profile, "model", key) in values:
        return values[(profile, "model", key)]
    if profile == "karty_graficzne":
        return values.get((profile, "chip", gpu_chip(key)))
    return values.get((profile, "rodzina", cpu_family(key)))


# ---------- raport: co daje nowa wycena -------------------------------------------------------------------------

def report(conn: sqlite3.Connection) -> dict:
    """Pokrycie, trafność (na sprzedanych, bez ich własnej ceny) i skuteczność ocen (czy "świetne" znikają szybciej)."""
    out = {}
    for prof, n, priced, conf_hi, great, good in conn.execute(
            """SELECT o.profile, COUNT(*), SUM(f.market_median IS NOT NULL), SUM(f.fair_conf IN ('wysoka', 'srednia')),
                      SUM(f.score = 'swietna'), SUM(f.score = 'dobra')
               FROM features f JOIN offers o ON o.id = f.offer_id JOIN classification c ON c.offer_id = o.id
               WHERE c.is_target = 1 AND o.active = 1 GROUP BY o.profile"""):
        out[prof] = {"aktywnych": n, "wycenionych": priced or 0, "pewnych": conf_hi or 0,
                     "swietnych": great or 0, "dobrych": good or 0}
    return out


def accuracy(conn: sqlite3.Connection, value_col: str = "market_median") -> dict:
    """Mediana błędu % wyceny wobec ceny ofert, które ZNIKNĘŁY (przybliżenie ceny sprzedaży)."""
    out = collections.defaultdict(list)
    for prof, price, val in conn.execute(
            f"""SELECT o.profile, o.price, f.{value_col} FROM features f JOIN offers o ON o.id = f.offer_id
                JOIN classification c ON c.offer_id = o.id
                WHERE c.is_target = 1 AND o.active = 0 AND f.{value_col} > 0 AND o.price > 1
                  AND COALESCE(f.flags, '') NOT LIKE '%uszkodzony%' AND c.flags NOT LIKE '%kilka_sztuk%'"""):
        out[prof].append(abs(price / val - 1) * 100)
    return {p: (len(v), round(statistics.median(v), 1)) for p, v in out.items()}


def lift(conn: sqlite3.Connection) -> dict:
    """Ile % ofert z daną oceną zniknęło (sprzedało się) – dobra wycena: świetne znikają częściej niż drogie."""
    out = collections.defaultdict(dict)
    for prof, score, n, gone in conn.execute(
            """SELECT o.profile, COALESCE(f.score, 'brak'), COUNT(*), SUM(o.active = 0)
               FROM features f JOIN offers o ON o.id = f.offer_id JOIN classification c ON c.offer_id = o.id
               WHERE c.is_target = 1 AND o.first_seen <= (SELECT MAX(started_at) FROM scrape_runs WHERE complete = 1
                                                          AND profile = o.profile)
               GROUP BY 1, 2"""):
        out[prof][score] = (n, round(100 * (gone or 0) / n, 1) if n else 0)
    return out


def main(argv=None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    from . import db
    ap = argparse.ArgumentParser(description="Wycena opłacalności.")
    ap.add_argument("--raport", action="store_true", help="pokrycie, trafność i skuteczność ocen")
    a = ap.parse_args(argv)
    conn = db.connect()
    if a.raport:
        print(json.dumps({"pokrycie": report(conn), "blad_na_sprzedanych_proc": accuracy(conn),
                          "znikniete_wg_oceny_proc": lift(conn)}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
