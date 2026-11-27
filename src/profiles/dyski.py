"""Profile "dyski": what an offer from the disk categories actually is.

Decisions are based mainly on the TITLE. OLX's "Rodzaj dysku" param is only a hint:
on real data it is wrong surprisingly often (mounting frames tagged "SSD",
plain HDDs tagged "Dysk zewnętrzny SSD", servers tagged "SSD").

Main rule: what is mentioned FIRST in the title is what is being sold.
"Dysk SAS 600GB + kieszeń" is a disk; "Kieszeń do dysku SAS" is an accessory.

kind:
    ssd, hdd                 - a disk (is_target = 1)
    akcesorium               - enclosure, caddy, adapter, heatsink, cable, frame...
    sprzet                   - laptop, PC, server, NAS, console (disk inside)
    zestaw                   - motherboard / CPU / RAM ... sold together with a disk
    inne                     - not computer storage at all (lamps, LEGO, Zip, SD cards)
    do_sprawdzenia           - ambiguous, look at it by hand
flags: zewnetrzny, uszkodzony, kilka_sztuk, z_dodatkami, brak_pojemnosci
"""
import re

from .wspolne import is_wanted

# --- słowa kluczowe (małe litery; to są wyrażenia regularne) ----------------
# Modele dysków rozpoznawalne bez słowa "dysk" (numery katalogowe i serie).
HDD_MODEL = (r"\bst ?\d{2,5}[a-z]{1,4}\d*|\bwd(?!s)\d{2,5}[a-z]{2,6}\d*\b|\bh[dt][st]\d{3,}|\bmk\d{4}|"
             r"\bmq0\d|\bdt01|\bhdw[a-z]\d|\bhd\d{3}[a-z]{2}\b|\bhm\d{3}[a-z]{2}\b|\bsp\d{4}[a-z]?\b|maxtor|"
             r"quantum|medalist|barracuda|caviar|ironwolf|skyhawk|\bexos\b|ultrastar|deskstar|travelstar|"
             r"constellation|\bpur[xz]\b|wd purple|\b\d[.,]\dk\b")
SSD_MODEL = (r"\bsn\d{3}x?\b|mx500|bx500|\ba[24]00{1,2}\b|\bnv[1-3]\b|\bkc\d{3,4}\b|\b9[789]0 ?(pro|evo|plus)|"
             r"\b8[56]0 ?(pro|evo|qvo)|\b870 ?(evo|qvo)|\bmp\d{3}\b|optane|\bpm9\d\d|\bsu\d{3}\b|\bsx\d{4}\b|"
             r"\bpx\d{3}\b|\bcs900\b|\bvp4300|\bt[579] ?(evo|shield)?\b(?=.*\d ?tb|.*ssd)")
# Silne słowa "to jest dysk".
DISK = r"\bdysk|\bdyski|\bssd|\bhdd|\bnvme|(?<![#\w])m\.?2\b|\bmsata|\btward[ye]|\bsas\b|\bsata\b"
# Marki dysków: liczą się jako "dysk" tylko gdy w tytule jest też pojemność.
BRANDS = (r"\b(western digital|wd|seagate|toshiba|samsung|kingstone?|crucial|lexar|goodram|adata|"
          r"sandisk|hitachi|hgst|micron|hynix|sk hynix|verbatim|patriot|silicon power|transcend|"
          r"pny|corsair|plextor|teamgroup|team group|kioxia|intenso|apacer|fujitsu)\b")
ACCESSORY = (r"obudow|kiesze[nń]|adapter|przej[sś]ci[oó]wk|radiator|ch[lł]odz|heatsink|sanki|ramk[aię]|"
             r"szyn[ya]|caddy|ta[sś]m[aęy]|tasiemk|kabel|kable|\bprzew[oó]d(y|em)?\b|konektor|z[lł][aą]cz|"
             r"[sś]rub|mocowan|uchwyt|zatok|stacj[aię] dokuj|docking|czytnik|klonowar|kontroler|"
             r"karta (adapter|rozszerze)|kart[ay] rozszerze|hyper m\.?2|upgrade kit|zestaw monta|backplane|"
             r"\brack\b|\bcage\b|\bbay\b|enclosure|wn[eę]k|tray\b|tack[aię]|naklej|koszyk|elektronik[ai]? (do|od) dysk|"
             r"\bpcb\b")
SYSTEM = (r"laptop|notebook|ultrabook|komputer|\bpc\b|serwer(?!ow)|server|\bnas\b|synology|qnap|macbook|"
          r"imac|mac mini|playstation|\bps[345]\b|xbox|konsol|steam deck|rog ally|\bclaw\b|mini ?pc|optiplex|"
          r"thinkpad|thinkcentre|elitebook|elitedesk|probook|latitude|precision|proliant|poweredge|tablet|"
          r"surface|chromebook|all.?in.?one|stacja robocza|workstation|vostro|inspiron|ideapad|"
          r"p[oó][lł]k[aię] dyskow|macierz|\bjbod\b|my cloud")
