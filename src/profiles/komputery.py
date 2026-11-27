"""Profile "komputery" (desktop PCs): is the offer a whole computer, and what is inside.

kind: komputer (target) / czesci / akcesorium / laptop / aio / kupie / inne
Features: CPU, GPU (dedicated or not), RAM GB, storage, type (gamingowy/biurowy), brand line (OptiPlex...).
model_key = CPU + GPU ("i5-12400F + RTX 3060 12GB") -> market price per configuration.
In extract.market_pass the PC also gets 'wartość części' = median CPU price + median GPU price from the
procesory/karty_graficzne profiles.
"""
import re

from .karty import parse_gpu, ONE_VRAM
from .procesory import parse_cpu
from .wspolne import is_wanted

PC = (r"komputer|\bpc\b|zestaw|stacja robocza|workstation|desktop|mini ?pc|\bsff\b|\busff\b|tower|optiplex|thinkcentre|"
      r"prodesk|elitedesk|vostro|precision|imac|mac mini|mac studio|\bnuc\b|gamingow|do gier|serwer")
PARTS = r"^\W*(karta graficzna|procesor|p[lł]yta g[lł][oó]wna|pami[eę][cć]|ram\b|zasilacz|obudowa|ch[lł]odzenie|dysk|wentylator)"
ACCESSORY = r"^\W*(monitor|klawiatur|mysz|g[lł]o[sś]nik|s[lł]uchawk|kabel|pad\b|kierownic|biurko|fotel|podk[lł]adk|kamerk|mikrofon)"
LAPTOP = r"laptop|notebook|macbook|ultrabook|chromebook"
# Laptop bez słowa "laptop" w tytule (05.11, np. "MSI Vector 16 HX • i9-14900HX • RTX 4080"):
# MOCNE sygnały (rodzina laptopów, przekątna ekranu, "RTX 4080 Laptop") wystarczą same;
# SŁABY (sam mobilny procesor HX/H/HQ/U...) tylko bez słów typu komputer / mini / Cubi / NUC (mini PC z procesorem U/H).
LAPTOP_HINT = (r"thinkpad|latitude|elitebook|probook|zbook|vivobook(?!\s?aio)|zenbook|ideapad(?!\s?aio)|travelmate|"
               r"\byoga\s\d|\baspire\s[357]\b|\bswift\s\d|inspiron\s1[3-7]\b|\bxps\s1[3-7]\b|"
               r"\bmsi\s(vector|katana|raider|stealth|titan|pulse|sword|cyborg|thin|modern|prestige|bravo|alpha|"
               r"crosshair|creator|summit)\b|\brog\s(strix\s)?(g1[3-8]|scar)|zephyrus|\brog\sflow|"
               r"\btuf\s(gaming\s)?[af]1[4-7]\b|\bnitro\s5\b|\bnitro\sv\b|predator\shelios|legion\s(5|7|pro|slim)\b|"
               r"\bomen\s1[5-7]\b|rtx\s?\d{4}\s?(ti\s)?(laptop|mobile|max-?q)|\b1[3-8][.,]\d\s?(\"|”|''|cal)")
LAPTOP_CPU = r"\bi[3579][\s-]\d{4,5}(hx|hk|hq|hs|h|u|y|g[1-7])\b|ryzen\s\d\s(pro\s)?\d{4}(hs|hx|h|u)\b"
MINI_PC = r"komputer|\bpc\b|desktop|tower|\bsff\b|\busff\b|mini|cubi|minisforum|\bnuc\b|beelink|tiny|micro"
AIO = r"all[\s-]?in[\s-]?one|\baio\b|\bimac\b"
# "AIO" w komputerze do gier to zwykle chłodzenie wodne ("AIO 240 mm", "Akwarium Aio ARGB") – to nie All-in-One
AIO_COOLING = (r"aio\s?\d{3}|aio\W{1,3}\d{3}\s?mm|(ch[lł]odz|wodn|akwarium|argb|liquid)[^|/]{0,25}\baio|"
               r"\baio[^|/]{0,12}(ch[lł]odz|wodn|argb)")
