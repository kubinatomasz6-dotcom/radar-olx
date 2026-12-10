"""💼 Firma – magazyn (zastępuje Excela Book.xlsx). Panel: panel/firma.py.

Jedna pozycja = jeden zakup (może być kilka sztuk albo zestaw). Cykl: w magazynie → wystawione → (zarezerwowane) →
sprzedane, albo zwrot / strata. Wyliczane przy każdym wczytaniu (nie trzymane w bazie): zysk, marża, dni w magazynie,
rabat od ceny wystawienia; podsumowanie: gotówka, towar, zysk. Każda zmiana pola trafia do magazyn_historia.

VBA nie działa w przeglądarce – rolę makr pełni ten moduł, a eksport do .xlsx ma prawdziwe formuły Excela (zysk,
marża, dni, podsumowanie SUMIFS), więc plik działa samodzielnie w Excelu bez makr.

Dane firmy zostają lokalnie (baza bota). Własne zakupy NIE trafiają do wyceny bota jako ceny rynkowe.
"""
from __future__ import annotations

import io
import re
from datetime import date, datetime, timezone

import pandas as pd

SCHEMA = """
CREATE TABLE IF NOT EXISTS magazyn (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    nazwa            TEXT NOT NULL,
    dzial            TEXT,               -- karty_graficzne / procesory / ram / dyski / komputery / plyty_glowne / zestaw / inne
    ilosc            INTEGER NOT NULL DEFAULT 1,
    cena_zakupu      REAL,               -- za WSZYSTKIE sztuki pozycji
    data_zakupu      TEXT,
    link             TEXT,               -- ogłoszenie, z którego kupiliśmy albo nasze wystawione
    status           TEXT NOT NULL DEFAULT 'w magazynie',
    cena_wystawienia REAL,
    data_wystawienia TEXT,
    cena_sprzedazy   REAL,               -- za wszystkie sztuki
    data_sprzedazy   TEXT,
    prowizja         REAL NOT NULL DEFAULT 0,
    koszty           REAL NOT NULL DEFAULT 0,   -- wysyłka, naprawa, części dokupione
    notatka          TEXT,
    utworzono        TEXT NOT NULL,
    zmieniono        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS magazyn_status ON magazyn (status);
CREATE TABLE IF NOT EXISTS magazyn_historia (
    kiedy     TEXT NOT NULL,
    pozycja   INTEGER NOT NULL,
    pole      TEXT NOT NULL,             -- nazwa pola albo (dodano) / (usunięto)
    stara     TEXT,
    nowa      TEXT
);
CREATE TABLE IF NOT EXISTS firma_ustawienia (klucz TEXT PRIMARY KEY, wartosc TEXT);
"""

STATUSY = ["w magazynie", "wystawione", "zarezerwowane", "sprzedane", "zwrot / strata"]
DZIALY = {"karty_graficzne": "🎮 Karta graficzna", "procesory": "🧠 Procesor", "ram": "🧩 RAM", "dyski": "💽 Dysk",
          "komputery": "🖥️ Komputer", "plyty_glowne": "🔌 Płyta główna", "zestaw": "📦 Zestaw części", "inne": "🔧 Inne"}
POLA = ["nazwa", "dzial", "ilosc", "cena_zakupu", "data_zakupu", "link", "status", "cena_wystawienia",
        "data_wystawienia", "cena_sprzedazy", "data_sprzedazy", "prowizja", "koszty", "notatka"]
LICZBY = ["ilosc", "cena_zakupu", "cena_wystawienia", "cena_sprzedazy", "prowizja", "koszty"]
DATY = ["data_zakupu", "data_wystawienia", "data_sprzedazy"]
KAPITAL_DOMYSLNY = 0.0


def ensure(conn) -> None:
    conn.executescript(SCHEMA)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------- wczytanie + wyliczenia ----------------
