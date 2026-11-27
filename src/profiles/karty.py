"""Profile "karty_graficzne": is the offer a graphics card, and which one.

kind: karta (target) / akcesorium / sprzet / zestaw / kupie / inne
Features: chip (e.g. "RTX 3060 Ti"), VRAM, chip vendor (NVIDIA/AMD/Intel), card maker (ASUS, MSI...).
model_key = chip + VRAM ("RTX 3060 12GB") -> market price per model (src/extract.py).
"""
import re

from .wspolne import is_wanted

# Układ graficzny: RTX 4070 Ti Super, GTX 1660 Super, RX 6700 XT, RX 7900 XTX, Arc A770, GT 1030, HD 7870...
NV = r"\b(rtx|gtx)\s?-?\s?(\d{3,4})\s?(ti\s?super|tis|ti|super|s(?=\b))?\b|\bgt\s?-?(\d{3,4})\b"   # "4070S" = Super
AMD = r"\brx\s?-?\s?(\d{3,4})\s?(xtx|xt|gre)?\b|\b(r[579]\s?\d{3})x?\b|\bhd\s?(\d{4})\b|\bvega\s?(56|64)\b|\bradeon\s?vii\b"
INTEL = r"\barc\s?([ab]\d{3})\b"
PRO = r"\bquadro\b|\btesla\b|\btitan\b|\brtx\s?a\d{3,4}\b|\bfirepro\b|\bradeon pro\b|\bnvs\s?\d{3}\b"
# Numer bez przedrostka ("Gigabyte 1660 Super", "Karta 5060ti") – tylko znane serie, żeby nie łapać cen itp.
NV_BARE = (r"\b(?:geforce\s?|nvidia\s?)?(1030|1050|1060|1070|1080|1630|1650|1660|20[6-8]0|30[5-9]0|40[6-9]0|50[5-9]0)"
           r"\s?(ti\s?super|ti|super)?\b(?!\s?(?:zł|zl|pln|mhz|w\b))")
AMD_OLD = r"\bradeon\s?(x\d{3,4}|[789]\d{3})\s?(pro|xt|se|gt)?\b"
NV_OLD = r"\bn(\d{3})gtx\b|\bgeforce\s?([4-9]\d{2})\s?(ti)?\b|\bgts\s?-?(\d{3})\b|\b(?:geforce\s?)?(?:fx\s?)?([5-9]\d{3})\s?(gtx|gts|gt|gs|le|ultra)\b"
RETRO = (r"\b(riva\s?tnt\s?2?|tnt\s?2|voodoo\s?\d?|rage\s?(?:pro|128|iic|xl)?|geforce\s?[2-4]\s?(?:mx|ti)?\s?\d{0,4}|"
         r"geforce\s?fx\s?\d{4}|geforce\s?256|matrox\s?\w+|s3\s?(?:trio|virge|savage)\w*)")
GPU = "|".join((NV, AMD, INTEL, PRO, NV_BARE, NV_OLD, AMD_OLD, RETRO, r"\bkart[aąyę] grafi", r"\bgrafika\b", r"\bgpu\b",
                r"\bradeon\b", r"\bgeforce\b"))

ACCESSORY = (r"\briser|\bkab(el|le|li)|przew[oó]d|przej[sś]ci[oó]wk|adapter|backplate|wspornik|podp[oó]rk|uchwyt|"
             r"anti.?sag|wentylator|ch[lł]odzen|radiator|cooler|blok wodny|waterblock|termopad|pasta|pud[eł][lł]?k|"
             r"\bbox\b(?! ?\d)|opakowani|mostek|\bsli\b|nvlink|obudowa egpu|egpu|stacja dokuj|rama do koparki|rama koparki")