# zestaw części / obudowa pod procesor – nie cały komputer ("Zestaw: Intel i7-10700K + 32GB RAM", "pod procesory i7")
NO_CPU = r"pod\s(procesor|cpu)|bez\s(procesora|cpu)|barebone"
PARTS_SET = r"zestaw\W+(intel|amd|procesor|p[lł]yt|i[3579]\b|i[3579]-|ryzen|core\b)"
DAMAGED = r"uszkodz|na cz[eę][sś]ci|nie dzia[lł]|niesprawn|nie uruchamia|nie startuje|do naprawy|dawc|spalon"
LINES = [(r"optiplex", "Dell OptiPlex"), (r"vostro", "Dell Vostro"), (r"precision", "Dell Precision"),
         (r"thinkcentre", "Lenovo ThinkCentre"), (r"thinkstation", "Lenovo ThinkStation"), (r"legion", "Lenovo Legion"),
         (r"prodesk", "HP ProDesk"), (r"elitedesk", "HP EliteDesk"), (r"\bomen\b", "HP Omen"), (r"\bimac\b", "Apple iMac"),
         (r"mac ?mini", "Apple Mac mini"), (r"\bnuc\b", "Intel NUC"), (r"fujitsu|esprimo", "Fujitsu"), (r"\bmsi\b", "MSI"),
         (r"\basus\b|\brog\b", "ASUS"), (r"\bacer\b|predator", "Acer"), (r"\bdell\b", "Dell"), (r"\bhp\b", "HP"),
         (r"lenovo", "Lenovo")]


RAM_OK = {2, 4, 6, 8, 12, 16, 20, 24, 32, 40, 48, 64, 96, 128, 192, 256, 384, 512}
SSD_MAX_GB, HDD_MAX_GB = 8000, 24000      # większe pojedyncze dyski w używanym PC = literówka ("512TB")


def _bare_gpu_ok(t: str, chip: str) -> bool:
    """Karta zapisana samym numerem ("1660 Super") – w komputerach tylko gdy kontekst mówi, że to karta.
    "Dell OptiPlex 5090", "HP 3090 SFF", "o mocy 5090" to modele obudów / porównania, nie RTX."""
    num = re.search(r"\d{3,4}", chip).group(0)
    if re.search(rf"\b(rtx|gtx|gt)\s?-?\s?{num}", t):
        return True                                            # był przedrostek – zwykła karta
    for m in re.finditer(rf"\b{num}\b", t):
        before, after = t[max(0, m.start() - 14):m.start()], t[m.end():m.end() + 12]
        if re.search(r"(geforce|nvidia|karta|kart[aąy] graficzn|grafika|gpu)\W*$", before):
            return True
        if re.match(r"\s?(ti\b|super\b|\d{1,2}\s?gb\b(?!\s?(ram|ddr)))", after) and \
                not re.search(r"(optiplex|precision|vostro|dell|hp|lenovo|fujitsu|esprimo|mocy|jak)\W*$", before):
            return True
    return False


def _gpu_not_included(desc: str, chip: str | None) -> bool:
    """"Zestaw pracował z RTX 5080", "pod kartę typu RTX 4070", "bez karty" – karta z opisu nie jest w zestawie."""
    t = (desc or "").lower()
    if re.search(r"bez\s?(karty|gpu|grafiki)|karta nie jest w zestawie|nie zawiera karty", t):
        return True
    num = re.search(r"\d{3,4}", chip or "")
    if not num:
        return False
    for m in re.finditer(num.group(0), t):
        before = t[max(0, m.start() - 40):m.start()]
        if re.search(r"pracowa\w*\s+z|pod\s+(kart|gpu)|dokupi|zalecan|polecam|uci[aą]gnie|obs[lł]u[zż]y|"
                     r"zmieści|wejdzie|np\.|typu|przyk[lł]ad|wcze[sś]niej|sprzeda[lł]em|osobno", before):
            return True
    return False


WORKSTATION = r"xeon|epyc|threadripper|serwer|workstation|stacja robocz|precision|thinkstation|z[48]40|z[68]20"


