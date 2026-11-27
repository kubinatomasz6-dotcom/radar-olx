"""Rules shared by all profiles."""
import re

# Ogłoszenia, w których ktoś KUPUJE, a nie sprzedaje ("Kupię RTX 3060", "Skup procesorów", "Szukam RAM").
WANTED = r"^\W*(kupi[eę]|kupuj[eę]|skup\b|skupuj|szukam|poszukuj[eę]|zamieni[eę]\b.*\bna\b)|\bskup (dysk|kart|proces|ram|komput|laptop|podzesp|elektron)"


def is_wanted(title: str) -> bool:
    return re.search(WANTED, (title or "").lower()) is not None
