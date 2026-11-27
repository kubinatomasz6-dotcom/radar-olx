"""Profile "ram": is the offer RAM memory, and what exactly.

kind: ram (target) / akcesorium / sprzet / zestaw / kupie / inne
Features: DDR type, DIMM/SO-DIMM, total GB, modules (2x8), speed (MHz), ECC/server, brand.
model_key = "DDR4 DIMM 16GB (2x8) 3000-3200" -> market price per configuration.
"""
import re

from .wspolne import is_wanted

RAM = r"\bddr\s?[2-5]l?\b|\bram\b|so-?dimm|\bdimm|\budimm|\brdimm|\blrdimm|pami[eę][cćć]|\bkvr\d|fury|vengeance|trident|ripjaws|ballistix"
ACCESSORY = r"radiator|ch[lł]odzen|wentylator|tester|adapter|przej[sś]ci[oó]wk|slot|pud[eł][lł]?k"
SYSTEM = r"komputer|\bpc\b|laptop|notebook|serwer(?!ow)|stacja robocza|workstation|macbook|mini ?pc|optiplex"
BUNDLE = r"p[lł]yt[aęy] g[lł][oó]wn|procesor|\bi[3579][- ]?\d{3,5}|ryzen|karta graficzna|\brtx\b|\bgtx\b"
OTHER = r"karta pami[eę]ci|micro ?sd|\bsd\b|pendrive|dysk|ssd|telefon|smartfon|aparat"
DAMAGED = r"uszkodz|na cz[eę][sś]ci|nie dzia[lł]|niesprawn|b[lł][eę]d(y|ami) w memtest|bsod|dawc"
BRANDS = [(r"kingston|hyperx|fury|\bkvr", "Kingston"), (r"corsair|vengeance|dominator", "Corsair"),
          (r"g\.?\s?skill|trident|ripjaws|flare", "G.Skill"), (r"crucial|ballistix", "Crucial"), (r"samsung", "Samsung"),
          (r"hynix", "SK hynix"), (r"micron", "Micron"), (r"goodram|irdm", "Goodram"), (r"adata|\bxpg\b", "ADATA"),
          (r"patriot|viper", "Patriot"), (r"team\s?group|t-?force|t-?create", "Team Group"), (r"lexar", "Lexar"),
          (r"thermaltake", "Thermaltake"), (r"\bpny\b", "PNY"), (r"silicon power", "Silicon Power")]
SPEED_BUCKETS = {"DDR3": [(1333, "≤1333"), (1600, "1600"), (99999, "1866+")],
                 "DDR4": [(2666, "≤2666"), (3200, "2933-3200"), (99999, "3600+")],
                 "DDR5": [(5200, "≤5200"), (6000, "5600-6000"), (99999, "6400+")]}


def _first(p, t):
    m = re.search(p, t)
    return m.start() if m else 10**6


def parse_ram(text: str) -> dict:
    t = " " + (text or "").lower().replace("×", "x") + " "
    ddr = None
    m = re.search(r"\bddr\s?([2-5])(l)?\b|\bddr([2-5])-\d{3,4}|\bpc([2-5])-?\d{4,5}", t)
    if m:
        ddr = "DDR" + (m.group(1) or m.group(3) or m.group(4)) + ("L" if m.group(2) else "")
    elif re.search(r"\bddr\b", t):
        ddr = "DDR"
    form = "SO-DIMM" if re.search(r"so-?dimm|sodimm|laptop|notebook|do lapt", t) else "DIMM"
    server = bool(re.search(r"\becc\b|\breg\b|registered|rdimm|lrdimm|serwer", t))
    # moduły: "2x8gb", "2 x 8 gb", "16gb (2x8gb)", "4x16"
    n, each = 1, None
    m = re.search(r"\b([1-8])\s?x\s?(\d{1,3})\s?(gb|g)?\b", t)
    if m and int(m.group(2)) in (1, 2, 4, 8, 16, 24, 32, 48, 64, 128):
        n, each = int(m.group(1)), int(m.group(2))
    caps = [int(x) for x in re.findall(r"\b(\d{1,3})\s?gb\b", t) if int(x) in (1, 2, 4, 8, 12, 16, 24, 32, 48, 64, 96, 128, 192, 256)]
    total = n * each if each else (max(caps) if caps else None)
    speed = None
    m = re.search(r"\b(\d{3,4})\s?(mhz|mt/s)\b|\bddr[2-5]-(\d{3,4})\b|\b(\d{4})\s?cl\d", t)
    if m:
        speed = int(m.group(1) or m.group(3) or m.group(4))
    return {"ddr": ddr, "form": form, "server": server, "modules": n, "module_gb": each or (total if n == 1 else None),
            "total_gb": total, "speed": speed}


