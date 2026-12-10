"""Propozycje wiadomości do sprzedawców (z negocjacją ceny) – Ty zatwierdzasz, Tampermonkey wkleja, Ty wysyłasz.

Bot NIGDY nie wysyła wiadomości sam: zatwierdzony tekst trafia do tabeli `wiadomosci`, a skrypt na stronie
ogłoszenia OLX wpisuje go w okno czatu – przycisk „Wyślij” klikasz Ty.

Cena propozycji (config.yaml -> negocjacje):
  - znana mediana rynku (ten sam model; dyski: zł/TB tego typu):
      oferta drożej niż rynek  -> propozycja ≈ 90% mediany (z uzasadnieniem "podobne chodzą po ~X zł")
      oferta już tania         -> skromny upust ≈ 6–7% (nie zrazić sprzedawcy przy dobrej cenie)
  - bez mediany              -> ≈ 10% mniej
  - nigdy poniżej 80% ceny (żeby nie obrażać) i zaokrąglone "po ludzku" (5 / 10 / 50 zł)
Pytania tylko o to, czego brakuje w opisie (SMART dysku, koparka, MemTest, zasilacz…).
"""
import hashlib
import json
import re
import sqlite3
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS wiadomosci (
    offer_id   INTEGER PRIMARY KEY REFERENCES offers(id),
    tekst      TEXT NOT NULL,
    cena       REAL,                 -- proponowana cena (NULL = bez negocjacji)
    status     TEXT NOT NULL,        -- zatwierdzona / wklejona
    updated_at TEXT NOT NULL
);
"""


def ensure(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)


def _cfg() -> dict:
    try:
        from .score import load_config
        return load_config().get("negocjacje") or {}
    except Exception:          # noqa: BLE001
        return {}


def _round_down(v: float) -> int:
    step = 5 if v < 200 else 10 if v < 1000 else 50
    return int(v // step * step)


def propose_price(price, median=None) -> int | None:
    """Proponowana cena albo None, gdy nie ma sensu się targować (różnica kilku złotych)."""
    if not price or price <= 0:
        return None
    c = _cfg()
    floor = price * c.get("min_proc_ceny", 80) / 100
    if median and median > 0:
        if price > median * 0.92:                                    # drożej niż rynek albo równo z rynkiem
            target = min(price * 0.92, median * c.get("cel_proc_mediany", 90) / 100)
        else:                                                         # już tanio – mały upust
            target = price * (1 - c.get("upust_gdy_tanio_proc", 7) / 100)
    else:
        target = price * (1 - c.get("upust_bez_mediany_proc", 10) / 100)
    target = _round_down(max(target, floor))
    return target if target <= price - max(5, price * 0.02) else None


def _has(desc: str, pattern: str) -> bool:
    return bool(re.search(pattern, (desc or "").lower()))


def generate(o: dict, desc: str | None, target: int | None = None) -> tuple[str, int | None]:
    """o: oferta z panelu (profile, title, price, market_median, rabat, przesylka, lokalnie, city, model_key…)."""
    price, prof = o.get("price"), o.get("profile")
    median = o.get("market_median")
    if not median and o.get("rabat") is not None and price:          # dyski: mediana z zł/TB typu
        try:
            median = price / (1 + float(o["rabat"]) / 100)
        except (TypeError, ValueError, ZeroDivisionError):
            median = None
    target = int(target) if target else propose_price(price, median)   # 🏠 Dziś podaje cenę docelową okazji
    h = int(hashlib.md5(str(o.get("id")).encode()).hexdigest(), 16)  # stały, ale różny wybór zwrotów
    pick = lambda opts: opts[h % len(opts)]

    lines = [pick(["Dzień dobry,", "Cześć,", "Witam,"])]
    what = o.get("model_key") or re.sub(r"\s+", " ", o.get("title") or "")[:60]
    lines.append(pick([f"jestem zainteresowany ofertą ({what}).", f"piszę w sprawie ogłoszenia: {what}.",
                       f"interesuje mnie {what} z Pana/Pani ogłoszenia."]))
    q = []
    if prof == "dyski" and not _has(desc, r"crystal|smart|kondycj|godzin\w* pracy|health|hd ?tune|victoria"):
        q.append("Czy mógłbym prosić o zrzut z CrystalDiskInfo (kondycja, godziny pracy, realokowane sektory)?")
    if prof == "karty_graficzne":
        if not _has(desc, r"kopark|kopani|mining|krypto"):
            q.append("Czy karta pracowała w koparce?")
        if not _has(desc, r"temperatur|furmark|°c|stopni|benchmark|3dmark|testowan"):
            q.append("Jakie ma temperatury pod obciążeniem i czy była niedawno testowana w grach?")
    if prof == "procesory" and not _has(desc, r"pin|n[oó][zż]k|ihs|podkr[eę]c|oc\b"):
        q.append("Czy piny są proste i czy procesor był podkręcany?")
    if prof == "ram" and not _has(desc, r"memtest|testowan|przetestowan"):
        q.append("Czy kości przechodzą MemTest bez błędów?")
    if prof == "plyty_glowne":
        if not _has(desc, r"pin|n[oó][zż]k|gniazd|socket"):
            q.append("Czy piny w gnieździe procesora są proste i nieuszkodzone (mógłbym prosić o zdjęcie z bliska)?")
        if not _has(desc, r"testowan|sprawdzon|bios|dzia[lł]a|sprawna"):
            q.append("Czy płyta była niedawno testowana z procesorem i jaka jest wersja BIOS-u?")
        if not _has(desc, r"za[sś]lepk|shield|maskownic|i/o"):
            q.append("Czy w zestawie jest zaślepka I/O (maskownica tylnego panelu)?")
    if prof == "komputery":
        if not _has(desc, r"zasilacz|psu|\d{3,4}\s?w\b"):
            q.append("Jaki dokładnie jest zasilacz (model, moc) i płyta główna?")
        if o.get("lokalnie"):
            q.append("Czy byłaby możliwość sprawdzenia komputera na miejscu przy odbiorze?")
    lines += q[:3]

    if target:
        if median and price > median * 1.02:
            lines.append(f"Podobne egzemplarze na OLX chodzą ostatnio po ok. {_round_down(median)} zł – "
                         f"czy byłaby możliwość za {target} zł?")
        else:
            lines.append(pick([f"Czy byłaby możliwość za {target} zł?", f"Zszedłby Pan/zeszłaby Pani do {target} zł?",
                               f"Moja propozycja to {target} zł – co Pan/Pani na to?"]))
    if o.get("przesylka"):
        lines.append("Jeśli się dogadamy, kupię od razu przez Przesyłkę OLX.")
    elif o.get("lokalnie"):
        lines.append(f"Mogę odebrać osobiście w {o.get('city') or 'Warszawie'}, gotówka lub BLIK.")
    else:
        lines.append("Czy jest możliwa wysyłka?")
    lines.append("Pozdrawiam")
    return "\n".join(lines), target


def approve(conn: sqlite3.Connection, offer_id: int, text: str, price) -> None:
    ensure(conn)
    conn.execute("INSERT OR REPLACE INTO wiadomosci (offer_id, tekst, cena, status, updated_at) VALUES (?, ?, ?, 'zatwierdzona', ?)",
                 (int(offer_id), text, price, datetime.now(timezone.utc).isoformat(timespec="seconds")))
    conn.commit()


def for_url(conn: sqlite3.Connection, path: str) -> dict | None:
    """Zatwierdzona wiadomość dla strony ogłoszenia (po fragmencie adresu, np. /d/oferta/...-ID1abc.html)."""
    ensure(conn)
    m = re.search(r"(ID[0-9A-Za-z]+)\.html", path or "")
    if not m:
        return None
    r = conn.execute("""SELECT w.offer_id, w.tekst, w.cena, w.status FROM wiadomosci w JOIN offers o ON o.id = w.offer_id
                        WHERE o.url LIKE ? ORDER BY w.updated_at DESC LIMIT 1""", (f"%{m.group(1)}.html%",)).fetchone()
    return {"offer_id": r[0], "tekst": r[1], "cena": r[2], "status": r[3]} if r else None


def mark_pasted(conn: sqlite3.Connection, offer_id: int) -> None:
    ensure(conn)
    conn.execute("UPDATE wiadomosci SET status = 'wklejona', updated_at = ? WHERE offer_id = ?",
                 (datetime.now(timezone.utc).isoformat(timespec="seconds"), int(offer_id)))
    conn.commit()


def status_map(conn: sqlite3.Connection) -> dict[int, dict]:
    ensure(conn)
    return {r[0]: {"tekst": r[1], "cena": r[2], "status": r[3]} for r in
            conn.execute("SELECT offer_id, tekst, cena, status FROM wiadomosci")}


def to_json(d) -> str:
    return json.dumps(d, ensure_ascii=False)
