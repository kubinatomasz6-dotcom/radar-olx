"""Profile "dyski": features of offers that ARE disks (kind ssd/hdd).

capacity_gb  - from the title; description only as a fallback (flag pojemnosc_z_opisu)
disk_type    - nvme_gen5 / nvme_gen4 / nvme_gen3 / nvme (gen unknown) / m2_sata / sata_25 /
               zewnetrzny_ssd / sas_ssd / ssd  (SSD)
               hdd_35 / hdd_25 / zewnetrzny_hdd / sas_hdd / hdd  (HDD)
brand, model - known brands and model families; None when unsure
health_pct   - SSD/HDD health % stated by the seller (CrystalDiskInfo/SMART). "100% sprawny"
               means "it works", NOT health, and is ignored.
hours        - power-on hours stated by the seller
"""
import re

from .dyski import capacities_gb

BRANDS = [  # (regex, nazwa) - kolejność ma znaczenie: pierwsze dopasowanie w tytule wygrywa
    (r"wd_?black|western digital|\bwdc?\b|\bwd(?=\d)|\bwds\d", "WD"),
    (r"samsung", "Samsung"), (r"crucial", "Crucial"), (r"kingstone?|\bhyperx\b", "Kingston"),
    (r"lexar", "Lexar"), (r"goodram|\birdm\b", "Goodram"), (r"\badata\b|\bxpg\b", "ADATA"),
    (r"sandisk", "SanDisk"), (r"seagate|\bst\d{3,5}[a-z]", "Seagate"), (r"toshiba", "Toshiba"),
    (r"kioxia", "Kioxia"), (r"hgst|hitachi", "Hitachi/HGST"), (r"micron", "Micron"),
    (r"sk ?hynix|\bhynix", "SK hynix"), (r"\bintel\b|optane", "Intel"), (r"patriot|viper", "Patriot"),
    (r"silicon ?power", "Silicon Power"), (r"transcend", "Transcend"), (r"\bpny\b", "PNY"),
    (r"corsair", "Corsair"), (r"plextor", "Plextor"), (r"team ?group|\bt-force", "Team Group"),
    (r"verbatim", "Verbatim"), (r"intenso", "Intenso"), (r"apacer", "Apacer"), (r"maxtor", "Maxtor"),
    (r"fujitsu", "Fujitsu"), (r"\bmsi\b", "MSI"), (r"gigabyte|aorus", "Gigabyte"), (r"\bhp\b|\bhpe\b", "HP"),
    (r"\bdell\b", "Dell"), (r"lenovo", "Lenovo"), (r"\bapple\b", "Apple"), (r"\bpioneer\b", "Pioneer"),
    (r"\bkioxia\b", "Kioxia"), (r"\bsabrent\b", "Sabrent"), (r"\bfikwot\b", "Fikwot"), (r"\bhikvision\b|hiksemi", "Hikvision"),
]

