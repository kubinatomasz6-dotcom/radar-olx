"""⚙️ Administracja – logika zakładek panelu (panel/administracja.py): zdrowie systemu, koszty AI, Discord,
jakość danych (bez wyceny, odstające sprzedaże), ręczne poprawki klasyfikacji, piaskownica.

Tu same obliczenia (testowalne, bez Streamlit); panel tylko je wyświetla.
"""
from __future__ import annotations

import json
import math
import re
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config.yaml"
CONFIG_BACKUP = ROOT / "backup" / "config"
ORDER = ["dyski", "karty_graficzne", "procesory", "ram", "komputery", "plyty_glowne"]

SWIEZE_H, STARE_H = 2, 12           # świeżość danych działu: 🟢 < 2 h, 🟡 < 12 h, 🔴 dalej
PELNY_STARY_H = 30                  # pełny skan co 12 h (skrypt) – po 30 h to już problem
SKRYPT_CISZA_MIN = 20               # skrypt pyta odbiornik co minutę, gdy karta OLX jest otwarta
SKAN_PRZERWANY_MIN = 60
DYSK_MIN_GB = 2.0
LIMIT_MAX_USD = 20.0

AI_RODZAJE = {                      # tabela -> (nazwa, co liczy kolumna „ile”)
    "llm_analyses": ("Analizy ofert", "analiz"),
    "ai_triage": ("Szybka selekcja", "ocenionych ofert"),
    "ai_kosztorys": ("Kosztorysy komputerów", "kosztorysów"),
    "sprawozdania": ("Sprawozdania", "sprawozdań"),
    "agent_czat": ("Czat – Filtracja Agenta", "odpowiedzi"),
}


