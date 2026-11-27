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
