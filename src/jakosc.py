"""Is an offer worth showing at all (all profiles, all views, Discord):

- uszkodzony_opis: the DESCRIPTION says it is damaged ("nie działa", "artefakty", "uszkodzone sektory"...),
  with negations skipped ("brak uszkodzeń", "0 bad sectorów", "artefaktów brak", "nie jest uszkodzony");
- slaba_karta: a graphics card weaker than GTX 1060 (GT 1030, GTX 1050 Ti, RX 560, retro...);
- stary_tani: old AND very cheap hardware (small disks, old CPUs, DDR2/DDR3, old PCs, old-platform motherboards) – not wanted.

Thresholds: config.yaml -> stary_tani.
"""
import re

# \b przed "nie": "legalnie działającą", "fajnie działa", "chłodzenie działa" to NIE "nie działa".
# Tylko formy o samym przedmiocie: "uszkodzony/a/e" – nie "z uszkodzonego laptopa" (źródło części).
# "na części" pomijamy w opisie ("rozbieram komputer na części" mówi o komputerze, nie o tej części).
DAMAGE = re.compile(
    # uszkodzenie wprost
    r"\buszkodzon[yaeą]\b|\bnie\s+dzia[lł]a\w*|\bniesprawn\w*|\bartefakt\w*|\bbrak\s+obrazu|\bczarny\s+ekran"
    r"|\bnie\s+wykrywa\w*|\bnie\s+uruchamia\s+si[eę]|\bnie\s+startuje|\bnie\s+wstaje|\bnie\s+posta?\b|\bno\s+post\b"
    r"|\bdla\s+majsterkowicz\w*|\bspalon[yaeą]\b|\bzalan[yaeą]\b|\bp[eę]kni[eę]t\w*|\bwadliw\w*|\b(?:ma|posiada|z)\s+wad[aęą]\b|\bwad[aą]\s+fabryczn"
    r"|\bnie\s+odpala\w*|\bzwiesza\s+si[eę]|\bzawiesza\s+si[eę]|\bwy[lł][aą]cza\s+si[eę]|\brestartuje\s+si[eę]"
    r"|\bprzegrzewa\s+si[eę]|\bbluescreen\w*|\bbsod\b|\bb[lł][aą]d\w*\s+(kod\w*\s+)?43\b|\bcode\s+43\b|\berror\s+43\b"
    r"|\bpasy\s+na\s+ekranie|\bkrzaczki\b"
    # naprawa / serwis / nieznany stan
    r"|\bdo\s+naprawy\b|\bdo\s+serwisu\b|\bnaprawa\b|\bpo\s+naprawie\b|\bnaprawian\w*|\bby[lł]a?\s+naprawian\w*|\breball\w*"
    r"|\bdo\s+wymiany\b|\bna\s+cz[eę][sś]ci\b|\bnie\s*testowan\w*|\bniesprawdzon\w*|\bstan\s+nieznany\b|\bbez\s+gwarancji\s+dzia[lł]ania"
    r"|\bsprzedaj[eę]\s+jak\s+jest\b|\bw\s+stanie\s+jak\s+na\s+zdj\w*\s+bez\s+gwarancji|\bjako\s+uszkodzon\w*"
)
# "idealny do naprawy laptopa", "na części do innego komputera", "naprawa komputerów" (usługa) – przedmiot nie jest zepsuty
REPAIR_OF_SOMETHING_ELSE = re.compile(
    r"^\s*(?:i\s+|lub\s+|albo\s+)?(?:\w+\s+){0,2}?(laptop\w*|komputer\w*|telefon\w*|konsol\w*|sprz[eę]t\w*|starsz\w*|inn\w*|"
    r"swoj\w*|twoj\w*|pc\b|rozbudow\w*|modernizac\w*|przywracani\w*|zamienn\w*|star\w*|jednordzen\w*)")