# Rodziny modeli: (regex w tytule, nazwa modelu, typ jeśli wynika z modelu)
MODELS = [
    (r"\b9100 ?pro\b", "9100 Pro", "nvme_gen5"), (r"\b990 ?pro\b", "990 Pro", "nvme_gen4"),
    (r"\b990 ?evo ?plus\b", "990 EVO Plus", "nvme_gen4"), (r"\b990 ?evo\b", "990 EVO", "nvme_gen4"),
    (r"\b980 ?pro\b", "980 Pro", "nvme_gen4"), (r"\b980\b(?! ?pro)", "980", "nvme_gen3"),
    (r"\b970 ?evo ?plus\b", "970 EVO Plus", "nvme_gen3"), (r"\b970 ?(evo|pro)\b", "970 EVO/Pro", "nvme_gen3"),
    (r"\b960 ?(evo|pro)\b", "960 EVO/Pro", "nvme_gen3"),
    (r"\b870 ?evo\b", "870 EVO", "sata_25"), (r"\b870 ?qvo\b", "870 QVO", "sata_25"),
    (r"\b860 ?evo\b", "860 EVO", None), (r"\b860 ?(pro|qvo)\b", "860 Pro/QVO", "sata_25"),
    (r"\b85[05] ?(evo|pro)\b", "850 EVO/Pro", None), (r"\bpm9a1\b", "PM9A1", "nvme_gen4"),
    (r"\bpm981a?\b", "PM981", "nvme_gen3"), (r"\bpm991a?\b", "PM991", "nvme_gen3"), (r"\bt7 ?shield\b", "T7 Shield", "zewnetrzny_ssd"),
    (r"\bt7\b", "T7", "zewnetrzny_ssd"), (r"\bt5 ?evo\b", "T5 EVO", "zewnetrzny_ssd"), (r"\bt5\b", "T5", "zewnetrzny_ssd"),
    (r"\bsn8100\b", "SN8100", "nvme_gen5"), (r"\bsn850x\b", "SN850X", "nvme_gen4"),
    (r"\bsn850p\b", "SN850P", "nvme_gen4"), (r"\bsn850\b", "SN850", "nvme_gen4"),
    (r"\bsn7100\b", "SN7100", "nvme_gen4"), (r"\bsn770\b", "SN770", "nvme_gen4"), (r"\bsn740\b", "SN740", "nvme_gen4"),
    (r"\bsn580\b", "SN580", "nvme_gen4"), (r"\bsn5000\b", "SN5000", "nvme_gen4"), (r"\bsn810\b", "SN810", "nvme_gen4"),
    (r"\bsn750\b", "SN750", "nvme_gen3"), (r"\bsn730\b", "SN730", "nvme_gen3"), (r"\bsn7[02]0\b", "SN720", "nvme_gen3"),
    (r"\bsn570\b", "SN570", "nvme_gen3"), (r"\bsn550\b", "SN550", "nvme_gen3"), (r"\bsn5[23]0\b", "SN520/530", "nvme_gen3"),
    (r"\bsn350\b", "SN350", "nvme_gen3"), (r"\bsn700\b", "SN700", "nvme_gen3"),
    (r"\bsn\d{3,4}[a-z]?\b", None, None),                            # inne WD SNxxx: nazwa z tytułu
    (r"\bnq790\b", "NQ790", "nvme_gen4"), (r"\bnq\d{3}\b", None, None),
    (r"\bmx500\b", "MX500", None), (r"\bbx500\b", "BX500", "sata_25"), (r"\bp5 ?plus\b", "P5 Plus", "nvme_gen4"),
    (r"\bp3 ?plus\b", "P3 Plus", "nvme_gen4"), (r"\bp3\b", "P3", "nvme_gen3"), (r"\bp2\b", "P2", "nvme_gen3"),
    (r"\bt[57]00\b", "T500/T700", None),
    (r"\bkc3000\b", "KC3000", "nvme_gen4"), (r"\bfury renegade\b", "Fury Renegade", "nvme_gen4"),
    (r"\bnv3\b", "NV3", "nvme_gen4"), (r"\bnv2\b", "NV2", "nvme_gen4"), (r"\bnv1\b", "NV1", "nvme_gen3"),
    (r"\ba2000\b", "A2000", "nvme_gen3"), (r"\bkc2500\b", "KC2500", "nvme_gen3"), (r"\bkc600\b", "KC600", "sata_25"),
    (r"\ba400\b", "A400", None), (r"\buv[45]00\b", "UV400/500", None),
    (r"\bnm790\b", "NM790", "nvme_gen4"), (r"\bnm1090\b", "NM1090", "nvme_gen5"), (r"\bnm\d{3,4}\b", "NM", None),
    (r"\bns100\b", "NS100", "sata_25"), (r"\bsl\d{3}\b", "SL", "zewnetrzny_ssd"),
    (r"\bpx600\b", "PX600", "nvme_gen4"), (r"\bpx500\b", "PX500", "nvme_gen3"), (r"\bcx400\b", "CX400", "sata_25"),
    (r"\bcl100\b", "CL100", "sata_25"), (r"\birdm\b", "IRDM", None),
    (r"\bsu\d{3}\b", "SU", "sata_25"), (r"\bsx8200\w*", "SX8200", "nvme_gen3"), (r"\blegend \d{3}\b", "Legend", None),
    (r"\bgammix s\d{2}\b", "Gammix", None), (r"\bcs900\b", "CS900", "sata_25"), (r"\bmp700\b", "MP700", "nvme_gen5"),
    (r"\bmp600\b", "MP600", "nvme_gen4"), (r"\bvp4300\b", "VP4300", "nvme_gen4"), (r"\bp300\b", "P300", None),
    (r"\bbarracuda\b", "Barracuda", None), (r"\bironwolf ?pro\b", "IronWolf Pro", None), (r"\bironwolf\b", "IronWolf", None),
    (r"\bexos\b", "Exos", None), (r"\bskyhawk\b", "SkyHawk", None), (r"\bfirecuda\b", "FireCuda", None),
    (r"\bwd ?(blue|red|green|black|purple|gold)\b", None, None),     # nazwa z grupy niżej
    (r"\bmy passport\b", "My Passport", "zewnetrzny_hdd"), (r"\belements\b", "Elements", "zewnetrzny_hdd"),
    (r"\bst ?\d{3,5}[a-z]{1,4}\d*", None, None),                     # numer katalogowy Seagate
]

