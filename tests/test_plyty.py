"""Dział „płyty główne” (src/profiles/plyty.py): typowe tytuły z kategorii OLX „Płyty główne”."""
import pytest

from src.profiles import plyty


@pytest.mark.parametrize("tytul, kind, chip, socket", [
    ("Płyta główna ASUS PRIME B450M-A AM4", "plyta", "B450", "AM4"),
    ("MSI B450 TOMAHAWK MAX", "plyta", "B450", "AM4"),
    ("Gigabyte Z690 AORUS ELITE DDR4", "plyta", "Z690", "LGA1700"),
    ("Płyta główna ASRock H61M-VS LGA 1155", "plyta", "H61", "LGA1155"),
    ("ASUS ROG STRIX X570-E GAMING", "plyta", "X570", "AM4"),
    ("MSI MAG B650 TOMAHAWK WIFI", "plyta", "B650", "AM5"),
    ("Płyta główna Gigabyte GA-H81M-S2H", "plyta", "H81", "LGA1150"),
    ("Asus Prime Z790-P WIFI D4", "plyta", "Z790", "LGA1700"),
    ("Płyta główna AMD 970 AM3+ Gigabyte", "plyta", "970", "AM3+"),
    ("Płyta główna MSI X99A SLI PLUS", "plyta", "X99", "LGA2011-3"),
    ("Zestaw płyta B450 + Ryzen 5 3600 + 16GB RAM", "zestaw", "B450", "AM4"),
    ("Płyta główna H310 + i5-8400", "zestaw", "H310", "LGA1151"),
    ("Płyta główna do laptopa Lenovo ThinkPad T480", "plyta_laptop", None, None),
    ("Zaślepka I/O shield ASUS B450", "akcesorium", "B450", "AM4"),
    ("Komputer i5 płyta B360", "sprzet", "B360", "LGA1151"),
    ("Kupię płytę główną AM4", "kupie", None, "AM4"),
])
def test_rozpoznanie(tytul, kind, chip, socket):
    r = plyty.classify(tytul)
    assert r["kind"] == kind, (tytul, r)
    b = plyty.parse_board(tytul)
    assert (b["chipset"], b["socket"]) == (chip, socket), (tytul, b)


def test_format_ddr_producent():
    b = plyty.parse_board("ASUS PRIME B450M-A")
    assert (b["brand"], b["series"], b["format"], b["ddr"]) == ("ASUS", "PRIME", "mATX", "DDR4")
    assert plyty.parse_board("Gigabyte B550I AORUS PRO AX mini-ITX")["format"] == "ITX"
    assert plyty.parse_board("MSI MAG B650 TOMAHAWK WIFI ATX")["format"] == "ATX"
    assert plyty.parse_board("MSI MAG B650 TOMAHAWK WIFI")["ddr"] == "DDR5"
    assert plyty.parse_board("MSI MAG B650 TOMAHAWK WIFI")["wifi"] is True
    assert plyty.parse_board("rx 570 4gb")["chipset"] is None, "RX 570 to karta, nie chipset X570"
    assert plyty.parse_board("Płyta 16 GB")["brand"] is None


def test_lga1700_ddr_nie_zgadujemy():
    e = plyty.extract("MSI PRO B660M-A", "", "plyta", [])
    assert e["extra"].get("ddr") is None and e["model_key"] == "B660 (LGA1700)"
    e = plyty.extract("MSI PRO B660M-A", "Płyta na pamięci DDR5, stan bdb", "plyta", [])
    assert e["extra"]["ddr"] == "DDR5"


def test_zestaw_ma_czesci_i_cene_za_komplet():
    t = "Zestaw płyta B450 + Ryzen 5 3600 + 16GB RAM"
    r = plyty.classify(t)
    assert r["is_target"] == 1 and "z_procesorem" in r["flags"] and "z_ram" in r["flags"]
    e = plyty.extract(t, "", r["kind"], r["flags"])
    assert e["extra"]["cpu_key"] == "AMD Ryzen 5 3600" and e["extra"]["ram_gb"] == 16 and "cena_za_komplet" in e["flags"]


