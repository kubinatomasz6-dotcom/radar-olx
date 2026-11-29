"""Wycena opłacalności (src/wycena.py): poziomy, przyciąganie, leave-one-out, dostawa, ocena."""
import random

import pytest

from src import wycena
from src.wycena import Engine, Group, cpu_family, gpu_chip, wmedian

S = wycena.settings({})                                  # same wartości domyślne
LOC = {"miasto": "Warszawa", "home": (52.23, 21.01), "daleko_km": 40}
NOW = "2026-11-05T12:00:00Z"


def offer(i, profile, price, key=None, active=1, cond="Używane", **kw):
    o = {"id": i, "profile": profile, "price": price, "active": active, "condition": cond, "olx_delivery": 1,
         "city": "Kraków", "title": "x", "description": "", "created_at": "2026-11-04T10:00:00Z",
         "first_seen": "2026-11-04T10:00:00Z", "last_seen": NOW, "lat": None, "lon": None, "model_key": key,
         "capacity_gb": None, "disk_type": None, "is_ssd": None, "health_pct": None, "hours": None,
         "extra_d": {}, "flags": set(), "fflags_list": [], "gone_ts": None, "drops": 0}
    o.update(kw)
    return o


def test_group_leave_one_out_matches_brute_force():
    random.seed(7)
    for _ in range(2000):
        n = random.randint(1, 10)
        items = [(random.choice([1.0, 2.0, random.random() * 3]), random.choice([0.5, 1.0, 2.0]), i) for i in range(n)]
        skip = random.randint(-1, n - 1)
        rest = sorted((v, w) for v, w, i in items if i != skip)
        assert Group(items).median(skip)[0] == (wmedian(rest) if rest else None)


@pytest.mark.parametrize("key,fam", [("Intel i5-7400", "Intel i5 gen7"), ("Intel i5-12400F", "Intel i5 gen12"),
                                     ("AMD Ryzen 5 2600", "AMD Ryzen 5 2xxx"), ("AMD Ryzen 7 5800X3D", "AMD Ryzen 7 5xxx"),
                                     ("Intel Xeon E5-2680 v4", "Intel Xeon E5-26xx v4"), ("Intel Pentium G4560", None)])
def test_cpu_family(key, fam):
    assert cpu_family(key) == fam


def test_gpu_chip():
    assert gpu_chip("RTX 3060 12GB") == "RTX 3060" and gpu_chip("RX 460") == "RX 460" and gpu_chip(None) is None


GONE = "2026-11-04T12:00:00Z"                            # zniknęło z OLX dzień temu = sprzedane


def sold(i, profile, price, key=None, **kw):
    return offer(i, profile, price, key, active=0, gone_ts=GONE, **kw)


def test_rare_model_pulled_to_family():
    """Jedna sprzedana i7-4790 (droga) + 10 sprzedanych i7 4. gen. po ~300 zł -> wycena blisko rodziny."""
    offers = [sold(i, "procesory", 300 + i, "Intel i7-4770") for i in range(10)]
    offers += [sold(100, "procesory", 600, "Intel i7-4790"), offer(101, "procesory", 250, "Intel i7-4790")]
    eng = Engine(offers, S, now=wycena._parse(NOW))
    v = eng.value(offers[-1])                            # ocena oferty 101: sprzedaże rodziny + 1 sprzedana i7-4790
    assert 300 < v["value"] < 400 and v["level"] == "model" and v["zrodlo"] == "sprzedaz"
    # Z-4.4 (DA-11): 1 sprzedaż na użytym poziomie (model) < min_sprzedanych -> pewność niska, choć 10 w rodzinie
    assert v["conf"] == "niska" and v["conf_dane"] == "srednia"