# "uszkodzone opakowanie/pudełko", "nie działa ze zwykłymi płytami" (zgodność), "rozebrałem go na części" (źródło)
AFTER_NOT_ITEM = re.compile(r"^\s*(opakowani\w*|pude[lł]\w*|karton\w*|folia|z\s|ze\s|na\s+zwyk|w\s+zwyk|ze\s+zwyk)")
BEFORE_SOURCE = re.compile(r"(rozebra\w*|rozkr[eę]c\w*|rozbier\w*|rozk[lł]ad\w*)\s+(\w+\s+){0,3}$")
# "z laptopa z uszkodzoną matrycą", "z uszkodzonego" – źródło części
Z_BEFORE = re.compile(r"\bz\s+$")
# SMART: liczy się tylko niezerowa liczba ("19 sektorów realokowanych", "bad sectory: 3"), nie "realokowane: 0"
SMART = re.compile(r"\brealokowan\w*|\bbad\s*[- ]?sector\w*|\buszkodzon\w*\s+sektor\w*|\bsektor\w*\s+uszkodzon\w*")
# przed: "nie jest uszkodzony", "bez artefaktów", "nigdy nie zalany", "zero"
NEG_BEFORE = re.compile(r"(?:\bnie\b|\bbez\b|\bbrak\w*|\b[zż]adn\w*|\bzero\w*|\bani\b|\bnigdy\b|\bwolny\s+od\b)[^.!?\n]{0,35}$")
# po: "artefaktów brak", "artefaktów – żadnych"
NEG_AFTER = re.compile(r"^\W{0,4}(?:brak\b|nie\s+ma\b|nie\s+posiada|[zż]adn|zero\b|\b0\b)")
# „uszkodzone bloki: 0”, „uszkodzonych sektorów = 0” – wynik testu, nie uszkodzenie
ZERO_AFTER = re.compile(r"^\s*(?:\w+\s+){0,2}\w*\s*[:=]\s*0\b")
# "z komputera, który nie działa", "desktop, na którym była używana, nie działa" – mowa o źródle, nie o części
# warunki zwrotu ("jeśli nie działa – zwrot"), naprawione wcześniej ("wymieniono uszkodzone termopady"),
# poprzedni egzemplarz ("za poprzedni uszkodzony model"), źródło ("z laptopa z uszkodzoną matrycą")
CONTEXT_BEFORE = re.compile(r"(je[zż]eli|je[sś]li|gdyby|w\s+razie|mo[zż]e\s+u|zwrot|wymien\w*|wymian\w*|naprawi\w*|"
                            r"poprzedn\w*|zamiast|by[lł]a\s+uszk|r[eę]kojm\w*|mog[aą]\s+wyst\w*)[^.!?\n]{0,30}$")
SOURCE_BEFORE = re.compile(r"(komputer\w*|laptop\w*|desktop\w*|\bpc\b|p[lł]yt\w*|zestaw\w*|kt[oó]r\w*)[^.!?\n]{0,30}$")


def damage_reason(text: str | None) -> str | None:
    """Fragment tekstu, który zdecydował o "uszkodzony" (do pokazania w panelu)."""
    t = (text or "")
    if not damaged_in_text(t):
        return None
    low = t.lower()
    for m in list(DAMAGE.finditer(low)) + list(SMART.finditer(low)):
        if damaged_in_text(low[max(0, m.start() - 60):m.end() + 40]):
            a, b = max(0, m.start() - 45), min(len(t), m.end() + 45)
            return ("…" if a else "") + " ".join(t[a:b].split()) + ("…" if b < len(t) else "")
    return None


def damaged_in_text(text: str | None) -> bool:
    t = (text or "").lower()
    for m in DAMAGE.finditer(t):
        before = t[max(0, m.start() - 40):m.start()]
        after = t[m.end():m.end() + 25]
        if NEG_BEFORE.search(before) or NEG_AFTER.search(after) or ZERO_AFTER.search(after):
            continue
        if m.group().startswith("nie") and SOURCE_BEFORE.search(before):
            continue
        if CONTEXT_BEFORE.search(before):
            continue
        g = m.group()
        if g.startswith("uszkodzon") and (Z_BEFORE.search(before) or AFTER_NOT_ITEM.search(after)):
            continue
        if g.startswith("nie") and AFTER_NOT_ITEM.search(after):
            continue
        if g.startswith("na") and BEFORE_SOURCE.search(before):
            continue
        if re.match(r"(do\s+naprawy|do\s+serwisu|naprawa|na\s+cz|do\s+wymiany)", g) and REPAIR_OF_SOMETHING_ELSE.search(after):
            continue
        if re.match(r"(do\s+naprawy|do\s+serwisu|naprawa)", g) and re.search(r"(idealn|przyda|przydatn|dobry|dobra|"
                                                                            r"[sś]wietn|nadaj\w*\s+si[eę]\s+do\s+napraw\w*\s+\w+)", before[-25:]):
            continue
        return True
    for m in SMART.finditer(t):
        before, after = t[max(0, m.start() - 14):m.start()], t[m.end():m.end() + 22]
        if re.search(r"\b[1-9]\d*\s*\D{0,3}$", before) or re.search(r"^[^\d.!?\n]{0,14}\b[1-9]\d*\b", after):
            if not re.search(r"(?:\b0\b|zero|brak|[zż]adn)", before + after[:8]):
                return True
    return False