def classify(title: str, description: str = "", category_id: int | None = None,
             disk_param: str | None = None, condition: str | None = None) -> dict:
    t = " " + (title or "").lower() + " "
    flags = []

    def out(kind, reason):
        return {"kind": kind, "is_target": int(kind == "ram"), "reason": reason, "flags": flags}

    if is_wanted(title):
        return out("kupie", "ogłoszenie kupna, nie sprzedaży")
    p_ram = _first(RAM, t)
    p_acc, p_sys, p_bun, p_oth = (_first(x, t) for x in (ACCESSORY, SYSTEM, BUNDLE, OTHER))
    NONE = 10**6
    if p_ram == NONE:
        # samo "8GB" w kategorii RAM to zwykle kość pamięci
        if re.search(r"\b\d{1,3}\s?gb\b", t) and min(p_acc, p_sys, p_bun, p_oth) == NONE:
            p_ram = 0
        elif p_sys < NONE:
            return out("sprzet", "komputer/laptop, nie sama pamięć")
        elif p_bun < NONE:
            return out("zestaw", "inny podzespół")
        elif p_acc < NONE:
            return out("akcesorium", "akcesorium, nie pamięć")
        else:
            return out("inne", "brak oznaczenia pamięci RAM w tytule")
    first = min(p_acc, p_sys, p_bun, p_oth)
    if first < p_ram:
        if first == p_sys:
            return out("sprzet", "tytuł zaczyna się od komputera/laptopa")
        if first == p_bun:
            return out("zestaw", "tytuł zaczyna się od innego podzespołu (płyta, procesor...)")
        if first == p_acc:
            return out("akcesorium", "tytuł zaczyna się od akcesorium")
        return out("inne", "tytuł zaczyna się od czegoś, co nie jest RAM (karta SD, dysk...)")
    if p_bun < NONE:                       # "+ procesor/płyta" – w cenie jest coś więcej niż pamięć
        flags.append("z_dodatkami")         # ("do laptopa" to tylko informacja o zgodności)
    if re.search(DAMAGED, t) or (condition or "").lower().startswith("uszkodz"):
        flags.append("uszkodzony")
    r = parse_ram(title)
    if not r["total_gb"]:
        flags.append("brak_pojemnosci")
    if r["server"]:
        flags.append("serwerowa_ecc")
    return out("ram", "pamięć RAM z tytułu")


def speed_bucket(ddr: str | None, speed: int | None) -> str | None:
    if not ddr or not speed or ddr not in SPEED_BUCKETS:
        return None
    return next(lab for lim, lab in SPEED_BUCKETS[ddr] if speed <= lim)


def extract(title: str, description: str, kind: str, flags: list[str]) -> dict:
    r = parse_ram(title)
    d = parse_ram((description or "")[:400])
    for k in ("ddr", "speed"):
        if not r[k] and d[k]:
            r[k] = d[k]
    if not r["total_gb"] and d["total_gb"]:
        r.update({k: d[k] for k in ("modules", "module_gb", "total_gb")})
    t = (title or "").lower()
    brand = next((n for rx, n in BRANDS if re.search(rx, t)), None)
    key = None
    if r["ddr"] and r["total_gb"]:
        mods = f" ({r['modules']}x{r['module_gb']})" if r["modules"] > 1 and r["module_gb"] else ""
        b = speed_bucket(r["ddr"], r["speed"])
        key = f"{r['ddr']} {r['form']}{' ECC' if r['server'] else ''} {r['total_gb']}GB{mods}" + (f" {b}" if b else "")
    per_gb = None
    return {
        "is_ssd": None, "capacity_gb": r["total_gb"], "disk_type": r["ddr"], "brand": brand,
        "model": f"{r['ddr'] or 'RAM'} {r['form']}" + (f" {r['speed']} MHz" if r["speed"] else ""),
        "health_pct": None, "hours": None, "tbw": None, "temperature_c": None, "part_number": None, "photos_own": None,
        "model_key": key, "flags": [],
        "extra": {"typ": r["ddr"], "format": r["form"], "moduly": r["modules"], "modul_gb": r["module_gb"],
                  "mhz": r["speed"], "ecc": r["server"], "zl_za_gb": per_gb},
    }
