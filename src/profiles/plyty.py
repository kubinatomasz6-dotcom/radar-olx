"""Profile "plyty_glowne": is the offer a motherboard, and which one (OLX kategoria 2188 „Płyty główne”).

kind: plyta (target) / zestaw (płyta + procesor [+ RAM] – też cel, wyceniany z części) / plyta_laptop / akcesorium /
      sprzet / kupie / inne
Features: chipset ("B450", "Z690"), socket ("AM4", "LGA1700"), producent, seria (ROG/TUF/PRIME/Tomahawk...), format
(ATX / mATX / ITX / E-ATX), DDR, Wi-Fi; w zestawie: procesor (cpu_key), RAM (GB).
model_key = "B450 (AM4)" -> cena rynkowa chipsetu; dokładniejsze poziomy (model, format) liczy wycena.
"""
import re

from .procesory import parse_cpu
from .wspolne import is_wanted

# chipset -> gniazdo (Intel po chipsecie, AMD po chipsecie)
CHIPSETY = {
    # Intel LGA775 / 1156 / 1366
    **{c: "LGA775" for c in ("G31", "G33", "G41", "G43", "G45", "P31", "P35", "P43", "P45", "X38", "X48", "Q35", "Q45")},
    **{c: "LGA1156" for c in ("H55", "H57", "P55", "Q57")}, "X58": "LGA1366",
    # LGA1155 / 2011 / 1150 / 2011-3
    **{c: "LGA1155" for c in ("H61", "H67", "P67", "Z68", "B65", "Q65", "Q67", "B75", "H77", "Z75", "Z77", "Q75", "Q77")},
    "X79": "LGA2011",
    **{c: "LGA1150" for c in ("H81", "B85", "Q85", "Q87", "H87", "Z87", "H97", "Z97")}, "X99": "LGA2011-3",
    # LGA1151 (6.–9. gen.), LGA2066
    **{c: "LGA1151" for c in ("H110", "B150", "Q150", "H170", "Q170", "Z170", "B250", "Q250", "H270", "Q270", "Z270",
                              "H310", "B360", "B365", "H370", "Q370", "Z370", "Z390", "C236", "C246", "C232", "C242")},
    "X299": "LGA2066",
    # LGA1200 / 1700 / 1851
    **{c: "LGA1200" for c in ("H410", "B460", "H470", "Q470", "Z490", "W480", "H510", "B560", "H570", "Q570", "Z590", "W580")},
    **{c: "LGA1700" for c in ("H610", "B660", "H670", "Q670", "Z690", "W680", "B760", "H770", "Z790")},
    **{c: "LGA1851" for c in ("H810", "B860", "Z890", "W880", "Q870")},
    # AMD
    **{c: "AM4" for c in ("A320", "A300", "B350", "X370", "B450", "X470", "A520", "B550", "X570", "X300")},
    **{c: "AM5" for c in ("A620", "B650", "B650E", "X670", "X670E", "B840", "B850", "X870", "X870E")},
    **{c: "AM3+" for c in ("970", "990X", "990FX", "760G", "780G", "880G", "890GX", "890FX")},
    **{c: "FM2+" for c in ("A58", "A68H", "A78", "A88X")}, "A55": "FM2", "A75": "FM1", "A85X": "FM2",
    "X399": "TR4", "TRX40": "sTRX4", "TRX50": "sTR5", "WRX80": "sWRX8", "WRX90": "sTR5",
}
_CH_RE = "|".join(sorted((re.escape(c.lower()) for c in CHIPSETY if not c.isdigit()), key=len, reverse=True))
# "B450M", "B450-A", "Z690-P", "A320M-K", "X570S"; cyfrowe AMD (970, 990FX) tylko z „AMD”/„AM3” obok
CHIPSET = rf"\b({_CH_RE})(?:[a-z]{{0,2}}|-[a-z0-9]{{1,4}})?\b"
CHIPSET_AMD_NUM = r"\b(970|990fx|990x)\b"
SOCKET = (r"\b(?:lga|socket|s)\s?-?(775|1150|1151|1155|1156|1200|1366|1700|1851|2011(?:-3| ?v3)?|2066)\b"
          r"|\b(am[2345]\+?|fm2\+?|fm1|tr4|strx4|str5|swrx8)\b")
