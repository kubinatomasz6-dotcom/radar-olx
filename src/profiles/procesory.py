"""Profile "procesory": is the offer a CPU, and which one.

kind: procesor (target) / akcesorium / sprzet / zestaw / kupie / inne
Features: model ("Intel i5-12400F", "AMD Ryzen 5 5600X", "Intel Xeon E5-2680 v4"), socket, box/tray.
model_key = model -> market price per model.
"""
import re

from .wspolne import is_wanted

INTEL_CORE = r"\b(?:core\s?)?i([3579])\s?-?\s?(\d{3,5})(?!\s?[gtm]b\b)\s?([a-z]{0,3})\b"   # "i5 512GB" to nie i5-512
INTEL_ULTRA = r"\bcore\s?ultra\s?([3579])\s?-?\s?(\d{3})([a-z]{0,2})\b|\bultra\s?([3579])\s?-?\s?(\d{3})([a-z]{0,2})\b"
XEON = r"\bxeon\s?((?:e[3579]|w)\s?-?\s?\d{4}[a-z]?\s?v?\d?|e\d{4}|x\d{4}|w-?\d{4,5}[a-z]?|(?:gold|silver|platinum|bronze)\s?\d{4}[a-z]?)"
INTEL_OTHER = r"\b(pentium|celeron)\s?(gold\s?)?([gjn]?\d{3,4}[a-z]?)\b|\bcore\s?2\s?(duo|quad)\s?([eqtx]\d{4})\b"
RYZEN = r"\bryzen\s?([3579])\s?(?:pro\s?)?(\d{4}[a-z0-9]{0,4})\b"
AMD_OTHER = r"\bthreadripper\s?(?:pro\s?)?(\d{4}[a-z]{0,2})\b|\b(athlon|phenom)\s?(ii\s?)?(x\d\s?)?(\d{3,4}[a-z]{0,2})\b|\bfx\s?-?\s?(\d{4})\b|\bepyc\s?(\d{4}[a-z]?)\b"
CPU = "|".join((INTEL_CORE, INTEL_ULTRA, XEON, INTEL_OTHER, RYZEN, AMD_OTHER, r"\bprocesor", r"\bcpu\b"))

ACCESSORY = (r"ch[lł]odzen|cooler|wentylator|radiator|pasta termo|termopad|podstawk|ramka|backplate|delid|"
             r"pud[eł][lł]?k|opakowani|uchwyt|aio\b|wodne")
SYSTEM = r"komputer|\bpc\b|zestaw komputer|laptop|notebook|stacja robocza|workstation|serwer|mini ?pc|optiplex|thinkcentre"
BUNDLE = r"p[lł]yt[aęy] g[lł][oó]wn|\bmobo\b|\bram\b|ddr[2-5]|karta graficzna|\brtx\b|\bgtx\b|\brx\s?\d"
DAMAGED = r"uszkodz|na cz[eę][sś]ci|nie dzia[lł]|niesprawn|krzyw|wygi[eę]t|brak (n[oó]zek|pin)|dawc|spalon"
MANY = r"\b([2-9]|\d{2})\s*(x|szt\.?|sztuk)\b|\bprocesory\b"


def _first(p, t):
    m = re.search(p, t)
    return m.start() if m else 10**6


def socket_for(brand: str, model: str) -> str | None:
    m = re.match(r"i[3579]-(\d{4,5})", model)
    if brand == "Intel" and m:
        n = m.group(1)
        gen = int(n[:2]) if len(n) == 5 else int(n[0])
        return {2: "LGA1155", 3: "LGA1155", 4: "LGA1150", 5: "LGA1150", 6: "LGA1151", 7: "LGA1151", 8: "LGA1151",
                9: "LGA1151", 10: "LGA1200", 11: "LGA1200", 12: "LGA1700", 13: "LGA1700", 14: "LGA1700"}.get(gen)
    if brand == "Intel" and model.startswith("Core Ultra"):
        return "LGA1851"
    m = re.match(r"Ryzen [3579] (\d)(\d{3})", model)
    if m:
        series = int(m.group(1))
        apu_mobile = re.search(r"\d{4}(u|h|hs|hx)\b", model.lower())
        if apu_mobile:
            return None
        return "AM4" if series <= 5 else "AM5" if series >= 7 else None
    return None