# Karty co najmniej na poziomie GTX 1060 (3 GB). Wszystko inne (i nierozpoznane) = slaba_karta.
GPU_OK = re.compile(
    r"^(GTX (1060|1070|1080|1660|1650 Super)\b"
    r"|RTX [2-5]0[5-9]0"
    r"|RX (470|480|570|580|590|55\d0|56\d0|57\d0|66\d0|67\d0|68\d0|69\d0|76\d0|77\d0|78\d0|79\d0|90[6-7]0)\b"
    r"|Vega (56|64)|Radeon VII"
    r"|Arc (A5|A7|B5|B7)\d\d)"
)


def gpu_ok(chip: str | None) -> bool:
    return bool(chip) and bool(GPU_OK.match(chip))


OLD_CPU = re.compile(
    r"^(Intel (i[3579]-[2-5]\d{3}|Core 2|Pentium|Celeron|Xeon (E5-\d{4}( v[1-4])?|E3-\d{4}( v[1-4])?|X\d{4}|W\d{4}|E\d{4}))"
    r"|AMD (Athlon|Phenom|FX-|Sempron|A\d{1,2}-))"
)


def old_cpu(key: str | None) -> bool:
    return bool(key) and bool(OLD_CPU.match(key))


def old_cheap(profile: str, f: dict, price, cfg: dict) -> bool:
    """Old AND very cheap: below the per-profile price limit and old/small by its features."""
    lim = (cfg.get("stary_tani") or {})
    if not price or price <= 1:
        return False
    if profile == "dyski":
        cap = f.get("capacity_gb") or 0
        small = (cap and ((f.get("is_ssd") and cap < 240) or (not f.get("is_ssd") and cap < 1000)))
        return bool(small) and price < lim.get("dyski_max_zl", 100)
    if profile == "procesory":
        return old_cpu(f.get("model_key")) and price < lim.get("procesory_max_zl", 150)
    if profile == "ram":
        ddr = (f.get("disk_type") or "") + " " + (f.get("model_key") or "")
        return bool(re.search(r"DDR[23]\b", ddr)) and price < lim.get("ram_max_zl", 100)
    if profile == "komputery":
        ex = f.get("extra") or {}
        cpu = ex.get("cpu_key")
        cpu = cpu if not cpu or cpu.startswith(("Intel", "AMD")) else (
            ("Intel " if re.match(r"(i[3579]|Core|Pentium|Celeron|Xeon)", cpu) else "AMD ") + cpu)
        if not ex.get("gpu_key") and (old_cpu(cpu) or not cpu):
            return True                                  # biurowy złom: stary procesor i bez karty – w każdej cenie
        return (old_cpu(cpu) or not cpu) and price < lim.get("komputery_max_zl", 400)
    if profile == "plyty_glowne":                        # stare platformy (DDR2/DDR3: LGA775…LGA1150, AM3+, FM2) i retro
        ex = f.get("extra") or {}
        stara = (ex.get("rodzaj") == "retro" or (f.get("disk_type") or ex.get("socket") or "") in OLD_BOARD_SOCKETS)
        return stara and price < lim.get("plyty_max_zl", 120)
    return False


OLD_BOARD_SOCKETS = {"LGA775", "LGA1156", "LGA1366", "LGA1155", "LGA1150", "LGA2011", "AM3+", "FM2", "FM2+", "FM1",
                     "Socket 478"}


# Karty z co najmniej 6 GB VRAM mają absolutny priorytet na listach. Gdy VRAM nie podano, a układ
# występuje wyłącznie w wersjach 6 GB+ (RTX 2060 i nowsze, GTX 1070/1080/1660, RX 5600+/6600+...), też się liczy.
VRAM6_CHIPS = re.compile(
    r"^(RTX [2-5]0[6-9]0|RTX [3-5]050"
    r"|GTX (1070|1080|1660)"
    r"|RX (56\d0|57\d0|66\d0|67\d0|68\d0|69\d0|76\d0|77\d0|78\d0|79\d0|90[6-7]0)\b"
    r"|Vega (56|64)|Radeon VII|Arc (A7\d\d|B5\d\d|B7\d\d))"
)


