"""🔎 Szukaj – cechy do filtrów (src/filtry.py)."""
import pandas as pd
import pytest

from src import filtry


@pytest.mark.parametrize("key,sock,gen", [
    ("Intel i5-12400F", "LGA1700", "Intel 12. gen"), ("Intel i5-7400", "LGA1151", "Intel 7. gen"),
    ("Intel i7-4790K", "LGA1150", "Intel 4. gen"), ("Intel i5-2500K", "LGA1155", "Intel 2. gen"),
    ("Intel i5-10400F", "LGA1200", "Intel 10. gen"), ("AMD Ryzen 5 5600X", "AM4", "Ryzen 5000"),
    ("AMD Ryzen 7 7800X3D", "AM5", "Ryzen 7000"), ("AMD Ryzen 9 9900X", "AM5", "Ryzen 9000"),
    ("Intel i7-7800X", None, None), ("Intel Pentium G4560", "LGA1151", "Pentium / Celeron"),
    ("Intel Xeon E5-2680 v4", "LGA2011-3", "Xeon E5 v4"), ("AMD FX-6300", "AM3+", "AMD FX"), ("Intel i7-8750H", None, None), (None, None, None)])
def test_cpu_socket_from_model(key, sock, gen):
    assert filtry.cpu_info(key) == (sock, gen)


@pytest.mark.parametrize("key,seria", [("RTX 3060 Ti 8GB", "RTX 30"), ("RTX 5090 32GB", "RTX 50"),
                                       ("GTX 1660 Super 6GB", "GTX 16"), ("GTX 1060 6GB", "GTX 10"),
                                       ("GTX 970", "GTX 900 i starsze"), ("RX 6700 XT 12GB", "RX 6000"),
                                       ("RX 580 8GB", "RX 400/500"), ("Arc A770 16GB", "Arc"), ("GT 1030 2GB", "GT (budżetowe)"),
                                       ("R9 270 2GB", "Radeon R5/R7/R9"), ("HD 7770 1GB", "Radeon HD"), (None, None)])
def test_gpu_series(key, seria):
    assert filtry.gpu_seria(key) == seria


def test_apply_filters_with_unknowns():
    d = pd.DataFrame({"f_socket": ["AM4", "LGA1700", None], "f_marka": ["AMD", "Intel", "Intel"],
                      "f_generacja": [None] * 3, "model_key": [None] * 3, "f_opakowanie": [None] * 3})
    assert len(filtry.zastosuj(d, "procesory", {"f_socket": ["AM4"]}, nierozpoznane=False)) == 1
    assert len(filtry.zastosuj(d, "procesory", {"f_socket": ["AM4"]}, nierozpoznane=True)) == 2
    r = pd.DataFrame({"f_mhz": [3200, 2400, None], "f_ecc": [True, False, None], "f_ddr": ["DDR4"] * 3,
                      "f_format": [None] * 3, "f_pojemnosc": [None] * 3, "f_konfiguracja": [None] * 3})
    assert len(filtry.zastosuj(r, "ram", {"f_mhz": 3000}, False)) == 1
    assert len(filtry.zastosuj(r, "ram", {"f_ecc": True}, False)) == 1


def test_jeden_zbior_ukrytych():
    """D-3: jeden zbiór ukrytych w panelu (Świeże, Oferty, Szukaj) = wątpliwe Ofert ∪ wątpliwe agenta + ai_odpusc;
    „są tańsze” i „mały zysk” to sygnały werdyktu, nie powody chowania."""
    import pandas as pd
    from panel import common as C
    from src import agent_czat, jakosc
    assert agent_czat.WATPLIWE <= jakosc.UKRYTE_W_PANELU and "ai_odpusc" in jakosc.UKRYTE_W_PANELU
    assert not {"sa_tansze", "maly_zysk", "ai_negocjuj"} & jakosc.UKRYTE_W_PANELU
    assert set().union(*(z for _, z in jakosc.UKRYTE_POWODY)) == jakosc.UKRYTE_W_PANELU
    f = pd.DataFrame({"fl": [["handlarz"], ["sa_tansze"], [], ["ai_odpusc"]],
                      "vs_market_pct": [0, -10, -70, 5], "zysk": [500, 300, 200, 400], "price": [100] * 4})
    assert C.ukryte(f).tolist() == [True, False, True, True]
    assert C.ukryte_opis(f[C.ukryte(f)], 2).startswith("ukryto 5: ")
    assert C.werdykt_ui(f).tolist() == [C.W_NEG, C.W_NEG, C.W_NEG, C.W_ODPUSC]   # flaga ryzyka / −65% -> nie 🟢