def parse_cpu(text: str) -> dict:
    """Brand + normalized model from free text."""
    t = " " + (text or "").lower() + " "
    m = re.search(INTEL_ULTRA, t)
    if m:
        tier, num, suf = (m.group(1), m.group(2), m.group(3)) if m.group(1) else (m.group(4), m.group(5), m.group(6))
        return {"brand": "Intel", "model": f"Core Ultra {tier} {num}{(suf or '').upper()}"}
    m = re.search(INTEL_CORE, t)
    if m:
        suf = (m.group(3) or "").upper()
        # "i5 8GB", "i5 12400 GTX 1650" – to nie sufiks modelu; dozwolone tylko prawdziwe sufiksy Intela
        if not re.fullmatch(r"(K|KF|KS|F|T|TE|S|X|XE|H|HK|HQ|HX|HF|U|Y|M|MQ|QM|P|E|G|R|C|B)?", suf):
            suf = ""
        return {"brand": "Intel", "model": f"i{m.group(1)}-{m.group(2)}{suf}"}
    m = re.search(XEON, t)
    if m:
        x = re.sub(r"\s+", " ", m.group(1)).upper().replace(" -", "-").replace("- ", "-").strip()
        x = re.sub(r"\s?V(\d)$", r" v\1", x)            # "E5-2680V4" -> "E5-2680 v4"
        x = re.sub(r"^(E\d) ?(\d{4})", r"\1-\2", x)        # "E5 2680" -> "E5-2680"
        x = re.sub(r"\b(GOLD|SILVER|PLATINUM|BRONZE)\b", lambda g: g.group(1).capitalize(), x)
        return {"brand": "Intel", "model": "Xeon " + x}
    m = re.search(RYZEN, t) or re.search(r"\br([3579])\s?-?\s?([1-9]\d{3}(?:x3d|xt|x|g|ge|f)?)\b", t)   # "R5 3600"
    if m:
        return {"brand": "AMD", "model": f"Ryzen {m.group(1)} {m.group(2).upper()}"}
    m = re.search(AMD_OTHER, t)
    if m:
        if m.group(1):
            return {"brand": "AMD", "model": f"Threadripper {m.group(1).upper()}"}
        if m.group(2):
            return {"brand": "AMD", "model": f"{m.group(2).capitalize()} {(m.group(5) or '').upper()}".strip()}
        if m.group(6):
            return {"brand": "AMD", "model": f"FX-{m.group(6)}"}
        return {"brand": "AMD", "model": f"EPYC {m.group(7).upper()}"}
    m = re.search(INTEL_OTHER, t)
    if m:
        if m.group(1):
            return {"brand": "Intel", "model": f"{m.group(1).capitalize()} {m.group(3).upper()}"}
        return {"brand": "Intel", "model": f"Core 2 {m.group(4).capitalize()} {m.group(5).upper()}"}
    if re.search(r"\bintel\b", t):
        return {"brand": "Intel", "model": None}
    if re.search(r"\bamd\b", t):
        return {"brand": "AMD", "model": None}
    return {"brand": None, "model": None}


def classify(title: str, description: str = "", category_id: int | None = None,
             disk_param: str | None = None, condition: str | None = None) -> dict:
    t = " " + (title or "").lower() + " "
    flags = []

    def out(kind, reason):
        return {"kind": kind, "is_target": int(kind == "procesor"), "reason": reason, "flags": flags}

    if is_wanted(title):
        return out("kupie", "ogłoszenie kupna, nie sprzedaży")
    p_cpu = _first(CPU, t)
    p_acc, p_sys, p_bun = (_first(x, t) for x in (ACCESSORY, SYSTEM, BUNDLE))
    NONE = 10**6
    if p_cpu == NONE:
        if p_acc < NONE:
            return out("akcesorium", "akcesorium (chłodzenie, pasta, ramka...), brak modelu procesora")
        if p_sys < NONE:
            return out("sprzet", "komputer, nie sam procesor")
        if p_bun < NONE:
            return out("zestaw", "inny podzespół")
        return out("inne", "brak modelu procesora w tytule")
    first = min(p_acc, p_sys, p_bun)
    if first < p_cpu:
        if first == p_acc:
            return out("akcesorium", "tytuł zaczyna się od akcesorium (chłodzenie, ramka...)")
        if first == p_sys:
            return out("sprzet", "tytuł zaczyna się od komputera")
        return out("zestaw", "tytuł zaczyna się od innego podzespołu (płyta, RAM, karta...)")
    if p_bun < NONE:
        flags.append("zestaw_z_plyta" if re.search(r"p[lł]yt", t) else "z_dodatkami")
    elif p_acc < NONE:
        flags.append("z_dodatkami")
    if re.search(DAMAGED, t) or (condition or "").lower().startswith("uszkodz"):
        flags.append("uszkodzony")
    if re.search(MANY, t):
        flags.append("kilka_sztuk")
    if re.search(r"\bes\b|\bqs\b|engineering sample|pr[oó]bka in[zż]", t):
        flags.append("probka_inzynieryjna")
    if not parse_cpu(title)["model"]:
        flags.append("brak_modelu")
    return out("procesor", "procesor z tytułu")


def extract(title: str, description: str, kind: str, flags: list[str]) -> dict:
    c = parse_cpu(title)
    if not c["model"]:
        cd = parse_cpu((description or "")[:300])
        if cd["model"]:
            c = cd
    t = (title or "").lower() + " " + (description or "").lower()[:300]
    pack = "box" if re.search(r"\bbox\b|boxed|w pude", t) else "tray" if re.search(r"\btray\b|bez pude|luz", t) else None
    socket = socket_for(c["brand"], c["model"]) if c["model"] else None
    key = f"{c['brand']} {c['model']}" if c["model"] else None
    # z płytą/innymi częściami cena nie dotyczy samego procesora -> nie do mediany rynku
    fl = ["cena_za_komplet"] if "zestaw_z_plyta" in flags else []
    return {
        "is_ssd": None, "capacity_gb": None, "disk_type": socket, "brand": c["brand"], "model": c["model"],
        "health_pct": None, "hours": None, "tbw": None, "temperature_c": None, "part_number": None, "photos_own": None,
        "model_key": key, "extra": {"socket": socket, "opakowanie": pack}, "flags": fl,
    }