def parse_ts(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def wiek_tekst(h: float) -> str:
    """Wiek danych jednym zaokrągleniem w całym panelu (menu, nagłówek, Update, Zdrowie): '5 min' / '22 h' / '3 dni'."""
    m = max(0, int(h * 60))
    if m < 60:
        return f"{m} min"
    if int(h + 0.5) < 48:
        return f"{int(h + 0.5)} h"
    return f"{int(h / 24 + 0.5)} dni"


def ago(d: datetime | None, now: datetime) -> str:
    """'5 min temu' / '3 h temu' / '2 dni temu'."""
    if d is None:
        return "nigdy"
    return wiek_tekst((now - d).total_seconds() / 3600) + " temu"


def stan_danych(conn, now: datetime | None = None) -> dict:
    """JEDNO źródło świeżości danych dla menu, nagłówka stron, Update i Zdrowia (Z-2.5):
    {wiek_h (najświeższe dane), kolor 🟢/🟡/🔴, poziom ok/stare/nieaktualne, tekst, akcja, stare [(dział, h)],
    ostatnia (datetime)}. Progi SWIEZE_H / STARE_H; dział starszy niż STARE_H podbija kolor co najmniej do 🟡."""
    now = now or datetime.now(timezone.utc)
    dz = dzialy(conn, now)
    hs = [d["h"] for d in dz if d["h"] is not None]
    if not hs:
        return {"wiek_h": None, "kolor": "🔴", "poziom": "nieaktualne", "tekst": "Brak danych", "akcja": "zrób update",
                "stare": [], "ostatnia": None}
    h = min(hs)
    bez_ikony = lambda n: n.split(" ", 1)[-1] if n and not n[:1].isalnum() else n     # noqa: E731
    stare = [(bez_ikony(d["dzial"]), d["h"]) for d in dz if d["h"] is None or d["h"] >= STARE_H]
    kol = kolor(h)
    if kol == "🟢" and stare:
        kol = "🟡"
    poziom = {"🟢": "ok", "🟡": "stare", "🔴": "nieaktualne"}[kol]
    wiek = wiek_tekst(h)
    if poziom == "nieaktualne":
        tekst, akcja = f"Dane sprzed {wiek} – nieaktualne", "zrób update"
    elif stare:
        tekst = f"Dane sprzed {wiek}"
        akcja = "stare: " + ", ".join(f"{n} {wiek_tekst(x) if x is not None else 'brak'}" for n, x in stare[:2]) \
                + (f" i {len(stare) - 2} inne" if len(stare) > 2 else "") + " · zrób update"
    elif poziom == "stare":
        tekst, akcja = f"Dane sprzed {wiek}", "świeższe po najbliższym update"
    else:
        tekst, akcja = f"Dane sprzed {wiek}", "wszystkie działy aktualne"
    return {"wiek_h": h, "kolor": kol, "poziom": poziom, "tekst": tekst, "akcja": akcja, "stare": stare,
            "ostatnia": max(d["ostatnia"] for d in dz if d["ostatnia"] is not None)}


def kolor(h: float | None) -> str:
    if h is None:
        return "🔴"
    return "🟢" if h < SWIEZE_H else "🟡" if h < STARE_H else "🔴"


# ---------------- 🩺 zdrowie systemu ----------------
def dzialy(conn, now: datetime | None = None) -> list[dict]:
    """Na dział: ostatnia aktualizacja, ostatni pełny skan, ile godzin temu, aktywne, nowe w 24 h."""
    from .powiadomienia import PROFILE_NAMES
    now = now or datetime.now(timezone.utc)
    runs = {p: (o, f, n) for p, o, f, n in conn.execute(
        """SELECT profile, MAX(run_ts), MAX(CASE WHEN complete = 1 THEN run_ts END), COUNT(*)
           FROM run_stats WHERE profile IS NOT NULL GROUP BY profile""")}
    day = (now - timedelta(days=1)).isoformat(timespec="seconds")
    off = {p: (a or 0, n or 0) for p, a, n in conn.execute(
        "SELECT profile, SUM(active), SUM(first_seen >= ?) FROM offers GROUP BY profile", (day,))}
    out = []
    for p in sorted(runs, key=lambda p: (ORDER.index(p) if p in ORDER else 99, p)):
        o, f, n = runs[p]
        do, df = parse_ts(o), parse_ts(f)
        h = (now - do).total_seconds() / 3600 if do else None
        hf = (now - df).total_seconds() / 3600 if df else None
        out.append({"profile": p, "dzial": PROFILE_NAMES.get(p, p), "ostatnia": do, "pelna": df, "h": h, "h_pelna": hf,
                    "kolor": kolor(h), "aktualizacji": n, "aktywne": off.get(p, (0, 0))[0],
                    "nowe_24h": off.get(p, (0, 0))[1]})
    return out


def problemy(conn, rx: dict | None, ai: dict, discord_kanaly: int, wolne_gb: float | None,
             now: datetime | None = None, chmura: bool = False) -> list[dict]:
    """Lista problemów z gotową instrukcją. rx = odpowiedź odbiornika /status (None = nie odpowiada);
    ai = {"ok": bool, "why": str, "spent": float, "limit": float}. chmura=True (strona online / skrypt v3.x wysyła
    do chmury): odbiornika na komputerze nie ma, więc nie alarmujemy o nim."""
    now = now or datetime.now(timezone.utc)
    out = []

    def add(poziom, co, zrob):
        out.append({"poziom": poziom, "co": co, "zrob": zrob})

    if chmura:
        pass
    elif rx is None:
        add("🔴", "Odbiornik nie odpowiada",
            "Uruchom odbiornik.bat na komputerze z botem – bez niego nowe dane z OLX nie trafią do bazy.")
    else:
        k = parse_ts((rx.get("kontakt") or {}).get("at"))
        od = parse_ts(rx.get("od"))
        if k is None and od is not None and now - od > timedelta(minutes=SKRYPT_CISZA_MIN):
            add("🟡", f"Skrypt Tampermonkey nie odezwał się od uruchomienia odbiornika ({ago(od, now)})",
                "Otwórz kartę olx.pl w przeglądarce z włączonym skryptem (wersja 3.1 z zakładki Update) – automat działa tylko przy "
                "otwartej karcie.")
        elif k is not None and now - k > timedelta(minutes=SKRYPT_CISZA_MIN):
            add("🟡", f"Skrypt Tampermonkey cichy – ostatni kontakt {ago(k, now)}",
                "Otwórz kartę olx.pl ze skryptem; jeśli jest otwarta, sprawdź w menu skryptu (⚙), czy automat "
                "nie jest wstrzymany.")
        for s in rx.get("w_toku") or []:
            try:                                        # odbiornik podaje czas lokalny bez strefy
                z = datetime.fromisoformat(s.get("zmieniony") or "")
                z = z.astimezone() if z.tzinfo is None else z
            except ValueError:
                continue
            if now - z > timedelta(minutes=SKAN_PRZERWANY_MIN):
                add("🟡", f"Przerwany pełny skan ({s.get('zapisane', 0)} ofert zapisanych, {ago(z, now)})",
                    "Wznowi się sam po otwarciu karty OLX ze skryptem.")
    dz = dzialy(conn, now)
    stare = [d for d in dz if d["h"] is None or d["h"] >= STARE_H]
    if len(stare) > 1 and len(stare) == len(dz):        # wszystkie działy stoją: jeden alarm zamiast pięciu (SD-01)
        h = min((d["h"] for d in stare if d["h"] is not None), default=None)
        add("🔴", f"Wszystkie działy: brak nowych danych od {wiek_tekst(h) if h is not None else 'zawsze'} "
                  f"({', '.join(d['dzial'] for d in stare)})",
            "Otwórz kartę OLX ze skryptem. Jeśli jest otwarta – sprawdź kanał 🛠-status-systemu "
            "(odmowa OLX?) i menu skryptu.")
    for d in dz:
        if d["h"] is None or d["h"] >= STARE_H:
            if len(stare) > 1 and len(stare) == len(dz):
                continue
            add("🔴", f"{d['dzial']}: brak nowych danych od {ago(d['ostatnia'], now).replace(' temu', '')}",
                "Otwórz kartę OLX ze skryptem. Jeśli jest otwarta – sprawdź kanał 🛠-status-systemu "
                "(odmowa OLX?) i menu skryptu.")
        elif d["h"] >= SWIEZE_H:
            add("🟡", f"{d['dzial']}: ostatnia aktualizacja {ago(d['ostatnia'], now)}",
                "Zwykle wystarczy otwarta karta OLX ze skryptem – automat sam nadrobi.")
        if d["h"] is not None and d["h"] < STARE_H and (d["h_pelna"] is None or d["h_pelna"] >= PELNY_STARY_H):
            add("🟡", f"{d['dzial']}: pełny skan {ago(d['pelna'], now)}",
                "Bez pełnego skanu nie widać zniknięć i obniżek. Zostaw kartę OLX otwartą dłużej albo uruchom "
                "pełny skan w menu skryptu.")
    if not ai.get("ok"):
        add("🔴", "Agent AI nie działa", ai.get("why") or "Brak klucza API w pliku .env.")
    elif ai.get("spent", 0) >= ai.get("limit", 1):
        add("🟡", "Dzienny limit AI wykorzystany",
            "Automatyczne analizy i czat wrócą o północy UTC – albo podnieś limit w zakładce 💸 AI i koszty.")
    if discord_kanaly == 0:
        add("🟡", "Discord bez kanałów", "Załóż kanały: python -m src.discord_setup --przebuduj --tak")
    if wolne_gb is not None and wolne_gb < DYSK_MIN_GB:
        add("🔴", f"Mało miejsca na dysku z bazą ({wolne_gb:.1f} GB)",
            "Zwolnij miejsce – przy pełnym dysku baza przestanie przyjmować dane (data/raw to najstarsze pobrania).")
    return out


# ---------------- 💸 AI i koszty ----------------
def ai_koszty(conn, dni: int = 30, now: datetime | None = None) -> list[dict]:
    """[{dzien (UTC, jak limit), rodzaj, ile, koszt}] z ostatnich `dni` dni."""
    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(days=dni)).replace(hour=0, minute=0, second=0, microsecond=0).isoformat(timespec="seconds")
    agg: dict[tuple[str, str], list] = {}
    for table, (name, _) in AI_RODZAJE.items():
        try:
            if table == "llm_analyses":
                rows = [(c[:10], float(((json.loads(t) or {}).get("_meta") or {}).get("koszt_usd") or 0))
                        for c, t in conn.execute("SELECT created_at, text FROM llm_analyses WHERE created_at >= ?",
                                                 (since,))]
            else:
                rows = list(conn.execute(f"SELECT substr(created_at, 1, 10), COALESCE(koszt_usd, 0) FROM {table} "
                                         f"WHERE created_at >= ?", (since,)))
        except Exception:        # noqa: BLE001 – brak tabeli / zły JSON: ten rodzaj pomijamy
            continue
        for day, cost in rows:
            a = agg.setdefault((day, name), [0, 0.0])
            a[0] += 1
            a[1] += cost or 0.0
    return [{"dzien": d, "rodzaj": r, "ile": n, "koszt": round(c, 6)} for (d, r), (n, c) in sorted(agg.items())]