GEN5 = r"gen ?\.?5|pcie ?5(\.0)?\b|pci-?e ?5(\.0)?\b|5\.0 ?x4"
GEN4 = r"gen ?\.?4|pcie ?4(\.0)?\b|pci-?e ?4(\.0)?\b|4\.0 ?x4"
GEN3 = r"gen ?\.?3|pcie ?3(\.0)?\b|pci-?e ?3(\.0)?\b|3\.0 ?x4"

HEALTH_WORDS = r"stan|kondycj|[zż]ywotno|zdrow|health|smart|crystal|cristal|[zż]ycia|pozosta[lł]|wear|life"
HOURS = r"(\d{1,3}(?:[ .]\d{3})+|\d{1,6})\s?(?:h\b|godz)"


def _norm_model(raw: str) -> str:
    return re.sub(r"\s+", " ", raw).strip().upper()


def health_pct(text: str) -> int | None:
    """Seller-stated health. Skips "100% sprawny" (= works) and shop marketing like "20% szybszy"."""
    t = text.lower().replace("\n", " ")
    for m in re.finditer(r"(?<![\d,.])(\d{1,3})\s?%", t):     # nie "0,1%" (to ułamek)
        v = int(m.group(1))
        if v > 100:
            continue
        before, after = t[max(0, m.start() - 45):m.start()], t[m.end():m.end() + 25]
        if re.search(r"sprawn", t[max(0, m.start() - 10):m.end() + 12]):
            continue                                   # "100% sprawny", "sprawny w 100%"
        if re.search(r"^\W{0,3}(" + HEALTH_WORDS + ")", after):
            return v                                   # "100% zdrowia" (słowo tuż po liczbie wygrywa)
        if re.search(r"zu[zż]yc", before[-25:]):
            return 100 - v                             # "zużycie 3%" -> 97%
        if re.search(HEALTH_WORDS, before):
            return v                                   # "stan wg CrystalDiskInfo: 83%"
    return None


def hours(title: str, description: str) -> int | None:
    """Power-on hours: "1454h" in the title, or "czas pracy 2018 godzin" in the description."""
    m = re.search(r"\b(\d{1,6})\s?h\b", (title or "").lower())
    if m:
        return int(m.group(1))
    t = (description or "").lower().replace("\n", " ")
    for m in re.finditer(HOURS, t):
        ctx = t[max(0, m.start() - 40):m.end() + 15]
        if re.search(r"czas pracy|przebieg|przepracowa|godzin pracy|power.?on|\bpoh\b|w[lł][aą]cze", ctx):
            v = int(re.sub(r"[ .]", "", m.group(1)))
            if v < 200000:
                return v
    return None