BRANDS = [(r"\basus\b|\brog\b|\btuf\b|\bprime\b|\bstrix\b", "ASUS"), (r"\bmsi\b|tomahawk|mortar|\bmag\b|\bmpg\b|\bmeg\b", "MSI"),
          (r"gigabyte|aorus|\bga-", "Gigabyte"), (r"asrock|as rock|phantom gaming|steel legend|taichi", "ASRock"),
          (r"biostar", "Biostar"), (r"\bevga\b", "EVGA"), (r"\bnzxt\b", "NZXT"), (r"supermicro", "Supermicro"),
          (r"\bdell\b|optiplex", "Dell"), (r"\bhp\b|hewlett|elitedesk|prodesk", "HP"), (r"lenovo|thinkcentre", "Lenovo"),
          (r"fujitsu|esprimo", "Fujitsu")]
SERIES = [(r"rog maximus|maximus", "ROG Maximus"), (r"rog crosshair|crosshair", "ROG Crosshair"), (r"rog strix|\bstrix\b", "ROG Strix"),
          (r"\btuf\b", "TUF"), (r"\bprime\b", "PRIME"), (r"\bproart\b", "ProArt"), (r"\bmeg\b", "MEG"), (r"\bmpg\b", "MPG"),
          (r"tomahawk", "Tomahawk"), (r"mortar", "Mortar"), (r"gaming plus", "Gaming Plus"), (r"\bpro[- ]?vdh|pro[- ]?vd\b|\bpro[- ]?p\b", "PRO"),
          (r"aorus master", "AORUS Master"), (r"aorus elite", "AORUS Elite"), (r"aorus pro", "AORUS Pro"), (r"\baorus\b", "AORUS"),
          (r"\bds3h\b", "DS3H"), (r"\bud\b", "UD"), (r"steel legend", "Steel Legend"), (r"phantom gaming", "Phantom Gaming"),
          (r"taichi", "Taichi"), (r"\bpro4\b", "Pro4"), (r"\bhdv\b", "HDV")]
LAPTOP = r"do laptop|laptopow|notebook|z laptopa|macbook|thinkpad|latitude|\bideapad|\bpavilion\b|\baspire\b|\bvostro\b"
SYSTEM = r"\bkomputer|\bpc\b(?! ?-?\d)|zestaw komputer|stacja robocza|workstation|mini ?pc"
ACCESSORY = (r"\b(?:i/?o )?shield|za[sś]lepk|maskownic|\bśled[zź]|\bsled[zź]|bateri|cmos\b|radiator|ch[lł]odzen|wentylator|"
             r"backplate|\bkabel|\btasm|\bpanel (?:przedni|i/?o)|riser|adapter|przej[sś]ci[oó]wk|\bm\.2 (?:radiator|[sś]rub)|[sś]rub")
BOARD = r"p[lł]yt[aęy]? ?g[lł][oó]wn|\bmobo\b|motherboard|mainboard|\bp[lł]yt[aęy]\b"
RAM_IN = r"\b\d{1,3}\s?gb\b|\bram\b|ddr[2-5]\s?\d{1,3}\s?gb"
CPU_IN = r"\bi[3579][- ]?\d{3,5}|\bryzen|\bxeon|\bpentium|\bceleron|\bathlon|\bfx-?\d{4}|\bprocesor|\bcpu\b|\bcore ?2|\bphenom"
GPU_IN = r"karta graficzna|\brtx\s?\d|\bgtx\s?\d|\brx\s?\d{3,4}"
DAMAGED = (r"uszkodz|na cz[eę][sś]ci|nie dzia[lł]|niesprawn|nie startuje|nie odpala|brak obrazu|dawc|spalon|zgi[eę]t\w* pin|"
           r"krzyw\w* pin|wygi[eę]t\w* pin|brak (?:pin|n[oó][zż]ek)|uszk\.|\bbios do wgrania|uceglon|ceg[lł]a")
