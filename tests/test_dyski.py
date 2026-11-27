"""Classifier tests on REAL OLX titles (download from 2026-11-04).

Run: python -m pytest -q
"""
import pytest

from src.profiles.dyski import classify

CASES = [
    # --- dyski SSD ---
    ("Dysk SSD M.2 NVMe Western Digital SN520 512GB 100% Sprawny", None, "ssd"),
    ("Lexar 1TB M.2 PCIe NVMe NM620 NOWY", None, "ssd"),
    ("Corsair MP700 PRO 2TB PCIe Gen5 NVMe SSD 12400MBs Odczyt M.2 TOMI-TECH", None, "ssd"),
    ("SSD 120GB iNTeNso", None, "ssd"),
    ("Samsung 990 i 980 Pro NVME 1tb", None, "ssd"),
    ("GOODRAM PX600 500GB NVMe M.2 + radiator SAVIO – gwarancja do 04.11.2028", "SSD", "ssd"),
    ("Zewnętrzny dysk SSD 4TB NVMe Kingston NV3 + Obudowa Silver Monkey USB-C (Stan 100%)", "Dysk zewnętrzny SSD", "ssd"),
    ("Samsung MU-PE2TOR T7 Shield 2TB NVMe 1050MB/s Mini Dysk Zewnętrzny IP65 Gwarancja !", None, "ssd"),
    ("Verbatim Pocket SSD 1TB", "Dysk zewnętrzny SSD", "ssd"),
    ("Dysk LEXAR SL200 512gb + karta Sd Samsung 512gb, 2X karta sd LEXAR 128gb", "SSD", "ssd"),
    # --- dyski HDD ---
    ("Dysk twardy 3.5\" cala 250GB Seagate", "HDD", "hdd"),
    ("Dysk Twardy do komputera Seagate Barracuda ST1000DM003 HDD SATA", "HDD", "hdd"),
    ("Dysk twardy Cisco 4TB SAS 7.2K 3.5\" 12G HDD UCS-C3K-HD4TB UCS C3160", None, "hdd"),
    ("Dysk Xbox Seagate 2TB", None, "do_sprawdzenia"),        # naprawdę nie wiadomo: SSD czy HDD
    ("Dysk Seagate 7200RPM 1TB 3,5\" 1000GB", "Dysk zewnętrzny SSD", "hdd"),   # parametr OLX kłamie
    ("Kieszeń sanki IBM FRU 10N7204 + Dysk SAS 146GB 15K Seagate / Nietestowany", None, "hdd"),
    ("Toshiba DT01ACA200 (2 TB) to twardy dysk", None, "hdd"),
    ("Dysk HDD Western Digital 250GB IDE/ATA Retro", "HDD", "hdd"),
    # --- akcesoria ---
    ("Obudowa Qoltec 52273 M.2 SSD SATA NVMe USB-C Szary", None, "akcesorium"),
    ("UGREEN CM400 – obudowa na dysk M.2 SATA SSD, USB-C", None, "akcesorium"),
    ("Kieszeń na dodatkowy dysk LANBERG SATA 2,5\" 13mm FV", None, "akcesorium"),
    ("Adapter ramka do dysku HDD/SSD 2.5 do 3.5 od Adata", "SSD", "akcesorium"),
    ("Radiator dysku SSD m.2 nvme 2280 dwa kolory, 2 x rurka cieplna", None, "akcesorium"),
    ("HDD/SSD cage rack. AC-25T5. Ramka na dyski SSD", "SSD", "akcesorium"),
    ("Taśma do dysku twardego IDE 80 żył", None, "akcesorium"),
    ("Mocowania dysków (sanki)", None, "akcesorium"),
    ("Śruba do dysków | M2 NVMe SATA | śrubka montażowa", None, "akcesorium"),
    ("Kabel sata do dysku", None, "akcesorium"),
    ("Stacja dokująca na 4 dyski SSD M.2 NVMe/SATA", None, "akcesorium"),
    ("HDD Upgrade Kit PK37A00DM00 do laptopa Lenovo (taśma + złącze)", None, "akcesorium"),
    ("Orico NGFF | Przezroczysta kieszeń USB-C na dyski M.2 | radiator | Nowa, komplet", "SSD", "akcesorium"),
    # --- sprzęt ---
    ("HPE ProLiant MicroServer Gen10 Plus v2 + SSD 240GB", "SSD", "sprzet"),
    ("Synology DS118 z dyskiem 2TB", None, "sprzet"),
    ("Lenovo i7 grafika 4gb 8gb ram SSD full HD 15 cali laptop", None, "sprzet"),
    ("Dell OptiPlex 9020 SFF i5-4570 /16GB /120GB SSD+ 2TB HDD /W10P #00", None, "sprzet"),
    ("MSI Claw 8 AI+  32Gb/1Tb ssd, stan jak now Gwarancja producenta.", None, "sprzet"),
    # --- zestawy ---
    ("Płyta główna ASUS, SSD 180GB M.2 + 8GB RAM", None, "zestaw"),
    ("Pamieć RAM DDR 3 (moduły 8 GB + 4 GB) + dysk SSD Patriot Burst 480 GB", None, "zestaw"),
    ("i5-10400F Saphire radeon 32GB ram 500gb ssd", None, "zestaw"),
    ("Oryginalna Bateria Dell 68Wh 6C GJKNX i dysk ssd hynix 256gb", None, "zestaw"),
    # --- inne ---
    ("Oprawa V-tac Downlight Samsung Chip 20W UGR19 CRI90+12st VT-2-21 2700K 1600lm 5 Lat Gwarancji Wyposażenie Wnęt", None, "inne"),
    ("LEGO Star Wars 8086 – 100% kompletny zestaw", None, "inne"),
    ("Dyski Zip 100MB - 10 sztuk", None, "inne"),
    ("Tandberg Data RDX 1TB Data Cartridge", "Dysk zewnętrzny HDD", "inne"),
    ("Dysk magnetooptyczny HP 88146J", None, "inne"),
    # --- poprawki po przeglądzie prawdziwej bazy (04.11) ---
    ("Seagate skyHawk dahua Model ST4000vx000.", None, "hdd"),            # model bez słowa "dysk"
    ("Kingstone KC3000 1024gb PCIe 4.0", None, "ssd"),                     # literówka w marce
    ("Maxtor dysk 300 GB", None, "hdd"),
    ("Dysk WDC WD800JD-55MUA1 80GB", None, "hdd"),
    ("TOSHIBA 640GB 5.4k 8MB SATA 2.5'' MK6475GSX", None, "hdd"),
    ("Dysk 500gb KINGSTONE a2000", None, "ssd"),
    ("2 Dyski Western Digital WD i SEAGATE 14TB", None, "hdd"),            # 14 TB = HDD
    ("Pakiet serwerowych dysków HDD SAS (IBM) – 1(6x duże 3.5\" Cena za komplet", None, "hdd"),
    ("Dysk 500gb 2,5 #m29", None, "do_sprawdzenia"),                       # "#m29" to kod, nie M.2
    ("2x be quiet! Nowy Dodatkowy koszyk HDD na dysk -odbior, wola, mokotów", "HDD", "akcesorium"),
    ("Karta rozszerzeń na pcie x16 na 5 dysków SSD m2", "SSD", "akcesorium"),
    ("Dell Inspiron 15 / Vostro 15 - Adapter dysku HDD/SSD SATA + KIESZEŃ+ Ś", None, "akcesorium"),
    ("Kieszeń do serwera FUJITSU 2,5\" SAS/SATA 480GB 4szt.", None, "do_sprawdzenia"),
    ("Obudowa dysku ADATA HD-770G", None, "akcesorium"),                   # "770G" to model, nie pojemność
    ("Obudowa Dysku 2.5 Cala San Zang Master SZPW25 USB 3.0 5GB/S HDD/SSD", None, "akcesorium"),
    ("Półka dyskowa MD1400 12x3.5 2x12Gbit", None, "sprzet"),
    ("4GB Kingston dual 2x2GN KVR800D2N5K2/2G", None, "zestaw"),
    ("sprawne elektroniki do dysków Seagate", None, "akcesorium"),
    ("Seagate 7200 160G", None, "hdd"),
    ("HDD HITACHI 500G (Data storage)", None, "hdd"),
]


