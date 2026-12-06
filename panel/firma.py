"""📦 Nasz Ekwipunek (06.12) – TYLKO podgląd arkusza zespołu w Google Sheets (na żywo, bez edycji na stronie).
Edytuje się w samym arkuszu; strona pokazuje jego aktualny stan. Link do arkusza NIE jest w publicznym repo:
zmienna EKWIPUNEK_ARKUSZ albo plik ekwipunek.json ({"arkusz": "<id>"}) w prywatnym repo z danymi (src/github_dane.py).
Dawna aplikacja magazynu (src/magazyn.py, magazyn.json) zostaje w danych – nic nie skasowane."""
import re
import time

import streamlit as st

from panel import common as C
from src import github_dane as GH

C.setup()
C.header("Nasz Ekwipunek", "Podgląd naszego arkusza – zmiany wprowadza się w Google Sheets, tu widać je na bieżąco")


def arkusz_id(v: str | None) -> str | None:
    """ID arkusza z samego ID albo z pełnego linku docs.google.com/spreadsheets/d/<id>/…"""
    m = re.search(r"/spreadsheets/d/([\w-]{20,})", v or "") or re.fullmatch(r"\s*([\w-]{20,})\s*", v or "")
    return m.group(1) if m else None


@st.cache_data(ttl=600, show_spinner=False)
def _id() -> str | None:
    if (z := arkusz_id(GH._env("EKWIPUNEK_ARKUSZ"))):
        return z
    if GH.wlaczone():
        try:
            dane, _ = GH.czytaj_plik("ekwipunek.json")
            return arkusz_id((dane or {}).get("arkusz"))
        except Exception:                                # noqa: BLE001 – brak sieci / pliku: komunikat niżej
            return None
    return None


aid = _id()
if not aid:
    st.info("Brak linku do arkusza Ekwipunku. Ustaw zmienną EKWIPUNEK_ARKUSZ albo plik ekwipunek.json w repo z danymi.",
            icon=":material/link_off:")
    st.stop()

baza = f"https://docs.google.com/spreadsheets/d/{aid}"
g = st.columns([3, 1, 1])
g[0].caption("Podgląd tylko do odczytu – synchronizuje się sam z arkuszem Google (do minuty opóźnienia).")
if g[1].button("Odśwież", icon=":material/refresh:", width="stretch"):
    st.session_state.ek_t = time.time()
g[2].link_button("Otwórz arkusz ↗", f"{baza}/edit", width="stretch", help="Edycja w Google Sheets")
# znacznik t: „Odśwież” wymusza nowe wczytanie ramki (przeglądarka nie bierze starej kopii)
st.iframe(f"{baza}/preview?rm=minimal&t={int(st.session_state.get('ek_t', 0))}", height=620 if C.telefon() else 900)