SYSTEM = r"komputer(?!a\b)(?!ow)|(?<!retro )(?<!do )\bpc\b(?!-a)|zestaw komputer|laptop|notebook|stacja robocza|workstation|serwer|\bkoparka\b|rig\b"
BUNDLE = r"p[lł]yt[aęy] g[lł][oó]wn|procesor|\bi[3579][- ]?\d{3,5}|ryzen|(?<!gb )(?<!gb)\bram\b|pami[eę][cć] ram|\bdimm\b|zasilacz"
OTHER = r"monitor|telewizor|konsol|playstation|xbox|telefon|\bgra\b"
DAMAGED = r"uszkodz|na cz[eę][sś]ci|artefakt|nie dzia[lł]|brak obrazu|do naprawy|niesprawn|dawc|spalon|bez obrazu"
# "3 szt.", "2x RTX 3070" = kilka kart; "Ventus 2X", "Dual 3X" to nazwy modeli (liczba wentylatorów)
MANY = r"\b([2-9]|\d{2})\s*(szt\.?|sztuk)\b|\b([2-9]|\d{2})\s?x\s?(rtx|gtx|rx|radeon|geforce|kart)|\bkarty graficzne\b"
MAKERS = [  # producent karty
    (r"\basus\b|\brog\b|\btuf\b|\bstrix\b|\bdual\b(?=.*asus)", "ASUS"), (r"\bmsi\b|ventus|gaming x|suprim", "MSI"),
    (r"gigabyte|aorus|windforce|eagle", "Gigabyte"), (r"zotac", "Zotac"), (r"palit", "Palit"), (r"gainward", "Gainward"),
    (r"sapphire|nitro\+?|pulse", "Sapphire"), (r"powercolor|red devil|hellhound|red dragon", "PowerColor"),
    (r"\bxfx\b", "XFX"), (r"asrock", "ASRock"), (r"inno3d|ichill", "Inno3D"), (r"\bevga\b", "EVGA"), (r"\bpny\b", "PNY"),
    (r"kfa2|galax", "KFA2/Galax"), (r"colorful", "Colorful"), (r"manli", "Manli"), (r"biostar", "Biostar"),
    (r"founders|\bfe\b", "NVIDIA FE"), (r"\bdell\b", "Dell"), (r"\bhp\b", "HP"), (r"lenovo", "Lenovo"), (r"sparkle", "Sparkle"),
]
VRAM_OK = {1, 2, 3, 4, 5, 6, 8, 10, 11, 12, 16, 20, 24, 32, 48}


def _first(p, t):
    m = re.search(p, t)
    return m.start() if m else 10**6


def norm(text: str) -> str:
    t = " " + (text or "").lower() + " "
    return re.sub(r"\s+", " ", re.sub(r"\bge\s+force\b|\bgf\s?(?=\d)", "geforce ", t))


# Chipy produkowane (prawie) tylko z jedną ilością VRAM: brak "GB" w tytule nie tworzy osobnego modelu.
ONE_VRAM = {
    "GTX 1050 Ti": 4, "GTX 1650 Super": 4, "GTX 1660": 6, "GTX 1660 Super": 6, "GTX 1660 Ti": 6, "GTX 1070": 8,
    "GTX 1070 Ti": 8, "GTX 1080": 8, "GTX 1080 Ti": 11, "GTX 970": 4, "GTX 980": 4, "GTX 980 Ti": 6,
    "RTX 2060 Super": 8, "RTX 2070": 8, "RTX 2070 Super": 8, "RTX 2080": 8, "RTX 2080 Super": 8, "RTX 2080 Ti": 11,
    "RTX 3060 Ti": 8, "RTX 3070": 8, "RTX 3070 Ti": 8, "RTX 3080 Ti": 12, "RTX 3090": 24, "RTX 3090 Ti": 24,
    "RTX 4060": 8, "RTX 4070": 12, "RTX 4070 Super": 12, "RTX 4070 Ti": 12, "RTX 4070 Ti Super": 16, "RTX 4080": 16,
    "RTX 4080 Super": 16, "RTX 4090": 24, "RTX 5070": 12, "RTX 5070 Ti": 16, "RTX 5080": 16, "RTX 5090": 32,
    "RX 5700": 8, "RX 5700 XT": 8, "RX 6600": 8, "RX 6600 XT": 8, "RX 6650 XT": 8, "RX 6700 XT": 12, "RX 6750 XT": 12,
    "RX 6800": 16, "RX 6800 XT": 16, "RX 6900 XT": 16, "RX 6950 XT": 16, "RX 7600": 8, "RX 7700 XT": 12,
    "RX 7800 XT": 16, "RX 7900 GRE": 16, "RX 7900 XT": 20, "RX 7900 XTX": 24, "RX 9070": 16, "RX 9070 XT": 16,
    "Vega 56": 8, "Vega 64": 8,
}


