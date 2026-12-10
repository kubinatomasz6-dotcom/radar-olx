"""Claude analysis of one offer: PHOTOS FIRST, then the text. Saved to llm_analyses.

Claude reads the offer's photos (disk label, CrystalDiskInfo/SMART screenshots, physical
condition, signs of a fake), extracts the key facts as JSON, and gives a verdict.

Plain HTTP to the Claude API (Messages API). The official `anthropic` SDK is not used because
on this machine Smart App Control blocks its dependency pydantic_core.

Two providers (config.yaml -> ai.provider, or AI_PROVIDER in .env): "claude" or "deepseek".
DeepSeek (api.deepseek.com, OpenAI-style chat completions, model deepseek-flash reads photos) gets the same
prompt; the schema goes into the prompt and the answer comes back in JSON mode.

Settings (.env locally, Secrets on Streamlit Cloud):
    DEEPSEEK_API_KEY=sk-...          # platform.deepseek.com -> API keys
    DEEPSEEK_MODEL=deepseek-flash    # optional (deepseek-v4-pro does NOT read photos)
    ANTHROPIC_API_KEY=sk-ant-...     # platform.claude.com -> API keys (paid per use, separate from claude.ai)
    CLAUDE_MODEL=claude-opus-5-5     # optional
    CLAUDE_EFFORT=medium             # optional: low / medium / high

CLI:
    python -m src.llm --test        # is the key set and does the API answer
    python -m src.llm <offer_id>    # analyse one offer and save the result
"""
import base64
import json
import os
import sqlite3
import statistics
import sys
import urllib.error
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

from . import db
from .score import load_config

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2026-10-21"
FALLBACK_BETA = "server-side-fallback-2026-07-01"   # on a safety decline, retry on Anthropic's recommended model
MAX_PHOTOS = 6
# $ per 1M tokens (input, output) – for the cost shown in the panel
PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50),
          # DeepSeek: cena w godzinach szczytu (poza szczytem połowa) – koszt w panelu jest górnym oszacowaniem
          "deepseek-flash": (0.30, 1.20), "deepseek-v4-pro": (1.32, 3.96)}
DEEPSEEK_URL = "https://api.deepseek.com/chat/completions"

SYSTEM_HEAD = """Jesteś doświadczonym kupującym używany sprzęt komputerowy na OLX i oceniasz ogłoszenia dla kolegi,
który chce kupić tanio, ale bezpiecznie. Piszesz po polsku, krótko i konkretnie.

NAJWAŻNIEJSZE SĄ ZDJĘCIA. Najpierw dokładnie obejrzyj każde zdjęcie i wyciągnij z niego fakty, potem porównaj je
z tytułem i opisem. Zawsze sprawdź:
- czy zdjęcia są WŁASNE (prawdziwy egzemplarz) czy katalogowe/stockowe ze sklepu,
- stan fizyczny i oznaki podróbki lub oszustwa (niezgodne oznaczenia, literówki, wygląd inny niż oryginał),
"""

# Na co patrzeć na zdjęciach – osobno dla każdego działu (profilu). Pola schematu, których dział nie dotyczy
# (np. godziny pracy dysku przy procesorze), wypełnij null.
SYSTEM_PROFILE = {
    "dyski": """- naklejka dysku: marka, model, pojemność, numer części (P/N), interfejs/format,
- zrzuty CrystalDiskInfo / SMART: kondycja (%), godziny pracy, zapisane dane (TB), temperatura, błędy,
- rysy, przebarwienia, ślady przegrzania, uszkodzone złącze, zerwane plomby.""",
    "karty_graficzne": """- model karty i producent (naklejka z tyłu, napis na chłodzeniu), ilość VRAM; zrzuty GPU-Z / testów,
- oznaki pracy w koparce: zakurzone lub zżółknięte elementy, zdjęte plomby, wymieniane pasty/termopady, wiele
  identycznych kart na zdjęciu, ślady po riserach,
- uszkodzenia: wygięty PCB, połamane łopatki wentylatora, przypalone złącza zasilania, brakujące elementy.
  W polach: model = model karty, pojemnosc_gb = VRAM w GB, interfejs = złącze (np. PCIe 4.0).""",
    "procesory": """- oznaczenia na IHS (napis na procesorze): model, numer seryjny, partia; czy pasuje do tytułu,
- wygięte lub brakujące piny (w procesorze lub zdjęciu podstawki), ślady pasty, uszkodzenia laminatu,
- zrzuty CPU-Z / BIOS potwierdzające działanie. W polach: model = model procesora.""",
    "ram": """- naklejka modułu: producent, pojemność, typ (DDR3/4/5), częstotliwość, opóźnienia, liczba sztuk w zestawie,
- zrzuty CPU-Z / testów pamięci (MemTest), uszkodzone styki, brak radiatorów.
  W polach: pojemnosc_gb = łączna pojemność zestawu, interfejs = typ i częstotliwość.""",
    "komputery": """- NAJWAŻNIEJSZE: jakie podzespoły NAPRAWDĘ są w środku (zdjęcia, zrzuty, opis): procesor, karta, RAM,
  dyski, zasilacz, płyta, obudowa – to podstawa KOSZTORYSU (ile części są warte osobno na OLX),
- czy specyfikacja z tytułu zgadza się ze zdjęciami (np. inna karta), brakujące części (bez RAM, bez dysku),
- tani zasilacz bez marki przy mocnej karcie to ryzyko. W polach: model = najważniejszy podzespół (karta / procesor).""",
    "plyty_glowne": """- NAJWAŻNIEJSZE: gniazdo procesora z bliska – wygięte, brakujące lub połamane piny (LGA) / uszkodzone otwory (AM4),
  zaślepka gniazda (jej brak przy LGA = ryzyko pinów); napis z modelem i chipsetem na płycie – czy pasuje do tytułu,
- wybrzuszone / wylane kondensatory, ślady przypalenia przy sekcji zasilania, pęknięty laminat, ślady zalania lub korozji,
- czy jest zaślepka I/O (shield) i pudełko; zrzut BIOS-u potwierdzający działanie (płyta bez CPU bywa nieprzetestowana),
- płyta laptopowa albo OEM (Dell/HP/Lenovo z nietypowym złączem zasilania) to inny, tańszy rynek.
  W polach: model = model płyty (np. MSI B450 Tomahawk), interfejs = gniazdo i chipset (np. AM4 / B450).""",
}
SYSTEM_TAIL = """
Zasady: podawaj tylko to, co NAPRAWDĘ widać na zdjęciu lub jest napisane w ogłoszeniu. Czego nie widać,
wpisz null (nie zgaduj). Liczby z zrzutów ekranu przepisuj dokładnie."""


