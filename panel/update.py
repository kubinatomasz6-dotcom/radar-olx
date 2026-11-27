"""🔄 Update – stan danych (każdy dział: kiedy ostatnia aktualizacja i pełny skan) + tutorial dla nowej osoby, jak zrobić
update. Dane z OLX pobiera WYŁĄCZNIE skrypt Tampermonkey w przeglądarce na komputerze z botem (OLX blokuje inne
programy) – strona online pokazuje ostatnią kopię, którą ten komputer wysłał.
"""
import json
import os
import urllib.request
from pathlib import Path

import pandas as pd
import streamlit as st

from panel import common as C
from src import admin, online

C.setup()
C.header("Update", "Jak świeże są dane i jak je odświeżyć – krok po kroku")

SKRYPT = Path(__file__).resolve().parent.parent / "pobieranie" / "OLX_BOT_v2.3_WKLEJ_DO_TAMPERMONKEY.js"
ONLINE = online.wlaczone()


@st.cache_data(ttl=15, show_spinner=False)
def _odbiornik() -> dict | None:
    port = int((C.cfg().get("receiver") or {}).get("port", 8765))
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/status?panel=1", timeout=2) as r:
            return json.loads(r.read() or b"{}")
    except Exception:          # noqa: BLE001
        return None


def kiedy(d) -> str:
    return "–" if d is None else pd.Timestamp(d).tz_convert("Europe/Warsaw").strftime("%d.%m %H:%M")


# ---------------- stan ----------------
now = pd.Timestamp.now(tz="UTC").to_pydatetime()
with C.connect() as c:
    dz = admin.dzialy(c, now)
najstarsza = max((d["h"] for d in dz if d["h"] is not None), default=None)
if najstarsza is None:
    st.error("Brak danych – zrób pierwszy update (instrukcja niżej).", icon="❌")
elif najstarsza <= 2:
    st.success("Wszystkie działy aktualne (najstarsze dane sprzed mniej niż 2 h).", icon="✅")
else:
    st.error(f"Najstarszy dział ma dane sprzed **{najstarsza:.0f} h**"
             + (f" (~{najstarsza / 24:.0f} dni)" if najstarsza >= 48 else "")
             + " – trzeba zrobić update (instrukcja niżej).", icon="⏳")

st.dataframe(pd.DataFrame([{
    "": d["kolor"], "Dział": d["dzial"], "Ostatnia aktualizacja": f"{kiedy(d['ostatnia'])} ({admin.ago(d['ostatnia'], now)})",
    "Pełny skan": f"{kiedy(d['pelna'])} ({admin.ago(d['pelna'], now)})", "Ofert na OLX": d["aktywne"],
    "Nowych w 24 h": d["nowe_24h"]} for d in dz]), hide_index=True, width="stretch",
    column_config={"": st.column_config.TextColumn(width="small")})
st.caption("🟢 do 2 h · 🟡 do 12 h · 🔴 starsze. „Aktualizacja” = nowe ogłoszenia (szybka, co godzinę). „Pełny skan” = "
           "całe działy, wykrywa sprzedane i obniżki (co 12 h).")

if ONLINE:
    w = online.wiek_kopii_h()
    st.info("To strona online: pokazuje kopię danych wysłaną przez komputer z botem"
            + (f" sprzed {w:.1f} h" if w is not None else "") + ". Update robi się na tamtym komputerze (instrukcja niżej) – "
            "kopia trafia tu sama najpóźniej 30 min po aktualizacji.", icon="🌐")
else:
    rx = _odbiornik()
    a = st.columns(3)
    if rx is None:
        a[0].metric("Odbiornik", "🔴 wyłączony", help="Uruchom odbiornik.bat (krok 1 niżej)")
    else:
        a[0].metric("Odbiornik", "🟢 działa")
    k = admin.parse_ts(((rx or {}).get("kontakt") or {}).get("at"))
    a[1].metric("Skrypt w przeglądarce", "–" if rx is None else ("⚪ nie odezwał się" if k is None else
                                                                 f"{'🟢' if (now - k).total_seconds() < 1200 else '🟡'} "
                                                                 f"{admin.ago(k, now)}"),
                help="Skrypt pyta odbiornik co minutę, gdy karta olx.pl jest otwarta.")
    wt = (rx or {}).get("w_tle") or {}
    a[2].metric("Przetwarzanie", "trwa: " + wt["teraz"] if wt.get("teraz") else
                (f"w kolejce {wt.get('w_kolejce')}" if wt.get("w_kolejce") else "nic nie czeka"),
                help="Po wysłaniu paczki bot przelicza bazę w tle (kilka minut przy pełnym skanie).")
    for s in (rx or {}).get("w_toku") or []:
        st.caption(f"⏳ Pełny skan w toku: {s.get('scan_id', '').split('_')[0]} – {s.get('zapisane', 0)} ofert zapisanych")

# ---------------- tutorial ----------------
st.divider()
st.subheader("📘 Jak zrobić update – dla nowej osoby")
from src import chmura  # noqa: E402

