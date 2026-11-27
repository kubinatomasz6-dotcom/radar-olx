"""Where an offer is and whether it can be shipped.

Used to push down offers that are pickup-only ("tylko odbiór osobisty", "nie wysyłam") AND far from
my city (config.yaml -> preferencje: miasto, wspolrzedne, daleko_km). OLX gives every ad approximate
coordinates in raw_json["map"] (lat/lon of the town or district).
"""
import math
import re

from .score import load_config

# "tylko odbiór osobisty", "wyłącznie odbiór", "odbiór tylko osobisty", "nie wysyłam", "bez wysyłki"...
# NIE łapie: "odbiór osobisty lub wysyłka", "nie wysyłam za pobraniem" / "za granicę" (to inne zastrzeżenia).
_NOT_COD = r"(?!\s+(?:za\s+pobraniem|pobraniem|na\s+pobranie|za\s*granic|zagranic|kurierem\s+za\s+pobraniem))"
PICKUP_ONLY = re.compile(r"\b(?:" +           # \b: "wcześnie wysyłamy" to nie "nie wysyłamy"
    r"(?:tylko|wy[lł][aą]cznie|jedynie)\s+(?:i\s+wy[lł][aą]cznie\s+)?(?:osobisty\s+)?odbi[oó]r"
    r"(?!\s+osobisty\s+(?:lub|albo|b[aą]d[zź]|i)\b)(?!\s+(?:lub|albo|b[aą]d[zź])\b)"
    r"|odbi[oó]r\s+(?:tylko|wy[lł][aą]cznie)\s+osobist"
    r"|nie\s+wysy[lł]am\b" + _NOT_COD + r"|nie\s+wysy[lł]amy\b" + _NOT_COD +
    r"|bez\s+(?:mo[zż]liwo[sś]ci\s+)?wysy[lł]ki|brak\s+(?:mo[zż]liwo[sś]ci\s+)?wysy[lł]ki"
    r"|tylko\s+osobi[sś]cie|wysy[lł]ki\s+nie\s+ma|nie\s+prowadz[eę]\s+wysy[lł]|wysy[lł]ka\s+nie\s+wchodzi"
    r")"
)

WARSZAWA = (52.2297, 21.0122)


def settings() -> dict:
    pref = {}
    try:
        pref = load_config().get("preferencje") or {}
    except Exception:          # noqa: BLE001
        pass
    lat, lon = pref.get("wspolrzedne") or WARSZAWA
    return {"miasto": (pref.get("miasto") or "Warszawa").strip(), "home": (float(lat), float(lon)),
            "daleko_km": float(pref.get("daleko_km", 40))}


def pickup_only(title: str | None, description: str | None) -> bool:
    """The seller says the item is pickup-only (no shipping at all)."""
    return bool(PICKUP_ONLY.search(((title or "") + " " + (description or "")).lower()))


def distance_km(lat, lon, home=WARSZAWA) -> float | None:
    """Great-circle distance in km (None without coordinates)."""
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    if math.isnan(lat) or math.isnan(lon):
        return None
    p1, p2 = math.radians(home[0]), math.radians(lat)
    dphi, dl = p2 - p1, math.radians(lon - home[1])
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(6371 * 2 * math.asin(math.sqrt(a)), 0)


def far_pickup(pickup: bool, km: float | None, city: str | None, cfg: dict, text: str | None = None) -> bool:
    """Lowest priority: pickup-only and far from home (or unknown place outside my city).
    Not when the text mentions my city ("odbiór osobisty: Łódź / Warszawa" – można odebrać u mnie)."""
    if not pickup:
        return False
    stem = cfg["miasto"].lower()[:-1] if len(cfg["miasto"]) > 5 else cfg["miasto"].lower()
    if text and stem in text.lower():
        return False
    if km is not None:
        return km > cfg["daleko_km"]
    return (city or "").strip().lower() != cfg["miasto"].lower()