def _ram_ok(gb: int, t: str) -> bool:
    """Ponad 64 GB tylko w stacjach roboczych – w zwykłym PC "128GB" to prawie zawsze dysk."""
    return gb in RAM_OK and (gb <= 64 or bool(re.search(WORKSTATION, t)))


def parse_pc(text: str) -> dict:
    t = " " + (text or "").lower() + " "
    cpu = parse_cpu(text)
    gpu = parse_gpu(text, near_only=True)
    if gpu["chip"] and re.match(r"(RTX|GTX|GT) \d", gpu["chip"]) and not _bare_gpu_ok(t, gpu["chip"]):
        gpu = {"chip": None, "vendor": None, "vram_gb": None}
    ram = None
    for m in re.finditer(r"\b(\d{1,3})\s?gb\s?(ram|ddr\d?|pami)|\bram\s?:?\s?(\d{1,3})\s?gb|\b(\d{1,3})\s?gb\s?ddr", t):
        if not m.group(3) and re.search(r"(ssd|hdd|nvme|m\.?2|dysk\w*)\W{0,3}$", t[max(0, m.start() - 8):m.start()]):
            continue                                           # "SSD 256GB DDR4" – 256 GB to dysk
        v = int(m.group(1) or m.group(3) or m.group(4))
        if _ram_ok(v, t):
            ram = v
            break
    if ram is None:   # "i5 / 16GB / 512 SSD" – pierwsza "typowa" ilość RAM, która nie jest dyskiem ani VRAM karty
        vram_pos = None
        if gpu["vram_gb"]:
            mv = re.search(rf"\b{gpu['vram_gb']}\s?(gb|g)\b", t[(re.search('|'.join(('rtx', 'gtx', r'\brx', 'arc')), t) or re.search('$', t)).start():])
            vram_pos = mv is not None
        for m in re.finditer(r"\b(4|8|12|16|24|32|48|64|96|128)\s?gb\b", t):
            after, before = t[m.end():m.end() + 6], t[max(0, m.start() - 14):m.start()]
            if re.match(r"\s?(ssd|hdd|nvme|m\.?2|gddr|vram|emmc|flash)", after) or not _ram_ok(int(m.group(1)), t):
                continue
            if re.search(r"(ssd|hdd|nvme|m\.?2|dysk\w*|emmc|samsung|kingston|crucial|wd)\W{0,3}(\w+\W{1,3})?$", before):
                continue                                   # "SSD Samsung 128GB" – to dysk
            if vram_pos and int(m.group(1)) == gpu["vram_gb"] and re.search(r"(rtx|gtx|rx|arc)\s?\S*\s?\S*\s?$", before):
                continue                                   # to VRAM tuż za modelem karty
            ram = int(m.group(1))
            break
    storage = []
    for m in re.finditer(r"(?<![\d.,])(\d+(?:[.,]\d{1,2})?)\s?(tb|gb)\s?(ssd|hdd|nvme|m\.?2)\b"
                         r"|\b(ssd|hdd|nvme)\s?(\d+(?:[.,]\d{1,2})?)\s?(tb|gb)\b", t):
        num, unit, kind = (m.group(1), m.group(2), m.group(3)) if m.group(1) else (m.group(5), m.group(6), m.group(4))
        typ = "HDD" if kind == "hdd" else "SSD"
        val = float(num.replace(",", "."))
        gb = val * (1000 if unit == "tb" else 1)
        if gb > (HDD_MAX_GB if typ == "HDD" else SSD_MAX_GB):
            if unit == "tb" and val >= 64 and val == int(val):
                gb = val                                       # "512TB SSD" = literówka, chodziło o 512 GB
            else:
                continue                                       # nierealne – pomijamy, zamiast wyceniać na tysiące
        if gb < 32:
            continue                                           # "8GB SSD" to raczej RAM / cache, nie dysk
        storage.append({"gb": int(gb), "typ": typ})
    dedicated = bool(gpu["chip"]) and not re.search(r"\b(uhd|iris|vega \d\b|radeon graphics|zintegrowan)", t)
    return {"cpu": cpu, "gpu": gpu if dedicated else None, "ram_gb": ram, "storage": storage}