def test_offer_does_not_value_itself_and_outliers_ignored():
    offers = [sold(i, "karty_graficzne", 500, "RTX 2060 6GB") for i in range(8)]
    offers.append(sold(50, "karty_graficzne", 5000, "RTX 2060 6GB"))       # literówka w cenie
    offers.append(sold(51, "karty_graficzne", 300, "RTX 2060 6GB"))
    eng = Engine(offers, S, now=wycena._parse(NOW))
    assert eng.value(offers[-1])["value"] == pytest.approx(500, rel=0.01)   # 5000 odcięte, 300 nie liczy samej siebie
    assert eng.value(offers[0])["conf"] == "wysoka"


def test_value_is_sale_price_not_asking_price():
    """GTX 1050 Ti: wystawione po 250–300, sprzedane po ~180 -> wartość = cena sprzedaży, nie mediana wystawionych."""
    offers = [offer(i, "karty_graficzne", 250 + 10 * (i % 6), "GTX 1050 Ti 4GB") for i in range(30)]
    offers += [sold(100 + i, "karty_graficzne", 170 + 5 * (i % 4), "GTX 1050 Ti 4GB") for i in range(8)]
    probe = offer(200, "karty_graficzne", 230, "GTX 1050 Ti 4GB")
    eng = Engine(offers + [probe], S, now=wycena._parse(NOW))
    v = eng.value(probe)
    assert 170 <= v["value"] <= 190 and v["zrodlo"] == "sprzedaz" and v["conf"] == "wysoka"
    # wygasłe (zniknęło w ostatnich dniach ważności) to nie sprzedaż
    exp = [sold(300 + i, "karty_graficzne", 90, "GTX 1050 Ti 4GB", valid_to="2026-11-05T00:00:00Z") for i in range(20)]
    assert Engine(offers + exp + [probe], S, now=wycena._parse(NOW)).value(probe)["value"] == pytest.approx(v["value"])


def test_too_few_sales_uses_cheapest_quarter_of_asks():
    offers = [offer(i, "karty_graficzne", 200 + 20 * i, "RX 580 8GB") for i in range(12)]   # 200..420
    offers += [sold(100 + i, "karty_graficzne", 150, "RX 580 8GB") for i in range(3)]       # 3 < min_sprzedanych
    probe = offer(200, "karty_graficzne", 200, "RX 580 8GB")
    v = Engine(offers + [probe], S, now=wycena._parse(NOW)).value(probe)
    assert v["zrodlo"] == "oferty" and v["conf"] == "niska" and v["value"] == pytest.approx(260, abs=21)


def test_manual_price_and_manual_sales():
    offers = [sold(i, "karty_graficzne", 300, "GTX 1060 6GB") for i in range(10)]
    probe = offer(200, "karty_graficzne", 250, "GTX 1060 6GB")
    key = ("karty_graficzne", "model", "GTX 1060 6GB")
    v = Engine(offers + [probe], S, now=wycena._parse(NOW), manual_prices={key: 220}).value(probe)
    assert v["value"] == 220 and v["zrodlo"] == "reczna" and v["conf"] == "wysoka"          # cena zespołu wygrywa
    sales = [{"tpl": probe, "price": 200.0}] * 8                                            # nasze sprzedaże po 200
    v = Engine(offers + [probe], S, now=wycena._parse(NOW), manual_sales=sales).value(probe)
    assert v["value"] == pytest.approx(200, rel=0.01)                                       # ważą 2× zniknięcia