# ---- tylko modele, które ISTNIEJĄ (06.11, użytkownik: "usuń modele, które nie istnieją") ----
# Numery kart konsumenckich wg przedrostka; spoza listy = literówka/błąd odczytu -> brak modelu (nie zgadujemy).
NV_REAL = {
    "RTX": {2050, 2060, 2070, 2080, 3050, 3060, 3070, 3080, 3090, 4060, 4070, 4080, 4090, 5050, 5060, 5070, 5080, 5090},
    "GTX": {1630, 1650, 1660, 1050, 1060, 1070, 1080, 950, 960, 970, 980, 745, 750, 760, 770, 780, 650, 660, 670, 680,
            690, 550, 555, 560, 570, 580, 590, 460, 465, 470, 480, 260, 275, 280, 285, 295},
    "GT": {1030, 1010, 710, 720, 730, 740, 610, 620, 630, 640, 520, 530, 545, 420, 430, 440, 310, 320, 330, 340,
           210, 220, 240},
}
RX_REAL = {9060, 9070, 7600, 7700, 7800, 7900, 6400, 6500, 6600, 6650, 6700, 6750, 6800, 6900, 6950, 5300, 5500, 5600,
           5700, 460, 470, 480, 540, 550, 560, 570, 580, 590, 640}
# Ilości pamięci, w jakich dany układ był produkowany (inna = błąd w ogłoszeniu -> pamięć nieznana, bez zgadywania)
VRAM_REAL = {
    "RTX 5090": {32}, "RTX 5080": {16}, "RTX 5070 Ti": {16}, "RTX 5070": {12}, "RTX 5060 Ti": {8, 16}, "RTX 5060": {8},
    "RTX 5050": {8}, "RTX 4090": {24}, "RTX 4080 Super": {16}, "RTX 4080": {16}, "RTX 4070 Ti Super": {16},
    "RTX 4070 Ti": {12}, "RTX 4070 Super": {12}, "RTX 4070": {12}, "RTX 4060 Ti": {8, 16}, "RTX 4060": {8},
    "RTX 3090 Ti": {24}, "RTX 3090": {24}, "RTX 3080 Ti": {12}, "RTX 3080": {10, 12}, "RTX 3070 Ti": {8},
    "RTX 3070": {8}, "RTX 3060 Ti": {8}, "RTX 3060": {8, 12}, "RTX 3050": {4, 6, 8}, "RTX 2080 Ti": {11},
    "RTX 2080 Super": {8}, "RTX 2080": {8}, "RTX 2070 Super": {8}, "RTX 2070": {8}, "RTX 2060 Super": {8},
    "RTX 2060": {6, 12}, "GTX 1660 Ti": {6}, "GTX 1660 Super": {6}, "GTX 1660": {6}, "GTX 1650 Super": {4},
    "GTX 1650": {4}, "GTX 1630": {4}, "GTX 1080 Ti": {11}, "GTX 1080": {8}, "GTX 1070 Ti": {8}, "GTX 1070": {8},
    "GTX 1060": {3, 5, 6}, "GTX 1050 Ti": {4}, "GTX 1050": {2, 3}, "GT 1030": {2, 4}, "GTX 980 Ti": {6},
    "GTX 980": {4}, "GTX 970": {4}, "GTX 960": {2, 4}, "GTX 950": {2, 4},
    "RX 9070 XT": {16}, "RX 9070": {16}, "RX 9060 XT": {8, 16}, "RX 7900 XTX": {24}, "RX 7900 XT": {20},
    "RX 7900 GRE": {16}, "RX 7800 XT": {16}, "RX 7700 XT": {12}, "RX 7600 XT": {16}, "RX 7600": {8},
    "RX 6950 XT": {16}, "RX 6900 XT": {16}, "RX 6800 XT": {16}, "RX 6800": {16}, "RX 6750 XT": {12},
    "RX 6700 XT": {12}, "RX 6700": {10}, "RX 6650 XT": {8}, "RX 6600 XT": {8}, "RX 6600": {8}, "RX 6500 XT": {4, 8},
    "RX 6400": {4}, "RX 5700 XT": {8}, "RX 5700": {8}, "RX 5600 XT": {6}, "RX 5500 XT": {4, 8}, "RX 590": {8},
    "RX 580": {2, 4, 8}, "RX 570": {4, 8}, "RX 480": {4, 8}, "RX 470": {4, 8}, "RX 560": {2, 4}, "RX 550": {2, 4},
    "RX 460": {2, 4},
}