def czat_log(conn, n: int = 50) -> list[dict]:
    try:
        rows = conn.execute("""SELECT created_at, kto, pytanie, odpowiedz, narzedzia, model, tokeny_we, tokeny_wy,
                                      koszt_usd FROM agent_czat ORDER BY created_at DESC LIMIT ?""", (n,)).fetchall()
    except Exception:            # noqa: BLE001
        return []
    out = []
    for c, kto, q, a, tools, model, we, wy, k in rows:
        try:
            nt = len(json.loads(tools or "[]"))
        except ValueError:
            nt = 0
        out.append({"kiedy": c, "kto": kto or "–", "pytanie": q, "odpowiedz": a, "zapytan": nt, "model": model,
                    "tokeny": (we or 0) + (wy or 0), "koszt": k or 0.0})
    return out


def czat_osoby(conn, dni: int = 30, now: datetime | None = None) -> list[dict]:
    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(days=dni)).isoformat(timespec="seconds")
    try:
        rows = conn.execute("""SELECT COALESCE(NULLIF(kto, ''), '–'), COUNT(*), COALESCE(SUM(koszt_usd), 0),
                                      MAX(created_at) FROM agent_czat WHERE created_at >= ?
                               GROUP BY 1 ORDER BY 3 DESC""", (since,)).fetchall()
    except Exception:            # noqa: BLE001
        return []
    return [{"kto": k, "pytan": n, "koszt": c, "ostatnio": o} for k, n, c, o in rows]


def ai_limit() -> float:
    from .score import load_config
    return float(((load_config(CONFIG) or {}).get("ai") or {}).get("auto_limit_usd_dzien", 1.0))


def set_ai_limit(value: float, path: Path | None = None, backup_dir: Path | None = None, kto: str = "",
                 conn=None) -> float:
    """Zmień ai.auto_limit_usd_dzien (src/ustawienia.py: komentarze zostają, kopia, historia). -> stara wartość."""
    import yaml

    from . import ustawienia
    path, backup_dir = path or CONFIG, backup_dir or CONFIG_BACKUP
    value = round(float(value), 2)
    if not 0 <= value <= LIMIT_MAX_USD:
        raise ValueError(f"limit musi być między 0 a {LIMIT_MAX_USD:g} $")
    old = float((yaml.safe_load(path.read_text(encoding="utf-8")).get("ai") or {}).get("auto_limit_usd_dzien", 1.0))
    ustawienia.zapisz({"ai.auto_limit_usd_dzien": value}, kto, conn, path, backup_dir)
    return old


# ---------------- 📣 Discord ----------------
def discord_kanaly() -> list[dict]:
    """Kanały informacyjne (discord_setup.KANALY) i czy mają webhook w .env."""
    import os
    from . import powiadomienia  # noqa: F401 – wczytuje .env (webhooki)
    from .discord_setup import KANALY
    return [{"klucz": k, "kanal": "#" + name, "opis": topic, "ok": bool(os.getenv(f"DISCORD_WEBHOOK_{k}", "").strip())}
            for k, name, topic in KANALY]


def digest_podglad(conn, now: datetime | None = None) -> dict:
    """Co pójdzie na 🔄-aktualizacje: tekst od ostatniego podsumowania i kiedy najwcześniej."""
    from . import discord_info as di
    now = now or datetime.now(timezone.utc)
    last = parse_ts(di._load(di.DIGEST_STATE).get("last"))
    since = last or now - timedelta(minutes=di.EVERY_MIN)
    text, tot = di.digest(conn, since.isoformat(timespec="seconds"))
    return {"tekst": text, "liczby": tot, "ostatnie": last, "najwczesniej": (last + timedelta(minutes=di.EVERY_MIN))
            if last else now}