def test_pc_sets_priced_by_class_config_and_ram():
    """Komputery: klasa (generacja CPU + układ) -> konfiguracja -> +RAM; handlarze się liczą, monitor i niekompletne nie."""
    pc = lambda i, price, key, cpu, gpu=None, ram=8, **kw: offer(
        i, "komputery", price, key, extra_d={"cpu_key": cpu, "gpu_key": gpu, "ram_gb": ram}, **kw)
    o = pc(1, 500, "i5-6500 (bez dedykowanej karty)", "Intel i5-6500")
    assert [k for _, k, _, _ in wycena.levels(o)] == [
        ("komputery", "klasa", "Intel i5 gen6 · bez karty"), ("komputery", "model", "i5-6500 (bez dedykowanej karty)"),
        ("komputery", "pelna", "i5-6500 (bez dedykowanej karty)", 8)]
    assert wycena.levels({**o, "flags": {"handlarz"}})                               # handlarz: liczy się
    assert not wycena.levels({**o, "title": "Komputer i5 z monitorem 24"})           # monitor w cenie: nie
    assert wycena.levels({**o, "title": "Komputer i5 bez monitora"})
    assert not wycena.levels({**o, "flags": {"niekompletny"}})
    assert not wycena.levels(pc(2, 900, "GTX 1060 6GB (procesor ?)", None, "GTX 1060 6GB"))
    assert wycena.pc_class("i5-7400 + GTX 1050 Ti 4GB") == "Intel i5 gen7 · GTX 1050 Ti"
    offers = [sold(10 + i, "komputery", 450, "i5-6500 (bez dedykowanej karty)", extra_d=o["extra_d"]) for i in range(6)]
    v = Engine(offers + [o], S, now=wycena._parse(NOW)).value(o)
    assert v["value"] == pytest.approx(450) and v["zrodlo"] == "sprzedaz"


@pytest.mark.parametrize("keys", [
    ["karty_graficzne|model|RTX 3060 12GB", "karty_graficzne|chip|RTX 3060 Ti", "karty_graficzne|model|RTX 3060 Ti 8GB",
     "karty_graficzne|model|GTX 1050 2GB", "karty_graficzne|chip|GTX 1050 Ti", "karty_graficzne|model|GTX 1050 Ti 4GB",
     "karty_graficzne|model|RX 6600 8GB", "karty_graficzne|model|RX 580 8GB"],
    ["procesory|rodzina|Intel i5 gen8", "procesory|model|Intel i5-8400", "procesory|model|Intel i5-8500",
     "procesory|rodzina|Intel i5 gen6", "procesory|model|Intel i5-6500", "procesory|model|AMD Ryzen 5 3600"],
    ["ram|typ_poj|DDR5|DIMM|32", "ram|typ_poj|DDR4|DIMM|8", "ram|typ_poj|DDR4|DIMM|16",
     "ram|model|DDR4 DIMM 16GB (2x8) 2933-3200", "ram|typ_poj|DDR4|SO-DIMM|8"],
    ["dyski|typ_poj|nvme_gen4|1000", "dyski|typ_poj|nvme_gen3|512", "dyski|typ_poj|sata_25|256",
     "dyski|typ_poj|hdd_35|2000"],
])
def test_catalog_default_order(keys):
    """Domyślny porządek cennika: kategoria -> seria (nowsze u góry) -> model; pozycja ogólna przed swoimi modelami."""
    from src import katalog
    assert sorted(keys, key=lambda k: katalog.describe(k)[2]) == keys
    kat, seria, _, lvl = katalog.describe("karty_graficzne|model|GTX 1050 Ti 4GB")
    assert (kat, seria, lvl) == ("NVIDIA GeForce", "GTX 10xx", 1)
    assert katalog.describe("procesory|model|Intel i5-8500")[:2] == ("Intel Core", "Core · 8. gen")   # seria = generacja
    assert katalog.describe("procesory|model|Intel i7-8700")[1] == katalog.describe("procesory|model|Intel i3-8100")[1]