def test_tabela_formaty_ze_stylera():
    """Z-3.1: przy Stylerze column_config bez `format` (inaczej nadpisuje „1 799 zł”, „−45%”, „—”); kwoty ze
    spacjami niełamiącymi; „+” w zarobku."""
    import pandas as pd
    from panel import common as C
    nb = "\u00a0"
    assert C.zl(1799) == f"1{nb}799{nb}zł" and C.zl(None) == "—" and C.zl(float("nan")) == "—"
    assert C.zl_signed(106) == f"+106{nb}zł" and C.zl_signed(-1240) == f"−1{nb}240{nb}zł"
    assert C.pct(-45) == "−45%" and C.liczba(43908) == f"43{nb}908"
    cfg = C.bez_formatu(C.COLS, ["price", "zysk", "title"])
    assert cfg["price"]["type_config"]["format"] is None and cfg["zysk"]["type_config"]["format"] is None
    assert cfg["zysk"]["help"] == C.COLS["zysk"]["help"] and cfg["price"]["width"] == C.COLS["price"]["width"]
    assert C.COLS["price"]["type_config"]["format"] == "%.0f zł"           # oryginał bez zmian
    assert cfg["wartosc"] is C.COLS["wartosc"]                             # spoza listy – bez zmian
    s = C.styled(pd.DataFrame({"price": [1799.0, None], "zysk": [106.0, None], "vs_market_pct": [-45.0, 1.0]}))
    html = s.to_html()
    assert f"1{nb}799{nb}zł" in html and f"+106{nb}zł" in html and "−45%" in html and "None" not in html


def test_duplikaty_najgorsza_flaga_wygrywa():
    """Z-4.5 (DA-12): kopie oferty z różnych kont -> jedna, flagi wszystkich kopii (też ukrytych z puli), werdykt
    niezależny od kolejności; ten sam sprzedawca z ceną ±2% = jedna grupa; etykiety „z N kont” / „×N u sprzedawcy”."""
    import pandas as pd
    from panel import common as C
    dlugi = "Gigabyte RTX 5060 Ti Windforce 16GB paragon gwarancja"
    f = pd.DataFrame({"title": [dlugi, dlugi, dlugi, "DDR4 16GB Kingston", "DDR4 16GB Kingston", "inna"],
                      "price": [1799, 1799, 1799, 229, 230, 100], "seller_id": [1, 2, 3, 9, 9, 9],
                      "fl": [[], ["ai_wstepnie_nie"], ["ai_odpusc"], [], [], []], "zysk": [400, 400, 400, 60, 60, 0],
                      "vs_market_pct": [-20.0] * 6, "fair_conf": ["wysoka"] * 6, "profile": ["karty_graficzne"] * 6},
                     index=[11, 12, 13, 21, 22, 31])
    f["werdykt_ui"] = C.werdykt_ui(f)
    widoczne = f[~C.ukryte(f)]
    for kolej in (widoczne, widoczne.iloc[::-1]):
        out = C.bez_duplikatow(kolej, pula=f)
        assert len(out) == 3
        gpu = out[out.title.str.startswith("Gigabyte")].iloc[0]
        assert "ai_odpusc" in gpu.fl and gpu.werdykt_ui == C.W_ODPUSC and "z 3 kont" in gpu.dup_opis
        assert gpu.title == dlugi and gpu.dup == "👥3"                 # dopisek osobno, tytuł bez zmian
        ram = out[out.title.str.startswith("DDR4")].iloc[0]
        assert ram.dup_opis == "×2 u sprzedawcy" and ram.title == "DDR4 16GB Kingston"
        assert out[out.title == "inna"].iloc[0].dup == ""
        assert len(C.bez_duplikatow(kolej, pula=f, ukryj=True)) == 2   # grupa z ai_odpusc chowana jak wątpliwe


def test_prawie_duplikaty_tego_samego_sprzedawcy():
    """Poprawka po weryfikacji 4: ten sam sprzedawca, 849/850 zł, tytuł z dopiskiem -> jedna oferta; krótkie tytuły,
    inny sprzedawca albo cena dalej niż 2% – osobno."""
    import pandas as pd
    from panel import common as C
    t = "Samsung 980 PRO 1TB NVMe M.2"
    f = pd.DataFrame({"title": [t, t + " gwarancja", "Dysk 512GB", "Dysk 512GB Samsung", t, t + " nowy"],
                      "price": [849, 850, 100, 101, 849, 900], "seller_id": [5, 5, 6, 6, 7, 7]},
                     index=[1, 2, 3, 4, 5, 6])
    out = C.bez_duplikatow(f)
    assert sorted(out.index) == [1, 3, 4, 5, 6]
    assert out.loc[1, "dup_opis"] == "×2 u sprzedawcy"


def test_werdykt_niska_pewnosc_nie_top():
    """Z-4.4: wycena z małej liczby sprzedaży (pewność niska) to nie 🟢 kupuj (komputery – zarobek z części)."""
    import pandas as pd
    from panel import common as C
    f = pd.DataFrame({"fl": [[], [], []], "vs_market_pct": [-30.0] * 3, "zysk": [500.0] * 3, "price": [1000.0] * 3,
                      "fair_conf": ["srednia", "niska", "niska"], "profile": ["dyski", "dyski", "komputery"]})
    assert C.werdykt_ui(f).tolist() == [C.W_KUPUJ, C.W_NEG, C.W_KUPUJ]
