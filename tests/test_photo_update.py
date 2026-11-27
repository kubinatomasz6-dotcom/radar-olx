"""Claude's photo analysis updates the offer's features (src/profiles/dyski_cechy.apply_photo)."""
from src.profiles.dyski import classify
from src.profiles.dyski_cechy import apply_photo, extract
from src.score import load_config, score


def feats(title, desc=""):
    c = classify(title, desc, None, None, None)
    return extract(title, desc, c["kind"], c["flags"]), c["kind"]


def photo(**kw):
    z = {"zdjecia_wlasne": "tak", "marka": None, "model": None, "pojemnosc_gb": None, "numer_czesci": None,
         "interfejs": None, "kondycja_proc": None, "godziny_pracy": None, "zapisane_tb": None,
         "temperatura_c": None, "zrodlo_danych_smart": None, "stan_fizyczny": "", "oznaki_podrobki": [],
         "inne_informacje": []}
    z.update(kw)
    return z


def test_photo_fills_and_overrides_text():
    f, kind = feats("Dysk SSD M.2 NVMe 1TB", "stan 90%")
    assert (f["health_pct"], f["disk_type"], f["brand"]) == (90, "nvme", None)
    ch = apply_photo(f, photo(marka="Samsung", model="990 PRO", pojemnosc_gb=1000, interfejs="NVMe PCIe 4.0 M.2 2280",
                              kondycja_proc=98, godziny_pracy=1234, zapisane_tb=12.5, temperatura_c=41,
                              numer_czesci="MZ-V9P1T0"), kind)
    assert f["brand"] == "Samsung" and f["model"] == "990 Pro"
    assert f["disk_type"] == "nvme_gen4"                      # z naklejki: NVMe -> NVMe Gen4
    assert f["health_pct"] == 98 and f["hours"] == 1234       # zrzut ekranu wygrywa z opisem
    assert (f["tbw"], f["temperature_c"], f["part_number"]) == (12.5, 41, "MZ-V9P1T0")
    assert "niezgodnosc_kondycji" in f["flags"]               # 90% w opisie vs 98% na zrzucie (> 5 pkt)
    assert "dane_ze_zdjec" in f["flags"]
    assert any(c.startswith("kondycja: 90%") for c in ch)


def test_capacity_mismatch_is_flagged_and_photo_wins():
    f, kind = feats("Dysk SSD Samsung 870 EVO 1TB")
    apply_photo(f, photo(pojemnosc_gb=500, model="870 EVO"), kind)
    assert f["capacity_gb"] == 500 and "niezgodnosc_pojemnosci" in f["flags"]


def test_1000_vs_1024_is_not_a_mismatch():
    f, kind = feats("Dysk SSD Kingston KC3000 1TB")
    apply_photo(f, photo(pojemnosc_gb=1024), kind)
    assert "niezgodnosc_pojemnosci" not in f["flags"]


def test_type_family_mismatch():
    f, kind = feats("Dysk SSD M.2 NVMe Gen4 1TB Lexar")
    apply_photo(f, photo(interfejs="SATA III 2,5\"", marka="Lexar"), kind)
    assert f["disk_type"] == "sata_25" and "niezgodnosc_typu" in f["flags"]


def test_stock_photos_fake_and_worn():
    f, kind = feats("Dysk SSD 4TB 990 PRO nowy")
    apply_photo(f, photo(zdjecia_wlasne="nie", oznaki_podrobki=["inna naklejka niż oryginał"], kondycja_proc=40), kind)
    assert {"zdjecia_stockowe", "podrobka_wg_zdjec", "zuzyty"} <= set(f["flags"])


def test_photo_shows_better_health_than_text_removes_worn():
    f, kind = feats("Dysk nvme 970 evo plus 250gb", "zdrowie dysku wynosi 0%")
    assert "zuzyty" in f["flags"]
    apply_photo(f, photo(kondycja_proc=95), kind)
    assert "zuzyty" not in f["flags"]


def test_nothing_visible_changes_nothing():
    f, kind = feats("Dysk SSD Crucial MX500 500GB SATA")
    before = dict(f)
    assert apply_photo(f, photo(), kind) == []
    assert {k: f[k] for k in ("capacity_gb", "disk_type", "brand", "model")} == \
           {k: before[k] for k in ("capacity_gb", "disk_type", "brand", "model")}


def test_new_capacity_changes_price_per_tb():
    cfg = load_config()
    f, kind = feats("Dysk SSD Samsung 870 EVO 1TB")
    assert score(400, f, [], cfg)[0] == 400.0
    apply_photo(f, photo(pojemnosc_gb=500), kind)
    assert score(400, f, [], cfg)[0] == 800.0                 # te same 400 zł za połowę pojemności
