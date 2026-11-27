"""Classification + features for GPUs, CPUs, RAM and desktop PCs."""
import pytest

from src.profiles import karty, komputery, procesory, ram


def run(mod, title):
    c = mod.classify(title, "", None, None, None)
    f = mod.extract(title, "", c["kind"], c["flags"]) if c["is_target"] else {}
    return c, f


@pytest.mark.parametrize("title,kind,key,maker", [
    ("Karta graficzna MSI GeForce RTX 3060 Ventus 2X 12GB OC", "karta", "RTX 3060 12GB", "MSI"),
    ("Asus TUF RX 6700 XT 12GB", "karta", "RX 6700 XT 12GB", "ASUS"),
    ("Gigabyte RTX 4070 Ti Super Gaming OC 16G", "karta", "RTX 4070 Ti Super 16GB", "Gigabyte"),
    ("Sapphire Pulse RX 7800 XT 16GB", "karta", "RX 7800 XT 16GB", "Sapphire"),
    ("RTX 5090 32GB Founders Edition", "karta", "RTX 5090 32GB", "NVIDIA FE"),
    ("Riser do karty graficznej PCIe x16", "akcesorium", None, None),
    ("Pudełko po RTX 3080", "akcesorium", None, None),
    ("Zestaw płyta główna + i5 + GTX 1060", "zestaw", None, None),
    ("Kupię RTX 3070", "kupie", None, None),
])
def test_gpu(title, kind, key, maker):
    c, f = run(karty, title)
    assert c["kind"] == kind
    if f:
        assert (f["model_key"], f["brand"]) == (key, maker)


def test_gpu_flags():
    assert "kilka_sztuk" not in run(karty, "MSI RTX 3060 Ventus 2X 12GB")[0]["flags"]   # 2X = wentylatory
    assert "kilka_sztuk" in run(karty, "2x RTX 3070 Gigabyte")[0]["flags"]
    assert "uszkodzony" in run(karty, "RTX 3070 uszkodzona artefakty")[0]["flags"]


@pytest.mark.parametrize("title,kind,key,socket", [
    ("Procesor Intel Core i5-12400F BOX", "procesor", "Intel i5-12400F", "LGA1700"),
    ("AMD Ryzen 7 5800X3D", "procesor", "AMD Ryzen 7 5800X3D", "AM4"),
    ("Ryzen 5 7600X", "procesor", "AMD Ryzen 5 7600X", "AM5"),
    ("Intel Xeon E5-2680 v4", "procesor", "Intel Xeon E5-2680 v4", None),
    ("Intel Xeon Silver 4210", "procesor", "Intel Xeon Silver 4210", None),
    ("i7 4790k + chłodzenie", "procesor", "Intel i7-4790K", "LGA1150"),
    ("Intel Core Ultra 7 265K", "procesor", "Intel Core Ultra 7 265K", "LGA1851"),
    ("Chłodzenie do procesora AM4", "akcesorium", None, None),
    ("Płyta główna B450 + Ryzen 5 3600", "zestaw", None, None),
])
def test_cpu(title, kind, key, socket):
    c, f = run(procesory, title)
    assert c["kind"] == kind
    if f:
        assert (f["model_key"], f["disk_type"]) == (key, socket)


@pytest.mark.parametrize("title,kind,key", [
    ("Pamięć RAM DDR4 16GB (2x8GB) 3200MHz Kingston Fury", "ram", "DDR4 DIMM 16GB (2x8) 2933-3200"),
    ("Corsair Vengeance DDR5 32GB 2x16 6000 CL30", "ram", "DDR5 DIMM 32GB (2x16) 5600-6000"),
    ("8GB DDR4 SODIMM", "ram", "DDR4 SO-DIMM 8GB"),
    ("Kości RAM 4x16GB DDR4 ECC REG serwerowe", "ram", "DDR4 DIMM ECC 64GB (4x16)"),
    ("Laptop Dell 8GB RAM", "sprzet", None),
    ("Radiator do RAM", "akcesorium", None),
])
def test_ram(title, kind, key):
    c, f = run(ram, title)
    assert c["kind"] == kind
    if f:
        assert f["model_key"] == key
    assert "z_dodatkami" not in run(ram, "Ram ddr3 4gb do laptopa")[0]["flags"]