MANY = r"\b([2-9]|\d{2})\s*(x|szt\.?|sztuk)\b|\bp[lł]yty g[lł][oó]wne\b"


def _first(p, t):
    m = re.search(p, t)
    return m.start() if m else 10**6


def parse_board(text: str) -> dict:
    """Chipset, gniazdo, producent, seria, format, DDR, Wi-Fi z dowolnego tekstu."""
    t = " " + (text or "").lower().replace("–", "-") + " "
    chip = None
    m = re.search(CHIPSET, t)
    if m:
        chip = m.group(1).upper()
        if chip in ("B650", "X670", "X870") and re.search(rf"\b{chip.lower()}e\b", t):
            chip += "E"
    else:
        m = re.search(CHIPSET_AMD_NUM, t)
        if m and re.search(r"\bamd\b|\bam3", t):
            chip = m.group(1).upper()
    socket = CHIPSETY.get(chip) if chip else None
    if not socket:
        m = re.search(SOCKET, t)
        if m:
            socket = ("LGA" + m.group(1).replace(" ", "").replace("v3", "-3")) if m.group(1) else m.group(2).upper().replace("STR", "sTR").replace("SWRX", "sWRX")
    brand = next((b for p, b in BRANDS if re.search(p, t)), None)
    series = next((s for p, s in SERIES if re.search(p, t)), None)
    fmt = None
    if re.search(r"e-?atx\b|extended atx", t):
        fmt = "E-ATX"
    elif re.search(r"mini[- ]?itx|\bitx\b|\bm-?itx\b", t) or bool(chip and re.search(rf"\b{re.escape(chip.lower())}-?i\b", t)):
        fmt = "ITX"
    elif re.search(r"micro[- ]?atx|\bm-?atx\b|\bμatx\b|\bmatx\b|\buatx\b", t) or (chip and re.search(rf"\b{re.escape(chip.lower())}m\b", t)):
        fmt = "mATX"
    elif re.search(r"\batx\b", t):
        fmt = "ATX"
    ddr = None
    m = re.search(r"\bddr\s?([2-5])\b", t)
    if m:
        ddr = "DDR" + m.group(1)
    elif socket == "AM5" or socket == "LGA1851":
        ddr = "DDR5"
    elif socket in ("AM4", "LGA1151", "LGA1200", "LGA2066", "LGA2011-3"):
        ddr = "DDR4"
    elif socket in ("LGA1155", "LGA1150", "AM3+", "FM2+", "FM2", "LGA1156", "LGA1366", "LGA2011"):
        ddr = "DDR3"
    wifi = bool(re.search(r"wi-?fi|\bwifi\b|\bac\b|\bax\b|wireless", t))
    return {"chipset": chip, "socket": socket, "brand": brand, "series": series, "format": fmt, "ddr": ddr, "wifi": wifi}