def load(conn) -> pd.DataFrame:
    ensure(conn)
    df = pd.read_sql("SELECT * FROM magazyn ORDER BY COALESCE(data_zakupu, utworzono) DESC, id DESC", conn)
    for c in DATY:
        df[c] = pd.to_datetime(df[c], errors="coerce").dt.date
    for c in LICZBY:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def wylicz(df: pd.DataFrame, dzis: date | None = None) -> pd.DataFrame:
    """Kolumny liczone (jak formuły w Excelu): zysk, marza_pct, dni_w_magazynie, rabat_pct, zamrozone (gotówka w towarze)."""
    dzis = dzis or date.today()
    d = df.copy()
    sold = d.status == "sprzedane"
    koszt = d.cena_zakupu.fillna(0) + d.koszty.fillna(0)
    d["zysk"] = (d.cena_sprzedazy.fillna(0) - koszt - d.prowizja.fillna(0)).where(sold)
    d["marza_pct"] = (d.zysk / koszt.where(koszt > 0) * 100).round(1)
    sale = pd.to_datetime(d.data_sprzedazy)
    end = sale.where(sold, pd.Timestamp(dzis))                   # sprzedane bez daty sprzedaży -> brak (nie „do dziś”)
    d["dni_w_magazynie"] = (end - pd.to_datetime(d.data_zakupu)).dt.days
    d["rabat_pct"] = ((d.cena_sprzedazy / d.cena_wystawienia - 1) * 100).where(sold & (d.cena_wystawienia > 0)).round(1)
    d["zamrozone"] = koszt.where(d.status.isin(["w magazynie", "wystawione", "zarezerwowane"]), 0.0)
    return d


def podsumowanie(df: pd.DataFrame, kapital: float) -> dict:
    """Gotówka = kapitał − wszystkie zakupy i koszty + sprzedaże − prowizje (zwrot / strata: zakup przepada)."""
    d = wylicz(df) if "zysk" not in df else df
    sold = d[d.status == "sprzedane"]
    zakupy = float(d.cena_zakupu.fillna(0).sum() + d.koszty.fillna(0).sum())
    wplywy = float(sold.cena_sprzedazy.fillna(0).sum() - sold.prowizja.fillna(0).sum())
    return {"kapital": kapital, "gotowka": kapital - zakupy + wplywy, "towar": float(d.zamrozone.sum()),
            "pozycji_w_towarze": int((d.zamrozone > 0).sum()), "sprzedanych": len(sold),
            "zysk": float(sold.zysk.sum()), "marza_pct": float(sold.zysk.sum() / max(1.0, (sold.cena_zakupu.fillna(0)
                                                                + sold.koszty.fillna(0)).sum()) * 100),
            "srednio_dni": float(sold.dni_w_magazynie.median()) if sold.dni_w_magazynie.notna().any() else None,
            "rabat_pct": float(sold.rabat_pct.median()) if sold.rabat_pct.notna().any() else None,
            "straty": float(d[d.status == "zwrot / strata"].cena_zakupu.fillna(0).sum())}


def kapital(conn) -> float:
    ensure(conn)
    r = conn.execute("SELECT wartosc FROM firma_ustawienia WHERE klucz = 'kapital_start'").fetchone()
    return float(r[0]) if r else KAPITAL_DOMYSLNY


def set_kapital(conn, value: float) -> None:
    ensure(conn)
    conn.execute("INSERT OR REPLACE INTO firma_ustawienia VALUES ('kapital_start', ?)", (str(float(value)),))
    conn.commit()


# ---------------- zapis zmian z arkusza ----------------
def _norm(v, pole: str):
    if v is None or (isinstance(v, float) and pd.isna(v)) or v is pd.NaT:
        return None
    if pole in DATY:
        try:
            return pd.Timestamp(v).date().isoformat()
        except (ValueError, TypeError):
            raise ValueError(f"zła data: {v}")
    if pole in LICZBY:
        x = float(v)
        return int(x) if pole == "ilosc" else round(x, 2)
    s = str(v).strip()
    return s or None


def _row(r: dict) -> dict:
    out = {p: _norm(r.get(p), p) for p in POLA}
    out["status"] = out["status"] or "w magazynie"
    out["ilosc"] = out["ilosc"] or 1
    out["prowizja"] = out["prowizja"] or 0
    out["koszty"] = out["koszty"] or 0
    dzis = date.today().isoformat()                      # „makra”: daty uzupełniane same przy zmianie statusu
    if out["status"] == "sprzedane" and not out["data_sprzedazy"]:
        out["data_sprzedazy"] = dzis
    if out["status"] in ("wystawione", "zarezerwowane") and not out["data_wystawienia"]:
        out["data_wystawienia"] = dzis
    if not out["data_zakupu"]:
        out["data_zakupu"] = dzis
    return out