def zmiany_status() -> list[dict]:
    """Wpisy z docs/zmiany_na_stronie.md (najnowsze pierwsze) i czy już poszły na kanał."""
    from . import discord_info as di
    done = set(di._load(di.ZMIANY_STATE).get("wyslane", []))
    return [{"tytul": t, "tresc": b, "wyslane": t in done} for t, b in di.changelog()[::-1]]


# ---------------- 🧪 jakość danych ----------------
PODEJRZANIE_TANIO = -65             # jak agent_czat: tańsze od wartości o > 65% = zwykle część / akcesorium / oszustwo
TARGET_NAME = {"dyski": "dysk", "karty_graficzne": "karta graficzna", "procesory": "procesor", "ram": "pamięć RAM",
               "komputery": "komputer", "plyty_glowne": "płyta główna"}
KIND_LABELS = {"do_sprawdzenia": "do sprawdzenia", "laptop": "laptop", "aio": "All-in-One", "czesci": "części",
               "akcesorium": "akcesorium", "zestaw": "zestaw", "sprzet": "sprzęt", "kupie": "„kupię”", "inne": "inne"}
NIE_CEL = {"akcesorium": "akcesorium / część (chłodzenie, pudełko, kabel…)", "zestaw": "zestaw kilku rzeczy",
           "sprzet": "inny sprzęt", "kupie": "„kupię” – to nie oferta sprzedaży", "inne": "coś innego"}
NIE_CEL_PC = {"czesci": "części / pusta obudowa", "laptop": "laptop", "aio": "All-in-One"}
# Słowa w tytułach WŁAŚCIWYCH ofert, przy których to często coś innego (część, akcesorium, pusta obudowa).
# (mocne – zawsze do kolejki; słabe – tylko gdy oferta jest też wyraźnie tańsza od wartości, SLABE_VS).
# Sprawdzone na danych 07.11: „box”, „pudełko”, „3 wentylatory”, „bez dysku” to zwykle pełne, normalne oferty.
_PO = r"pude[lł]ko po|opakowanie po"
SLOWA = {
    "karty_graficzne": (
        r"\b(?:tylko|sam[aoy]?)\s+(?:uk[lł]ad\s+)?(?:ch[lł]odz\w*|wentylator\w*|radiator\w*|cooler\w*|backplate|obudow\w*|"
        r"pude[lł]k\w*|box)|(?:ch[lł]odzeni\w*|wentylator\w*|radiator\w*|cooler|backplate|obudow\w*|shroud|waterblock|"
        r"blok wodny)\s+(?:do|od|z|ze|for|na)\s+(?:kart\w*|gpu|rtx|gtx|rx|radeon|geforce|nvidia)|" + _PO +
        r"|brak (?:wentylator\w*|ch[lł]odz\w*)|\briser\w*|\bmostek\b|anti.?sag|wspornik\w*",
        r"ch[lł]odzeni\w*|wentylator\w*|radiator\w*|\bcooler\b|backplate|waterblock|blok wodny|\bobudow\w*|shroud|"
        r"termopad\w*"),
    "procesory": (
        _PO + r"|\b(?:sam[aeo]?|tylko) (?:ch[lł]odz\w*|wentyl\w*|radiator\w*|pude\w*)|\bdo procesor\w*|"
        r"backplate|ice ?pad|laminar|termopad\w*", r"podstawk\w*|naklejk\w*|pasta termo\w*"),
    "ram": (r"\b(?:sam[ae]?|tylko) radiator\w*|radiatory? do|" + _PO + r"|blaszk\w*", None),
    "dyski": (
        r"obudow\w* (?:na|do) dysk\w*|kiesze[nń]\w* (?:na|do)|\bdo dysk\w*|" + _PO +
        r"|\b(?:sam[ae]?|tylko) (?:obudow\w*|kiesze\w*|radiator\w*)|radiator\w* do",
        r"kiesze[nń]\w*|\btaśm\w*|przej[sś]ci[oó]wk\w*|adapter\w*"),
    "komputery": (r"sam[aą] obudow\w*|tylko obudow\w*|pusta obudow\w*|\bbez (?:procesora|p[lł]yty)\b|\bdawc\w*", None),
}
SLABE_VS = -30


def _wycena_brak(profile: str) -> str:
    return "json_extract(f.extra, '$.cpu_key') IS NULL" if profile == "komputery" else "f.market_median IS NULL"


def jakosc(conn) -> list[dict]:
    """Na dział: aktywne właściwe, bez wyceny, podejrzanie tanie, sprzedaże (liczone do ceny / pominięte), wygasłe."""
    from .powiadomienia import PROFILE_NAMES
    out = []
    for p in ORDER:
        n, bez, sus = conn.execute(
            f"""SELECT COUNT(*), COALESCE(SUM(o.price > 1 AND {_wycena_brak(p)}), 0),
                       COALESCE(SUM(f.vs_market_pct <= ?), 0)
                FROM offers o JOIN classification c ON c.offer_id = o.id LEFT JOIN features f ON f.offer_id = o.id
                WHERE o.active = 1 AND c.is_target = 1 AND o.profile = ?""", (PODEJRZANIE_TANIO, p)).fetchone()
        try:
            sold, ok, gone = conn.execute(
                """SELECT COALESCE(SUM(rodzaj = 'sprzedana'), 0), COALESCE(SUM(rodzaj = 'sprzedana' AND do_ceny = 1), 0),
                          COALESCE(SUM(rodzaj = 'wygasla'), 0)
                   FROM sprzedaze WHERE zrodlo = 'olx_znikniecie' AND profile = ?""", (p,)).fetchone()
        except Exception:        # noqa: BLE001
            sold = ok = gone = 0
        if not n and not sold:
            continue
        out.append({"profile": p, "dzial": PROFILE_NAMES.get(p, p), "aktywne": n, "bez_wyceny": bez, "podejrzane": sus,
                    "sprzedane": sold, "do_ceny": ok, "wygasle": gone})
    return out