TASK_PC = """
KOMPUTER – kosztorys części (to jest najważniejsze, ma być zwięźle):
- kosztorys: lista części, które NAPRAWDĘ są w zestawie: {czesc, model, wartosc_zl}; czesc = procesor / karta / RAM /
  dysk / reszta (reszta = płyta + zasilacz + obudowa jednym wpisem). wartosc_zl = ile ta UŻYWANA część jest warta na
  OLX – bierz wartości z wycena_czesci_bota, gdy są, brakujące szacuj ostrożnie. Części, których nie ma, pomiń.
- wady: najwyżej 3, po kilka słów (np. "brak RAM", "zasilacz no-name", "kurz w środku").
- KUPUJ tylko, gdy suma części po kosztach sprzedaży wyraźnie przekracza koszt z dostawą (zysk ≥ 150 zł i ≥ 15%).
- zgodnosc_z_ogloszeniem, ocena_ceny, uzasadnienie: po jednym krótkim zdaniu."""

PC_EXTRA = {
    "kosztorys": {"type": "array", "items": {
        "type": "object", "properties": {"czesc": {"type": "string"}, "model": {"type": "string"},
                                         "wartosc_zl": {"type": "integer"}},
        "required": ["czesc", "model", "wartosc_zl"], "additionalProperties": False}},
    "wady": {"type": "array", "items": {"type": "string"}},
}


def schema_for(profile: str | None) -> dict:
    """Schemat odpowiedzi; komputery mają dodatkowo kosztorys części i krótkie wady."""
    if profile != "komputery":
        return SCHEMA
    return {**SCHEMA, "properties": {**SCHEMA["properties"], **PC_EXTRA},
            "required": SCHEMA["required"] + list(PC_EXTRA)}


def task_prompt(profile: str | None) -> str:
    return TASK + (TASK_PC if profile == "komputery" else "")


def pc_kosztorys(data: dict, cost: float | None, cfg: dict | None = None) -> dict | None:
    """Rachunek liczy kod (nie model): suma części, zysk po kosztach sprzedaży, czy spełnia progi z config.yaml."""
    rows = [r for r in data.get("kosztorys") or [] if isinstance(r, dict) and (r.get("wartosc_zl") or 0) > 0]
    if not rows or not cost:
        return None
    pc = ((cfg if cfg is not None else load_config()).get("komputery") or {})
    fee = pc.get("koszt_sprzedazy_pct", 10) / 100
    suma = sum(int(r["wartosc_zl"]) for r in rows)
    zysk = round(suma * (1 - fee) - cost)
    pct = round(zysk / cost * 100, 1)
    ok = zysk >= pc.get("oplacalny_min_zl", 150) and pct >= pc.get("oplacalny_min_pct", 15)
    return {"suma": suma, "koszt": round(cost), "oplata_pct": round(fee * 100), "zysk": zysk, "zysk_pct": pct, "ok": ok}


def system_prompt(profile: str | None) -> str:
    return SYSTEM_HEAD + SYSTEM_PROFILE.get(profile or "dyski", SYSTEM_PROFILE["dyski"]) + SYSTEM_TAIL


SYSTEM = system_prompt("dyski")                 # zgodność ze starszym kodem i testami


TASK = """Przeanalizuj to ogłoszenie (zdjęcia są powyżej). Wypełnij odpowiedź zgodnie ze schematem:
- ze_zdjec: fakty odczytane ZE ZDJĘĆ (nie z opisu),
- zgodnosc_z_ogloszeniem: czy zdjęcia zgadzają się z tytułem/opisem (1–2 zdania),
- ocena_ceny: jak cena wypada na tle WYCENY BOTA (wycena_bota: wartość rynkowa z porównywalnych ofert OLX,
  koszt z dostawą, różnica w %) – 1–2 zdania; ceny sklepowe możesz dodać tylko jako uzupełnienie,
- ryzyka: 1–4 konkretne punkty, pytania_do_sprzedawcy: 2–3 krótkie pytania,
- werdykt – szukamy TYLKO PRAWDZIWIE OPŁACALNYCH ofert, bądź surowy:
  KUPUJ = opłacalne PRZY OBECNEJ CENIE (koszt z dostawą wyraźnie poniżej wartości rynkowej) i bez poważnych ryzyk;
  NEGOCJUJ = opłacalne dopiero po obniżce – proponowana_cena_zl = cena, przy której BYŁOBY opłacalne;
  ODPUŚĆ = nieopłacalne albo za ryzykowne (podróbka, uszkodzenie, niezgodność ze zdjęciami, brak dowodów stanu
  przy wysokiej cenie, podejrzanie tanio).
- uzasadnienie: przy KUPUJ 1–2 zdania; przy NEGOCJUJ i ODPUŚĆ JEDNO krótkie zdanie (najwyżej 12 słów) – sam powód."""


def _nullable(t: str) -> dict:
    return {"anyOf": [{"type": t}, {"type": "null"}]}


