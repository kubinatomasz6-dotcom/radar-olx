"""Katalog pozycji cennika: KATEGORIA, SERIA i KOLEJNOŚĆ – domyślny porządek w panelu 💰 Cennik.

Karty:      NVIDIA GeForce / AMD Radeon / Intel Arc -> seria (RTX 40xx, GTX 10xx, RX 6000, RX 400/500…), najnowsze serie
            u góry, w serii od najsłabszej (1050 -> 1060 -> 1070), wariant: – < Super < Ti < Ti Super, na końcu VRAM.
Procesory:  Intel Core / AMD Ryzen / Intel Xeon / Pentium i Celeron / starsze AMD -> seria = generacja ("Core · 8. gen",
            "Ryzen 3000"), najnowsze generacje u góry, w generacji od i3 do i9 (Ryzen 3 -> 9).
RAM:        DDR5 -> DDR2, seria DIMM / SO-DIMM, pojemność rosnąco.
Dyski:      SSD / HDD -> typ (NVMe Gen5 … HDD 3,5"), pojemność rosnąco.
Komputery:  🎮 z kartą / 🖥️ bez karty -> seria = klasa (karta, potem procesor).
Pozycja ogólna (układ, rodzina, typ+pojemność, klasa) stoi przed swoimi modelami.
Klucz pozycji: "profil|rodzaj|…" jak wycena.key_str (np. "karty_graficzne|model|GTX 1050 Ti 4GB").
"""
import functools
import re

from .wycena import SSD_TYPES, cpu_family, gpu_chip, pc_parts

LEVEL = {"chip": 0, "rodzina": 0, "typ_poj": 0, "klasa": 0, "gniazdo": 0, "model": 1, "pelna": 2}
DISK_ORDER = ["nvme_gen5", "nvme_gen4", "nvme_gen3", "nvme", "m2_sata", "sata_25", "ssd", "sas_ssd", "zewnetrzny_ssd",
              "hdd_35", "hdd_25", "sas_hdd", "zewnetrzny_hdd", "hdd"]
N = 8                                                       # długość klucza sortowania (same liczby całkowite)


def _pad(*xs) -> tuple:
    return tuple(int(x) for x in xs) + (0,) * (N - len(xs))


UNKNOWN = "❓ Nierozpoznane"                               # literówki sprzedawców / błędny odczyt – na koniec listy
# serie, które naprawdę istnieją (pierwsze cyfry numeru): GTX 1050 -> 10, RTX 3060 -> 30, GTX 970 -> 9
NV_GENS = {"RTX": {20, 30, 40, 50}, "GTX": {2, 4, 5, 6, 7, 9, 10, 16}, "GT": {2, 3, 4, 5, 6, 7, 10}}
NV_PRO = {4000, 5000, 6000, 8000}                          # RTX 4000/5000/6000 – karty do stacji roboczych
RX_GENS = {5, 6, 7, 9}                                     # RX 5500…, 6600…, 7800…, 9070…
RX_OLD = {4, 5}                                            # RX 460…590


PRO_NV = "NVIDIA Quadro / RTX (stacje robocze)"
OLD_NV = "NVIDIA GeForce – starsze (do 2010)"