def vram6(chip: str | None, vram_gb) -> bool:
    try:
        if vram_gb is not None and vram_gb == vram_gb:            # podane (nie NaN)
            return float(vram_gb) >= 6
    except (TypeError, ValueError):
        pass
    return bool(chip) and bool(VRAM6_CHIPS.match(chip))


# Flagi wykluczające ofertę ze "Możliwie opłacalnych" (panel) i z kanału #mozliwie-oplacalne (Discord)
HOT_BAD = {"uszkodzony", "uszkodzony_opis", "slaba_karta", "stary_tani", "karta_koparkowa", "karta_laptopowa", "handlarz",
           "podejrzana", "podrobka", "podrobka_wg_zdjec", "kilka_sztuk", "cena_za_komplet", "zuzyty",
           "niezgodnosc_pojemnosc", "niezgodnosc_model",
           "ai_odpusc", "ai_negocjuj",
           "maly_zysk", "ai_wstepnie_nie",
           "sa_tansze",                        # ten sam model taniej na OLX (src/wycena.py, odrzuc_gdy_tanszych)
           "za_drogi"}                         # powyżej swietne.max_cena_zl (5000 zł) – za drogi sprzęt     # ai_wstepnie_nie: odrzucona w szybkiej selekcji listy (ranking.py)                         # tani sprzęt z małym zyskiem w zł (src/wycena.py, min_zysk_zl)          # agent AI: nieopłacalne przy obecnej cenie (src/wycena.apply_ai)


# Oferty chowane w panelu (Świeże, Oferty, Szukaj) – JEDEN zbiór (D-3, 29.11): dawne panel/oferty.WATPLIWE ∪
# agent_czat.WATPLIWE + odrzucone przez agenta AI (D-2). Widoczne po „pokaż ukryte”. Bez „sa_tansze”/„maly_zysk” –
# to sygnały werdyktu w wierszu, nie powody chowania. Kanały Discorda i ranking dalej używają HOT_BAD.
UKRYTE_W_PANELU = {"uszkodzony", "uszkodzony_opis", "podejrzana", "podrobka", "podrobka_wg_zdjec", "zuzyty",
                   "kilka_sztuk", "cena_za_komplet", "niekompletny", "slaba_karta", "stary_tani", "karta_koparkowa",
                   "karta_laptopowa", "handlarz", "ai_odpusc"}
PODEJRZANIE_TANIO_PCT = -65        # vs rynek, % – taniej o ponad tyle = zwykle część, akcesorium albo oszustwo (ukryte)
# powód ukrycia do podpisu „ukryto N: …” – pierwszy pasujący (kolejność = ważność)
UKRYTE_POWODY = [("odrzucone przez AI", {"ai_odpusc"}), ("handlarze", {"handlarz"}), ("stary tani", {"stary_tani"}),
                 ("uszkodzone/zużyte", {"uszkodzony", "uszkodzony_opis", "zuzyty"}),
                 ("podróbki/podejrzane", {"podrobka", "podrobka_wg_zdjec", "podejrzana"}),
                 ("komplety/kilka sztuk", {"kilka_sztuk", "cena_za_komplet", "niekompletny"}),
                 ("słabe/koparki/z laptopa", {"slaba_karta", "karta_koparkowa", "karta_laptopowa"})]