BUNDLE = (r"p[lł]yt[aęy] g[lł][oó]wn|procesor|\bcpu\b|\bi[3579][- ]?\d{3,5}|ryzen|xeon|\brtx\b|\bgtx\b|"
          r"radeon|karta graficzna|\bddr[2-5]?\b|pami[eę][cć] ram|\bram\b|so-?dimm|\bdimm|\bkvr\d|zasilacz|"
          r"bateri|akumulator")
OTHER = (r"oprawa|\blamp|\bled\b|kart[aey] (sd|cf|pami)|\bsd\b|micro ?sd|\bcf\b|pendrive|\bdvd\b|\bcd\b|"
         r"blu-?ray|nap[eę]d|kaset|magnetoopty")
# "Dyski" Zip, kasety RDX, LEGO itd.: nie dyski komputerowe, gdziekolwiek w tytule.
NOT_STORAGE = r"\bzip\b|dyskietk|floppy|\brdx\b|cartridge|\blego\b|downlight|magnetoopty"
# Kości RAM (marka + pojemność wyglądają jak dysk: "4GB Kingston KVR800...").
RAM_CODE = r"\bkvr\d|so-?dimm|\bdimm\b|\budimm|\brdimm"
# Rodzaj dysku z tytułu.
SSD_HINT = r"\bssd|nvme|(?<![#\w])m\.?2\b|msata|pcie|\bevo\b|" + SSD_MODEL
HDD_HINT = (r"\bhdd|\btward[ye]|talerz|\d{4} ?rpm|\brpm\b|\b(5400|5900|7200)(?!\d)|\b1[05]k\b|\bide\b|"
            r"\bpata\b|\bscsi\b|\beide\b|" + HDD_MODEL)
EXTERNAL = (r"zewn[eę]trzn|przeno[sś]n|\busb\b|portable|pocket|\bt[579]\b|passport|\belements\b|"
            r"expansion|shield|store ?'?n'? ?go|for mac")
DAMAGED = r"uszkodz|na cz[eę][sś]ci|bad ?sektor|zablokowan|nie dzia[lł]|dawc|niesprawn|nie wykrywa|z[lł]om"
# Sprzedawca sam przyznaje, że to nie oryginał.
FAKE = r"zamiennik|chi[nń]sk|replik|podr[oó]bk|\bkopia\b|no.?name|\bfake\b|nieoryginaln"
# "2x", "4 szt." = kilka sztuk; "x4" NIE (to linie PCIe: "M.2 PCIe x4").
MANY = r"\b([2-9]|\d{2})\s*(x|szt\.?|sztuk)\b|\bdyski\b|komplet|pakiet|\bzestaw \d"
INCLUDED = r"\+\s*(dysk|ssd|hdd)|\bz dyskiem|wraz z dyskiem|\bdysk(iem|i)? \w*\s?\d+\s?(gb|tb)"
# Pojemność: "500GB", "1 TB", "2T", "750 gig". NIE prędkość ("10 Gb/s", "5Gbps") i NIE "6G" (SATA 6 Gb/s).
#             Samo "G" liczy się tylko po liczbie 3-4 cyfrowej ("160G", "500 G"), nie "6G"/"12G".
#             Liczba po myślniku to kod modelu ("HD-770G"), nie pojemność.
CAPACITY = r"(?<!-)\b(\d+(?:[.,]\d+)?)\s?(tb|gb|t|mb|gig|(?<=\d{3})g|(?<=\d{3} )g)\b(?!\s?/\s?s|ps)"


def _first(pattern: str, t: str) -> int:
    m = re.search(pattern, t)
    return m.start() if m else 10**6


def _any(pattern: str, t: str) -> bool:
    return re.search(pattern, t) is not None


def capacities_gb(t: str) -> list[float]:
    """Distinct capacities in the title, in GB. "1TB" = "1000GB", "500GB" ~ "512GB"."""
    vals = []
    for num, unit in re.findall(CAPACITY, t):
        if unit == "mb":
            continue
        gb = float(num.replace(",", ".")) * (1000 if unit in ("tb", "t") else 1)
        if gb <= 0:
            continue                             # "0 GB" w opisie
        if not any(abs(gb - v) / max(gb, v) < 0.1 for v in vals):
            vals.append(gb)
    return vals


def _flags(t: str, disk_param: str, condition: str | None, has_cap: bool) -> list[str]:
    flags = []
    internal = _any(r"(?<![#\w])m\.?2\b|nvme|\bsata\b|2[,.]5|3[,.]5|msata|\bsas\b", t)
    if _any(EXTERNAL, t) or ("zewn" in disk_param and not internal):
        flags.append("zewnetrzny")
    if _any(DAMAGED, t) or (condition or "").lower().startswith("uszkodz"):
        flags.append("uszkodzony")
    if _any(MANY, t) or len(capacities_gb(t)) > 1:
        flags.append("kilka_sztuk")
    if _any(FAKE, t):
        flags.append("podrobka")
    if not has_cap:
        flags.append("brak_pojemnosci")
    return flags


