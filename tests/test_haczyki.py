"""Haczyki w opisie ogłoszenia (src/jakosc.haczyki) – wykrywanie i zaprzeczenia."""
from src.jakosc import haczyki


def co(t):
    return [h["co"] for h in haczyki(t)]


def test_koparka():
    assert "pracowała w koparce" in co("Karta pracowała w koparce przez 9 miesięcy, sprawna.")
    assert co("Nigdy nie była używana w koparce kryptowalut, tylko do gier.") == []
    assert co("karta nie była używana jako koparka tylko do celów prywatnych") == []


def test_pudelko_zamiana_rezerwacja():
    assert "sprzedaje samo pudełko / sam box" in co("Sprzedaję samo pudełko po RTX 3080, bez karty.")
    assert "zamiana / kupię zamiast sprzedaży" in co("Sprzedam bądź zamienię na coś, masz propozycje pisz")
    assert "część już sprzedana / rezerwacja" in co("Druga kość już sprzedana, zostaje jedna.")


def test_przedplata_i_naprawa():
    assert "tylko przedpłata (ryzyko oszustwa)" in co("Wysyłka tylko przedpłata na konto, bez odbioru.")
    assert co("Nie wysyłam za pobraniem, przelew lub odbiór") == []
    assert "po naprawie / serwisie" in co("Karta po naprawie w serwisie, wymieniony kondensator.")


def test_uszkodzenie_z_cytatem():
    h = haczyki("Sprzedam kartę. Niestety artefakty w grach po 10 minutach.")
    assert h and h[0]["co"] == "uszkodzenie wspomniane w opisie" and "artefakty" in h[0]["cytat"]


def test_czysty_opis():
    assert co("W 100% sprawna, bez uszkodzeń, nigdy nie podkręcana. Paragon, gwarancja do 2027.") == []


def test_falszywe_alarmy():
    assert co("Sprzedaję sam procesor, bez chłodzenia i pudełka.") == []          # procesor tray – norma
    assert co("Płyta ma przycisk Flash BIOS i 4 sloty RAM.") == []
    assert "bez chłodzenia / niekompletna" in [h["co"] for h in haczyki("Karta bez wentylatora, sam radiator.",
                                                                         "karty_graficzne")]
    assert all(h["powazny"] for h in haczyki("Pracowała w koparce rok."))
    assert not any(h["powazny"] for h in haczyki("Cena za sztukę, mam dwie."))


def test_zera_i_sklep():
    assert co("Realokowane sektory: 0. Uszkodzone bloki: 0. Błędy: brak.") == []
    assert co("Sklep: pełna lista urządzeń, możliwość szybkiej rezerwacji online.") == []
    assert "część już sprzedana / rezerwacja" in co("Rezerwacja do 28.11, potem wolna.")