def waliduj(r: dict) -> list[str]:
    err = []
    if not r["nazwa"]:
        err.append("brak nazwy")
    if r["status"] not in STATUSY:
        err.append(f"status musi być jednym z: {', '.join(STATUSY)}")
    if r["dzial"] and r["dzial"] not in DZIALY:
        err.append("nieznany dział")
    if r["ilosc"] < 1:
        err.append("ilość co najmniej 1")
    for p in ("cena_zakupu", "cena_wystawienia", "cena_sprzedazy", "prowizja", "koszty"):
        if r[p] is not None and r[p] < 0:
            err.append(f"{p.replace('_', ' ')} nie może być ujemna")
    if r["status"] == "sprzedane" and not r["cena_sprzedazy"]:
        err.append("sprzedane bez ceny sprzedaży")
    if r["data_sprzedazy"] and r["data_zakupu"] and r["data_sprzedazy"] < r["data_zakupu"]:
        err.append("data sprzedaży przed datą zakupu")
    return err


def zapisz(conn, edited: pd.DataFrame, widoczne_id: list[int]) -> dict:
    """Zapisz arkusz po edycji. edited: wiersze z kolumną id (None = nowy wiersz); widoczne_id: id pozycji, które były
    w arkuszu przed edycją (brakujące = usunięte; filtr ukrywa resztę, więc jej nie ruszamy).
    -> {"dodane", "zmienione", "usuniete", "bledy": {nr_wiersza: [..]}}; przy błędach nic nie zapisuje."""
    ensure(conn)
    rows, bledy = [], {}
    for i, r in enumerate(edited.to_dict("records"), start=1):
        if all(_is_empty(r.get(p)) for p in POLA):                 # pusty, nowy wiersz z arkusza – pomijamy
            continue
        try:
            n = _row(r)
            e = waliduj(n)
        except (ValueError, TypeError) as ex:
            n, e = None, [str(ex)]
        if e:
            bledy[i] = e
        rid = r.get("id")
        rows.append((None if _is_empty(rid) else int(rid), n))
    if bledy:
        return {"dodane": 0, "zmienione": 0, "usuniete": 0, "bledy": bledy}
    now = _now()
    old = {r[0]: dict(zip(["id", *POLA], tuple(r))) for r in
           conn.execute(f"SELECT id, {', '.join(POLA)} FROM magazyn").fetchall()}
    hist, dodane, zmienione = [], 0, 0
    keep = set()
    for rid, n in rows:
        if rid is None or rid not in old:
            cur = conn.execute(f"INSERT INTO magazyn ({', '.join(POLA)}, utworzono, zmieniono) "
                               f"VALUES ({', '.join('?' * len(POLA))}, ?, ?)", [n[p] for p in POLA] + [now, now])
            hist.append((now, cur.lastrowid, "(dodano)", None, n["nazwa"]))
            dodane += 1
            continue
        keep.add(rid)
        o = dict(old[rid])
        diff = [p for p in POLA if _s(o.get(p)) != _s(n[p])]
        if diff:
            conn.execute(f"UPDATE magazyn SET {', '.join(f'{p} = ?' for p in POLA)}, zmieniono = ? WHERE id = ?",
                         [n[p] for p in POLA] + [now, rid])
            hist += [(now, rid, p, _s(o.get(p)), _s(n[p])) for p in diff]
            zmienione += 1
    usun = [i for i in widoczne_id if i not in keep and i in old]
    for i in usun:
        hist.append((now, i, "(usunięto)", dict(old[i])["nazwa"], None))
    if usun:
        conn.execute(f"DELETE FROM magazyn WHERE id IN ({','.join('?' * len(usun))})", usun)
    conn.executemany("INSERT INTO magazyn_historia VALUES (?, ?, ?, ?, ?)", hist)
    conn.commit()
    return {"dodane": dodane, "zmienione": zmienione, "usuniete": len(usun), "bledy": {}}