def bez_wyceny(conn, profile: str, n: int = 300) -> list[dict]:
    """Aktywne właściwe oferty bez wyceny – od najdroższych (tam brak wyceny najbardziej boli)."""
    rows = conn.execute(
        f"""SELECT o.id, o.title, o.price, o.url, f.model_key FROM offers o JOIN classification c ON c.offer_id = o.id
            LEFT JOIN features f ON f.offer_id = o.id
            WHERE o.active = 1 AND c.is_target = 1 AND o.profile = ? AND o.price > 1 AND {_wycena_brak(profile)}
            ORDER BY o.price DESC LIMIT ?""", (profile, n)).fetchall()
    why = {"dyski": "brak pojemności albo typu", "komputery": "nierozpoznany procesor"}
    return [{"id": i, "tytul": t, "cena": pr, "url": u, "model": mk,
             "powod": why.get(profile) or ("model bez danych o cenach" if mk else "nierozpoznany model")}
            for i, t, pr, u, mk in rows]


def do_sprawdzenia(conn, profile: str | None = None, n: int = 300) -> list[dict]:
    """Kolejka „może błędnie przepuszczone”: właściwe oferty podejrzanie tanie albo ze słowem typu „chłodzenie”.
    Bez ofert z ręczną decyzją."""
    q = """SELECT o.id, o.profile, o.title, o.price, o.url, f.market_median, f.vs_market_pct
           FROM offers o JOIN classification c ON c.offer_id = o.id LEFT JOIN features f ON f.offer_id = o.id
           WHERE o.active = 1 AND c.is_target = 1 AND o.id NOT IN (SELECT offer_id FROM klasyfikacja_reczna)"""
    args: tuple = ()
    if profile:
        q, args = q + " AND o.profile = ?", (profile,)
    rx = {p: (re.compile(s, re.I), re.compile(w, re.I) if w else None) for p, (s, w) in SLOWA.items()}
    out = []
    for oid, p, title, price, url, val, vs in conn.execute(q, args):
        strong, weak = rx.get(p, (None, None))
        m = strong.search(title or "") if strong else None
        if m is None and weak is not None and vs is not None and vs <= SLABE_VS:
            m = weak.search(title or "")
        cheap = vs is not None and vs <= PODEJRZANIE_TANIO
        if not (m or cheap):
            continue
        why = ([f"{-vs:.0f}% poniżej wartości"] if cheap else []) + ([f"„{m.group(0).lower()}” w tytule"] if m else [])
        out.append({"id": oid, "profile": p, "tytul": title, "cena": price, "wartosc": val, "vs": vs, "url": url,
                    "dlaczego": " · ".join(why)})
    out.sort(key=lambda r: (r["vs"] if r["vs"] is not None else 0, -(r["cena"] or 0)))
    return out[:n]


def decyzje(conn) -> list[dict]:
    rows = conn.execute("""SELECT r.offer_id, o.profile, o.title, o.url, o.price, r.decyzja, r.kind, r.kto, r.created_at
                           FROM klasyfikacja_reczna r LEFT JOIN offers o ON o.id = r.offer_id
                           ORDER BY r.created_at DESC""").fetchall()
    return [{"id": i, "profile": p, "tytul": t, "url": u, "cena": pr, "decyzja": d, "kind": k, "kto": kto, "kiedy": c}
            for i, p, t, u, pr, d, k, kto, c in rows]


def decide(conn, offer_id: int, decyzja: str, kind: str | None = None, kto: str = "") -> dict | None:
    """Ręczna decyzja (cel / nie_cel / podejrzana) – zapis + od razu przeliczona klasyfikacja tej oferty."""
    from . import classify, db, extract
    if decyzja not in ("cel", "nie_cel", "podejrzana"):
        raise ValueError(f"nieznana decyzja: {decyzja}")
    if decyzja == "nie_cel" and kind not in {**NIE_CEL, **NIE_CEL_PC}:
        raise ValueError(f"nieznany rodzaj: {kind}")
    was = conn.execute("SELECT is_target FROM classification WHERE offer_id = ?", (offer_id,)).fetchone()
    conn.execute("INSERT OR REPLACE INTO klasyfikacja_reczna (offer_id, decyzja, kind, kto, created_at) "
                 "VALUES (?, ?, ?, ?, ?)", (offer_id, decyzja, kind if decyzja == "nie_cel" else None, kto or None,
                                            db.now_iso()))
    res = classify.classify_one(conn, offer_id)
    conn.commit()
    if res and res["is_target"] and not (was and was[0]):
        extract.refresh_offer(conn, offer_id, market=False)        # cechy od razu, wycena przy aktualizacji
    return res


def undo_decision(conn, offer_id: int) -> dict | None:
    from . import classify, extract
    was = conn.execute("SELECT is_target FROM classification WHERE offer_id = ?", (offer_id,)).fetchone()
    conn.execute("DELETE FROM klasyfikacja_reczna WHERE offer_id = ?", (offer_id,))
    res = classify.classify_one(conn, offer_id)
    conn.commit()
    if res and res["is_target"] and not (was and was[0]):
        extract.refresh_offer(conn, offer_id, market=False)
    return res