def test_flagi():
    assert "uszkodzony" in plyty.classify("Płyta główna Z370 uszkodzona, krzywe piny")["flags"]
    assert "brak_modelu" in plyty.classify("Płyta główna Dell 0XYZ12")["flags"]
    assert plyty.classify("Płyta główna Dell 0XYZ12")["is_target"] == 1
    assert plyty.classify("Gigabyte LGA1151 ATX")["kind"] == "plyta"
    assert plyty.classify("Procesor i5-8400")["kind"] == "inne"


def test_w_profilach():
    from src.profiles import PROFILES
    assert PROFILES["plyty_glowne"].target == "plyta"


# 10.12: przypadki z 1017 ogłoszeń płyt zebranych w chmurze (sprawdzone ręcznie)
@pytest.mark.parametrize("title,kind", [
    ("Zestaw AFOX AFB250-ETH12EX + Celeron G3900 + 8GB DDR4 + chłodzenie", "zestaw"),
    ("Asus p6t deluxe + i7 930 + 12gb ram + chłodzenie noctua", "zestaw"),
    ("Gigabyte AM2 + AMD Athlon 64 X2 5200+ + 2GB RAM DDR2 | Retro PC", "zestaw"),
    ("Zestaw retro PC: ASUS P5L-MX + Intel Pentium E2220 + 2GB RAM DDR2 | Sprawny", "zestaw"),
    ("Maskownica portów płyty głównej ASUS PRIME B460-PLUS", "akcesorium"),
    ("Radiator M.2 płyty głównej MSI MAG Z790 TOMAHAWK WIFI", "akcesorium"),
    ("Komputer Retro Win. XP | Gigabyte GA-G41M-Combo / Pentium 4 / 7300GT", "sprzet"),
    ("Płyta główna Vestel 17MB82S", "inne"),
    ("Płyta główna Canon", "inne"),
    ("Biostar NF325-A7", "plyta"),
    ("MSI Claw 8 AI+  32Gb/1Tb ssd, stan jak now Gwarancja producenta.", "inne"),
    ("Płyta główna ThinkPad L520 Sprawna/testowana bez hasła", "plyta_laptop"),
])
def test_chmura_10_12(title, kind):
    assert plyty.classify(title, "", 2188)["kind"] == kind


def test_rodzaj_retro_i_desktop():
    e = plyty.extract("Płyta główna Asus P4P800 SE Socket 478 AGP", "", "plyta", [])
    assert e["extra"]["rodzaj"] == "retro"
    assert plyty.extract("MSI B650 Tomahawk WiFi", "", "plyta", [])["extra"]["rodzaj"] == "desktop"


def test_poziomy_wyceny_plyt():
    from src import wycena
    o = {"profile": "plyty_glowne", "model_key": "Z790 (LGA1700)", "disk_type": "LGA1700",
         "extra_d": {"rodzaj": "desktop", "socket": "LGA1700", "series": "AORUS Elite", "format": "ATX"}}
    lv = wycena.levels(o)
    assert [x[1] for x in lv] == [("plyty_glowne", "gniazdo", "LGA1700"), ("plyty_glowne", "chip", "Z790 (LGA1700)"),
                                  ("plyty_glowne", "model", "Z790 (LGA1700) AORUS Elite")]
    o["extra_d"] = {"rodzaj": "oem", "socket": "LGA1151"}
    o["model_key"] = "H110 (LGA1151)"
    assert [x[1][2] for x in wycena.levels(o)] == ["LGA1151 · OEM", "H110 (LGA1151) · OEM"]   # OEM osobno od desktopu
    assert wycena.key_name(("plyty_glowne", "gniazdo", "AM4")) == "gniazdo AM4"


def test_plyty_stary_tani_i_pytania():
    from src import jakosc, wiadomosci
    cfg = {"stary_tani": {"plyty_max_zl": 120}}
    stara = {"disk_type": "LGA775", "extra": {"socket": "LGA775", "rodzaj": "desktop"}}
    nowa = {"disk_type": "AM5", "extra": {"socket": "AM5", "rodzaj": "desktop"}}
    assert jakosc.old_cheap("plyty_glowne", stara, 80, cfg)
    assert not jakosc.old_cheap("plyty_glowne", stara, 200, cfg)
    assert not jakosc.old_cheap("plyty_glowne", nowa, 80, cfg)
    assert jakosc.old_cheap("plyty_glowne", {"disk_type": None, "extra": {"rodzaj": "retro"}}, 50, cfg)
    import inspect
    assert "Czy piny w gnieździe" in inspect.getsource(wiadomosci)