def classify(title: str, description: str = "", category_id: int | None = None,
             disk_param: str | None = None, condition: str | None = None) -> dict:
    t = " " + (title or "").lower() + " "
    flags = []

    def out(kind, reason):
        return {"kind": kind, "is_target": int(kind == "komputer"), "reason": reason, "flags": flags}

    if is_wanted(title):
        return out("kupie", "ogłoszenie kupna, nie sprzedaży")
    desktop = re.search(r"komputer stacjonarn|\bpc\b|desktop|tower|\bsff\b|mini ?pc", t)
    if re.search(LAPTOP, t) and not desktop:
        return out("laptop", "laptop, nie komputer stacjonarny")
    if re.search(AIO, t) and not re.search(AIO_COOLING, t):
        return out("aio", "All-in-One / iMac – nie da się wycenić ani sprzedać w częściach")
    if re.search(LAPTOP_HINT, t) and not desktop:
        return out("laptop", "laptop (model / przekątna ekranu), nie komputer stacjonarny")
    if re.search(LAPTOP_CPU, t) and not re.search(MINI_PC, t):
        return out("laptop", "laptop (mobilny procesor), nie komputer stacjonarny")
    if re.search(ACCESSORY, t):
        return out("akcesorium", "akcesorium/peryferia, nie komputer")
    pc = parse_pc(title)
    has_pc = re.search(PC, t) is not None
    if re.search(PARTS, t) and (not has_pc or not pc["cpu"]["model"]):
        return out("czesci", "pojedyncza część komputerowa, nie cały komputer")
    if re.search(NO_CPU, t):
        return out("czesci", "bez procesora (obudowa / zestaw pod procesor) – nie cały komputer")
    if re.search(PARTS_SET, t) and not re.search(r"komputer|\bpc\b|stacja|desktop|tower|gaming|do gier|karta|"
                                                 r"\b(rtx|gtx|rx)\s?\d", t):
        return out("czesci", "zestaw podzespołów (procesor / płyta / RAM), nie cały komputer")
    if not has_pc and not pc["cpu"]["model"] and not (pc["gpu"] or {}).get("chip"):
        return out("inne", "brak oznak komputera w tytule (procesor, karta, 'PC', 'komputer'...)")
    if re.search(DAMAGED, t) or (condition or "").lower().startswith("uszkodz"):
        flags.append("uszkodzony")
    if re.search(r"bez (dysku|ram|karty|zasilacza)|\bniekompletn", t):
        flags.append("niekompletny")
    if re.search(r"\b([2-9]|\d{2})\s*(x|szt\.?|sztuk)\s*(komputer|pc|zestaw)", t):
        flags.append("kilka_sztuk")
    return out("komputer", "komputer z tytułu")


def _ddr(text: str | None, ram_gb=None) -> str | None:
    """Typ RAM komputera. "GTX 750 1GB DDR5" / "GDDR6" to pamięć karty – pomijamy; przy kilku wzmiankach
    wygrywa ta tuż przy ilości RAM ("16 GB DDR3")."""
    t = (text or "").lower()
    found = [(m.start(), m.group(1)) for m in re.finditer(r"(?<!g)\bddr\s?([2-5])\b", t)
             if not re.search(r"(rtx|gtx|gt|rx|radeon|geforce|karta|vram)\s?[\w ]{0,12}\d{1,2}\s?gb\s?$",
                              t[max(0, m.start() - 26):m.start()])]
    if not found:
        return None
    if ram_gb and len({d for _, d in found}) > 1:
        for pos, d in found:
            if re.search(rf"(\b{ram_gb}\s?gb|ram)[\s:]*$", t[max(0, pos - 14):pos]):
                return f"DDR{d}"
    return f"DDR{found[0][1]}"