# ---------------- sprzedaże odstające / „nie licz do ceny” ----------------
def sprzedaze_odstajace(conn, profile: str | None = None, dni: int = 90, razy: float = 2.0, min_n: int = 3,
                        now: datetime | None = None) -> list[dict]:
    """Sprzedaże liczone do ceny, które są ≥ `razy` tańsze/droższe od mediany swojej pozycji (z min_n sprzedaży)."""
    import statistics
    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(days=dni)).isoformat(timespec="seconds")
    q = """SELECT s.offer_id, s.profile, s.klucz, s.nazwa, s.price, s.sold_at, s.url, o.title FROM sprzedaze s
           LEFT JOIN offers o ON o.id = s.offer_id
           WHERE s.zrodlo = 'olx_znikniecie' AND s.rodzaj = 'sprzedana' AND s.do_ceny = 1 AND s.sold_at >= ?"""
    args: tuple = (since,)
    if profile:
        q, args = q + " AND s.profile = ?", (since, profile)
    rows = conn.execute(q, args).fetchall()
    by: dict[str, list] = {}
    for r in rows:
        by.setdefault(r[2], []).append(r[4])
    med = {k: (statistics.median(v), len(v)) for k, v in by.items() if len(v) >= min_n}
    out = []
    for oid, p, klucz, nazwa, price, sold_at, url, title in rows:
        if klucz not in med or not price:
            continue
        m, n = med[klucz]
        x = price / m if m else 1
        if x >= razy or x <= 1 / razy:
            out.append({"id": oid, "profile": p, "pozycja": nazwa, "tytul": title, "cena": price, "mediana": m,
                        "n": n, "x": x, "kiedy": sold_at, "url": url})
    out.sort(key=lambda r: -abs(math.log(r["x"])))
    return out


def wykluczone(conn) -> list[dict]:
    rows = conn.execute("""SELECT w.offer_id, o.profile, o.title, o.price, o.url, w.kto, w.powod, w.created_at
                           FROM cena_wykluczone w LEFT JOIN offers o ON o.id = w.offer_id
                           ORDER BY w.created_at DESC""").fetchall()
    return [{"id": i, "profile": p, "tytul": t, "cena": pr, "url": u, "kto": k, "powod": pw, "kiedy": c}
            for i, p, t, pr, u, k, pw, c in rows]


def wyklucz(conn, offer_id: int, kto: str = "", powod: str = "") -> None:
    from . import db
    conn.execute("INSERT OR REPLACE INTO cena_wykluczone (offer_id, kto, powod, created_at) VALUES (?, ?, ?, ?)",
                 (offer_id, kto or None, powod or None, db.now_iso()))
    conn.execute("UPDATE sprzedaze SET do_ceny = 0, powod = 'wykluczone ręcznie' "
                 "WHERE offer_id = ? AND zrodlo = 'olx_znikniecie'", (offer_id,))
    conn.commit()


def przywroc(conn, offer_id: int) -> None:
    conn.execute("DELETE FROM cena_wykluczone WHERE offer_id = ?", (offer_id,))
    conn.execute("UPDATE sprzedaze SET do_ceny = 1, powod = NULL "
                 "WHERE offer_id = ? AND zrodlo = 'olx_znikniecie' AND powod = 'wykluczone ręcznie'", (offer_id,))
    conn.commit()


def przelicz_wycene(conn) -> None:
    """Wycena + rejestr sprzedaży + cennik od nowa (~10 s) – żeby poprawki zadziałały przed następną aktualizacją."""
    from . import extract
    from .score import load_config
    extract.market_pass(conn, load_config())
    conn.commit()


def historia_cen(conn, n: int = 30) -> list[dict]:
    try:
        rows = conn.execute("""SELECT h.klucz, c.nazwa, h.cena_reczna, h.kto, h.notatka, h.changed_at
                               FROM cennik_historia h LEFT JOIN cennik c ON c.klucz = h.klucz
                               ORDER BY h.changed_at DESC LIMIT ?""", (n,)).fetchall()
    except Exception:            # noqa: BLE001
        return []
    return [{"klucz": k, "nazwa": nm or k, "cena": c, "kto": kto, "notatka": nt, "kiedy": t}
            for k, nm, c, kto, nt, t in rows]


# ---------------- piaskownica ----------------
def piaskownica(conn, title: str, profile: str, description: str = "", price: float | None = None) -> dict:
    """Co bot zrobi z takim ogłoszeniem: klasyfikacja, rozpoznane cechy, pozycje cennika z ceną (orientacyjnie –
    pełna wycena liczy jeszcze stan, dostawę i porównania)."""
    from . import extract, wycena
    from .importer import CATEGORY_PROFILE
    from .profiles import PROFILES
    from .score import load_config
    mod = PROFILES[profile]
    cat = next((c for c, p in CATEGORY_PROFILE.items() if p == profile), None)
    res = mod.classify(title, description, cat, None, None)
    out = {"is_target": bool(res["is_target"]), "kind": res["kind"], "reason": res["reason"],
           "flags": list(res["flags"]), "cechy": {}, "pozycje": []}
    if not res["is_target"]:
        return out
    row = {"id": 0, "profile": profile, "title": title, "description": description, "price": price,
           "kind": res["kind"], "flags": json.dumps(res["flags"])}
    values, _, _ = extract._features(mod, row, None, load_config())
    f = dict(zip(("offer_id", *extract.COLS, "pln_per_tb", "score", "flags"), values))
    flags = set(json.loads(f["flags"] or "[]")) | set(res["flags"])
    out["flags"] = sorted(flags)
    lab = {"model_key": "model / konfiguracja", "brand": "producent",
           "capacity_gb": {"karty_graficzne": "VRAM [GB]", "dyski": "pojemność [GB]", "ram": "pojemność [GB]"}.get(profile),
           "disk_type": {"dyski": "typ", "ram": "typ"}.get(profile)}
    out["cechy"] = {name: f[k] for k, name in lab.items() if name and f.get(k)}
    o = {"profile": profile, "model_key": f["model_key"], "capacity_gb": f["capacity_gb"], "disk_type": f["disk_type"],
         "is_ssd": f["is_ssd"], "extra_d": json.loads(f["extra"] or "{}") or {}, "flags": flags, "title": title}
    for name, key, _, _ in wycena.levels(o):
        if key[1] not in wycena.PRICED_KINDS:
            continue
        r = conn.execute("""SELECT nazwa, cena, zrodlo, n_sprzedazy, n_ofert FROM cennik_dzienny WHERE klucz = ?
                            ORDER BY dzien DESC LIMIT 1""", (wycena.key_str(key),)).fetchone()
        out["pozycje"].append({"poziom": name, "nazwa": (r[0] if r else None) or wycena.key_name(key),
                               "cena": r[1] if r else None, "zrodlo": r[2] if r else None,
                               "n_sprzedazy": r[3] if r else 0, "n_ofert": r[4] if r else 0})
    return out