SCHEMA = {
    "type": "object",
    "properties": {
        "ze_zdjec": {
            "type": "object",
            "properties": {
                "zdjecia_wlasne": {"type": "string", "enum": ["tak", "nie", "nie_wiadomo"]},
                "marka": _nullable("string"), "model": _nullable("string"),
                "pojemnosc_gb": _nullable("integer"), "numer_czesci": _nullable("string"),
                "interfejs": _nullable("string"),
                "kondycja_proc": _nullable("integer"), "godziny_pracy": _nullable("integer"),
                "zapisane_tb": _nullable("number"), "temperatura_c": _nullable("integer"),
                "zrodlo_danych_smart": _nullable("string"),
                "stan_fizyczny": {"type": "string"},
                "oznaki_podrobki": {"type": "array", "items": {"type": "string"}},
                "inne_informacje": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["zdjecia_wlasne", "marka", "model", "pojemnosc_gb", "numer_czesci", "interfejs",
                         "kondycja_proc", "godziny_pracy", "zapisane_tb", "temperatura_c", "zrodlo_danych_smart",
                         "stan_fizyczny", "oznaki_podrobki", "inne_informacje"],
            "additionalProperties": False,
        },
        "zgodnosc_z_ogloszeniem": {"type": "string"},
        "ocena_ceny": {"type": "string"},
        "ryzyka": {"type": "array", "items": {"type": "string"}},
        "pytania_do_sprzedawcy": {"type": "array", "items": {"type": "string"}},
        "werdykt": {"type": "string", "enum": ["KUPUJ", "NEGOCJUJ", "ODPUŚĆ"]},
        "proponowana_cena_zl": _nullable("integer"),
        "uzasadnienie": {"type": "string"},
    },
    "required": ["ze_zdjec", "zgodnosc_z_ogloszeniem", "ocena_ceny", "ryzyka", "pytania_do_sprzedawcy",
                 "werdykt", "proponowana_cena_zl", "uzasadnienie"],
    "additionalProperties": False,
}


def provider() -> str:
    p = os.getenv("AI_PROVIDER", "").strip().lower()
    if not p:
        try:
            p = str((load_config().get("ai") or {}).get("provider", "claude")).lower()
        except Exception:          # noqa: BLE001
            p = "claude"
    return "deepseek" if p == "deepseek" else "claude"


def settings() -> dict:
    if provider() == "deepseek":
        return {
            "provider": "deepseek",
            "api_key": os.getenv("DEEPSEEK_API_KEY", "").strip(),
            "model": os.getenv("DEEPSEEK_MODEL", "deepseek-flash").strip() or "deepseek-flash",
            "effort": None,
            "url": os.getenv("DEEPSEEK_API_URL", DEEPSEEK_URL),     # nadpisywane tylko w testach
        }
    return {
        "provider": "claude",
        "api_key": os.getenv("ANTHROPIC_API_KEY", "").strip(),
        "model": os.getenv("CLAUDE_MODEL", "claude-opus-5-5").strip() or "claude-opus-5-5",
        "effort": os.getenv("CLAUDE_EFFORT", "medium").strip() or "medium",
        "url": os.getenv("CLAUDE_API_URL", API_URL),            # nadpisywane tylko w testach
    }


def available() -> tuple[bool, str]:
    s = settings()
    if not s["api_key"]:
        if s["provider"] == "deepseek":
            return False, "Brak klucza DEEPSEEK_API_KEY. Utwórz go na platform.deepseek.com (API keys) i wpisz do pliku .env."
        return False, ("Brak klucza ANTHROPIC_API_KEY. Utwórz go na platform.claude.com (API keys) i wpisz do pliku .env "
                       "(lokalnie) albo do Secrets (Streamlit Cloud).")
    return True, f"Klucz ustawiony, {s['provider']}, model {s['model']}"


def photo_urls(raw: dict, n: int = MAX_PHOTOS) -> list[str]:
    """Photo URLs from the OLX API ad, sized to at most 1568 px on the long edge (Claude's useful max)."""
    out = []
    for p in (raw.get("photos") or [])[:n]:
        w, h = p.get("width") or 1000, p.get("height") or 1000
        k = min(1.0, 1568 / max(w, h))
        out.append(p["link"].replace("{width}", str(int(w * k))).replace("{height}", str(int(h * k))))
    return out


def _market(conn: sqlite3.Connection, disk_type: str | None) -> dict | None:
    if not disk_type:
        return None
    vals = [r[0] for r in conn.execute(
        """SELECT f.pln_per_tb FROM features f JOIN offers o ON o.id = f.offer_id
           JOIN classification c ON c.offer_id = f.offer_id
           WHERE o.active = 1 AND f.disk_type = ? AND f.pln_per_tb IS NOT NULL
             AND c.flags NOT LIKE '%uszkodzony%' AND f.flags NOT LIKE '%podejrzana%'""", (disk_type,))]
    return {"typ": disk_type, "ofert_tego_typu_na_olx": len(vals),
            "mediana_zl_za_tb": round(statistics.median(vals)) if vals else None}


def build_request(conn: sqlite3.Connection, offer_id: int, images: list[dict] | None = None) -> dict:
    r = conn.execute(
        """SELECT o.title, o.description, o.price, o.city, o.condition, o.olx_delivery, o.created_at,
                  o.raw_json, o.profile, c.kind, c.reason, c.flags AS cflags, f.capacity_gb, f.disk_type, f.brand,
                  f.model, f.health_pct, f.hours, f.pln_per_tb, f.score, f.flags AS fflags, f.extra,
                  f.model_key, f.market_n, f.market_median, f.vs_market_pct, f.total_cost, f.target_price,
                  f.fair_conf, f.wycena
           FROM offers o JOIN classification c ON c.offer_id = o.id
           LEFT JOIN features f ON f.offer_id = o.id WHERE o.id = ?""", (offer_id,)).fetchone()
    if r is None:
        raise ValueError(f"Nie ma oferty {offer_id} w bazie")
    raw = json.loads(r["raw_json"])
    facts = {
        "cena_zl": r["price"], "miasto": r["city"], "stan_wg_olx": r["condition"],
        "przesylka_olx": bool(r["olx_delivery"]), "dodano": r["created_at"],
        "sprzedawca_firma": bool(raw.get("business")),
        "wyliczone_przez_bota_z_tekstu": {
            "rodzaj": r["kind"], "pojemnosc_gb": r["capacity_gb"], "typ": r["disk_type"], "marka": r["brand"],
            "model": r["model"], "kondycja_proc": r["health_pct"], "godziny_pracy": r["hours"],
            "zl_za_tb": r["pln_per_tb"], "ocena": r["score"],
            "flagi": sorted(set(json.loads(r["cflags"] or "[]") + json.loads(r["fflags"] or "[]"))),
        },
        "rynek_olx": _market(conn, r["disk_type"]),
        "wycena_czesci_bota": ({k: v for k, v in (json.loads(r["extra"] or "{}") or {}).items()
                                if k in ("cpu", "gpu", "ram_gb", "ddr", "dyski", "czesci", "wartosc_czesci",
                                         "zysk_zl", "rentownosc_pct", "brakuje")}
                               if r["profile"] == "komputery" else None),
        # wycena bota (src/wycena.py) – na niej opieraj ocenę ceny
        "wycena_bota": {"wartosc_rynkowa_zl": r["market_median"], "koszt_z_dostawa_zl": r["total_cost"],
                        "koszt_vs_wartosc_proc": r["vs_market_pct"], "pewnosc_wyceny": r["fair_conf"],
                        "porownywalnych_ofert": r["market_n"], "poziom": (json.loads(r["wycena"]) or {}).get("poziom"),
                        "cena_przy_ktorej_oferta_jest_dobra_zl": r["target_price"]}
        if r["market_median"] else None,
    }
    if images is None:
        images = [{"type": "image", "source": {"type": "url", "url": u}} for u in photo_urls(raw)]
    note = (f"Zdjęć w ogłoszeniu: {len(raw.get('photos') or [])}, przesłano {len(images)}."
            if images else "UWAGA: ogłoszenie nie ma zdjęć – oceń na podstawie tekstu i zaznacz to w ryzykach.")
    text = (f"{note}\n\nTYTUŁ: {r['title']}\n\nDANE:\n{json.dumps(facts, ensure_ascii=False, indent=1)}\n\n"
            f"OPIS SPRZEDAWCY:\n{r['description'] or ''}\n\n{task_prompt(r['profile'])}")
    s = settings()
    return {
        "model": s["model"],
        "max_tokens": 16000,
        "fallbacks": "default",
        "output_config": {"effort": s["effort"], "format": {"type": "json_schema", "schema": schema_for(r["profile"])}},
        "system": system_prompt(r["profile"]),
        "messages": [{"role": "user", "content": images + [{"type": "text", "text": text}]}],
    }


def _post(payload: dict, timeout: float) -> dict:
    s = settings()
    req = urllib.request.Request(
        s["url"], data=json.dumps(payload).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json", "x-api-key": s["api_key"],
                 "anthropic-version": API_VERSION, "anthropic-beta": FALLBACK_BETA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        try:
            msg = json.loads(body)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            msg = body[:300]
        raise ApiError(e.code, msg) from None


class ApiError(RuntimeError):
    def __init__(self, status, message, who="Claude"):
        super().__init__(f"API {who}: błąd {status}: {message}")
        self.status, self.message = status, message


def _download_as_base64(urls: list[str]) -> list[dict]:
    """Fallback when the API cannot fetch the photo URLs itself: download them here (plain image GETs)."""
    out = []
    for u in urls:
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as r:
                data, mt = r.read(), r.headers.get_content_type()
        except (urllib.error.URLError, OSError):
            continue
        if mt in ("image/jpeg", "image/png", "image/webp", "image/gif"):
            out.append({"type": "image", "source": {"type": "base64", "media_type": mt,
                                                     "data": base64.standard_b64encode(data).decode()}})
    return out


def _example(schema: dict):
    """Wzór odpowiedzi z kluczami ze schematu (DeepSeek trzyma się klucza lepiej, gdy widzi przykład)."""
    if "anyOf" in schema:                                   # pole może być null – we wzorze pokaż typ, nie null
        return _example(next(x for x in schema["anyOf"] if x.get("type") != "null"))
    t = schema.get("type")
    if t == "object":
        return {k: _example(v) for k, v in schema["properties"].items()}
    if t == "array":
        return [_example(schema.get("items") or {"type": "string"})]     # lista obiektów: pokaż ich klucze
    if "enum" in schema:
        return " | ".join(schema["enum"])
    return "..." if t == "string" else 0


# pola, bez których karta analizy jest niepełna – gdy ich brakuje, DeepSeek dostaje drugą szansę
KEY_FIELDS = ("werdykt", "uzasadnienie", "ocena_ceny", "zgodnosc_z_ogloszeniem", "ryzyka")


def _fix_keys(data: dict, schema: dict) -> dict:
    """Klucze z literówką -> właściwe ("ocena_cena" -> "ocena_ceny"), także w ze_zdjec. Nadmiarowe usuwa."""
    import difflib
    if not isinstance(data, dict) or schema.get("type") != "object":
        return data
    props = schema["properties"]
    out = {k: v for k, v in data.items() if k in props}
    for k, v in data.items():
        if k in props or k.startswith("_"):
            continue
        free = [p for p in props if p not in out]
        match = difflib.get_close_matches(k, free, n=1, cutoff=0.75)
        if match:
            out[match[0]] = v
    for k, sub in props.items():
        if k in out and sub.get("type") == "object":
            out[k] = _fix_keys(out[k], sub)
    if "_meta" in data:
        out["_meta"] = data["_meta"]
    return out


def _missing(data: dict, schema: dict | None = None) -> list[str]:
    keys = KEY_FIELDS + (("kosztorys",) if schema and "kosztorys" in schema["properties"] else ())
    return [k for k in keys if data.get(k) in (None, "", [])]


def to_deepseek(payload: dict) -> dict:
    """Ten sam request co dla Claude, w formacie DeepSeek (chat completions + tryb JSON).
    Schemat trafia do promptu (DeepSeek nie ma json_schema), zdjęcia jako image_url."""
    s = settings()
    schema = payload["output_config"]["format"]["schema"]
    parts = []
    for b in payload["messages"][0]["content"]:
        if b["type"] == "image":
            src = b["source"]
            url = src["url"] if src["type"] == "url" else f"data:{src['media_type']};base64,{src['data']}"
            parts.append({"type": "image_url", "image_url": {"url": url}})
        else:
            parts.append({"type": "text", "text": b["text"]})
    system = (payload["system"] + "\n\nOdpowiedz WYŁĄCZNIE jednym obiektem JSON (json), bez komentarzy i bez markdown. "
              "Użyj DOKŁADNIE tych nazw kluczy (bez zmian, bez literówek) i wypełnij KAŻDE pole. Wzór:\n"
              + json.dumps(_example(schema), ensure_ascii=False, indent=1)
              + "\n\nPełny schemat JSON Schema (typy i dozwolone wartości):\n" + json.dumps(schema, ensure_ascii=False))
    return {"model": s["model"], "max_tokens": 16000, "response_format": {"type": "json_object"},   # + rozumowanie
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": parts}]}


def _post_deepseek(payload: dict, timeout: float) -> dict:
    s = settings()
    req = urllib.request.Request(s["url"], data=json.dumps(payload).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {s['api_key']}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        try:
            msg = json.loads(body)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            msg = body[:300]
        raise ApiError(e.code, msg, "DeepSeek") from None


def _fill_defaults(data: dict) -> dict:
    """DeepSeek nie ma wymuszonego schematu: brakujące pola uzupełnij, nieznany werdykt -> NEGOCJUJ."""
    z = data.get("ze_zdjec") if isinstance(data.get("ze_zdjec"), dict) else {}
    for k in SCHEMA["properties"]["ze_zdjec"]["required"]:
        z.setdefault(k, [] if k in ("oznaki_podrobki", "inne_informacje") else
                     "nie_wiadomo" if k == "zdjecia_wlasne" else "" if k == "stan_fizyczny" else None)
    data["ze_zdjec"] = z
    for k in ("zgodnosc_z_ogloszeniem", "ocena_ceny", "uzasadnienie"):
        data[k] = str(data.get(k) or "")
    for k in ("ryzyka", "pytania_do_sprzedawcy"):
        data[k] = [str(x) for x in data.get(k) or [] if x]
    if data.get("werdykt") not in ("KUPUJ", "NEGOCJUJ", "ODPUŚĆ"):
        data["werdykt"] = {"ODPUSC": "ODPUŚĆ"}.get(str(data.get("werdykt", "")).upper(), "NEGOCJUJ")
    try:
        data["proponowana_cena_zl"] = int(data["proponowana_cena_zl"]) if data.get("proponowana_cena_zl") else None
    except (TypeError, ValueError):
        data["proponowana_cena_zl"] = None
    if "kosztorys" in data or "wady" in data:                   # komputery
        rows = []
        for r in data.get("kosztorys") or []:
            if isinstance(r, dict):
                try:
                    rows.append({"czesc": str(r.get("czesc") or "?"), "model": str(r.get("model") or "–"),
                                 "wartosc_zl": int(float(r.get("wartosc_zl") or 0))})
                except (TypeError, ValueError):
                    pass
        data["kosztorys"] = rows
        data["wady"] = [str(x) for x in data.get("wady") or [] if x][:3]
    return data


def _analyze_deepseek(conn: sqlite3.Connection, offer_id: int, timeout: float) -> tuple[dict, str, dict, int]:
    """-> (data, model, usage {input_tokens, output_tokens}, liczba zdjęć)."""
    req = build_request(conn, offer_id)
    schema = req["output_config"]["format"]["schema"]
    payload = to_deepseek(req)
    try:
        resp = _post_deepseek(payload, timeout)
    except ApiError as e:
        if e.status == 400 and "image" in e.message.lower():      # zdjęcie z OLX niedostępne -> base64
            raw = json.loads(conn.execute("SELECT raw_json FROM offers WHERE id = ?", (offer_id,)).fetchone()[0])
            payload = to_deepseek(build_request(conn, offer_id, images=_download_as_base64(photo_urls(raw))))
            resp = _post_deepseek(payload, timeout)
        else:
            raise
    except (urllib.error.URLError, OSError) as e:
        raise RuntimeError(f"Brak połączenia z API DeepSeek: {e}") from e
    text = ((resp.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    if not text.strip():                                           # tryb JSON: niepoprawny JSON -> same spacje
        resp = _post_deepseek(payload, timeout)
        text = ((resp.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    try:
        data = _fix_keys(json.loads(text), schema)
    except ValueError as e:
        raise RuntimeError(f"DeepSeek zwrócił niepoprawny JSON: {text[:200]}") from e
    usage = [resp.get("usage") or {}]
    miss = _missing(data, schema)
    if miss:                                                       # druga szansa: wskaż brakujące pola
        retry = {**payload, "messages": payload["messages"] + [
            {"role": "assistant", "content": text},
            {"role": "user", "content": "Brakuje albo są puste pola: " + ", ".join(miss) + ". Odpowiedz ponownie "
                                        "pełnym obiektem JSON z dokładnie tymi kluczami co we wzorze."}]}
        try:
            r2 = _post_deepseek(retry, timeout)
            d2 = _fix_keys(json.loads(((r2.get("choices") or [{}])[0].get("message") or {}).get("content") or "{}"), schema)
            usage.append(r2.get("usage") or {})
            if len(_missing(d2, schema)) < len(miss):
                data, resp = d2, r2
        except (ApiError, ValueError, OSError, urllib.error.URLError):
            pass                                                   # zostaje pierwsza odpowiedź
    u = {"prompt_tokens": sum(x.get("prompt_tokens", 0) for x in usage),
         "completion_tokens": sum(x.get("completion_tokens", 0) for x in usage)}
    n_img = sum(1 for b in payload["messages"][1]["content"] if b["type"] == "image_url")
    return (_fill_defaults(data), resp.get("model") or payload["model"],
            {"input_tokens": u.get("prompt_tokens", 0), "output_tokens": u.get("completion_tokens", 0)}, n_img)


TRIAGE_SYSTEM = """Jesteś doświadczonym kupującym używany sprzęt komputerowy na OLX. Robisz SZYBKĄ, WSTĘPNĄ selekcję
listy kandydatów (tylko tekst, bez zdjęć): które oferty warto przeanalizować dokładnie (zdjęcia, kosztorys).
Szukamy tylko PRAWDZIWIE OPŁACALNYCH. Odrzucaj (NIE): stary/słaby sprzęt o małej realnej wartości, "na części",
uszkodzone, zamiany, "kupię", podejrzanie tanie, niezgodności tytułu z opisem, sprzęt, którego nikt nie odkupi,
oferty, w których wycena bota wygląda na błąd odczytu. Zostawiaj (TAK) tylko te z realnym potencjałem zysku.
Piszesz po polsku, powód w kilku słowach."""

TRIAGE_SCHEMA = {
    "type": "object",
    "properties": {"oceny": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "integer"}, "decyzja": {"type": "string", "enum": ["TAK", "NIE"]},
                       "powod": {"type": "string"}},
        "required": ["id", "decyzja", "powod"], "additionalProperties": False}}},
    "required": ["oceny"], "additionalProperties": False,
}


def triage(conn: sqlite3.Connection, offers: list[dict], timeout: float = 180) -> dict[int, tuple[str, str]]:
    """Jedno zapytanie o całą listę: {id: (TAK/NIE, powód)}. Zapisuje do ai_triage. Brak odpowiedzi o ofercie = TAK
    (lepiej dokładnie sprawdzić niż przegapić). Rzuca RuntimeError przy błędzie API."""
    if not offers:
        return {}
    ok, msg = available()
    if not ok:
        raise RuntimeError(msg)
    items = []
    for o in offers:
        r = conn.execute("SELECT description, condition FROM offers WHERE id = ?", (o["id"],)).fetchone()
        desc = " ".join((r[0] or "").split())[:350] if r else ""
        items.append({"id": o["id"], "tytul": o["title"], "cena_zl": o["price"], "stan": r[1] if r else None,
                      "koszt_z_dostawa_zl": o.get("cost"), "zysk_wg_bota_zl": o.get("zysk"),
                      "vs_wartosc_proc": o.get("vs"), "opis": desc})
    task = ("Oceń każdą ofertę z listy (dział: " + str(offers[0].get("prof")) + "). Dla KAŻDEGO id zwróć decyzję TAK/NIE "
            "i powód (kilka słów). Odpowiedz jednym obiektem JSON (json): "
            + json.dumps(_example(TRIAGE_SCHEMA), ensure_ascii=False) + "\n\nLISTA:\n"
            + json.dumps(items, ensure_ascii=False, indent=0))
    s = settings()
    try:
        if s["provider"] == "deepseek":
            resp = _post_deepseek({"model": s["model"], "max_tokens": 16000, "response_format": {"type": "json_object"},
                                   "messages": [{"role": "system", "content": TRIAGE_SYSTEM},
                                                {"role": "user", "content": task}]}, timeout)
            text = ((resp.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            u = resp.get("usage") or {}
            usage = {"input_tokens": u.get("prompt_tokens", 0), "output_tokens": u.get("completion_tokens", 0)}
        else:
            resp = _post({"model": s["model"], "max_tokens": 16000, "fallbacks": "default", "system": TRIAGE_SYSTEM,
                          "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": TRIAGE_SCHEMA}},
                          "messages": [{"role": "user", "content": task}]}, timeout)
            text = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text")
            usage = resp.get("usage") or {}
    except (urllib.error.URLError, OSError) as e:
        raise RuntimeError(f"Brak połączenia z API: {e}") from e
    try:
        data = _fix_keys(json.loads(text), TRIAGE_SCHEMA)
    except ValueError as e:
        raise RuntimeError(f"Wstępna selekcja: niepoprawny JSON: {text[:200]}") from e
    model = resp.get("model") or s["model"]
    pin, pout = PRICES.get(model, PRICES.get(s["model"], PRICES["claude-opus-5-5"]))
    cost = (usage.get("input_tokens", 0) * pin + usage.get("output_tokens", 0) * pout) / 1e6
    got = {}
    rows = data.get("oceny") if isinstance(data, dict) else data
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict):
            continue
        try:
            got[int(r.get("id"))] = ("NIE" if str(r.get("decyzja", "")).upper().startswith("N") else "TAK",
                                     " ".join(str(r.get("powod") or "").split()[:12]))
        except (TypeError, ValueError):
            continue
    now = db.now_iso()
    out = {}
    for o in offers:
        dec = got.get(o["id"], ("TAK", "brak oceny – sprawdzić dokładnie"))
        out[o["id"]] = dec
        conn.execute("INSERT OR REPLACE INTO ai_triage (offer_id, created_at, price, decyzja, powod, model, koszt_usd) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?)", (o["id"], now, o["price"], dec[0], dec[1], model,
                                                      round(cost / len(offers), 6)))
    conn.commit()
    return out


# ---------------- kosztorys na żądanie (panel: zaznaczone komputery) ----------------
KOSZTORYS_SYSTEM = """Jesteś doświadczonym kupującym i odsprzedającym używane komputery na OLX w Polsce. Robisz
KOSZTORYS CZĘŚCI zestawów na podstawie samego TEKSTU ogłoszenia (bez zdjęć): ile każda UŻYWANA część jest warta,
gdyby sprzedać ją osobno na OLX. Nie oceniasz opłacalności – zysk liczy program.
Zasady:
- wypisuj tylko części, które NAPRAWDĘ wynikają z tytułu lub opisu. czesc = procesor / karta / RAM / dysk / reszta
  (reszta = płyta + zasilacz + obudowa jednym wpisem) / dodatki (monitor, klawiatura itp. – tylko gdy są w zestawie),
- model: dokładnie jak w ogłoszeniu (np. "i5-8500", "RTX 3060 12GB", "16 GB DDR4", "SSD 512 GB NVMe"); części
  bez modelu (np. "karta graficzna" bez nazwy) wyceniaj bardzo ostrożnie i wpisz model "nieznany",
- wartosc_zl: realna cena sprzedaży UŻYWANEJ części na OLX (nie sklepowa). wycena_czesci_bota to ceny z naszych
  danych z OLX – trzymaj się ich, gdy model się zgadza; gdy bot rozpoznał część źle, popraw model i cenę,
- pewnosc: wysoka = pełna specyfikacja w ogłoszeniu, srednia = brakuje drobiazgów, niska = ogólnikowy opis,
- uwagi: jedno krótkie zdanie (czego brakuje w opisie, o co dopytać sprzedawcę).
Piszesz po polsku. Odpowiedź dla KAŻDEGO id z listy."""

KOSZTORYS_SCHEMA = {
    "type": "object",
    "properties": {"komputery": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "integer"}, "kosztorys": PC_EXTRA["kosztorys"],
                       "pewnosc": {"type": "string", "enum": ["wysoka", "srednia", "niska"]},
                       "uwagi": {"type": "string"}},
        "required": ["id", "kosztorys", "pewnosc", "uwagi"], "additionalProperties": False}}},
    "required": ["komputery"], "additionalProperties": False,
}
KOSZTORYS_BATCH = 5            # komputerów w jednym zapytaniu (krótsza odpowiedź = szybciej, mniej pomyłek)
KOSZTORYS_WORKERS = 4          # zapytań równolegle
KOSZTORYS_MAX = 40             # najwięcej komputerów na jedno kliknięcie
KOSZTORYS_EST_USD = 0.0014     # szacunek na komputer (~550 tokenów we, ~1000 wy, deepseek-flash w szczycie)
KOSZTORYS_OPIS = 1500          # znaków opisu (90% ogłoszeń jest krótszych)