def gpu(name: str, level: int = 1) -> tuple[str, str, tuple]:
    n = (name or "").upper()
    vram = int(m.group(1)) if (m := re.search(r"(\d+)\s?GB", n)) else 0
    sfx = 3 if re.search(r"TI\s+SUPER", n) else 2 if re.search(r"\bTI\b", n) else 1 if "SUPER" in n else 0
    if n.startswith("RETRO:"):                                     # karty sprzed ~2005 (parser: "retro: …")
        return "Retro (do 2005)", "retro", _pad(8, 0, 0, 0, level, vram)
    if m := re.search(r"\bQUADRO\s?(RTX|FX|[KMPT]|A)?\s?(\d{0,4})|\bRTX\s?A(\d{3,4})|\bNVS\s?(\d{3})|\bTESLA", n):
        if m.group(3):
            seria, num = "RTX A", int(m.group(3))
        elif m.group(4):
            seria, num = "NVS", int(m.group(4))
        elif "TESLA" in n and not m.group(0).startswith("QUADRO"):
            seria, num = "Tesla", 0
        else:
            seria = f"Quadro {m.group(1)}" if m.group(1) else "Quadro"
            num = int(m.group(2)) if m.group(2) else 0
        order = ["RTX A", "Quadro RTX", "Quadro A", "Quadro T", "Quadro P", "Quadro M", "Quadro K", "Quadro FX",
                 "Quadro", "NVS", "Tesla"]
        return PRO_NV, seria, _pad(3, order.index(seria) if seria in order else 20, num, 0, level, vram)
    if m := re.search(r"\bGEFORCE\s?(\d{4})\b", n):                # GeForce 9600 GT, 8800 GTS, 7300 GS
        num = int(m.group(1))
        return OLD_NV, f"GeForce {num // 1000}xxx", _pad(6, -(num // 1000), num % 1000, 0, level, vram)
    if m := re.search(r"\bGTS\s?(\d{3})", n):
        num = int(m.group(1))
        return "NVIDIA GeForce", f"GTS {num // 100}xx", _pad(0, -(num // 100), num % 100, 0, level, vram)
    if "TITAN" in n:
        return "NVIDIA GeForce", "Titan", _pad(0, -11, 99, 0, level, vram)
    if m := re.search(r"\b(RTX|GTX|GT)\s?(\d{3,4})", n):
        pre, num = m.group(1), int(m.group(2))
        gen = num // 100                                           # 1050 -> 10, 3060 -> 30, 1660 -> 16, 970 -> 9
        if pre == "RTX" and num in NV_PRO:
            return PRO_NV, "Quadro RTX", _pad(3, 1, num, 0, level, vram)
        if gen not in NV_GENS[pre] or (num >= 1000 and num % 10):  # GTX 5500, GT 9500, RTX 5055…
            return UNKNOWN, "do sprawdzenia", _pad(99, 0, num, 0, level, vram)
        return "NVIDIA GeForce", f"{pre} {gen}xx", _pad(0, -gen, num % 100, sfx, level, vram)
    if m := re.search(r"\bRX\s?(\d{3,4})", n):
        num = int(m.group(1))
        xt = 2 if "XTX" in n else 1 if re.search(r"\bXT\b|\d+XT\b", n) else 0
        if num >= 1000 and num // 1000 in RX_GENS and not num % 10:
            return "AMD Radeon", f"RX {num // 1000}000", _pad(1, -(num // 1000) * 10, num % 1000, xt, level, vram)
        if num < 1000 and num // 100 in RX_OLD:
            return "AMD Radeon", "RX 400/500", _pad(1, -45, num, xt, level, vram)
        return UNKNOWN, "do sprawdzenia", _pad(99, 1, num, 0, level, vram)
    if "VEGA" in n:
        return "AMD Radeon", "RX Vega", _pad(1, -46, int(m.group(1)) if (m := re.search(r"VEGA\s?(\d+)", n)) else 0,
                                             0, level, vram)
    if m := re.search(r"\b(FIREPRO|RADEON PRO)\s?([A-Z]{0,2}\d{3,4})?", n):
        return "AMD Radeon Pro / FirePro (stacje robocze)", m.group(1).title().replace("pro", "Pro"), \
            _pad(4, 0, int(re.sub(r"\D", "", m.group(2) or "0") or 0), 0, level, vram)
    if m := re.search(r"\b(R[579]|HD)\s?(\d{3,4})", n):
        return "AMD Radeon", f"Radeon {m.group(1)}", _pad(1, -30, int(m.group(2)), 0, level, vram)
    if "RADEON VII" in n:
        return "AMD Radeon", "RX Vega", _pad(1, -46, 99, 0, level, vram)
    if m := re.search(r"\bRADEON\s?(X?)(\d{3,4})", n):           # Radeon 9250 / 9600 Pro / X1650 – lata 2002–2007
        return "AMD Radeon", "Radeon 9xxx / X (stare)", _pad(1, -20, int(m.group(2)), 0, level, vram)
    if "ARC" in n:
        num = int(m.group(1)) if (m := re.search(r"[AB](\d{3})", n)) else 0
        return "Intel Arc", "Arc", _pad(2, 0, num, 0, level, vram)
    return "Inne karty", "", _pad(9, 0, 0, 0, level, vram)


MOBILE = "Intel – mobilne (laptopowe)"
MOBILE_SFX = re.compile(r"^(M|QM|XM|MQ|U|UM|LM|H|HQ|HK|HS|HX|Y|G\d|P|E)$")     # E = wbudowane (embedded)


def cpu(name: str, level: int = 1) -> tuple[str, str, tuple]:
    n = (name or "").replace(" (rodzina)", "")
    if m := re.search(r"Core\s+Ultra\s+([3579])\s+(\d)(\d{2})([A-Z]{0,2})", n, re.I):     # Core Ultra 245K / 265KF
        tier, gen, sfx = int(m.group(1)), int(m.group(2)), m.group(4).upper()
        if sfx and sfx[0] in "HUV":
            return MOBILE, f"Core Ultra · seria {gen}", _pad(5, -15, tier, level, int(m.group(2) + m.group(3)))
        return "Intel Core Ultra", f"Core Ultra · seria {gen}00", _pad(0, -15 - gen, tier, level, int(m.group(2) + m.group(3)))
    # seria = GENERACJA (decyzja użytkownika): "Core · 8. gen" zbiera i3/i5/i7/i9 tej generacji, w środku od i3 do i9
    if m := re.search(r"\bi([3579])[- ](\d{3,5})([A-Z]{0,2}\d?)", n):
        tier, num, sfx = int(m.group(1)), m.group(2), (m.group(3) or "").upper()
        if len(num) == 3:
            gen = 1                                                # i5-750, i7-920 – 1. generacja (2008–2010)
        elif len(num) == 5 or num.startswith("1"):
            gen = int(num[:2])                                     # i5-12400, mobilne i5-1135G7 / i7-1260P
        else:
            gen = int(num[0])
        if not (1 <= gen <= 14):
            return UNKNOWN, "do sprawdzenia", _pad(99, tier, 0, level, int(num))
        mobile = bool(MOBILE_SFX.match(sfx)) and not (sfx == "P" and len(num) == 4 and not num.startswith("1"))
        if mobile:                                                 # i5-3350P to desktop, i7-1260P to laptop
            return MOBILE, f"Core · {gen}. gen", _pad(5, -gen, tier, level, int(num))
        return "Intel Core", f"Core · {gen}. gen", _pad(0, -gen, tier, level, int(num))
    if m := re.search(r"Core\s*2\s+(Duo|Quad|Extreme|Solo)\s*([A-Z]{1,2})?(\d{3,4})", n, re.I):
        kind, letter = m.group(1).title(), (m.group(2) or "").upper()
        kat = MOBILE if letter in ("T", "P", "L", "U", "SU", "SL", "SP") else "Intel Core 2"
        return kat, f"Core 2 {kind}", _pad(0 if kat != MOBILE else 5, 1, 0, level, int(m.group(3)))
    if m := re.search(r"EPYC\s*(\d)(\d{3})", n, re.I):                # serwerowe AMD
        return "AMD EPYC (serwerowe)", f"EPYC {m.group(1)}xxx", _pad(1, -int(m.group(2)[-1]), 11, level,
                                                                    int(m.group(1) + m.group(2)))
    if m := re.search(r"Threadripper\s*(?:PRO\s*)?(\d)(\d{3})", n, re.I):
        gen = int(m.group(1))
        return "AMD Threadripper", f"Threadripper {gen}000", _pad(1, -gen, 10, level, int(m.group(1) + m.group(2)))
    if m := re.search(r"\bi([3579]) gen(\d+)", n):                          # rodzina z wycena.cpu_family
        tier, gen = int(m.group(1)), int(m.group(2))
        return "Intel Core", f"Core · {gen}. gen", _pad(0, -gen, tier, level, 0)
    if m := re.search(r"Ryzen\s+(\d)\s+(?:PRO\s+)?(\d)(\d{3}|xxx)", n, re.I):
        tier, gen = int(m.group(1)), int(m.group(2))
        num = int(m.group(2) + m.group(3)) if m.group(3).isdigit() else 0
        return "AMD Ryzen", f"Ryzen {gen}000", _pad(1, -gen, tier, level, num)
    if m := re.search(r"Xeon\s+(E\d)-(\d{2})(\d{2}|xx)\w*\s*(v\d)?", n, re.I):
        v = int((m.group(4) or "v1")[1:])
        num = int(m.group(2) + m.group(3)) if m.group(3).isdigit() else 0
        return "Intel Xeon", f"Xeon {m.group(1)} v{v}", _pad(2, int(m.group(1)[1]), -v, level, num)
    if m := re.search(r"Xeon\s+(Platinum|Gold|Silver|Bronze)\s+(\d{4})", n, re.I):
        order = ["Platinum", "Gold", "Silver", "Bronze"]
        return "Intel Xeon", "Xeon Scalable", _pad(2, 0, order.index(m.group(1).title()), level, int(m.group(2)))
    if m := re.search(r"Xeon\s+W-?(\d{4,5})", n, re.I):
        return "Intel Xeon", "Xeon W", _pad(2, 1, 0, level, int(m.group(1)))
    if m := re.search(r"Xeon\s+([EXWL])(\d{4})", n, re.I):            # E5645, X5675, W3503 – lata 2008–2011
        return "Intel Xeon", "Xeon 3000/5000 (stare)", _pad(2, 9, 0, level, int(m.group(2)))
    for word, rank in (("Pentium", 0), ("Celeron", 1)):
        if word.lower() in n.lower():
            num = int(m.group(1)) if (m := re.search(r"(\d{3,4})", n)) else 0
            return "Intel Pentium / Celeron", word, _pad(3, rank, 0, level, num)
    for word, rank in (("Ryzen", 0), ("FX", 1), ("Phenom", 2), ("Athlon", 3), ("A10", 4), ("A8", 5), ("A6", 6)):
        if re.search(rf"\b{word}", n, re.I):
            num = int(m.group(1)) if (m := re.search(r"(\d{3,4})", n)) else 0
            return "AMD (starsze)", word, _pad(4, rank, 0, level, num)
    return "Inne procesory", "", _pad(9, 0, 0, level, 0)


def ram(parts: list[str], level: int) -> tuple[str, str, tuple]:
    if parts[1] == "typ_poj":
        typ, fmt, gb = parts[2], parts[3], int(float(parts[4]))
    else:
        name = parts[2]
        typ = m.group(0) if (m := re.search(r"DDR\dL?", name)) else "typ nieznany"
        fmt = "SO-DIMM" if "SO-DIMM" in name.upper() else "DIMM" if "DIMM" in name.upper() else "format nieznany"
        if len(parts) > 3 and parts[3].upper() in ("DIMM", "SO-DIMM", "DIMM ECC", "SO-DIMM ECC"):
            fmt = parts[3].upper()          # Z-4.8: „ram|typ|DDR3L|SO-DIMM” – format w 4. części klucza (też „… ECC”)
        gb = int(m.group(1)) if (m := re.search(r"(\d+)\s?GB", name)) else 0
    ddr = int(m.group(1)) if (m := re.search(r"DDR(\d)", typ)) else 0
    return typ, fmt, _pad(-ddr, 0 if fmt == "DIMM" else 1 if fmt == "SO-DIMM" else 2, gb, level)


def disk(parts: list[str]) -> tuple[str, str, tuple]:
    typ, b = parts[2], int(float(parts[3]))
    kat = "SSD" if typ in SSD_TYPES else "HDD"
    order = DISK_ORDER.index(typ) if typ in DISK_ORDER else len(DISK_ORDER)
    return kat, typ, _pad(0 if kat == "SSD" else 1, order, b)


def pc(parts: list[str], level: int) -> tuple[str, str, tuple]:
    if parts[1] == "klasa":
        klasa = parts[2]
        cpu_txt, chip = klasa.split(" · ", 1) if " · " in klasa else (klasa, "bez karty")
        gpu_txt = None if chip == "bez karty" else chip
    else:
        cpu_txt, gpu_txt = pc_parts(parts[2])
        klasa = f"{cpu_family(cpu_txt) or cpu_txt or 'procesor nieznany'} · {gpu_chip(gpu_txt) if gpu_txt else 'bez karty'}"
    ram_gb = int(float(parts[3])) if parts[1] == "pelna" and len(parts) > 3 else 0
    gk, _, g = gpu(gpu_txt or "", 0) if gpu_txt else ("", "", _pad(9))
    ck, _, c = cpu(cpu_txt or "", 0)
    if UNKNOWN in (gk, ck):                                        # zestaw z nieistniejącą kartą / procesorem
        return UNKNOWN, klasa, (2, *g[:3], *c[:3], level * 1000 + ram_gb)
    kat = "🎮 z kartą" if gpu_txt else "🖥️ bez karty"
    # karta: firma, seria, model; procesor: rodzaj, poziom (i3..i9), generacja; potem poziom pozycji i RAM
    return kat, klasa, (0 if gpu_txt else 1, g[0], g[1], g[2], c[0], c[1], c[2], level * 1000 + ram_gb)


# płyty: grupa = platforma (gniazdo, od najnowszych), sekcja = chipset; rodzaje nie-desktopowe na końcu
PLYTY_GNIAZDA = ["AM5", "LGA1851", "LGA1700", "AM4", "LGA1200", "LGA1151", "LGA2066", "TR4", "sTRX4", "sTR5", "sWRX8",
                 "LGA1150", "LGA2011-3", "LGA1155", "LGA2011", "AM3+", "FM2+", "FM2", "FM1", "LGA1156", "LGA1366", "LGA775",
                 "Socket 478", "LGA3647", "LGA4677"]
PLYTY_RODZAJE = ["OEM", "serwerowa", "HEDT", "chińska", "retro"]


def plyta(parts: list[str], level: int) -> tuple[str, str, tuple]:
    """'B450 (AM4) Tomahawk · OEM' -> ("AMD · AM4", "B450", sort) / ("Płyty OEM", ...)."""
    txt = parts[2]
    rodz = txt.rsplit(" · ", 1)[1] if " · " in txt else None
    base = txt.rsplit(" · ", 1)[0] if rodz else txt
    if parts[1] == "gniazdo":
        sock, chip = base, ""
    else:
        m = re.match(r"(\S+) \(([^)]+)\)", base)
        chip, sock = (m.group(1), m.group(2)) if m else (base, "")
    vend = "AMD" if re.match(r"(?:AM|FM|TR|sTR|sWR)", sock) else "Intel" if sock else ""
    kat = f"Płyty {rodz}" if rodz else (f"{vend} · {sock}" if sock else UNKNOWN)
    gi = PLYTY_GNIAZDA.index(sock) if sock in PLYTY_GNIAZDA else 50
    ri = PLYTY_RODZAJE.index(rodz) + 1 if rodz in PLYTY_RODZAJE else 0
    return kat, chip or f"gniazdo {sock}", _pad(ri, gi, sum(map(ord, chip)) % 100000 if chip else 0, level)


INTEL_PLATFORM = [(12, 14, "Intel 12–14 gen · LGA1700"), (10, 11, "Intel 10–11 gen · LGA1200"),
                  (6, 9, "Intel 6–9 gen · LGA1151"), (4, 5, "Intel 4–5 gen · LGA1150"), (2, 3, "Intel 2–3 gen · LGA1155"),
                  (1, 1, "Intel 1 gen · LGA1156 / LGA1366")]


@functools.lru_cache(maxsize=100_000)
def layout(klucz: str) -> tuple[str, str]:
    """Dodatkowy szczebel (decyzja użytkownika): GRUPA -> SEKCJA -> pozycje. Karty: NVIDIA RTX / GTX·GT / AMD nowe /
    starsze…, sekcja = seria; procesory: platforma (gniazdo), sekcja = generacja; RAM: typ DDR, sekcja = format +
    pojemność; dyski: SSD/HDD, sekcja = typ; komputery: z kartą / bez karty, sekcja = klasa."""
    parts = (klucz or "").split("|")
    if len(parts) < 3:
        return UNKNOWN, "bez modelu"
    kat, seria, _, _ = describe(klucz)
    if kat == UNKNOWN:
        return UNKNOWN, seria
    prof = parts[0]
    if prof == "karty_graficzne":
        if kat == "NVIDIA GeForce":
            return ("NVIDIA RTX" if seria.startswith("RTX") else "NVIDIA GTX / GT"), seria
        if kat == "AMD Radeon":
            return ("AMD Radeon RX 5000–9000" if re.fullmatch(r"RX \d000", seria) else "AMD Radeon – starsze"), seria
        return kat, seria
    if prof == "procesory":
        return _cpu_platform(kat, seria), seria
    if prof == "ram":
        gb = _pad(*ram(parts, 0)[2])[2]
        return kat, f"{seria} {gb} GB" if gb else seria
    if prof == "komputery":                     # sekcja: seria karty (z kartą) albo platforma procesora (bez karty)
        if parts[1] == "klasa":
            cpu_txt, chip = (seria.split(" · ", 1) + ["bez karty"])[:2]
            gpu_txt = None if chip == "bez karty" else chip
        else:
            cpu_txt, gpu_txt = pc_parts(parts[2])
        if gpu_txt:
            gk, gs, _ = gpu(gpu_txt, 0)
            return kat, gs if gk not in (UNKNOWN, "Inne karty") and gs else "inne karty"
        ck, cs, _ = cpu(cpu_txt or "", 0)
        return kat, _cpu_platform(ck, cs)
    return kat, seria                                               # dyski: SSD/HDD -> typ


def _cpu_platform(kat: str, seria: str) -> str:
    """Platforma (gniazdo) procesora z kategorii i generacji: "Intel 6–9 gen · LGA1151", "AMD Ryzen · AM4"…"""
    if kat == "Intel Core" and (m := re.search(r"(\d+)\. gen", seria)):
        gen = int(m.group(1))
        return next((name for lo, hi, name in INTEL_PLATFORM if lo <= gen <= hi), "Intel Core")
    if kat == "AMD Ryzen" and (m := re.search(r"Ryzen (\d)000", seria)):
        return "AMD Ryzen · AM5" if int(m.group(1)) >= 7 else "AMD Ryzen · AM4"
    if kat == "Intel Core Ultra":
        return "Intel Core Ultra · LGA1851"
    if kat == "Intel Core 2":
        return "Intel Core 2 · LGA775"
    return kat


@functools.lru_cache(maxsize=100_000)
def describe(klucz: str) -> tuple[str, str, tuple, int]:
    """klucz pozycji -> (kategoria, seria, klucz sortowania, poziom: 0 ogólna, 1 model, 2 model+RAM)."""
    parts = (klucz or "").split("|")
    if len(parts) < 3:
        return "Inne", "", _pad(9), 1
    prof, kind = parts[0], parts[1]
    level = LEVEL.get(kind, 1)
    if prof == "karty_graficzne":
        kat, seria, s = gpu(parts[2], level)
    elif prof == "procesory":
        kat, seria, s = cpu(parts[2], level)
    elif prof == "ram":
        kat, seria, s = ram(parts, level)
    elif prof == "dyski" and kind == "typ_poj":
        kat, seria, s = disk(parts)
    elif prof == "komputery":
        kat, seria, s = pc(parts, level)
    elif prof == "plyty_glowne":
        kat, seria, s = plyta(parts, level)
    else:
        kat, seria, s = "Inne", "", _pad(9)
    return kat, seria, s, level