def _ddr_from_cpu(cpu: str | None) -> str | None:
    """Gdy ogłoszenie nie podaje typu RAM: wynika z generacji procesora (i5-4460 -> DDR3, Ryzen 7600 -> DDR5)."""
    c = (cpu or "").upper()
    m = re.match(r"I[3579]-(\d{3,5})", c)
    if m:
        n = m.group(1)
        gen = int(n[:2]) if len(n) == 5 else int(n[0]) if len(n) == 4 else 1
        return "DDR3" if gen <= 5 else "DDR4"            # 6.–14. gen: DDR4 (bezpieczniej – tańsza niż DDR5)
    m = re.match(r"RYZEN \d (\d)\d{3}", c)
    if m:
        return "DDR5" if int(m.group(1)) >= 7 and not c.endswith(("G", "GE")) or int(m.group(1)) == 9 else "DDR4"
    if re.match(r"(FX-|PHENOM|ATHLON II|CORE 2|PENTIUM [GE]\d{3}\b|XEON E5-\d{4}$|XEON E5-\d{4} V[12]|XEON E3-\d{4}$)", c):
        return "DDR3"
    if re.match(r"CORE ULTRA", c):
        return "DDR5"
    return None


def extract(title: str, description: str, kind: str, flags: list[str]) -> dict:
    pc = parse_pc(title)
    d = parse_pc((description or "")[:800])
    if not pc["cpu"]["model"] and d["cpu"]["model"]:
        pc["cpu"] = d["cpu"]
    if re.search(r"bez\s?kart|bez\s?gpu|bez\s?grafiki", (title or "").lower()):
        pc["gpu"] = None                                 # "BezKarty" – karta z opisu to tylko opcja do dokupienia
    elif not pc["gpu"] and d["gpu"] and not _gpu_not_included((description or "")[:800], d["gpu"]["chip"]):
        pc["gpu"] = d["gpu"]
    for k in ("ram_gb",):
        if pc[k] is None:
            pc[k] = d[k]
    if not pc["storage"]:
        # opis z listą wariantów ("512GB / 1TB / 2TB SSD do wyboru") – liczymy tylko pierwszy dysk
        pc["storage"] = d["storage"] if len(d["storage"]) <= 3 else d["storage"][:1]
    t = (title or "").lower()
    line = next((n for rx, n in LINES if re.search(rx, t)), None)
    cpu_model = pc["cpu"]["model"]
    gpu = pc["gpu"]
    if gpu and gpu.get("chip") and not gpu.get("vram_gb") and gpu["chip"] in ONE_VRAM and not gpu.get("vram_bad"):
        gpu = {**gpu, "vram_gb": ONE_VRAM[gpu["chip"]]}      # "GTX 1660 Super" = zawsze 6 GB -> ta sama cena co w kartach
    gpu_key = (gpu["chip"] + (f" {gpu['vram_gb']}GB" if gpu.get("vram_gb") else "")) if gpu and gpu.get("chip") else None
    cpu_key = f"{pc['cpu']['brand']} {cpu_model}" if cpu_model else None
    key = None
    if cpu_model:
        key = f"{cpu_model} + {gpu_key}" if gpu_key else f"{cpu_model} (bez dedykowanej karty)"
    elif gpu_key:
        key = f"{gpu_key} (procesor ?)"                  # "Komputer i9 RTX 4090" – karta decyduje o cenie
    storage_gb = sum(s["gb"] for s in pc["storage"]) or None
    return {
        "is_ssd": None, "capacity_gb": pc["ram_gb"], "disk_type": "gamingowy" if gpu_key else "biurowy",
        "brand": line, "model": key, "health_pct": None, "hours": None, "tbw": None, "temperature_c": None,
        "part_number": None, "photos_own": None, "model_key": key, "flags": [],
        "extra": {"cpu": cpu_model, "cpu_key": cpu_key, "gpu": gpu.get("chip") if gpu else None, "gpu_key": gpu_key,
                  "ram_gb": pc["ram_gb"], "dyski_gb": storage_gb, "dyski": pc["storage"],
                  "ddr": _ddr(title, pc["ram_gb"]) or _ddr((description or "")[:800], pc["ram_gb"])
                         or _ddr_from_cpu(cpu_model)},
    }