def _is_empty(v) -> bool:
    return v is None or v is pd.NaT or (isinstance(v, float) and pd.isna(v)) or (isinstance(v, str) and not v.strip())


def _s(v) -> str | None:
    if _is_empty(v):
        return None
    if isinstance(v, float) and v == int(v):
        v = int(v)
    return str(v)


def historia(conn, n: int = 200) -> pd.DataFrame:
    ensure(conn)
    return pd.read_sql("""SELECT h.kiedy, h.pozycja, COALESCE(m.nazwa, '(usunięta)') AS nazwa, h.pole, h.stara, h.nowa
                          FROM magazyn_historia h LEFT JOIN magazyn m ON m.id = h.pozycja
                          ORDER BY h.kiedy DESC LIMIT ?""", conn, params=(n,))


# ---------------- Excel: eksport z formułami, import ----------------
NAGLOWKI = {"id": "ID", "nazwa": "Nazwa", "dzial": "Dział", "ilosc": "Ilość", "cena_zakupu": "Cena zakupu",
            "data_zakupu": "Data zakupu", "status": "Status", "cena_wystawienia": "Cena wystawienia",
            "data_wystawienia": "Data wystawienia", "cena_sprzedazy": "Cena sprzedaży", "data_sprzedazy": "Data sprzedaży",
            "prowizja": "Prowizja", "koszty": "Koszty dodatkowe", "link": "Link", "notatka": "Notatka"}