def disk_type(t: str, kind: str, flags: list[str], model_type: str | None) -> str:
    if kind == "hdd":
        if "zewnetrzny" in flags:
            return "zewnetrzny_hdd"
        if re.search(r"\bsas\b", t):
            return "sas_hdd"
        if re.search(r"3[,.]5|desktop|stacjonar", t):
            return "hdd_35"
        if re.search(r"2[,.]5|laptop|notebook|slim", t):
            return "hdd_25"
        return "hdd"
    # SSD
    if "zewnetrzny" in flags or model_type == "zewnetrzny_ssd":
        return "zewnetrzny_ssd"
    if re.search(r"\bsas\b", t):
        return "sas_ssd"
    nvme = re.search(r"nvme|nvne|pcie|pci-e|\bnvm\b", t) or (model_type or "").startswith("nvme")
    if nvme:
        if re.search(GEN5, t):
            return "nvme_gen5"
        if re.search(GEN4, t):
            return "nvme_gen4"
        if re.search(GEN3, t):
            return "nvme_gen3"
        return model_type if (model_type or "").startswith("nvme_") else "nvme"
    if re.search(r"(?<![#\w])m\.?2\b|ngff|msata", t):
        return "m2_sata"
    if model_type:
        return model_type
    if re.search(r"2[,.]5|\bsata\b", t):
        return "sata_25"
    return "ssd"


def extract(title: str, description: str, kind: str, flags: list[str]) -> dict:
    t = " " + (title or "").lower() + " "
    desc = description or ""
    f = []
    caps = capacities_gb(t)
    if caps:
        cap = caps[0]
    else:
        dcaps = capacities_gb(" " + desc.lower()[:600] + " ")
        cap = dcaps[0] if len(dcaps) == 1 else None
        if cap:
            f.append("pojemnosc_z_opisu")
    brand = next((name for rx, name in BRANDS if re.search(rx, t)), None)
    model, model_type = None, None
    for rx, name, mtype in MODELS:
        m = re.search(rx, t)
        if m:
            model, model_type = (name or _norm_model(m.group(0))), mtype
            break
    hp = health_pct(title)
    if hp is None:
        hp = health_pct(desc)
    if hp is not None and hp < 80:
        f.append("zuzyty")                           # sprzedawca sam podaje niską kondycję
    dt = disk_type(t, kind, flags, model_type)
    if dt in ("ssd", "nvme", "hdd"):                 # tytuł mówi mało -> doprecyzuj z opisu
        dt2 = disk_type(t + " " + desc.lower()[:500], kind, flags, model_type)
        if dt2 != dt:
            dt = dt2
            f.append("typ_z_opisu")
    out = {
        "is_ssd": int(kind == "ssd"),
        "capacity_gb": int(round(cap)) if cap else None,
        "disk_type": dt,
        "brand": brand,
        "model": bez_marki(brand, model),
        "health_pct": hp,
        "hours": hours(title, desc),
        "tbw": None, "temperature_c": None, "part_number": None, "photos_own": None,   # tylko ze zdjęć (AI)
        "flags": f,
    }
    out["model_key"] = model_key(out)
    return out


def cap_label(gb: int | float | None) -> str | None:
    """Marketing capacity: 480/500/512 GB -> "512GB", 960/1000/1024 -> "1TB", 1920/2000 -> "2TB"."""
    if not gb:
        return None
    if gb >= 900:
        tb = round(gb / 1000 * 2) / 2
        return f"{tb:g}TB"
    for lo, hi, lab in ((100, 135, "128GB"), (200, 270, "256GB"), (400, 540, "512GB"), (600, 899, "750GB")):
        if lo <= gb <= hi:
            return lab
    return f"{int(gb)}GB"


def bez_marki(brand: str | None, model: str | None) -> str | None:
    """Model bez powtórzonej marki (Z-4.7, DA-13): „WD BLUE” przy marce WD -> „BLUE” (było „WD WD BLUE 2TB”)."""
    if not brand or not model:
        return model
    rest = re.sub(rf"^{re.escape(brand)}\s*", "", model, flags=re.I).strip()
    return rest or model


def model_key(f: dict) -> str | None:
    """Same product for the market price: brand + model + capacity, e.g. "Samsung 990 Pro 1TB"."""
    if f.get("brand") and f.get("model") and f.get("capacity_gb"):
        return f"{f['brand']} {bez_marki(f['brand'], f['model'])} {cap_label(f['capacity_gb'])}"
    return None


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 else None