def classify(title: str, description: str = "", category_id: int | None = None,
             disk_param: str | None = None, condition: str | None = None) -> dict:
    t = " " + (title or "").lower() + " "
    desc = (description or "").lower()
    has_cap = _any(CAPACITY, t)
    flags: list[str] = []
    NONE = 10**6

    # Marka liczy się jako dysk, gdy obok jest pojemność albo cecha dysku ("Seagate 7200 160G").
    brand_ok = has_cap or _any(r"\b(5400|5900|7200)(?!\d)|\d{4} ?rpm|nvme|pcie", t)
    p_disk = min(_first(DISK, t), _first(HDD_MODEL, t), _first(SSD_MODEL, t),
                 _first(BRANDS, t) if brand_ok else NONE)
    p_acc, p_sys, p_bun, p_oth = (_first(x, t) for x in (ACCESSORY, SYSTEM, BUNDLE, OTHER))

    def out(kind, reason):
        return {"kind": kind, "is_target": int(kind in ("ssd", "hdd")), "reason": reason, "flags": flags}

    # 0. Ktoś kupuje, a nie sprzedaje ("Kupię dysk SSD", "Skup dysków").
    if is_wanted(title):
        return out("kupie", "ogłoszenie kupna, nie sprzedaży")
    # Zip, RDX, LEGO...: nie dyski komputerowe, nawet jeśli tytuł zaczyna się od "Dyski".
    if _any(NOT_STORAGE, t):
        return out("inne", "to nie jest dysk komputerowy (Zip/RDX/dyskietka/...)")
    if _any(RAM_CODE, t) and _first(DISK, t) == NONE:
        return out("zestaw", "pamięć RAM, nie dysk")

    # 1. Nic dyskowego w tytule.
    if p_disk == NONE:
        if p_acc < NONE:
            return out("akcesorium", "akcesorium, brak słowa 'dysk' w tytule")
        if p_sys < NONE:
            return out("sprzet", "sprzęt, brak słowa 'dysk' w tytule")
        if p_bun < NONE:
            return out("zestaw", "inne podzespoły, brak słowa 'dysk' w tytule")
        return out("inne", "brak słowa 'dysk', modelu ani pojemności w tytule")

    # 2. Akcesorium przed dyskiem i bez pojemności = akcesorium, nawet jeśli wcześniej
    #    jest nazwa laptopa ("Dell Inspiron 15 - Adapter dysku HDD/SSD").
    if p_acc < p_disk and not has_cap:
        return out("akcesorium", "tytuł zaczyna się od akcesorium")

    # 3. Coś innego wymienione PRZED dyskiem = to jest sprzedawane (decyduje to, co pierwsze).
    first = min(p_oth, p_sys, p_bun, p_acc)
    if first < p_disk:
        if first == p_acc:
            if _any(INCLUDED, t):
                flags.append("z_dodatkami")      # "Kieszeń + dysk SAS 146GB"
            else:
                return out("do_sprawdzenia", "akcesorium z pojemnością w tytule: dysk w zestawie czy tylko maks. obsługiwana pojemność?")
        elif first == p_oth:
            return out("inne", "tytuł zaczyna się od czegoś, co nie jest dyskiem")
        elif first == p_sys:
            return out("sprzet", "tytuł zaczyna się od sprzętu (laptop/PC/serwer/NAS/konsola)")
        else:
            if p_sys < NONE:                     # "Lenovo i7 ... 8gb ram SSD ... laptop"
                return out("sprzet", "sprzęt (laptop/PC/...) z wymienionymi podzespołami")
            return out("zestaw", "tytuł zaczyna się od innego podzespołu (płyta/CPU/RAM...)")
    elif p_acc < NONE and not has_cap:
        return out("akcesorium", "akcesorium do dysku (brak pojemności w tytule)")
    if min(p_acc, p_bun, p_oth, p_sys) < NONE and "z_dodatkami" not in flags:
        flags.append("z_dodatkami")              # "Dysk 500GB + radiator", "... + karta SD"

    # 4. To jest dysk: flagi, potem SSD czy HDD?
    p = (disk_param or "").lower()
    flags += _flags(t, p, condition, has_cap)
    ssd_t, hdd_t = _any(SSD_HINT, t), _any(HDD_HINT, t)
    if ssd_t and not hdd_t:
        return out("ssd", "SSD z tytułu")
    if hdd_t and not ssd_t:
        return out("hdd", "HDD z tytułu")
    if not ssd_t and not hdd_t:
        ssd_d, hdd_d = _any(SSD_HINT, desc), _any(HDD_HINT, desc)
        if ssd_d != hdd_d:
            return out("ssd", "SSD z opisu") if ssd_d else out("hdd", "HDD z opisu")
        caps = capacities_gb(t)
        if caps and max(caps) >= 10000:
            return out("hdd", "HDD: 10 TB i więcej (takich SSD prawie nie ma na OLX)")
    if "ssd" in p or "hdd" in p:
        flags.append("typ_niepewny")             # parametr OLX bywa błędny
        if "ssd" in p:
            return out("ssd", "SSD z parametru OLX (tytuł niejednoznaczny)")
        return out("hdd", "HDD z parametru OLX (tytuł niejednoznaczny)")
    return out("do_sprawdzenia", "nie wiadomo, czy SSD, czy HDD")