def real_gpu(chip: str | None, vram: int | None) -> tuple[str | None, int | None, bool]:
    """(układ, pamięć, pamięć_błędna) – tylko istniejące: "RTX 1050 Ti" -> "GTX 1050 Ti" (zły przedrostek),
    "GT 9500" -> "GeForce 9500 GT" (stara nazwa), nieistniejący numer ("GTX 5500", "RTX 5700") -> None,
    pamięć, której układ nie miał ("RTX 5060 16GB") -> None (bez zgadywania, czy to wersja Ti)."""
    if not chip:
        return chip, vram, False
    m = re.fullmatch(r"(RTX|GTX|GTS|GT) (\d{3,4})(.*)", chip)
    if m:
        pre, n, rest = m.group(1), int(m.group(2)), m.group(3)
        if pre == "RTX" and n in NV_REAL["GTX"]:
            pre = "GTX"                                    # "rtx 1050 ti" w ogłoszeniu
        elif pre == "GTX" and n in NV_REAL["RTX"] and n >= 2000:
            pre = "RTX"                                    # "gtx 3060"
        if pre in ("GT", "GTS") and 5000 <= n <= 9999:
            return f"GeForce {n} {pre}", vram, False       # "GT 9500" = GeForce 9500 GT
        if pre != "GTS" and n not in NV_REAL.get(pre, set()):
            return None, None, False                       # taki model nie istnieje
        chip = f"{pre} {n}{rest}"
    m = re.fullmatch(r"RX (\d{3,4})(.*)", chip)
    if m and int(m.group(1)) not in RX_REAL:
        return None, None, False
    if vram is not None and chip in VRAM_REAL and vram not in VRAM_REAL[chip]:
        return chip, None, True
    return chip, vram, False


def _pro_chip(t: str):
    """Karty do stacji roboczych: Quadro K620 / P2000 / RTX 4000, RTX A2000, NVS 310, Tesla, FirePro, Radeon Pro."""
    m = re.search(r"\bquadro\s?(rtx\s?\d{4}|fx\s?\d{3,4}|[kmpt]\s?\d{3,4}|\d{3,4})?", t)
    if m:
        return ("Quadro " + re.sub(r"\s+", " ", m.group(1).upper()).replace("RTX", "RTX ").replace("  ", " ")
                if m.group(1) else "Quadro"), "NVIDIA"
    m = re.search(r"\brtx\s?a(\d{3,4})\b", t)
    if m:
        return f"RTX A{m.group(1)}", "NVIDIA"
    m = re.search(r"\bnvs\s?(\d{3})\b", t)
    if m:
        return f"NVS {m.group(1)}", "NVIDIA"
    m = re.search(r"\btesla\s?([kmpvat]\d{1,3})?", t)
    if m:
        return ("Tesla " + m.group(1).upper()) if m.group(1) else "Tesla", "NVIDIA"
    m = re.search(r"\b(firepro|radeon pro)\s?([a-z]{0,2}\d{3,4})?", t)
    if m:
        name = "FirePro" if m.group(1) == "firepro" else "Radeon Pro"
        return (f"{name} {m.group(2).upper()}" if m.group(2) else name), "AMD"
    return None