def apply_photo(f: dict, z: dict, kind: str) -> list[str]:
    """Update features with what Claude READ FROM THE PHOTOS (label, CrystalDiskInfo/SMART screenshot).

    The photo is evidence, so it wins over the title/description. A clear mismatch between photo and
    text gets its own flag (a strong warning sign). Returns a human-readable list of changes.
    """
    changes, flags = [], f["flags"]

    def setv(key, new, label, unit="", conflict_flag=None, differs=None):
        old = f.get(key)
        if new is None or new == old:
            return
        if old is not None and conflict_flag and (differs(old, new) if differs else True):
            flags.append(conflict_flag)
        changes.append(f"{label}: {old if old is not None else '–'}{unit if old is not None else ''} → {new}{unit}")
        f[key] = new

    # pojemność: 1000 vs 1024 to nie rozbieżność, 1000 vs 512 już tak
    cap = _num(z.get("pojemnosc_gb"))
    setv("capacity_gb", int(cap) if cap else None, "pojemność", " GB", "niezgodnosc_pojemnosci",
         lambda a, b: abs(a - b) / max(a, b) > 0.1)

    label_text = " ".join(str(z.get(k) or "") for k in ("marka", "model", "interfejs", "numer_czesci")).lower()
    brand = next((name for rx, name in BRANDS if re.search(rx, " " + label_text + " ")), None) or (z.get("marka") or None)
    setv("brand", brand, "marka")
    model = None
    model_type = None
    for rx, name, mtype in MODELS:
        m = re.search(rx, " " + label_text + " ")
        if m:
            model, model_type = (name or _norm_model(m.group(0))), mtype
            break
    setv("model", model or (z.get("model") or None), "model")

    # typ z interfejsu/modelu na naklejce (np. "NVMe PCIe 4.0 M.2 2280", "SATA 2,5\"")
    if label_text.strip():
        GENERIC = ("ssd", "nvme", "hdd", None)
        family = lambda t: "nvme" if (t or "").startswith("nvme") else t
        dt, cur = disk_type(" " + label_text + " ", kind, flags, model_type), f.get("disk_type")
        if dt not in GENERIC or cur in GENERIC:           # naklejka mówi coś konkretnego (albo tekst nic)
            if cur not in GENERIC and dt not in GENERIC and family(cur) != family(dt):
                flags.append("niezgodnosc_typu")           # np. tytuł: NVMe, naklejka: SATA 2,5"
            setv("disk_type", dt, "typ")

    hp = _num(z.get("kondycja_proc"))
    setv("health_pct", int(hp) if hp is not None and hp <= 100 else None, "kondycja", "%",
         "niezgodnosc_kondycji", lambda a, b: abs(a - b) > 5)
    h = _num(z.get("godziny_pracy"))
    setv("hours", int(h) if h is not None else None, "godziny pracy", " h",
         "niezgodnosc_godzin", lambda a, b: abs(a - b) / max(a, b, 1) > 0.2)
    setv("tbw", _num(z.get("zapisane_tb")), "zapisane dane", " TB")
    setv("temperature_c", _num(z.get("temperatura_c")), "temperatura", " °C")
    setv("part_number", z.get("numer_czesci") or None, "numer części")
    f["photos_own"] = z.get("zdjecia_wlasne")

    if changes:
        flags.append("dane_ze_zdjec")
    if z.get("zdjecia_wlasne") == "nie":
        flags.append("zdjecia_stockowe")               # zdjęcia katalogowe – nie widać prawdziwego egzemplarza
    if z.get("oznaki_podrobki"):
        flags.append("podrobka_wg_zdjec")
    if f.get("health_pct") is not None and f["health_pct"] < 80 and "zuzyty" not in flags:
        flags.append("zuzyty")
    if f.get("health_pct") is not None and f["health_pct"] >= 80 and "zuzyty" in flags:
        flags.remove("zuzyty")                         # zrzut ekranu pokazał lepszy stan niż tekst
    f["flags"] = list(dict.fromkeys(flags))
    f["model_key"] = model_key(f)                       # marka/model/pojemność mogły się zmienić
    return changes