# ---------------- 🗄️ baza i kopie ----------------
KOPIE_BAZY = ROOT / "backup" / "baza"
KOPIE_BAZY_MAX = 5                   # tyle ostatnich kopii bazy zostaje (starsze usuwane przy nowej kopii)


def _mb(p: Path) -> float:
    try:
        if p.is_dir():
            return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) / 1e6
        return p.stat().st_size / 1e6 if p.exists() else 0.0
    except OSError:
        return 0.0


def magazyn(db_path: Path | None = None) -> dict:
    """Ile miejsca zajmuje bot: baza, surowe pobrania, kopie; wolne miejsce na dysku."""
    from . import db
    dbp = Path(db_path or db.DB_PATH)
    raw = dbp.parent / "raw"
    try:
        free = shutil.disk_usage(dbp.parent).free / 1e9
    except OSError:
        free = None
    return {"baza_mb": _mb(dbp), "dziennik_mb": _mb(dbp.with_name(dbp.name + "-journal")) + _mb(dbp.with_name(dbp.name + "-wal")),
            "raw_mb": _mb(raw), "raw_plikow": len(list(raw.glob("*.json"))) if raw.exists() else 0,
            "kopie_mb": _mb(KOPIE_BAZY), "kopie_config_mb": _mb(CONFIG_BACKUP), "wolne_gb": free}


def tabele(conn) -> list[dict]:
    names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
                                        "ORDER BY name")]
    return sorted(({"tabela": t, "wierszy": conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]} for t in names),
                  key=lambda r: -r["wierszy"])


def kopia_bazy(db_path: Path | None = None, dest: Path | None = None, keep: int = KOPIE_BAZY_MAX) -> Path:
    """Spójna kopia bazy (mechanizm backup SQLite – bezpieczny, gdy odbiornik akurat zapisuje). Zostaje `keep` ostatnich."""
    import sqlite3

    from . import db
    dbp, dest = Path(db_path or db.DB_PATH), Path(dest or KOPIE_BAZY)
    dest.mkdir(parents=True, exist_ok=True)
    stamp, n = f"{datetime.now():%Y-%m-%d_%H%M%S}", 0
    out = dest / f"olx_{stamp}.db"
    while out.exists():
        n += 1
        out = dest / f"olx_{stamp}_{n}.db"
    tmp = out.with_suffix(".db.tmp")
    src = sqlite3.connect(f"file:{dbp}?mode=ro", uri=True, timeout=60)
    try:
        dst = sqlite3.connect(tmp)
        try:
            src.backup(dst, pages=4096, sleep=0.05)          # w kawałkach – odbiornik może w tym czasie zapisywać
            ok = dst.execute("PRAGMA quick_check").fetchone()[0]
        finally:
            dst.close()
    finally:
        src.close()
    if ok != "ok":
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"kopia nie przeszła sprawdzenia ({ok})")
    tmp.replace(out)
    for old in sorted(dest.glob("olx_*.db"))[:-keep]:
        old.unlink(missing_ok=True)
    return out


def kopie_bazy(dest: Path | None = None) -> list[dict]:
    dest = Path(dest or KOPIE_BAZY)
    return [{"plik": f.name, "kiedy": datetime.fromtimestamp(f.stat().st_mtime), "mb": f.stat().st_size / 1e6}
            for f in sorted(dest.glob("olx_*.db"), reverse=True)] if dest.exists() else []


# ---------------- 📜 dziennik zdarzeń ----------------
DZIENNIK_RODZAJE = {"import": "📥 Import", "aktualnosc": "🔄 Aktualność", "ai": "🤖 AI", "discord": "📣 Discord",
                    "poprawki": "✍️ Poprawki", "ustawienia": "🔧 Ustawienia", "bledy": "⚠️ Błędy"}