def classify(title: str, description: str = "", category_id: int | None = None,
             disk_param: str | None = None, condition: str | None = None) -> dict:
    t = " " + (title or "").lower() + " "
    flags = []

    def out(kind, reason):
        return {"kind": kind, "is_target": int(kind in ("plyta", "zestaw")), "reason": reason, "flags": flags}

    if is_wanted(title):
        return out("kupie", "ogłoszenie kupna, nie sprzedaży")
    b = parse_board(title)
    p_board = min(_first(BOARD, t), _first(CHIPSET, t) if b["chipset"] else 10**6)
    p_lap, p_sys, p_acc = _first(LAPTOP, t), _first(SYSTEM, t), _first(ACCESSORY, t)
    p_cpu, p_ram, p_gpu = _first(CPU_IN, t), _first(RAM_IN, t), _first(GPU_IN, t)
    NONE = 10**6
    if p_lap < NONE:
        return out("plyta_laptop", "płyta do laptopa (osobny rynek, wycena po modelu laptopa)")
    if p_board == NONE:
        if p_acc < NONE:
            return out("akcesorium", "akcesorium do płyty (zaślepka, bateria, radiator...)")
        if p_sys < NONE:
            return out("sprzet", "komputer, nie sama płyta")
        if p_cpu < NONE or p_gpu < NONE:
            return out("inne", "inny podzespół, bez płyty w tytule")
        if b["socket"]:
            p_board = 0                                   # „Gigabyte LGA1151 ATX” w kategorii płyt
        else:
            return out("inne", "brak płyty / chipsetu w tytule")
    if p_acc < p_board:
        return out("akcesorium", "tytuł zaczyna się od akcesorium (zaślepka, radiator...)")
    if p_sys < p_board:
        return out("sprzet", "tytuł zaczyna się od komputera")
    if p_gpu < NONE:
        flags.append("z_karta")
    if re.search(DAMAGED, t) or (condition or "").lower().startswith("uszkodz"):
        flags.append("uszkodzony")
    if re.search(MANY, t):
        flags.append("kilka_sztuk")
    if not b["chipset"]:
        flags.append("brak_modelu")
    if p_cpu < NONE and parse_cpu(title)["model"] or (p_cpu < NONE and p_ram < NONE):
        flags.append("z_procesorem")
        if p_ram < NONE:
            flags.append("z_ram")
        return out("zestaw", "płyta z procesorem" + (" i RAM" if p_ram < NONE else "") + " (cena za komplet)")
    if p_ram < NONE and re.search(r"\+|\bz\s|\bi\s|\bwraz|\bram\b", t):
        flags.append("z_ram")
    return out("plyta", "płyta główna z tytułu")


def extract(title: str, description: str, kind: str, flags: list[str]) -> dict:
    b = parse_board(title)
    if not b["chipset"]:
        bd = parse_board((description or "")[:400])
        if bd["chipset"]:
            b = {**bd, **{k: v for k, v in b.items() if v and k not in ("chipset", "socket")}}
    else:
        bd = parse_board((description or "")[:400])
        for k in ("brand", "format", "series"):
            b[k] = b[k] or bd[k]
        if not re.search(r"\bddr\s?[2-5]", (title or "").lower()) and bd["ddr"] and b["socket"] in ("LGA1700", None):
            b["ddr"] = bd["ddr"]                        # LGA1700: DDR4 albo DDR5 – z opisu
    if b["socket"] == "LGA1700" and not re.search(r"\bddr\s?[45]", ((title or "") + " " + (description or "")[:400]).lower()):
        b["ddr"] = None                                  # nie zgadujemy (B660/Z690 bywają DDR4 i DDR5)
    key = f"{b['chipset']} ({b['socket']})" if b["chipset"] and b["socket"] else b["chipset"]
    ex = {k: v for k, v in b.items() if v not in (None, False)}
    fl = []
    if kind == "zestaw":
        c = parse_cpu(title)
        if c["model"]:
            ex["cpu_key"] = f"{c['brand']} {c['model']}"
        m = re.search(r"\b(\d{1,3})\s?gb\b", (title or "").lower())
        if m and int(m.group(1)) in (2, 4, 6, 8, 12, 16, 24, 32, 48, 64, 128):
            ex["ram_gb"] = int(m.group(1))
        fl.append("cena_za_komplet")                     # z procesorem/RAM cena nie dotyczy samej płyty
    elif "z_ram" in flags or "z_karta" in flags:
        fl.append("cena_za_komplet")
    return {
        "is_ssd": None, "capacity_gb": None, "disk_type": b["socket"], "brand": b["brand"], "model": b["chipset"],
        "health_pct": None, "hours": None, "tbw": None, "temperature_c": None, "part_number": None, "photos_own": None,
        "model_key": key, "extra": ex, "flags": fl,
    }