@pytest.mark.parametrize("title,param,kind", CASES)
def test_kind(title, param, kind):
    res = classify(title, "", None, param, None)
    assert res["kind"] == kind, f"{title!r} -> {res}"


def test_flags():
    f = lambda t, p=None, c=None: classify(t, "", None, p, c)["flags"]
    assert "zewnetrzny" in f("Verbatim Pocket SSD 1TB")
    assert "zewnetrzny" not in f("Dysk SSD M.2 NVMe Western Digital SN520 512GB 100% Sprawny")
    assert "uszkodzony" in f("Dysk 2 TB HDD uszkodzony")
    assert "uszkodzony" in f("Dysk twardy wewnętrzny HGST 1 TB", c="Uszkodzone")
    assert "kilka_sztuk" in f("Zestaw 6 dysków HDD –2TB / 1TB / 500GB i inne– SATA + IDE  – 100% OK")
    assert "kilka_sztuk" in f("Dyski sprawne od 120gb do 1tb")
    assert "kilka_sztuk" not in f("Corsair MP700 PRO 2TB PCIe Gen5 NVMe SSD 12400MBs Odczyt M.2 x4")
    assert "z_dodatkami" in f("GOODRAM PX600 500GB NVMe M.2 + radiator SAVIO")
    assert "brak_pojemnosci" in f("Dysk twardy do laptopa")
    # ta sama pojemność dwa razy albo prędkość/standard to NIE kilka sztuk
    assert "kilka_sztuk" not in f("Ssd PNY 500Gb cs900 SATA 512Gb dysk")
    assert "kilka_sztuk" not in f("Dysk dell emc 480GB SSD SATA 6G 2,5 AF 512e 0KCT7J")
    assert "kilka_sztuk" not in f("Dysk Seagate 7200RPM 1TB 3,5\" 1000GB")
    assert "z_dodatkami" not in f("Dysk twardy SSD 128GB WALRAM 2,5 calowy półprzewodnikowy SATA III")


def test_description_decides_when_title_is_vague():
    assert classify("Dysk 1.92Tb NOWY", "Dysk SSD Samsung PM883, SATA", None, None, None)["kind"] == "ssd"
    assert classify("Dysk 1.92Tb NOWY", "", None, None, None)["kind"] == "do_sprawdzenia"