@pytest.mark.parametrize("title,kind,key,ram_gb", [
    ("Komputer gamingowy i5-12400F RTX 3060 12GB 16GB RAM 1TB SSD", "komputer", "i5-12400F + RTX 3060 12GB", 16),
    ("Dell OptiPlex 7050 SFF i5-6500 8GB 256GB SSD", "komputer", "i5-6500 (bez dedykowanej karty)", 8),
    ("PC do gier Ryzen 5 5600 RX 6700 XT 32GB", "komputer", "Ryzen 5 5600 + RX 6700 XT 12GB", 32),
    ("PC i7-8700 / GTX 1070 8GB / 16GB / 500GB SSD", "komputer", "i7-8700 + GTX 1070 8GB", 16),
    ("Komputer i9 RTX 4090 24GB 64GB RAM", "komputer", "RTX 4090 24GB (procesor ?)", 64),
    ("Monitor 24 cale", "akcesorium", None, None),
    ("Karta graficzna GTX 1050", "czesci", None, None),
    ("Laptop HP 15", "laptop", None, None),
    # 05.11 – z rankingu: laptopy bez słowa "laptop", zestawy części, All-in-One
    ("MSI Vector 16 HX A14VHG • i9-14900HX • 32GB • RTX 4080 • 1TB SSD", "laptop", None, None),
    ("Lenovo ThinkPad T480 i5-8350U 16GB", "laptop", None, None),
    ("Dell Latitude 5490 i5 8GB 256 SSD", "laptop", None, None),
    ("Acer Nitro 5 Ryzen 5 4600H GTX 1650", "laptop", None, None),
    ("Gaming 15,6\" i7 RTX 3060 16GB", "laptop", None, None),
    ("ASUS ROG Zephyrus G14 RTX 4060", "laptop", None, None),
    ("Mini PC Beelink Ryzen 7 5800H 16GB 500GB", "komputer", "Ryzen 7 5800H (bez dedykowanej karty)", 16),
    ("Lenovo Legion T5 tower i7-10700 RTX 3070 / 16GB RAM", "komputer", "i7-10700 + RTX 3070 8GB", 16),
    ("estaw: Intel Core i7-10700K + 32GB RAM DDR4 Goodram IRDM X 3200MHz", "komputer", "i7-10700K (bez dedykowanej karty)", 32),
    ("Zestaw: Intel Core i7-10700K + 32GB RAM DDR4 Goodram", "czesci", None, None),
    ("Zestaw płyta główna B450 + Ryzen 5 2600 + 16GB", "czesci", None, None),
    ("Komputer pod procesory Intel core I7 6-7 generacji DDR4", "czesci", None, None),
    ("Obudowa PC Tower, MSI B450 Tomahawk, karta WiFi", "czesci", None, None),
    ("Komputer Lenovo m900z AIO i5-6500 8Gb DDR4", "aio", None, None),
    ("iMac 27\" Retina 5K (2020)", "aio", None, None),
    ("Komputer gamingowy i5-10400F | GTX 1650 4 GB | 16 GB RAM", "komputer", "i5-10400F + GTX 1650 4GB", 16),
    # audyt 05.11: AIO = chłodzenie, desktopy z nazwą podobną do laptopa, mini PC z procesorem U/H
    ("Komputer gamingowy GTX 1660 SUPER  16 GB RAM | AIO 240 mm | Intel Optane", "komputer", "GTX 1660 Super 6GB (procesor ?)", 16),
    ("Komputer RTX 5060Ti / Ryzen 7 / SSD / 16GB RAM / Akwarium Aio ARGB", "komputer", "RTX 5060 Ti (procesor ?)", None),
    ("ACER Nitro 50 N50-620 i5-11400f 16 GB RAM 1TB SSD RTX3060 12GB", "komputer", "i5-11400F + RTX 3060 12GB", 16),
    ("Komputer MSI Cubi 5 12M-405BEU Intel Core i7-1255U 2x LAN", "komputer", "i7-1255U (bez dedykowanej karty)", None),
    ("Gigabyte G5 i5 11400h/3060/512GB/16GB ram", "laptop", None, None),
    ("Nexoc G730 17,3\" / i7 - 4700MQ / GTX 980M / 24 GB RAM", "laptop", None, None),
    ("Komputer All-in-One ASUS Vivo AiO 24\" i5-1135G7 16GB SSD", "aio", None, None),
    ("Kupię komputer", "kupie", None, None),
])
def test_pc(title, kind, key, ram_gb):
    c, f = run(komputery, title)
    assert c["kind"] == kind
    if f:
        assert (f["model_key"], f["capacity_gb"]) == (key, ram_gb)


@pytest.mark.parametrize("title,key", [          # z audytu prawdziwych tytułów (04.11)
    ("Sprzedam Gigabyte GeForce 1660 Super", "GTX 1660 Super 6GB"),
    ("Karta graficzna 5060ti", "RTX 5060 Ti"),
    ("Asus 1050Ti Rog Strix Gaming OC 4GB Ram", "GTX 1050 Ti 4GB"),
    ("Karta graficzna Gigabyte GeForce770", "GTX 770"),
    ("karta grafiki Ge Force 550 Ti Gainward", "GTX 550 Ti"),
    ("Zotac GTS250 Eco 1gb", "GTS 250 1GB"),
    ("Karta graficzna Nvidia 9800gt", "GeForce 9800 GT"),
    ("Nvidia Quadro K620 2GB sprawna, niskoprofilowa", "Quadro K620 2GB"),
    ("Quadro RTX 4000 8GB", "Quadro RTX 4000 8GB"),
    ("Karta graficzna NVIDIA RTX A1000 8GB", "RTX A1000 8GB"),
    ("Karta graficzna ASUS Radeon R7 250 1GB GDDR5", "R7 250 1GB"),
    ("karta grafiki galaxy gf 8600 gts-e 512mb ddr3", "GeForce 8600 GTS"),
    ("PowerColor GeForce2 MX 32 MB AGP – RETRO PC – karta graficzna", "retro: Geforce2 MX 32"),
])
def test_gpu_real_titles(title, key):
    c, f = run(karty, title)
    assert c["kind"] == "karta" and f["model_key"] == key