def dziennik(conn, dni: float = 1, now: datetime | None = None, limit: int = 2000) -> list[dict]:
    """Wspólny dziennik z istniejących źródeł: [{kiedy (ISO UTC), rodzaj, dzial, co, kto}] – najnowsze pierwsze."""
    from . import dziennik as dz
    from .powiadomienia import PROFILE_NAMES, sent_log
    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(days=dni)).isoformat(timespec="seconds")
    out: list[dict] = []

    def add(kiedy, rodzaj, co, dzial=None, kto=None):
        if kiedy and str(kiedy) >= since:
            out.append({"kiedy": str(kiedy), "rodzaj": rodzaj, "dzial": dzial, "co": co, "kto": kto})

    def q(sql, *args):
        try:
            return conn.execute(sql, args).fetchall()
        except Exception:      # noqa: BLE001 – brak tabeli w starszej bazie
            return []

    pl = lambda n: f"{n:,}".replace(",", " ")                         # noqa: E731
    for ts, p, full, act, new, gone, down, up in q(
            """SELECT run_ts, profile, complete, n_active, n_new, n_removed, n_price_down, n_price_up FROM run_stats
               WHERE run_ts >= ? ORDER BY run_ts DESC LIMIT ?""", since, limit):
        add(ts, "import", f"{'pełny skan' if full else 'szybka aktualizacja'}: +{new or 0} nowych · {gone or 0} zniknęło · "
            f"{down or 0} taniej · {up or 0} drożej · aktywnych {pl(act or 0)}", p)
    for ts, src, n, a, g, ch, pr, u in q("""SELECT run_ts, source, checked, active, gone, cheaper, pricier, unknown
                                           FROM check_log WHERE run_ts >= ? ORDER BY run_ts DESC LIMIT ?""", since, limit):
        add(ts, "aktualnosc", f"sprawdzono {n or 0} ({src or '–'}): zniknęło {g or 0}, taniej {ch or 0}, drożej {pr or 0}"
            + (f", bez odpowiedzi {u}" if u else ""))
    for ts, p, title, text in q("""SELECT a.created_at, o.profile, o.title, a.text FROM llm_analyses a
                                  LEFT JOIN offers o ON o.id = a.offer_id WHERE a.created_at >= ?
                                  ORDER BY a.created_at DESC LIMIT ?""", since, limit):
        try:
            d = json.loads(text or "{}")
        except ValueError:
            d = {}
        add(ts, "ai", f"analiza: {d.get('werdykt', '?')} – {(title or '')[:70]} "
            f"({((d.get('_meta') or {}).get('koszt_usd') or 0):.3f} $)", p)
    for ts, n, tak, cost, p in q("""SELECT t.created_at, COUNT(*), SUM(t.decyzja = 'TAK'), SUM(t.koszt_usd), MIN(o.profile)
                                   FROM ai_triage t LEFT JOIN offers o ON o.id = t.offer_id WHERE t.created_at >= ?
                                   GROUP BY t.created_at ORDER BY t.created_at DESC LIMIT ?""", since, limit):
        add(ts, "ai", f"szybka selekcja: {n} ofert, {tak or 0} do pełnej analizy ({(cost or 0):.3f} $)", p)
    for ts, p, title, cost in q("""SELECT k.created_at, o.profile, o.title, k.koszt_usd FROM ai_kosztorys k
                                  LEFT JOIN offers o ON o.id = k.offer_id WHERE k.created_at >= ?
                                  ORDER BY k.created_at DESC LIMIT ?""", since, limit):
        add(ts, "ai", f"kosztorys: {(title or '')[:70]} ({(cost or 0):.3f} $)", p)
    for ts, kto, pyt, cost in q("""SELECT created_at, kto, pytanie, koszt_usd FROM agent_czat WHERE created_at >= ?
                                  ORDER BY created_at DESC LIMIT ?""", since, limit):
        add(ts, "ai", f"czat: „{(pyt or '')[:90]}” ({(cost or 0):.3f} $)", kto=kto)
    for x in sent_log(limit):
        add(x.get("at"), "discord", f"#{x.get('kanal')} {'✅' if x.get('ok') else '❌ nie wysłano'}"
            f"{' 🖼️' if x.get('obrazek') else ''}: {(x.get('tekst') or '').replace(chr(10), ' · ')[:140]}")
    for ts, p, title, dec, kind, kto in q("""SELECT r.created_at, o.profile, o.title, r.decyzja, r.kind, r.kto
                                            FROM klasyfikacja_reczna r LEFT JOIN offers o ON o.id = r.offer_id
                                            WHERE r.created_at >= ?""", since):
        what = {"cel": "właściwa oferta", "podejrzana": "podejrzana"}.get(dec) or f"to nie jest oferta działu ({kind})"
        add(ts, "poprawki", f"decyzja: {what} – {(title or '')[:70]}", p, kto)
    for ts, p, title, kto, powod in q("""SELECT w.created_at, o.profile, o.title, w.kto, w.powod FROM cena_wykluczone w
                                        LEFT JOIN offers o ON o.id = w.offer_id WHERE w.created_at >= ?""", since):
        add(ts, "poprawki", f"nie licz do ceny: {(title or '')[:70]}" + (f" ({powod})" if powod else ""), p, kto)
    for ts, klucz, cena, kto in q("""SELECT changed_at, klucz, cena_reczna, kto FROM cennik_historia
                                    WHERE changed_at >= ?""", since):
        add(ts, "poprawki", f"cena ręczna: {klucz} → {cena if cena is not None else 'z danych'}", klucz.split("|")[0], kto)
    for ts, kto, klucz, old, new in q("""SELECT changed_at, kto, klucz, stara, nowa FROM ustawienia_historia
                                        WHERE changed_at >= ?""", since):
        add(ts, "ustawienia", f"{klucz}: {old if old is not None else '–'} → {new if new is not None else '–'}", kto=kto)
    for x in dz.bledy(limit):
        add(x.get("at"), "bledy", f"{x.get('gdzie')}: {x.get('tekst')}")
    for r in out:
        r["dzial_nazwa"] = PROFILE_NAMES.get(r["dzial"], r["dzial"]) if r["dzial"] else None
    out.sort(key=lambda r: r["kiedy"], reverse=True)
    return out[:limit]