def _clean_parts(rows) -> list[dict]:
    out = []
    for r in rows or []:
        if isinstance(r, dict):
            try:
                out.append({"czesc": str(r.get("czesc") or "?"), "model": str(r.get("model") or "–"),
                            "wartosc_zl": int(float(r.get("wartosc_zl") or 0))})
            except (TypeError, ValueError):
                pass
    return out


def _kosztorys_items(conn: sqlite3.Connection, offer_ids: list[int]) -> tuple[list[dict], dict]:
    items, info = [], {}
    for oid in offer_ids:
        r = conn.execute("""SELECT o.title, o.description, o.price, o.condition, o.profile, f.extra,
                                   COALESCE(f.total_cost, o.price)
                            FROM offers o LEFT JOIN features f ON f.offer_id = o.id WHERE o.id = ?""", (oid,)).fetchone()
        if not r or r[4] != "komputery":
            continue
        ex = json.loads(r[5] or "{}") or {}
        bot = {k: ex[k] for k in ("cpu", "cpu_key", "gpu", "gpu_key", "ram_gb", "ddr", "dyski", "czesci") if ex.get(k)}
        items.append({"id": oid, "tytul": r[0], "cena_zl": r[2], "stan": r[3],
                      "opis": " ".join((r[1] or "").split())[:KOSZTORYS_OPIS], "wycena_czesci_bota": bot or None})
        info[oid] = {"price": r[2], "cost": r[6]}
    return items, info