# ---------------- haczyki w opisie (asystent / agent AI) ----------------
# Rzeczy, które sprzedający pisze dopiero w opisie, a które zmieniają ofertę. Uszkodzenia łapie damaged_in_text
# (flaga uszkodzony_opis – takie oferty i tak są ukryte); tu reszta. Zaprzeczenia („nigdy nie była w koparce”,
# „bez przedpłat”) są pomijane tak samo jak przy uszkodzeniach (NEG_BEFORE / NEG_AFTER).
HACZYKI = {
    "pracowała w koparce": r"\bkopa[lł]\w*|\bw\s+koparce|\bz\s+koparki|\bkoparkow\w*|\bmining\w*|\bminingu",
    "sprzedaje samo pudełko / sam box": r"\bsamo\s+pude[lł]\w*|\bsam\s+box\b|\btylko\s+(?:pude[lł]\w*|box\w*|opakowani\w*)"
                                        r"|\bpude[lł]ko\s+po\s+(?:karcie|procesorze)(?!\s+gratis)",
    "zamiana / kupię zamiast sprzedaży": r"\bkupi[eę]\b|\bzamieni[eę]\b|\bwy[lł][aą]cznie\s+zamian|\btylko\s+zamian",
    "część już sprzedana / rezerwacja": r"\bju[zż]\s+sprzedan\w*|\bzosta[lł]\w*\s+(?:ju[zż]\s+)?sprzedan\w*"
                                        r"|\brezerwacja\s+(?:do|dla|na)\b|\[rezerwacja\]|\brezerwacja\s*!|\bzarezerwowan\w*"
                                        r"|\bog[lł]oszenie\s+nieaktualn\w*",
    "cena za sztukę / za komplet – sprawdź, czego dotyczy cena": r"\bcena\s+za\s+(?:sztuk|szt\b|1\s*szt|jedn)\w*"
                                                                r"|\bcena\s+za\s+(?:komplet|ca[lł]o[sś][cć]|zestaw)",
    "tylko przedpłata (ryzyko oszustwa)": r"\btylko\s+przedp[lł]at\w*|\bwy[lł][aą]cznie\s+przedp[lł]at\w*"
                                          r"|\bjedynie\s+(?:za\s+)?przedp[lł]at\w*|\bzaliczk\w*",
    "zmieniony BIOS / modyfikacje": r"\bwgran\w*\s+(?:inny\s+|zmodyfikowany\s+)?bios|\bbios\s+mod\b|\bzmodyfikowan\w*\s+bios"
                                    r"|\bshunt\s*mod|\bundervolt\w*\s+na\s+sta[lł]e",
    "bez chłodzenia / niekompletna": r"\bbez\s+(?:ch[lł]odzeni\w*|wentylator\w*|radiator\w*|backplate\w*)\b"
                                     r"|\bbrak\s+(?:wentylator\w*|ch[lł]odzeni\w*|radiator\w*|jednego\s+wentylator\w*)",
    "po naprawie / serwisie": r"\bpo\s+naprawie\b|\bby[lł]a?\s+naprawian\w*|\bpo\s+serwisie\b|\breball\w*",
    "zdjęcia poglądowe / nie ten egzemplarz": r"\bzdj[eę]ci\w*\s+pogl[aą]dow\w*|\bzdj[eę]ci\w*\s+z\s+internetu"
                                              r"|\bzdj[eę]ci\w*\s+(?:s[aą]\s+)?(?:ze\s+strony|katalogow\w*)",
}
_HACZYKI_RX = {k: re.compile(v) for k, v in HACZYKI.items()}
# poważne = oferta nie powinna być polecana jako okazja (asystent pokazuje ją osobno, z cytatem);
# reszta = uwaga do przeczytania (cena za sztukę, po serwisie, zamiana obok sprzedaży…)
POWAZNE = {"uszkodzenie wspomniane w opisie", "pracowała w koparce", "sprzedaje samo pudełko / sam box",
           "część już sprzedana / rezerwacja", "tylko przedpłata (ryzyko oszustwa)",
           "zdjęcia poglądowe / nie ten egzemplarz"}
TYLKO_KARTY = {"bez chłodzenia / niekompletna"}             # procesor „bez chłodzenia” to norma (OEM / tray)


def haczyki(text: str | None, profil: str | None = None) -> list[dict]:
    """Haczyki w opisie: [{"co": nazwa, "cytat": "…fragment opisu…", "powazny": bool}] (bez zaprzeczonych).
    Uszkodzenie z opisu (damaged_in_text) idzie na początek jako „uszkodzenie wspomniane w opisie”."""
    t = text or ""
    low = t.lower()
    out = []
    if damaged_in_text(t):
        out.append({"co": "uszkodzenie wspomniane w opisie", "cytat": damage_reason(t) or "", "powazny": True})
    for co, rx in _HACZYKI_RX.items():
        if co in TYLKO_KARTY and profil != "karty_graficzne":
            continue
        for m in rx.finditer(low):
            before, after = low[max(0, m.start() - 40):m.start()], low[m.end():m.end() + 25]
            if NEG_BEFORE.search(before) or NEG_AFTER.search(after):
                continue
            a, b = max(0, m.start() - 50), min(len(t), m.end() + 50)
            out.append({"co": co, "cytat": ("…" if a else "") + " ".join(t[a:b].split()) + ("…" if b < len(t) else ""),
                        "powazny": co in POWAZNE})
            break
    return out
