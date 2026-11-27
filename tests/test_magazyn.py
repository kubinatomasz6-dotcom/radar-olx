"""💼 Firma – magazyn (src/magazyn.py): wyliczenia, zapis arkusza, eksport z formułami, import."""
import io
from datetime import date

import pandas as pd
import pytest

from src import magazyn as M
from test_aktualizacje import conn  # noqa: F401 – fixture conn: osobna baza testowa


def _sheet(rows):
    df = pd.DataFrame(rows)
    for c in ["id", *M.POLA]:
        if c not in df:
            df[c] = None
    return df[["id", *M.POLA]]


def test_add_edit_delete_with_history(conn):
    r = M.zapisz(conn, _sheet([{"nazwa": "RTX 3060 12GB", "dzial": "karty_graficzne", "cena_zakupu": 900,
                                "data_zakupu": date(2026, 11, 1)},
                               {"nazwa": "Ryzen 5 5600", "dzial": "procesory", "cena_zakupu": 300,
                                "data_zakupu": date(2026, 11, 2)}]), [])
    assert (r["dodane"], r["bledy"]) == (2, {})
    df = M.load(conn)
    gpu = df[df.nazwa == "RTX 3060 12GB"].id.iloc[0]
    df.loc[df.id == gpu, ["status", "cena_sprzedazy", "prowizja"]] = ["sprzedane", 1100, 20]
    keep = df[df.nazwa != "Ryzen 5 5600"]                               # Ryzena usuwamy z arkusza
    r = M.zapisz(conn, keep[["id", *M.POLA]], df.id.tolist())
    assert (r["zmienione"], r["usuniete"]) == (1, 1)
    d = M.wylicz(M.load(conn), dzis=date(2026, 11, 27))
    row = d.iloc[0]
    assert row.zysk == 180 and row.marza_pct == 20.0 and row.data_sprzedazy == date.today()   # data uzupełniona sama
    h = M.historia(conn)
    assert {"(dodano)", "(usunięto)", "status", "cena_sprzedazy"} <= set(h.pole)


def test_validation_blocks_whole_save(conn):
    r = M.zapisz(conn, _sheet([{"nazwa": "Dysk", "cena_zakupu": 100},
                               {"nazwa": "", "cena_zakupu": 50},
                               {"nazwa": "Karta", "status": "sprzedane"}]), [])
    assert r["dodane"] == 0 and set(r["bledy"]) == {2, 3} and M.load(conn).empty


def test_summary_cash_and_stock(conn):
    M.set_kapital(conn, 5000)
    M.zapisz(conn, _sheet([
        {"nazwa": "A", "cena_zakupu": 1000, "status": "sprzedane", "cena_sprzedazy": 1300, "prowizja": 30},
        {"nazwa": "B", "cena_zakupu": 500, "status": "wystawione", "cena_wystawienia": 700, "koszty": 15},
        {"nazwa": "C", "cena_zakupu": 200, "status": "zwrot / strata"}]), [])
    s = M.podsumowanie(M.wylicz(M.load(conn)), M.kapital(conn))
    assert s["gotowka"] == 5000 - 1715 + 1270 and s["towar"] == 515 and s["zysk"] == 270 and s["straty"] == 200


def test_excel_export_has_formulas_and_roundtrips(conn):
    from openpyxl import load_workbook
    M.zapisz(conn, _sheet([{"nazwa": "RAM DDR4 2x16", "dzial": "ram", "cena_zakupu": 400, "status": "sprzedane",
                            "cena_sprzedazy": 520, "cena_wystawienia": 560, "data_zakupu": date(2026, 11, 1),
                            "data_sprzedazy": date(2026, 11, 5)}]), [])
    data = M.eksport_xlsx(M.load(conn), 5000)
    wb = load_workbook(io.BytesIO(data))
    ws = wb["Magazyn"]
    assert ws["P2"].value.startswith("=IF(") and "sprzedane" in ws["P2"].value      # zysk = formuła Excela
    assert wb["Podsumowanie"]["B4"].value == "=B1-B2+B3" and ws.auto_filter.ref
    df, kap, fmt = M.czytaj_xlsx(data)
    assert fmt == "eksport panelu" and kap == 5000 and df.iloc[0].nazwa == "RAM DDR4 2x16" and df.iloc[0].dzial == "ram"


def test_import_old_company_excel(conn):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["ZAKUPIONE CZĘŚCI:", "NAZWA", "CENA ZAKUPU", None, "DATA ZAKUPU", None, "CENA WYSTAWIONA", None,
               "CENA SPRZEDAŻY", "PROWIZJA", "ZYSK/STRATA", None, "BUDŻET", None, None, "Start", "Zysk"])
    ws.append([None] * 15 + [5000, 1234])
    ws.append([None, "Plyta Z490 + i5-10400 + DDR4 8GB", "500 ZŁ", None, "2026-07-08", None,
               "Płyta 450/Porc 200/Ram 150", None, "Płyta 420/Procek 190/Ram 120", None, "230+"])
    ws.append([None, "Pamiec Ram Kingston 32GB", 3000, "3x", "2026-08-06", None, 1300, "x3", 3600, 90, "500+"])
    ws.append([None, "Płyta głowna", 150, None, None, None, 220])
    buf = io.BytesIO()
    wb.save(buf)
    df, kap, fmt = M.czytaj_xlsx(buf.getvalue())
    assert fmt.startswith("stary") and kap == 5000 and len(df) == 3
    a, ram, plyta = df.to_dict("records")
    assert (a["cena_zakupu"], a["cena_wystawienia"], a["cena_sprzedazy"], a["dzial"]) == (500, 800, 730, "zestaw")
    assert (ram["ilosc"], ram["cena_wystawienia"], ram["dzial"]) == (3, 3900, "ram")
    assert plyta["status"] == "wystawione"
    assert M.importuj(conn, df)["dodane"] == 3
    d = M.wylicz(M.load(conn))
    sold = d[d.status == "sprzedane"]
    assert sold.data_sprzedazy.isna().all() and sold.dni_w_magazynie.isna().all()   # bez dat: dni nieznane


@pytest.mark.parametrize("nazwa,dzial", [("RTX 4060 8GB", "karty_graficzne"), ("AMD Ryzen 5 5600X", "procesory"),
                                         ("Dysk Lexar NM790 2TB", "dyski"), ("PC RX 6600", "komputery"),
                                         ("DDR 42x16gb 3600mhz cl 18", "ram")])
def test_department_guess(nazwa, dzial):
    assert M._dzial_z_nazwy(nazwa) == dzial
