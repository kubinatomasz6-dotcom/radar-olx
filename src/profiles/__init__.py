"""Per-profile rules. A profile has:
    classify(title, description, category_id, disk_param, condition) -> {kind, is_target, reason, flags}
    extract(title, description, kind, flags) -> features dict   (only for is_target offers)
    apply_photo(features, photo_facts, kind) -> list of changes  (optional: Claude's photo analysis)
    per_tb = True  -> scored by zł/TB thresholds (disks); otherwise by price vs. the same model on OLX.

New component = new modules here + an entry in PROFILES (+ the profile in pobieranie/pobierz_olx.js).
"""
from types import SimpleNamespace

from . import dyski, dyski_cechy, karty, komputery, plyty, procesory, ram

PROFILES = {
    "dyski": SimpleNamespace(classify=dyski.classify, extract=dyski_cechy.extract,
                             apply_photo=dyski_cechy.apply_photo, per_tb=True, target="dysk"),
    "karty_graficzne": SimpleNamespace(classify=karty.classify, extract=karty.extract, target="karta"),
    "procesory": SimpleNamespace(classify=procesory.classify, extract=procesory.extract, target="procesor"),
    "ram": SimpleNamespace(classify=ram.classify, extract=ram.extract, target="ram"),
    "plyty_glowne": SimpleNamespace(classify=plyty.classify, extract=plyty.extract, target="plyta"),
    "komputery": SimpleNamespace(classify=komputery.classify, extract=komputery.extract, target="komputer"),
}
