"""Osoby z zespołu: osobny PIN = osobny profil (Obserwowane – kto dodał, łapki, „Moje”).

PIN-y NIE są w kodzie (repo publiczne). Zmienna środowiskowa / Secrets:
    PANEL_OSOBY = "Imię1:PIN1, Imię2:PIN2, Imię3:PIN3"
Wspólny PIN zespołu (PANEL_PIN) dalej działa – loguje bez profilu. Stare PANEL_HASLO jest ignorowane (usunięte 06.12).
"""
from __future__ import annotations

import hmac
import os


def osoby() -> dict[str, str]:
    """PIN -> imię (z PANEL_OSOBY). Błędne wpisy pomijane."""
    out: dict[str, str] = {}
    for wpis in os.getenv("PANEL_OSOBY", "").split(","):
        imie, _, pin = wpis.partition(":")
        imie, pin = imie.strip(), pin.strip()
        if imie and pin.isdigit():
            out[pin] = imie
    return out


def kto(pin: str | None) -> str | None:
    """Imię osoby dla PIN-u (porównanie odporne na pomiar czasu) albo None."""
    if not isinstance(pin, str) or not pin:
        return None
    for p, imie in osoby().items():
        if hmac.compare_digest(p, pin):
            return imie
    return None


def znak(haslo: str, imie: str) -> str:
    """Podpis zapamiętanego logowania osoby (ciasteczko / ?rk=) – bez PIN-u w przeglądarce."""
    return hmac.new(haslo.encode(), f"radar-osoba|{imie}".encode(), "sha256").hexdigest()


def z_znaku(haslo: str, podpis: str | None) -> str | None:
    """Imię osoby, której podpis pasuje, albo None."""
    if not haslo or not isinstance(podpis, str) or not podpis:
        return None
    for imie in osoby().values():
        if hmac.compare_digest(znak(haslo, imie), podpis):
            return imie
    return None