SKRYPT_CHMURA = chmura.skrypt()          # gotowy skrypt v3.0 z kluczem – tylko gdy chmura skonfigurowana
if SKRYPT_CHMURA:
    st.markdown("""
Update może zrobić **każdy z zespołu na swoim komputerze** – wystarczy przeglądarka z Tampermonkey i otwarta karta
olx.pl. Skrypt wysyła ogłoszenia do naszej chmury, a automat sam przelicza bazę (dane widać tu po kilku–kilkunastu
minutach). Kilka osób naraz niczego nie psuje.
""")
else:
    st.markdown("""
Update robi się na **komputerze z botem** (tym, na którym jest folder `olx-ssd-bot`). Zajmuje to chwilę pracy
i potem dzieje się samo, dopóki karta OLX jest otwarta.
""")
    with st.expander("**Krok 1 – uruchom bota na komputerze**", expanded=True):
        st.markdown("""
1. Otwórz folder **`olx-ssd-bot`** i kliknij dwa razy **`START_RADAR.bat`**.
2. Otworzą się dwa czarne okna (odbiornik i panel) – **nie zamykaj ich** – oraz ta strona i karta **olx.pl**.
3. Gotowe do kroku 3. (Ręcznie to samo: `odbiornik.bat`, a kilka sekund później `panel.bat`.)
""")

with st.expander("**Krok 2 – zainstaluj Tampermonkey i skrypt bota** (tylko pierwszy raz)", expanded=najstarsza is None):
    st.markdown("""
1. W Chrome / Edge zainstaluj rozszerzenie **Tampermonkey** (Chrome Web Store → „Tampermonkey” → *Dodaj do Chrome*).
2. Pobierz skrypt bota przyciskiem poniżej.
3. Kliknij ikonę Tampermonkey → **Panel sterowania** → zakładka **Narzędzia** → **Importuj z pliku** i wybierz pobrany plik
   (albo: **+** nowy skrypt → wyczyść wszystko → wklej zawartość pliku → *Plik → Zapisz*).
4. Sprawdź, że skrypt **„OLX Bot – automatyczne pobieranie ofert”** jest **włączony** (zielony przełącznik).
5. Przy pierwszym połączeniu Tampermonkey może zapytać o zgodę (adres `127.0.0.1` albo `github.com`) – kliknij
   **„Zawsze zezwalaj”** (*Always allow domain*).
""")
    if SKRYPT_CHMURA:
        st.download_button("⬇️ Pobierz skrypt bota v3.0 (chmura)", SKRYPT_CHMURA.encode("utf-8"),
                           file_name="OLX_BOT_v3.0_chmura.user.js", mime="text/javascript", type="primary")
        st.caption("🔒 Skrypt zawiera klucz do naszej chmury – nie wysyłaj go nikomu spoza zespołu.")
    elif SKRYPT.exists():
        st.download_button("⬇️ Pobierz skrypt bota (Tampermonkey)", SKRYPT.read_bytes(), file_name=SKRYPT.name,
                           mime="text/javascript", type="primary")

with st.expander("**Krok 3 – otwórz OLX i uruchom pełny skan**", expanded=True):
    st.markdown("""
1. Wejdź na **www.olx.pl** w tej samej przeglądarce.
2. W rogu strony pojawi się pasek **🤖** z kropką: 🟢 = połączony. Jeśli 🔴 – sprawdź internet (albo, w wersji na komputerze z botem, czy działa odbiornik).
3. Kliknij **zębatkę ⚙** na pasku → otworzy się menu bota.
4. Kliknij **„Pełny skan”** (na dole menu). Bot przejdzie kolejno wszystkie działy: dyski, karty, procesory, RAM,
   komputery. **Trwa to kilkadziesiąt minut – zostaw kartę otwartą**, możesz w tym czasie pracować w innych kartach.
5. Postęp widać na pasku 🤖 i w zakładce **„Działy”** w menu. Gdy przejdzie wszystkie – tabela na górze tej strony
   zrobi się zielona (odśwież stronę).
""")

with st.expander("**Krok 4 – na co dzień**"):
    st.markdown("""
- Wystarczy **otwarta karta olx.pl** z działającym odbiornikiem: bot sam robi szybką aktualizację co godzinę
  i pełny skan co 12 h. Przycisk **„Aktualizuj”** w menu ⚙ = szybka aktualizacja od razu.
- **„Wstrzymaj”** w menu zatrzymuje automat (np. gdy chcesz spokojnie przeglądać OLX) – pamiętaj potem „Wznów”.
- Wyłączenie komputera w trakcie skanu nic nie psuje: po ponownym otwarciu OLX skan **wznowi się** od miejsca,
  w którym stanął.
""")

with st.expander("**Coś nie działa?**"):
    st.markdown("""
| Objaw | Co zrobić |
|---|---|
| Pasek 🤖 się nie pokazuje | Tampermonkey wyłączony albo skrypt wyłączony – włącz oba, odśwież olx.pl |
| 🔴 „odbiornik nie odpowiada” | Uruchom `odbiornik.bat` (krok 1); okno musi zostać otwarte |
| „OLX odmówił (HTTP 403)” | OLX chwilowo blokuje – nic nie rób, bot spróbuje sam za godzinę |
| Skan stoi długo na jednym dziale | Normalne przy komputerach (najwięcej ofert); patrz licznik ofert na pasku |
| Tabela tu nadal czerwona po skanie | Odśwież stronę; bot przelicza bazę kilka minut po skanie (kafelek „Przetwarzanie”) |
""")