@pytest.mark.parametrize("title,chip,vram", [
    ("GeForce rtx 1050 ti 4gb", "GTX 1050 Ti", 4),        # zły przedrostek -> poprawiony
    ("Karta gtx 4060 8GB", "RTX 4060", 8),
    ("Rtx 5060 to 16gb", "RTX 5060", None),              # 16 GB nie istnieje -> pamięć nieznana (bez zgadywania)
    ("RTX 3070 16GB", "RTX 3070", None),
    ("GeForce 9500 GT 512MB", "GeForce 9500 GT", None),  # stara nazwa
    ("Karta gtx 5500", None, None),                      # nie istnieje
    ("RTX 5700", None, None),
    ("RX 1650 XT", None, None),
    ("RTX 4060 Ti 16GB", "RTX 4060 Ti", 16),             # istnieje – bez zmian
    ("GT 520 2GB", "GT 520", 2),
])
def test_only_real_gpu_models(title, chip, vram):
    from src.profiles.karty import parse_gpu
    g = parse_gpu(title)
    assert (g["chip"], g["vram_gb"]) == (chip, vram)


@pytest.mark.parametrize("key,grupa", [
    ("karty_graficzne|model|GeForce 9600 GT", "NVIDIA GeForce – starsze (do 2010)"),
    ("karty_graficzne|model|Quadro P2000 5GB", "NVIDIA Quadro / RTX (stacje robocze)"),
    ("karty_graficzne|model|RTX A2000 6GB", "NVIDIA Quadro / RTX (stacje robocze)"),
    ("karty_graficzne|model|retro: Riva TNT2", "Retro (do 2005)"),
    ("karty_graficzne|model|Radeon 9250", "AMD Radeon – starsze"),
    ("karty_graficzne|model|GTS 450 1GB", "NVIDIA GTX / GT"),
    ("procesory|model|Intel i5-750", "Intel 1 gen · LGA1156 / LGA1366"),
    ("procesory|model|Intel i7-720QM", "Intel – mobilne (laptopowe)"),
    ("procesory|model|Intel i5-1135G7", "Intel – mobilne (laptopowe)"),
    ("procesory|model|Intel i5-3350P", "Intel 2–3 gen · LGA1155"),
    ("procesory|model|Intel Core Ultra 7 265K", "Intel Core Ultra · LGA1851"),
    ("procesory|model|Intel Core 2 Quad Q6600", "Intel Core 2 · LGA775"),
    ("procesory|model|AMD Threadripper 1920X", "AMD Threadripper"),
    ("procesory|model|Intel Xeon Gold 6140", "Intel Xeon"),
    ("procesory|model|Intel Xeon X5675", "Intel Xeon"),
])
def test_catalog_knows_old_and_pro_models(key, grupa):
    from src import katalog
    assert katalog.layout(key)[0] == grupa


def test_group_quantile_leave_one_out_matches_brute_force():
    random.seed(11)
    for _ in range(1000):
        n = random.randint(1, 10)
        items = [(random.random() * 3, random.choice([0.5, 1.0, 2.0]), i) for i in range(n)]
        skip = random.randint(-1, n - 1)
        rest = sorted((v, w) for v, w, i in items if i != skip)
        assert Group(items).quantile(0.25, skip)[0] == (wycena.wquantile(rest, 0.25) if rest else None)


def test_new_items_normalized_to_used():
    offers = []
    for m in range(3):
        offers += [offer(m * 10 + i, "ram", 100, f"DDR4 DIMM 16GB m{m}", capacity_gb=16,
                         extra_d={"typ": "DDR4", "format": "DIMM"}) for i in range(3)]
        offers += [offer(m * 10 + 5 + i, "ram", 130, f"DDR4 DIMM 16GB m{m}", cond="Nowe", capacity_gb=16,
                         extra_d={"typ": "DDR4", "format": "DIMM"}) for i in range(3)]
    eng = Engine(offers, S, now=wycena._parse(NOW))
    assert eng.new_x["ram"] == pytest.approx(1.3)
    used, new = offers[0], offers[5]
    assert eng.value(used)["value"] == pytest.approx(100, rel=0.02)
    assert eng.value(new)["value"] == pytest.approx(130, rel=0.02)