def _other_chip(t: str):
    """Numer bez przedrostka (1660 Super -> GTX 1660 Super) i starsze/retro karty."""
    m = re.search(NV_BARE, t)
    if m:
        n = int(m.group(1))
        pre = "GT" if n == 1030 else "GTX" if n < 2000 else "RTX"
        suf = {"ti super": " Ti Super", "tisuper": " Ti Super", "ti": " Ti", "super": " Super"}.get(
            re.sub(r"\s+", " ", m.group(2) or "").strip(), "")
        return f"{pre} {n}{suf}", "NVIDIA"
    m = re.search(NV_OLD, t)
    if m:
        if m.group(1):                                        # MSI "N560GTX"
            return f"GTX {m.group(1)}", "NVIDIA"
        m = re.search(NV_OLD.split("|", 1)[1], t)
    if m:
        if m.group(1):
            return f"GTX {m.group(1)}" + (" Ti" if m.group(2) else ""), "NVIDIA"
        if m.group(3):
            return f"GTS {m.group(3)}", "NVIDIA"
        return f"GeForce {m.group(4)} {m.group(5).upper()}", "NVIDIA"
    m = re.search(AMD_OLD, t)
    if m:
        return f"Radeon {m.group(1).upper()}" + (f" {m.group(2).upper()}" if m.group(2) else ""), "ATI/AMD"
    m = re.search(RETRO, t)
    if m:
        name = re.sub(r"\s+", " ", m.group(1)).strip()
        vendor = "3dfx" if "voodoo" in name else "ATI" if "rage" in name else "Matrox" if "matrox" in name \
            else "S3" if name.startswith("s3") else "NVIDIA"
        return "retro: " + name.title().replace("Tnt", "TNT").replace("Mx", "MX").replace("Fx", "FX"), vendor
    if re.search(r"quadro|tesla|titan", t):
        return None, "NVIDIA"
    return None, None


def parse_gpu(text: str, near_only: bool = False) -> dict:
    """Chip name, vendor and VRAM from free text ("Asus RTX 3060 Ti 8GB" -> RTX 3060 Ti, NVIDIA, 8).
    near_only: VRAM only when written right after the chip (in a PC title "RTX 3060 16GB RAM" the 16GB is RAM)."""
    t = norm(text)
    chip, vendor, chip_end = None, None, None
    pro = _pro_chip(t)
    m = None if pro else re.search(NV, t)
    m_any = re.search("|".join((PRO, NV, AMD, INTEL, NV_BARE, NV_OLD)), t)
    if m_any:
        chip_end = m_any.end()
    if pro:
        chip, vendor = pro
    elif m:
        if m.group(1):
            suf = {"ti super": " Ti Super", "tisuper": " Ti Super", "tis": " Ti Super", "ti": " Ti", "super": " Super",
                   "s": " Super"}.get(
                (m.group(3) or "").replace("  ", " ").strip(), "")
            chip, vendor = f"{m.group(1).upper()} {m.group(2)}{suf}", "NVIDIA"
        else:
            chip, vendor = f"GT {m.group(4)}", "NVIDIA"
    if not chip and not pro:
        m = re.search(AMD, t)
        if m:
            vendor = "AMD"
            if m.group(1):
                chip = f"RX {m.group(1)}" + (f" {m.group(2).upper()}" if m.group(2) else "")
            elif m.group(3):
                chip = re.sub(r"(r\d)\s?", r"\1 ", m.group(3)).upper()
            elif m.group(4):
                chip = f"HD {m.group(4)}"
            elif m.group(5):
                chip = f"Vega {m.group(5)}"
            else:
                chip = "Radeon VII"
    if not chip:
        m = re.search(INTEL, t)
        if m:
            chip, vendor = f"Arc {m.group(1).upper()}", "Intel"
    if not chip:
        chip, vendor = _other_chip(t)
    vram = None
    near = re.search(r"^\s?(?:ti\s?|super\s?|xt\s?|oc\s?|[-,/]\s?)*(\d{1,2})\s?(gb|g)\b(?!\s?(ram|ddr\d?\b))",
                     t[chip_end:chip_end + 18]) if chip_end else None
    # Ponad 16 GB VRAM mają tylko nieliczne karty – "RX 6700 XT 32GB" to 32 GB RAM komputera, nie karty.
    big_ok = re.search(r"\b(3090|4090|5090|7900|titan|quadro|tesla|rtx\s?a\d{4}|radeon pro|w\d{4})\b", t)
    if near and int(near.group(1)) in VRAM_OK and (int(near.group(1)) <= 16 or big_ok):
        vram = int(near.group(1))
    elif not near_only:
        for m in re.finditer(r"\b(\d{1,2})\s?(gb|g)\b", t):
            if re.match(r"\s?(ram|ddr)", t[m.end():m.end() + 8]):
                continue                               # "16GB RAM" to pamięć komputera, nie karty
            v = int(m.group(1))
            if v in VRAM_OK and (v <= 16 or big_ok):
                vram = v
                break
    chip, vram, vram_bad = real_gpu(chip, vram)                # tylko istniejące modele i ilości pamięci
    return {"chip": chip, "vendor": vendor if chip else None, "vram_gb": vram, "vram_bad": vram_bad}