def _kosztorys_call(items: list[dict], timeout: float) -> tuple[dict, str, dict]:
    """Jedno zapytanie o paczkę komputerów -> ({id: {kosztorys, pewnosc, uwagi}}, model, usage). Bez bazy (wątki)."""
    s = settings()
    task = ("Zrób kosztorys części dla KAŻDEGO komputera z listy. Odpowiedz jednym obiektem JSON (json) według wzoru: "
            + json.dumps(_example(KOSZTORYS_SCHEMA), ensure_ascii=False) + "\n\nLISTA:\n"
            + json.dumps(items, ensure_ascii=False, indent=0))
    usage = {"input_tokens": 0, "output_tokens": 0}
    data, model, bad = None, s["model"], ""
    for _ in range(2):                                       # pusty albo niepoprawny JSON -> jeszcze raz
        try:
            if s["provider"] == "deepseek":
                resp = _post_deepseek({"model": s["model"], "max_tokens": 16000, "response_format": {"type": "json_object"},
                                       "messages": [{"role": "system", "content": KOSZTORYS_SYSTEM},
                                                    {"role": "user", "content": task}]}, timeout)
                text = ((resp.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
                u = resp.get("usage") or {}
                usage["input_tokens"] += u.get("prompt_tokens", 0)
                usage["output_tokens"] += u.get("completion_tokens", 0)
            else:
                resp = _post({"model": s["model"], "max_tokens": 16000, "fallbacks": "default", "system": KOSZTORYS_SYSTEM,
                              "output_config": {"effort": "low", "format": {"type": "json_schema",
                                                                            "schema": KOSZTORYS_SCHEMA}},
                              "messages": [{"role": "user", "content": task}]}, timeout)
                text = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text")
                u = resp.get("usage") or {}
                usage["input_tokens"] += u.get("input_tokens", 0)
                usage["output_tokens"] += u.get("output_tokens", 0)
        except (urllib.error.URLError, OSError) as e:
            raise RuntimeError(f"Brak połączenia z API: {e}") from e
        model = resp.get("model") or model
        try:
            data = json.loads(text)
            break
        except ValueError:
            bad = text[:200]
    if data is None:
        raise RuntimeError(f"Kosztorys: niepoprawny JSON: {bad}")
    rows = data.get("komputery") if isinstance(data, dict) else data
    out = {}
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict):
            continue
        try:
            oid = int(r.get("id"))
        except (TypeError, ValueError):
            continue
        p = str(r.get("pewnosc") or "").strip().lower().replace("ś", "s")
        out[oid] = {"kosztorys": _clean_parts(r.get("kosztorys")), "pewnosc": p if p in ("wysoka", "srednia", "niska")
                    else None, "uwagi": " ".join(str(r.get("uwagi") or "").split())[:300]}
    return out, model, usage


def kosztorys(conn: sqlite3.Connection, offer_ids: list[int], timeout: float = 300) -> dict:
    """Kosztorys części (tylko tekst, bez zdjęć) dla wybranych komputerów – na żądanie z panelu. Paczki po
    KOSZTORYS_BATCH, do KOSZTORYS_WORKERS zapytań naraz, najwyżej KOSZTORYS_MAX ofert. Zapis do ai_kosztorys; zysk liczy
    kod (pc_kosztorys – te same progi co pełna analiza). Inne działy niż komputery są pomijane.
    -> {"wyniki": {id: {kosztorys, pewnosc, uwagi, _kosztorys}}, "koszt_usd", "bledy": [...], "pominiete": [...]}"""
    from concurrent.futures import ThreadPoolExecutor
    ok, msg = available()
    if not ok:
        raise RuntimeError(msg)
    ids = list(dict.fromkeys(int(i) for i in offer_ids))[:KOSZTORYS_MAX]
    items, info = _kosztorys_items(conn, ids)
    batches = [items[k:k + KOSZTORYS_BATCH] for k in range(0, len(items), KOSZTORYS_BATCH)]
    results, errors, total = {}, [], 0.0
    if batches:
        with ThreadPoolExecutor(max_workers=min(KOSZTORYS_WORKERS, len(batches))) as pool:
            futures = [(b, pool.submit(_kosztorys_call, b, timeout)) for b in batches]
            for b, fut in futures:                           # zapis do bazy tylko w tym wątku
                try:
                    got, model, usage = fut.result()
                except RuntimeError as e:
                    errors.append(str(e))
                    continue
                pin, pout = PRICES.get(model, PRICES.get(settings()["model"], PRICES["claude-opus-5-5"]))
                cost = (usage["input_tokens"] * pin + usage["output_tokens"] * pout) / 1e6
                total += cost
                done = [it["id"] for it in b if it["id"] in got]
                errors += [f"brak odpowiedzi dla oferty {it['id']}" for it in b if it["id"] not in got]
                now = db.now_iso()
                for oid in done:
                    d = got[oid]
                    conn.execute("INSERT OR REPLACE INTO ai_kosztorys (offer_id, created_at, price, data, model, koszt_usd) "
                                 "VALUES (?, ?, ?, ?, ?, ?)", (oid, now, info[oid]["price"],
                                                               json.dumps(d, ensure_ascii=False), model,
                                                               round(cost / len(done), 6)))
                    results[oid] = {**d, "_kosztorys": pc_kosztorys(d, info[oid]["cost"])}
        conn.commit()
    return {"wyniki": results, "koszt_usd": round(total, 4), "bledy": errors,
            "pominiete": [i for i in ids if i not in info]}


def last_kosztorys(conn: sqlite3.Connection, offer_id: int) -> dict | None:
    """Ostatni kosztorys na żądanie: {created_at, model, data, cost_usd, price} (rachunek zysku liczy panel od bieżącej
    ceny – pc_kosztorys)."""
    try:
        r = conn.execute("SELECT created_at, model, data, koszt_usd, price FROM ai_kosztorys WHERE offer_id = ? "
                         "ORDER BY created_at DESC LIMIT 1", (offer_id,)).fetchone()
    except sqlite3.OperationalError:                         # starsza baza bez tabeli
        return None
    if not r:
        return None
    return {"created_at": r[0], "model": r[1], "data": json.loads(r[2]), "cost_usd": r[3], "price": r[4]}


def analyze(conn: sqlite3.Connection, offer_id: int, timeout: float = 300) -> dict:
    """Run Claude on the offer, save and return {created_at, model, data, cost_usd}.
    Raises RuntimeError with a message that can be shown to the user."""
    ok, msg = available()
    if not ok:
        raise RuntimeError(msg)
    if settings()["provider"] == "deepseek":
        data, model, u, n_img = _analyze_deepseek(conn, offer_id, timeout)
        return _save(conn, offer_id, data, model, u, n_img)
    payload = build_request(conn, offer_id)
    try:
        resp = _post(payload, timeout)
    except ApiError as e:
        # Photo URL the API could not download -> send the photos as base64 instead.
        if e.status == 400 and "image" in e.message.lower():
            raw = json.loads(conn.execute("SELECT raw_json FROM offers WHERE id = ?", (offer_id,)).fetchone()[0])
            payload = build_request(conn, offer_id, images=_download_as_base64(photo_urls(raw)))
            resp = _post(payload, timeout)
        else:
            raise
    except (urllib.error.URLError, OSError) as e:
        raise RuntimeError(f"Brak połączenia z API Claude: {e}") from e

    if resp.get("stop_reason") == "refusal":
        cat = (resp.get("stop_details") or {}).get("category")
        raise RuntimeError(f"Claude odmówił analizy tej oferty (kategoria: {cat}).")
    if resp.get("stop_reason") == "max_tokens":
        raise RuntimeError("Odpowiedź została ucięta (max_tokens). Spróbuj ponownie.")
    text = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text")
    try:
        data = json.loads(text)
    except ValueError as e:
        raise RuntimeError(f"Claude zwrócił niepoprawny JSON: {text[:200]}") from e

    return _save(conn, offer_id, data, resp.get("model", payload["model"]), resp.get("usage") or {},
                 sum(1 for b in payload["messages"][0]["content"] if b["type"] == "image"))


def _pc_verdict(conn, offer_id: int, data: dict) -> dict:
    """Komputer: suma części z kosztorysu vs koszt z dostawą. Zysk poniżej progu -> nie KUPUJ (rachunek ma ostatnie słowo)."""
    r = conn.execute("SELECT o.profile, COALESCE(f.total_cost, o.price) FROM offers o LEFT JOIN features f "
                     "ON f.offer_id = o.id WHERE o.id = ?", (offer_id,)).fetchone()
    if not r or r[0] != "komputery":
        return data
    k = pc_kosztorys(data, r[1])
    if k is None:
        return data
    data["_kosztorys"] = k
    if data.get("werdykt") == "KUPUJ" and not k["ok"]:
        data["werdykt"] = "NEGOCJUJ" if k["zysk"] > 0 else "ODPUŚĆ"
        data["uzasadnienie"] = f"Kosztorys: zysk tylko {k['zysk']:+d} zł ({k['zysk_pct']:+.0f}%) – za mało."
        if data["werdykt"] == "NEGOCJUJ":                     # cena, przy której zysk spełnia progi
            pc = load_config().get("komputery") or {}
            need = max(pc.get("oplacalny_min_zl", 150), 0)
            fee = pc.get("koszt_sprzedazy_pct", 10) / 100
            data["proponowana_cena_zl"] = max(0, int(min(k["suma"] * (1 - fee) - need,
                                                         k["suma"] * (1 - fee) / (1 + pc.get("oplacalny_min_pct", 15) / 100))
                                                     - (k["koszt"] - (conn.execute("SELECT price FROM offers WHERE id = ?",
                                                                                    (offer_id,)).fetchone()[0] or 0))))
    return data


def _save(conn, offer_id: int, data: dict, model: str, u: dict, n_img: int) -> dict:
    data = _pc_verdict(conn, offer_id, data)
    pin, pout = PRICES.get(model, PRICES.get(settings()["model"], PRICES["claude-opus-5-5"]))
    cost = round((u.get("input_tokens", 0) * pin + u.get("output_tokens", 0) * pout) / 1e6, 4)
    price = conn.execute("SELECT price FROM offers WHERE id = ?", (offer_id,)).fetchone()
    data["_meta"] = {"zdjec": n_img, "input_tokens": u.get("input_tokens"), "output_tokens": u.get("output_tokens"),
                     "koszt_usd": cost, "cena": price[0] if price else None}    # werdykt dotyczy tej ceny
    created = db.now_iso()
    try:
        conn.execute("INSERT INTO llm_analyses (offer_id, created_at, model, text) VALUES (?, ?, ?, ?)",
                     (offer_id, created, model, json.dumps(data, ensure_ascii=False)))
        conn.commit()
    except sqlite3.Error:
        pass                                   # baza tylko do odczytu (np. wersja www) – wynik i tak wraca
    return {"created_at": created, "model": model, "data": data, "cost_usd": cost}


def last_analysis(conn: sqlite3.Connection, offer_id: int) -> dict | None:
    r = conn.execute("SELECT created_at, model, text FROM llm_analyses WHERE offer_id = ? "
                     "ORDER BY created_at DESC LIMIT 1", (offer_id,)).fetchone()
    if not r:
        return None
    try:
        data = json.loads(r[2])
    except ValueError:
        data = {"uzasadnienie": r[2]}         # starsze zapisy w czystym tekście
    return {"created_at": r[0], "model": r[1], "data": data, "cost_usd": (data.get("_meta") or {}).get("koszt_usd")}


def ping(timeout: float = 60) -> str:
    """Najtańsze możliwe zapytanie: czy klucz działa i API odpowiada (ułamek grosza)."""
    s = settings()
    if s["provider"] == "deepseek":
        resp = _post_deepseek({"model": s["model"], "max_tokens": 300,      # model najpierw rozumuje
                               "messages": [{"role": "user", "content": "Odpowiedz jednym słowem: ok"}]}, timeout)
        text = ((resp.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    else:
        resp = _post({"model": s["model"], "max_tokens": 16, "output_config": {"effort": "low"},
                      "messages": [{"role": "user", "content": "Odpowiedz jednym słowem: ok"}]}, timeout)
        text = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text")
    return f"model {resp.get('model', s['model'])}, odpowiedź: {text.strip()[:40]!r}"


def main(argv=None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] == "--test":
        ok, msg = available()
        print(("OK: " if ok else "BŁĄD: ") + msg)
        if ok:
            try:
                print("OK: API odpowiada –", ping())
            except (RuntimeError, OSError, urllib.error.URLError) as e:
                print("BŁĄD:", e)
        return
    conn = db.connect()
    try:
        res = analyze(conn, int(argv[0]))
    except (RuntimeError, ValueError) as e:
        print("BŁĄD:", e)
        return
    print(f"[{res['model']}] koszt ~${res['cost_usd']}")
    print(json.dumps(res["data"], ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
