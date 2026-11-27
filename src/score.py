"""Price per TB and value score vs. the user's thresholds in config.yaml."""
from pathlib import Path

import yaml

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.yaml"


def load_config(path: Path = CONFIG_PATH) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def score(price: float | None, f: dict, class_flags: list[str], cfg: dict) -> tuple[float | None, str | None, list[str]]:
    """Returns (pln_per_tb, score, extra_flags).

    No zł/TB when: no price, no capacity, or several disks in one offer (price is for the lot).
    """
    extra = []
    cap = f.get("capacity_gb")
    if not price or price <= 1 or not cap:
        return None, None, extra
    if "kilka_sztuk" in class_flags:
        return None, None, ["cena_za_komplet"]
    per_tb = round(price / (cap / 1000), 1)
    th = cfg["thresholds_pln_per_tb"]
    t = th.get(f.get("disk_type")) or th["ssd" if f.get("is_ssd") else "hdd"]
    s = "swietna" if per_tb <= t["great"] else "dobra" if per_tb <= t["good"] else "droga"
    sus = cfg.get("suspicious", {})
    # Za tanio, żeby było prawdziwe: duża pojemność i cena poniżej ułamka progu "świetna"
    # (np. "Samsung 9100 PRO 4TB za 700 zł" = 175 zł/TB przy rynku ~600).
    if cap >= sus.get("min_capacity_gb", 1000) and per_tb <= t["great"] * sus.get("ratio_of_great", 0.5):
        extra.append("podejrzana")
    return per_tb, s, extra