def classify(title: str, description: str = "", category_id: int | None = None,
             disk_param: str | None = None, condition: str | None = None) -> dict:
    t = " " + (title or "").lower() + " "
    flags = []

    def out(kind, reason):
        return {"kind": kind, "is_target": int(kind == "karta"), "reason": reason, "flags": flags}

    if is_wanted(title):
        return out("kupie", "ogłoszenie kupna, nie sprzedaży")
    p_gpu = _first(GPU, t)
    p_acc, p_sys, p_bun, p_oth = (_first(x, t) for x in (ACCESSORY, SYSTEM, BUNDLE, OTHER))
    NONE = 10**6
    first = min(p_acc, p_sys, p_bun, p_oth)
    if p_gpu == NONE:
        if p_acc < NONE:
            return out("akcesorium", "akcesorium do karty, brak modelu karty w tytule")
        if p_sys < NONE:
            return out("sprzet", "komputer/koparka, nie sama karta")
        if p_bun < NONE:
            return out("zestaw", "inny podzespół")
        return out("inne", "brak modelu karty graficznej w tytule")
    if first < p_gpu:
        if first == p_acc:
            return out("akcesorium", "tytuł zaczyna się od akcesorium (riser, kabel, chłodzenie, pudełko...)")
        if first == p_sys:
            return out("sprzet", "tytuł zaczyna się od komputera/koparki")
        if first == p_bun:
            return out("zestaw", "tytuł zaczyna się od innego podzespołu (płyta, procesor, RAM...)")
        return out("inne", "tytuł zaczyna się od czegoś, co nie jest kartą")
    if min(p_acc, p_bun, p_sys) < NONE:
        flags.append("z_dodatkami")
    if re.search(DAMAGED, t) or (condition or "").lower().startswith("uszkodz"):
        flags.append("uszkodzony")
    if re.search(MANY, t):
        flags.append("kilka_sztuk")
    if not parse_gpu(title)["chip"]:
        flags.append("brak_modelu")
    return out("karta", "karta graficzna z tytułu")


def extract(title: str, description: str, kind: str, flags: list[str]) -> dict:
    g = parse_gpu(title)
    if g["vram_gb"] is None:                        # VRAM często tylko w opisie
        gd = parse_gpu((description or "")[:400])
        if gd["chip"] in (None, g["chip"]):
            g["vram_gb"] = gd["vram_gb"]
    if not g["chip"]:
        gd = parse_gpu((description or "")[:300])
        if gd["chip"]:
            g.update({k: v for k, v in gd.items() if v})
    vram_default = False
    if g["vram_gb"] is None and g["chip"] in ONE_VRAM and not g.get("vram_bad"):   # błędna pamięć: nie dopowiadamy
        g["vram_gb"], vram_default = ONE_VRAM[g["chip"]], True
    t = " " + (title or "").lower() + " "
    maker = next((n for rx, n in MAKERS if re.search(rx, t)), None)
    key = None
    if g["chip"]:
        key = g["chip"] + (f" {g['vram_gb']}GB" if g["vram_gb"] else "")
    return {
        "is_ssd": None, "capacity_gb": g["vram_gb"], "disk_type": g["vendor"], "brand": maker, "model": g["chip"],
        "health_pct": None, "hours": None, "tbw": None, "temperature_c": None, "part_number": None, "photos_own": None,
        "model_key": key, "extra": {"vram_gb": g["vram_gb"], "producent_ukladu": g["vendor"], "vram_domyslny": vram_default}, "flags": [],
    }