def test_disks_by_type_and_capacity_with_health():
    offers = [offer(i, "dyski", 300, capacity_gb=1000, disk_type="nvme_gen4", is_ssd=1) for i in range(10)]
    worn = offer(99, "dyski", 200, capacity_gb=960, disk_type="nvme_gen4", is_ssd=1, health_pct=85)
    eng = Engine(offers + [worn], S, now=wycena._parse(NOW))
    v = eng.value(worn)
    assert v["value"] == pytest.approx(300 * 0.96 * 0.9, rel=0.03)         # 960 GB -> koszyk 1 TB, kondycja ×0,9
    assert v["level"] == "typ+pojemność"


def test_total_cost_and_scoring(monkeypatch):
    monkeypatch.setattr(wycena.lokalizacja, "distance_km", lambda lat, lon, home: 100.0)
    o = offer(1, "karty_graficzne", 400)
    assert wycena.total_cost(o, S, LOC) == (415, "Przesyłka OLX +15 zł")
    assert wycena.total_cost({**o, "city": "Warszawa"}, S, LOC)[0] == 400
    pick = {**o, "olx_delivery": 0, "description": "Tylko odbiór osobisty", "lat": 50.0, "lon": 19.0}
    assert wycena.total_cost(pick, S, LOC) == (400 + 120, "dojazd 100 km +120 zł")