def eksport_xlsx(df: pd.DataFrame, kapital_start: float) -> bytes:
    """Plik .xlsx z formułami (bez makr): Magazyn (zysk, marża, dni, rabat liczone przez Excela, autofiltr, zamrożony
    nagłówek, listy wyboru statusu i działu) + Podsumowanie (SUMIFS/COUNTIFS – liczy się po każdej zmianie w Excelu)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    wb = Workbook()
    ws = wb.active
    ws.title = "Magazyn"
    cols = list(NAGLOWKI)
    calc = ["Zysk", "Marża %", "Dni w magazynie", "Rabat od wystawienia %"]
    ws.append([NAGLOWKI[c] for c in cols] + calc)
    L = {c: get_column_letter(i + 1) for i, c in enumerate(cols)}
    n = len(df)
    for k, r in enumerate(df.to_dict("records"), start=2):
        row = []
        for c in cols:
            v = r.get(c)
            if c == "dzial":
                v = DZIALY.get(v, v)
            row.append(None if _is_empty(v) else v)
        S, K, Z, KO, PR = (f"{L[x]}{k}" for x in ("status", "cena_sprzedazy", "cena_zakupu", "koszty", "prowizja"))
        DZ, DS, CW = f"{L['data_zakupu']}{k}", f"{L['data_sprzedazy']}{k}", f"{L['cena_wystawienia']}{k}"
        zysk = f'=IF({S}="sprzedane",{K}-{Z}-{KO}-{PR},"")'
        zc = get_column_letter(len(cols) + 1)
        row += [zysk,
                f'=IF(AND({S}="sprzedane",({Z}+{KO})>0),{zc}{k}/({Z}+{KO}),"")',
                f'=IF({DZ}="","",IF({S}="sprzedane",IF({DS}="","",{DS}-{DZ}),TODAY()-{DZ}))',
                f'=IF(AND({S}="sprzedane",{CW}>0),{K}/{CW}-1,"")']
        ws.append(row)
    bold, head = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3B5C")
    for cell in ws[1]:
        cell.font, cell.fill = bold, head
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(cols) + len(calc))}{max(2, n + 1)}"
    widths = {"nazwa": 46, "link": 30, "notatka": 30, "dzial": 18, "status": 15}
    for c, l in L.items():
        ws.column_dimensions[l].width = widths.get(c, 14)
    for j in range(len(calc)):
        ws.column_dimensions[get_column_letter(len(cols) + j + 1)].width = 16
    last = max(n + 1, 2) + 500                                    # miejsce na nowe wiersze dopisywane w Excelu
    for c in ("cena_zakupu", "cena_wystawienia", "cena_sprzedazy", "prowizja", "koszty"):
        for cell in ws[f"{L[c]}2:{L[c]}{last}"]:
            cell[0].number_format = '#,##0" zł"'
    for c in ("data_zakupu", "data_wystawienia", "data_sprzedazy"):
        for cell in ws[f"{L[c]}2:{L[c]}{last}"]:
            cell[0].number_format = "DD.MM.YYYY"
    zc, mc, dc, rc = (get_column_letter(len(cols) + j) for j in (1, 2, 3, 4))
    for cell in ws[f"{zc}2:{zc}{last}"]:
        cell[0].number_format = '#,##0" zł"'
    for col in (mc, rc):
        for cell in ws[f"{col}2:{col}{last}"]:
            cell[0].number_format = "0.0%"
    dv = DataValidation(type="list", formula1='"' + ",".join(STATUSY) + '"', allow_blank=False)
    dv2 = DataValidation(type="list", formula1='"' + ",".join(DZIALY.values()) + '"', allow_blank=True)
    ws.add_data_validation(dv)
    ws.add_data_validation(dv2)
    dv.add(f"{L['status']}2:{L['status']}{last}")
    dv2.add(f"{L['dzial']}2:{L['dzial']}{last}")

    p = wb.create_sheet("Podsumowanie")
    rng = lambda c: f"Magazyn!{L[c]}2:{L[c]}{last}"           # noqa: E731
    zr = f"Magazyn!{zc}2:{zc}{last}"
    p.append(["Kapitał startowy", kapital_start])
    p.append(["Zakupy + koszty (wszystkie)", f"=SUM({rng('cena_zakupu')})+SUM({rng('koszty')})"])
    p.append(["Wpływy ze sprzedaży (po prowizji)",
              f'=SUMIFS({rng("cena_sprzedazy")},{rng("status")},"sprzedane")'
              f'-SUMIFS({rng("prowizja")},{rng("status")},"sprzedane")'])
    p.append(["Gotówka", "=B1-B2+B3"])
    p.append(["Towar w magazynie (cena zakupu)",
              "=" + "+".join(f'SUMIFS({rng("cena_zakupu")},{rng("status")},"{s}")+SUMIFS({rng("koszty")},{rng("status")},"{s}")'
                             for s in ("w magazynie", "wystawione", "zarezerwowane"))])
    p.append(["Zysk ze sprzedanych", f"=SUM({zr})"])
    p.append(["Liczba sprzedanych", f'=COUNTIFS({rng("status")},"sprzedane")'])
    p.append(["Straty (zwrot / strata)", f'=SUMIFS({rng("cena_zakupu")},{rng("status")},"zwrot / strata")'])
    p.append([])
    p.append(["Dział", "Sprzedanych", "Zysk"])
    for name in DZIALY.values():
        r = p.max_row + 1
        p.append([name, f'=COUNTIFS({rng("dzial")},A{r},{rng("status")},"sprzedane")',
                  f'=SUMIFS({zr},{rng("dzial")},A{r})'])
    for row in p.iter_rows(min_row=1, max_row=8, min_col=2, max_col=2):
        row[0].number_format = '#,##0" zł"'
    p["B7"].number_format = "0"
    for row in p.iter_rows(min_row=11, min_col=3, max_col=3):
        row[0].number_format = '#,##0" zł"'
    p.column_dimensions["A"].width, p.column_dimensions["B"].width, p.column_dimensions["C"].width = 36, 16, 14
    p["A10"].font = p["B10"].font = p["C10"].font = Font(bold=True)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _dzial_z_nazwy(nazwa: str) -> str:
    t = nazwa.lower()
    if re.search(r"\bpc\b|komputer|zestaw komp", t):
        return "komputery"
    if "+" in t or re.search(r"\bpłyta|\bplyta", t) and re.search(r"ram|ddr|i[3579]|ryzen|proc", t):
        return "zestaw"
    if re.search(r"rtx|gtx|\brx ?\d|radeon|geforce|karta graf", t):
        return "karty_graficzne"
    if re.search(r"\bram\b|ddr|pamie|pamię", t):
        return "ram"
    if re.search(r"dysk|ssd|nvme|hdd|m\.2", t):
        return "dyski"
    if re.search(r"ryzen|\bi[3579][ -]?\d|procesor|xeon", t):
        return "procesory"
    return "inne"


def _suma(v):
    """'Płyta 380/Procek 180/Ram 110' -> 670; '1020' -> 1020; brak liczb -> None."""
    if _is_empty(v):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    nums = re.findall(r"\d+(?:[.,]\d+)?", str(v))
    return sum(float(x.replace(",", ".")) for x in nums) if nums else None


def czytaj_xlsx(data: bytes) -> tuple[pd.DataFrame, float | None, str]:
    """Plik .xlsx -> (pozycje w formacie arkusza, kapitał startowy albo None, rozpoznany format).
    Formaty: nasz eksport (nagłówek „Nazwa”) albo stary Excel firmy (Book.xlsx: „ZAKUPIONE CZĘŚCI”)."""
    raw = pd.read_excel(io.BytesIO(data), header=None, sheet_name=0)
    first = [str(x).strip() for x in raw.iloc[0].tolist()]
    if "Nazwa" in first:
        df = pd.read_excel(io.BytesIO(data), sheet_name=0)
        back = {v: k for k, v in NAGLOWKI.items()}
        df = df.rename(columns=back)[[c for c in [*NAGLOWKI] if c in back.values() and c in df.rename(columns=back)]]
        rev = {v: k for k, v in DZIALY.items()}
        df["dzial"] = df.dzial.map(lambda x: rev.get(x, x if x in DZIALY else None))
        df = df.drop(columns=["id"], errors="ignore")
        kap = None
        try:
            kap = float(pd.read_excel(io.BytesIO(data), sheet_name="Podsumowanie", header=None).iloc[0, 1])
        except Exception:      # noqa: BLE001 – podsumowanie opcjonalne
            pass
        return df.dropna(subset=["nazwa"]), kap, "eksport panelu"
    if "ZAKUPIONE" in first[0].upper() or "CENA ZAKUPU" in [x.upper() for x in first]:
        rows = []
        for i in range(2, len(raw)):
            r = raw.iloc[i]
            nazwa = " ".join(str(r[1]).split()) if pd.notna(r[1]) else ""
            if not nazwa:
                continue
            qty = int(re.sub(r"\D", "", r[3])) if isinstance(r[3], str) and re.search(r"\d", r[3]) else 1
            buy, lst, sold, fee = _suma(r[2]), _suma(r[6]), _suma(r[8]), _suma(r[9]) or 0.0
            if qty > 1 and lst and sold and lst < sold:          # „1600 x3” = cena wystawienia za sztukę
                lst *= qty
            rows.append({"nazwa": nazwa, "dzial": _dzial_z_nazwy(nazwa), "ilosc": qty, "cena_zakupu": buy,
                         "data_zakupu": pd.to_datetime(r[4], errors="coerce"),
                         "status": "sprzedane" if sold else ("wystawione" if lst else "w magazynie"),
                         "cena_wystawienia": lst, "cena_sprzedazy": sold, "prowizja": fee, "koszty": 0.0,
                         "notatka": "import z Book.xlsx" + (f" · {r[11]}" if len(r) > 11 and pd.notna(r[11]) else "")
                                    + (" · data sprzedaży nieznana" if sold else "")})
        kap = None
        for j in range(len(raw.columns)):
            if str(raw.iloc[0, j]).strip().lower() == "start" and pd.notna(raw.iloc[1, j]):
                kap = float(raw.iloc[1, j])
        df = pd.DataFrame(rows)
        df["data_sprzedazy"] = None                              # stary Excel nie ma dat sprzedaży
        return df, kap, "stary Excel firmy (Book.xlsx)"
    raise ValueError("Nie rozpoznaję tego pliku – użyj eksportu z panelu (⬇️ Pobierz Excel) albo starego Book.xlsx.")


def importuj(conn, df: pd.DataFrame) -> dict:
    """Dopisz pozycje z pliku (nie nadpisuje istniejących)."""
    d = df.copy()
    d["id"] = None
    for c in POLA:
        if c not in d:
            d[c] = None
    res = zapisz(conn, d[["id", *POLA]], widoczne_id=[])
    if not res["bledy"] and "data_sprzedazy" in df and df.data_sprzedazy.isna().any():
        # stary Excel nie ma dat sprzedaży: _row wpisałby dzisiejszą – czyścimy, żeby nie fałszować „dni w magazynie”
        conn.execute("""UPDATE magazyn SET data_sprzedazy = NULL WHERE status = 'sprzedane'
                        AND notatka LIKE '%data sprzedaży nieznana%'""")
        conn.commit()
    return res


# ---------------- synchronizacja z GitHubem (magazyn online) ----------------
PLIK_GITHUB = "magazyn.json"
_KOL_MAG = ["id", *POLA, "utworzono", "zmieniono"]
_KOL_HIST = ["kiedy", "pozycja", "pole", "stara", "nowa"]


def do_json(conn) -> dict:
    ensure(conn)
    return {"wersja": 1, "kapital": kapital(conn),
            "pozycje": [dict(zip(_KOL_MAG, tuple(r))) for r in conn.execute(f"SELECT {', '.join(_KOL_MAG)} FROM magazyn")],
            "historia": [dict(zip(_KOL_HIST, tuple(r))) for r in
                         conn.execute(f"SELECT {', '.join(_KOL_HIST)} FROM magazyn_historia")]}


def z_json(conn, data: dict) -> None:
    """Podmień lokalne tabele magazynu na stan z pliku (lokalne = tylko kopia robocza)."""
    ensure(conn)
    conn.execute("DELETE FROM magazyn")
    conn.execute("DELETE FROM magazyn_historia")
    conn.executemany(f"INSERT INTO magazyn ({', '.join(_KOL_MAG)}) VALUES ({', '.join('?' * len(_KOL_MAG))})",
                     [[p.get(k) for k in _KOL_MAG] for p in data.get("pozycje", [])])
    conn.executemany("INSERT INTO magazyn_historia VALUES (?, ?, ?, ?, ?)",
                     [[h.get(k) for k in _KOL_HIST] for h in data.get("historia", [])])
    conn.execute("INSERT OR REPLACE INTO firma_ustawienia VALUES ('kapital_start', ?)",
                 (str(float(data.get("kapital") or 0)),))
    conn.commit()


def pobierz(conn) -> str | None:
    """GitHub -> lokalne tabele. Pierwszy raz (brak pliku w repo): wysyła obecny lokalny magazyn. -> sha wersji.
    Bez GitHuba (brak GITHUB_TOKEN / GITHUB_REPO_DANE) nic nie robi i zwraca None."""
    from . import github_dane as gh
    if not gh.wlaczone():
        return None
    data, sha = gh.czytaj_plik(PLIK_GITHUB)
    if data is None:
        return gh.zapisz_plik(PLIK_GITHUB, do_json(conn), None, "Magazyn: pierwsza wersja z panelu")
    z_json(conn, data)
    return sha


def wyslij(conn, sha: str | None, opis: str) -> str | None:
    """Lokalne tabele -> GitHub (commit). Gdy ktoś zapisał w międzyczasie – github_dane.Konflikt."""
    from . import github_dane as gh
    if not gh.wlaczone():
        return None
    return gh.zapisz_plik(PLIK_GITHUB, do_json(conn), sha, opis)


# ---------------- wycena bota dla towaru ----------------
def wycena_bota(conn, df: pd.DataFrame) -> pd.Series:
    """Za ile bot sprzedałby niesprzedany towar (najbardziej szczegółowa pozycja cennika z ceną; dla zestawów
    i „inne” brak). Tylko orientacyjnie – jak piaskownica w ⚙️ Administracja."""
    from .admin import piaskownica
    out = {}
    for r in df[df.status.isin(["w magazynie", "wystawione", "zarezerwowane"])].itertuples():
        if r.dzial not in ("karty_graficzne", "procesory", "ram", "dyski", "komputery", "plyty_glowne"):
            continue
        try:
            p = piaskownica(conn, r.nazwa, r.dzial)
        except Exception:      # noqa: BLE001 – jedna nierozpoznana pozycja nie psuje reszty
            continue
        best = next((x for x in reversed(p["pozycje"]) if x["cena"]), None)
        if best:
            out[r.id] = best["cena"] * (r.ilosc or 1)
    return pd.Series(out, dtype=float)
