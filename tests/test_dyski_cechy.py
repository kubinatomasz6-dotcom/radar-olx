"""Feature extraction + scoring tests on REAL OLX titles/descriptions (2026-11-04)."""
from src.profiles.dyski import classify
from src.profiles.dyski_cechy import extract, health_pct, hours
from src.score import load_config, score


def feats(title, desc=""):
    c = classify(title, desc, None, None, None)
    return extract(title, desc, c["kind"], c["flags"])


def test_capacity_type_brand_model():
    f = feats("Dysk SSD Samsung 990 PRO 1TB M.2 2280 PCI-E x4 Gen4 NVMe")
    assert (f["capacity_gb"], f["disk_type"], f["brand"], f["model"]) == (1000, "nvme_gen4", "Samsung", "990 Pro")
    f = feats("Dysk SSD Crucial MX500 500GB SATA, 1454h")
    assert (f["capacity_gb"], f["disk_type"], f["brand"], f["model"], f["hours"]) == (500, "sata_25", "Crucial", "MX500", 1454)
    f = feats("Corsair MP700 PRO 2TB PCIe Gen5 NVMe SSD 12400MBs Odczyt M.2 TOMI-TECH")
    assert (f["capacity_gb"], f["disk_type"], f["brand"]) == (2000, "nvme_gen5", "Corsair")
    f = feats("nowy dysk ssd wd black sn850p na 4 tb  z radiatorom do playstation 5")
    assert (f["capacity_gb"], f["disk_type"], f["brand"], f["model"]) == (4000, "nvme_gen4", "WD", "SN850P")
    f = feats("Dysk SK Hynix SC311 256GB SSD M.2 2280 SATA")
    assert (f["disk_type"], f["brand"]) == ("m2_sata", "SK hynix")
    f = feats("Samsung MU-PE2TOR T7 Shield 2TB NVMe 1050MB/s Mini Dysk Zewnętrzny IP65 Gwarancja !")
    assert (f["capacity_gb"], f["disk_type"]) == (2000, "zewnetrzny_ssd")
    f = feats("Dysk HDD Seagate IronWolf Pro 8TB (7200RPM, 256MB)")
    assert (f["capacity_gb"], f["disk_type"], f["brand"], f["model"]) == (8000, "hdd", "Seagate", "IronWolf Pro")
    f = feats("Dysk twardy Western Digital WD Purple WD40PURX 2TB SATA 3,5\" Monitoring")
    assert (f["capacity_gb"], f["disk_type"], f["brand"]) == (2000, "hdd_35", "WD")
    f = feats("Dysk  1T  ,SSD 2,5\" Goodram CX400 Gen.2")
    assert (f["capacity_gb"], f["disk_type"], f["brand"], f["model"]) == (1000, "sata_25", "Goodram", "CX400")


def test_capacity_from_description_only_as_fallback():
    f = feats("Dysk SSD Samsung", "Sprzedam dysk SSD 512 GB, sprawny.")
    assert f["capacity_gb"] == 512 and "pojemnosc_z_opisu" in f["flags"]


def test_health():
    assert health_pct("stan według crystaldiskinfo: 83%, czas pracy około 12 896 godzin") == 83
    assert health_pct("kondycja wg s.m.a.r.t.: 92% (dobry)") == 92
    assert health_pct("żywotność dysku 100%  przebieg dysku zaledwie 3 godziny") == 100
    assert health_pct("znikome zużycie i 100% zdrowia według programu crystal") == 100
    assert health_pct("zużycie 3%") == 97
    assert health_pct("dysk w 100% sprawny, testowany") is None          # "sprawny" to nie kondycja
    assert health_pct("na sprzedaż oferuję w 100% sprawny dysk ssd") is None
    assert health_pct("posiada 0,1% bad sectorów") is None                # ułamek, nie kondycja
    assert health_pct("do 20% większa wydajność") is None                 # marketing
    assert health_pct("programy diagnostyczne pokazują jego stan jako 0%") == 0


def test_hours():
    assert hours("Dysk SSD Crucial MX500 500GB SATA, 1454h", "") == 1454
    assert hours("Dysk", "stan 83%, czas pracy około 12 896 godzin.") == 12896
    assert hours("Dysk", "przebieg dysku 4978 godzin") == 4978
    assert hours("Dysk", "wysyłka w 24 godziny") is None


def test_score_and_flags():
    cfg = load_config()
    f = feats("Dysk SSD Samsung 990 PRO 1TB M.2 2280 PCI-E x4 Gen4 NVMe")
    assert score(450, f, [], cfg)[1] == "swietna"           # 450 zł/TB <= 465
    assert score(600, f, [], cfg)[1] == "droga"
    assert score(None, f, [], cfg) == (None, None, [])
    assert score(450, f, ["kilka_sztuk"], cfg) == (None, None, ["cena_za_komplet"])
    f4 = feats("Dysk SSD Samsung 9100 PRO NVMe 4TB PCIe 5.0 NOWY")
    assert "podejrzana" in score(700, f4, [], cfg)[2]        # 175 zł/TB przy rynku ~600
    assert "podrobka" in classify("Dysk SSD M.2 4TB – Model 990 PRO (SATA NGFF / zamiennik)", "", None, None, None)["flags"]
    assert "zuzyty" in feats("Dysk nvme 970 evo plus 250gb", "zdrowie dysku wynosi 0%")["flags"]


def test_model_key_bez_podwojnej_marki():
    """Z-4.7 (SW-17, DA-13): „WD WD BLUE 2TB” -> „WD BLUE 2TB” (model bez prefiksu marki)."""
    from src.profiles import dyski_cechy
    f = dyski_cechy.extract("Dysk WD Blue 2TB", "", "hdd", [])
    assert f["brand"] == "WD" and f["model"] == "BLUE" and f["model_key"] == "WD BLUE 2TB"
    assert dyski_cechy.model_key({"brand": "WD", "model": "WD RED", "capacity_gb": 4000}) == "WD RED 4TB"
    assert dyski_cechy.bez_marki("Samsung", "990 Pro") == "990 Pro"


def test_ram_typ_format_z_klucza():
    """Z-4.8: klucz „ram|typ|DDR3L|SO-DIMM” – format z 4. części klucza, nie „format nieznany”."""
    from src import katalog, wycena
    assert katalog.describe("ram|typ|DDR3L|SO-DIMM")[:2] == ("DDR3L", "SO-DIMM")
    assert wycena.key_name(("ram", "typ", "DDR3L", "SO-DIMM")) == "DDR3L SO-DIMM"