def test_run_writes_valuation(tmp_path, monkeypatch):
    """Cały przebieg na bazie z pipeline'u: wartość, koszt, ocena, cena docelowa, JSON z detalami."""
    import json
    from test_aktualizacje import ad, dump, run  # noqa: F401
    from src import db, importer, odbiornik
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(importer, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(odbiornik, "RAW_DIR", tmp_path / "raw")
    for k in ("DISCORD_WEBHOOK_URL", "DISCORD_BOT_TOKEN", "DEEPSEEK_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(k, "")
    conn = db.connect()
    from test_aktualizacje import sold_history
    sold_history(conn)                                    # 10 sprzedanych po 300 zł (zdjęte z OLX)
    ads = [ad(i, 300) for i in range(1, 11)] + [ad(11, 200, "Dysk SSD Samsung 870 EVO 1TB okazja")]
    run(conn, dump(ads, "2026-11-04T10:00:00+00:00"), "a")
    r = conn.execute("SELECT market_median, total_cost, vs_market_pct, score, target_price, fair_conf, wycena "
                     "FROM features WHERE offer_id = 11").fetchone()
    assert r[0] == pytest.approx(300, rel=0.02) and r[1] == 215            # 200 + Przesyłka OLX 15
    assert r[2] == pytest.approx((215 / 300 - 1) * 100, abs=1) and r[3] == "swietna" and r[5] == "srednia"   # 10 sprzedaży
    assert r[4] == round(300 * 0.9 - 15)
    w = json.loads(r[6])
    assert w["poziom"] == "typ+pojemność" and w["dostawa"].startswith("Przesyłka OLX") and w["zrodlo"] == "sprzedaz"
    # rejestr sprzedaży i zdjęcie cennika
    n, klucz, price = conn.execute("SELECT COUNT(*), MIN(klucz), MIN(price) FROM sprzedaze").fetchone()
    assert n == 11 and klucz.startswith("dyski|typ_poj|") and price == 300   # 10 + ogłoszenie "x" z 2. skanu
    c = conn.execute("SELECT cena, zrodlo, n_sprzedazy FROM cennik_dzienny WHERE klucz = ?", (klucz,)).fetchone()
    assert tuple(c) == (300, "sprzedaz", 11)


def test_registry_keeps_all_disappearances(tmp_path, monkeypatch):
    """Rejestr = WSZYSTKIE zniknięcia: czysta sprzedaż liczy się do ceny, uszkodzona tylko do statystyk (z powodem),
    wygasłe ogłoszenie osobno (rodzaj wygasla)."""
    from test_aktualizacje import ad, dump, run
    from src import db, importer, odbiornik
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(importer, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(odbiornik, "RAW_DIR", tmp_path / "raw")
    for k in ("DISCORD_WEBHOOK_URL", "DISCORD_BOT_TOKEN", "DEEPSEEK_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(k, "")
    conn = db.connect()
    expiring = {**ad(4, 310), "valid_to_time": "2026-11-05T00:00:00+00:00"}          # kończyło się za 15 h
    ads = [ad(1, 300), ad(2, 60, "Dysk SSD Samsung 870 EVO 1TB uszkodzony, nie działa"), expiring, ad(5, 300)]
    run(conn, dump(ads, "2026-11-04T08:00:00+00:00"), "a")
    run(conn, dump([ad(5, 300)], "2026-11-04T09:00:00+00:00"), "b")                  # 1, 2, 4 zniknęły
    rows = {r[0]: tuple(r[1:]) for r in conn.execute("SELECT offer_id, rodzaj, do_ceny, powod FROM sprzedaze")}
    assert rows[1] == ("sprzedana", 1, None)
    assert rows[2][:2] == ("sprzedana", 0) and "uszkodzony" in rows[2][2]
    assert rows[4][:2] == ("wygasla", 0) and rows[4][2].startswith("wygasło")
    assert 5 not in rows                                                             # nadal na OLX


def test_cheaper_same_model_drops_out_of_ranking(tmp_path, monkeypatch):
    """Reguła "są tańsze": 3+ tańsze aktywne ogłoszenia tego samego produktu -> flaga sa_tansze (poza rankingiem)."""
    import json
    from test_aktualizacje import ad, dump, run, sold_history
    from src import db, importer, jakosc, odbiornik
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(importer, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(odbiornik, "RAW_DIR", tmp_path / "raw")
    for k in ("DISCORD_WEBHOOK_URL", "DISCORD_BOT_TOKEN", "DEEPSEEK_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(k, "")
    conn = db.connect()
    sold_history(conn, price=400)                         # sprzedają się po 400
    ads = [ad(i, 250 + i) for i in range(1, 5)] + [ad(11, 300, "Dysk SSD Samsung 870 EVO 1TB okazja")]
    run(conn, dump(ads, "2026-11-04T10:00:00+00:00"), "a")
    fl, info = conn.execute("SELECT flags, wycena FROM features WHERE offer_id = 11").fetchone()
    assert "sa_tansze" in json.loads(fl) and json.loads(info)["tanszych"] == 4 and "sa_tansze" in jakosc.HOT_BAD
    fl1 = conn.execute("SELECT flags FROM features WHERE offer_id = 1").fetchone()[0]
    assert "sa_tansze" not in json.loads(fl1)             # najtańsza zostaje


def test_sold_at_is_last_seen_not_detection():
    """Z-4.2 (DA-04): data sprzedaży = ostatnio widziana aktywna (last_seen), nie przebieg, który zauważył zniknięcie;
    okno wyceny i „dni do sprzedaży” od tej daty."""
    o = offer(1, "karty_graficzne", 500, "RTX 2060 6GB", active=0, created_at="2026-08-20T10:00:00Z",
              last_seen="2026-09-01T10:00:00Z", gone_ts="2026-11-04T10:00:00Z")
    assert wycena.sold_ts(o) == "2026-09-01T10:00:00Z"
    now = wycena._parse(NOW)
    assert not wycena.likely_sold(o, now, S)                              # 65 dni temu – poza oknem 60 dni
    assert wycena.likely_sold(o, now, {**S, "sold_days": 90})
    assert wycena.sold_ts({"gone_ts": "2026-11-04T10:00:00Z", "last_seen": None}) == "2026-11-04T10:00:00Z"
    eng = Engine([o], {**S, "sold_days": 90}, now=now)
    assert eng.lifetimes[("karty_graficzne", "model", "RTX 2060 6GB")] == [pytest.approx(12.0)]   # do last_seen
