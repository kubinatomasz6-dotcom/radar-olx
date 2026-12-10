"""🔄 Update – stan danych (każdy dział: kiedy ostatnia aktualizacja i pełny skan), stan automatu w chmurze
i tutorial dla nowej osoby. Dane z OLX pobiera WYŁĄCZNIE skrypt Tampermonkey w przeglądarce (OLX blokuje inne
programy). Skrypt v3.0 wysyła paczki do prywatnego repo z danymi, automat w chmurze (GitHub Actions) przelicza bazę
i podmienia kopię dla strony – update może zrobić każdy z zespołu, z dowolnego komputera (src/chmura.py).
"""
import os

import pandas as pd
import streamlit as st

from panel import common as C
from src import admin, chmura, github_dane as GH, online

C.setup()
C.header("Update", "Jak świeże są dane i jak je odświeżyć – krok po kroku")

ONLINE = online.wlaczone()
SKRYPT = chmura.skrypt()          # gotowy skrypt v3.2 z kluczem – None, gdy chmura nie jest skonfigurowana


@st.cache_data(ttl=60, show_spinner=False)
def _chmura() -> dict | None:
    """Skrzynka (paczki czekające na automat) + ostatnie uruchomienie automatu. None = brak połączenia."""
    try:
        czeka = len(GH.pliki(chmura.SKRZYNKA))
        kod = os.getenv("GITHUB_REPO_KOD", "").strip()
        runs = (GH._json("GET", f"/repos/{kod}/actions/runs?per_page=1") or {}).get("workflow_runs") or []
        return {"czeka": czeka, "run": runs[0] if runs else None}
    except Exception:          # noqa: BLE001 – brak internetu / klucza: kafelki pokażą „–”
        return None


def kiedy(d) -> str:
    return "–" if d is None else pd.Timestamp(d).tz_convert("Europe/Warsaw").strftime("%d.%m %H:%M")


# ---------------- stan danych ----------------
now = pd.Timestamp.now(tz="UTC").to_pydatetime()
with C.connect() as c:
    dz = admin.dzialy(c, now)
    sd = admin.stan_danych(c, now)              # to samo źródło co menu i nagłówki stron (Z-2.5)
najstarsza = max((d["h"] for d in dz if d["h"] is not None), default=None)
_wiek = admin.wiek_tekst

stare = [d for d in dz if d["h"] is not None and d["h"] >= admin.STARE_H]
if najstarsza is None:
    st.error("Brak danych – zrób pierwszy update (instrukcja niżej).", icon="❌")
elif najstarsza < admin.SWIEZE_H:
    st.success("Wszystkie działy aktualne (najstarsze dane sprzed mniej niż 2 h).", icon="✅")
elif not stare:
    st.info(f"Dane sprzed maks. {_wiek(najstarsza)} – w porządku; świeższe po najbliższym update.", icon="🕐")
else:
    lista = ", ".join(f"**{d['dzial']}** ({_wiek(d['h'])})" for d in stare)
    (st.error if len(stare) == len(dz) else st.warning)(
        f"Stare dane: {lista} – zrób **pełny skan** "
        + ("wszystkich działów" if len(stare) == len(dz) else "tego działu" if len(stare) == 1 else "tych działów")
        + " (instrukcja niżej). Pozostałe działy są aktualne." * (len(stare) < len(dz)), icon="⏳")

st.dataframe(pd.DataFrame([{
    "": d["kolor"], "Dział": d["dzial"], "Ostatnia aktualizacja": f"{kiedy(d['ostatnia'])} ({admin.ago(d['ostatnia'], now)})",
    "Pełny skan": f"{kiedy(d['pelna'])} ({admin.ago(d['pelna'], now)})", "Ofert na OLX": C.liczba(d["aktywne"]),
    "Nowych w 24 h": C.liczba(d["nowe_24h"])} for d in dz]), hide_index=True, width="stretch",
    column_config={"": st.column_config.TextColumn(width="small")})
st.caption("🟢 do 2 h · 🟡 do 12 h · 🔴 starsze. „Aktualizacja” = nowe ogłoszenia (szybka, co godzinę). „Pełny skan” = "
           "całe działy, wykrywa sprzedane i obniżki (co 12 h).")

if not SKRYPT:
    st.warning("Chmura nie jest skonfigurowana (brak GITHUB_TOKEN / GITHUB_REPO_DANE / GITHUB_REPO_KOD) – "
               "nie ma skąd pobrać skryptu. Ustawia to administrator.", icon="⚠️")
    st.stop()

# ---------------- automat w chmurze ----------------
ch = _chmura()
a = st.columns(3)
if ch is None:
    a[0].metric("Chmura", "🔴 brak połączenia", help="Brak internetu albo nieważny klucz – daj znać administratorowi.")
else:
    r = ch["run"]
    if r is None:
        a[0].metric("Automat", "⚪ jeszcze nie działał")
    else:
        t = admin.parse_ts(r.get("updated_at"))
        ikona = {"success": "🟢", "failure": "🔴", "cancelled": "⚪"}.get(r.get("conclusion"), "⏳")
        # paczki czekają, a dane (któregoś działu) starsze niż STARE_H -> kolor z admin.stan_danych, jak menu i Zdrowie
        zalega = bool(ch["czeka"]) and bool(sd["stare"])
        utknal = zalega and sd["poziom"] == "nieaktualne"
        a[0].metric("Automat", "🔴 nie odpowiada" if utknal else f"🟡 {ch['czeka']} paczek czeka" if zalega else
                    f"{ikona} {'pracuje' if r.get('status') != 'completed' else admin.ago(t, now)}",
                    help="Ostatnie uruchomienie automatu, który wciąga paczki do bazy (sam, co godzinę i po każdej paczce). "
                         f"🟡/🔴 = paczki czekają, a dane są starsze niż {admin.STARE_H} h – daj znać administratorowi.")
        if zalega:
            (st.error if utknal else st.warning)(
                f"Automat {'nie odpowiada' if utknal else 'nie nadąża'} – {ch['czeka']} paczek czeka, a dane mają "
                f"{admin.wiek_tekst(sd['wiek_h'])}"
                + ("" if utknal else f" (stare: {', '.join(n for n, _ in sd['stare'][:3])})")
                + ". Daj znać administratorowi (GitHub Actions).", icon="🔴" if utknal else "🟡")
    a[1].metric("Paczki w kolejce", ch["czeka"],
                help="Paczki od skryptów czekające na automat. Kawałki trwającego pełnego skanu czekają do jego końca.")
w = online.wiek_kopii_h() if ONLINE else None
a[2].metric("Dane na stronie", ("brak kopii" if ONLINE else "baza lokalna") if w is None else f"sprzed {w:.1f} h" if w >= 1 else f"sprzed {w * 60:.0f} min",
            help="Strona pobiera nową kopię bazy najpóźniej 10 min po tym, jak automat ją przeliczy.")

# ---------------- tutorial ----------------
st.divider()
st.subheader("📘 Jak zaktualizować oferty – poradnik")
st.markdown("""
W skrócie: **wtyczka Tampermonkey → Create a new script → Ctrl+V podanego skryptu → Ctrl+S**, potem otwórz olx.pl.
Zrobić to może **każdy z zespołu, na dowolnym komputerze**. Skrypt zbiera ogłoszenia z OLX i wysyła je do naszej
chmury, a automat sam przelicza bazę – nowe oferty są na tej stronie **po ok. 10–15 minutach**.
Kilka osób naraz niczego nie psuje – skrypty same się dogadują, kto robi pełny skan.
""")

with st.expander("**Krok 1 – wklej skrypt do Tampermonkey** (tylko pierwszy raz)", expanded=False):   # UP-02
    st.markdown("""
1. Nie masz Tampermonkey? Zainstaluj go w Chrome / Edge (Chrome Web Store → „Tampermonkey” → *Dodaj do Chrome*).
   **W Chrome** dodatkowo: `chrome://extensions` → **Szczegóły** przy Tampermonkey → włącz
   **„Zezwalaj na skrypty użytkownika”** (bez tego skrypt nie ruszy).
2. Skopiuj skrypt: najedź na ramkę z kodem poniżej i kliknij ikonę **kopiowania** w jej prawym górnym rogu
   (kopiuje się cały skrypt, nie tylko widoczny kawałek).
3. Kliknij ikonę **Tampermonkey** na pasku przeglądarki → **Create a new script** (*Utwórz nowy skrypt*).
4. W edytorze zaznacz wszystko (**Ctrl+A**), wklej skrypt (**Ctrl+V**) i zapisz (**Ctrl+S**).
5. Starą wersję bota (2.x) wyłącz: Tampermonkey → **Dashboard** (*Panel sterowania*) → przełącznik przy starym
   „OLX Bot” na szaro. Włączony ma zostać tylko **3.35.1**.
""")
    st.code(SKRYPT, language="javascript", height=180)
    st.caption("🔒 Skrypt zawiera klucz do naszej chmury – nie wysyłaj go nikomu spoza zespołu. Nowa wersja skryptu? "
               "Zrób to samo jeszcze raz w istniejącym skrypcie (Ctrl+A → Ctrl+V → Ctrl+S).")
    st.download_button("⬇️ albo pobierz jako plik", SKRYPT.encode("utf-8"), file_name="OLX_BOT_v3.35.1.user.js",
                       mime="text/javascript")

try:
    SKRYPT_VINTED = chmura.skrypt(plik="VINTED_BOT_chmura_szablon.js")
except TypeError:                     # Streamlit Cloud po wypchnięciu bywa ze starą kopią src.chmura w pamięci
    import importlib
    SKRYPT_VINTED = importlib.reload(chmura).skrypt(plik="VINTED_BOT_chmura_szablon.js")
with st.expander("🟢 **Vinted – wtyczka** (to samo co bot OLX; oferty Vinted na razie nie widać w tabelach)", expanded=False):
    st.markdown("""
Osobny skrypt dla **www.vinted.pl** – instalacja jak wyżej (Tampermonkey → *Create a new script* → Ctrl+A, Ctrl+V,
Ctrl+S). Panel jest **taki sam jak w bocie OLX** (uchwyt „Vinted” przy lewej krawędzi strony). Działy: dyski, karty,
procesory, RAM. **„Tylko nowe”** co godzinę (wchodzi w każdą nową ofertę po opis), **pełny skan** co 12 h
(zespół dzieli się działami; wykrywa oferty, których już nie ma).
Oferty z Vinted trafiają do bazy, ale w tabelach strony pokażą się dopiero po Etapie 3 (oznaczenie OLX / Vinted).
""")
    if SKRYPT_VINTED:
        st.download_button("⬇️ pobierz wtyczkę Vinted", SKRYPT_VINTED.encode("utf-8"), file_name="VINTED_BOT_v1.1.user.js",
                           mime="text/javascript", key="dl_vinted")
        st.code(SKRYPT_VINTED, language="javascript", height=140)

try:
    SKRYPT_AL = chmura.skrypt(plik="ALLEGRO_LOKALNIE_BOT_chmura_szablon.js")
except TypeError:                     # jw. – stara kopia src.chmura w pamięci
    import importlib
    SKRYPT_AL = importlib.reload(chmura).skrypt(plik="ALLEGRO_LOKALNIE_BOT_chmura_szablon.js")
with st.expander("🟠 **Allegro Lokalnie – wtyczka** (ceny z Allegro Lokalnie dla nakładki OLX; ofert nie widać w tabelach)",
                 expanded=False):
    st.markdown("""
Osobny skrypt dla **allegrolokalnie.pl** – instalacja jak wyżej (Tampermonkey → *Create a new script* → Ctrl+A, Ctrl+V,
Ctrl+S), potem otwórz allegrolokalnie.pl. Panel jest **taki sam jak w bocie OLX** (uchwyt „Lokalnie” przy lewej
krawędzi strony). Działy: karty graficzne, RAM, procesory, płyty główne, dyski SSD, komputery – tylko oferty z Allegro
Lokalnie (bez allegro.pl). **„Tylko nowe”** co godzinę, **pełny skan** raz na dobę (zespół dzieli się działami;
wykrywa oferty, których już nie ma). Przerwy 2–4 s między stronami; gdy serwis pokaże captcha albo odmówi – bot staje
na 30 min i nic nie obchodzi. Oferty trafiają do bazy jako osobne źródło i służą jako cena odniesienia („ile to kosztuje
na Allegro Lokalnie”) – w tabelach strony ich nie ma.
""")
    if SKRYPT_AL:
        st.download_button("⬇️ pobierz wtyczkę Allegro Lokalnie", SKRYPT_AL.encode("utf-8"),
                           file_name="ALLEGRO_LOKALNIE_BOT_v1.0.user.js", mime="text/javascript", key="dl_allegro_lokalnie")
        st.code(SKRYPT_AL, language="javascript", height=140)

with st.expander("**Krok 2 – otwórz OLX i zaktualizuj oferty**", expanded=True):
    st.markdown("""
1. Wejdź na **www.olx.pl** w tej samej przeglądarce.
2. Przy **lewej krawędzi** strony pojawi się uchwyt **„OLX”** z radarem: zielony = czeka, niebieski = pobiera, czerwony = problem.
3. Przy pierwszej wysyłce Tampermonkey zapyta o połączenie z `github.com` – kliknij **„Always allow domain”**
   (*Zawsze zezwalaj na domenę*).
4. Kliknij uchwyt → z lewej wysunie się panel bota (strzałka **‹** w nagłówku go chowa).
5. **„Tylko nowe”** = szybki update (nowe ogłoszenia ze wszystkich działów, kilka minut).
   **„Pełny skan”** = całe działy, wykrywa sprzedane i obniżki – **trwa kilkadziesiąt minut, zostaw kartę otwartą**
   (możesz w tym czasie pracować w innych kartach).
6. Postęp widać na uchwycie (procent) i w zakładce **„Działy”** w menu. Po zakończeniu odśwież tę stronę za ~10–15 min –
   tabela na górze zrobi się zielona.
""")

with st.expander("**Na co dzień**"):
    st.markdown("""
- Wystarczy **otwarta karta olx.pl**: bot sam robi szybki update co godzinę i pełny skan co 12 h.
  Jeśli ktoś inny z zespołu niedawno zrobił pełny skan, Twój skrypt go pominie (widzi to w chmurze).
- **„Wstrzymaj”** w menu zatrzymuje automat (np. gdy chcesz spokojnie przeglądać OLX) – pamiętaj potem **„Wznów”**.
- Zamknięcie karty lub wyłączenie komputera w trakcie skanu nic nie psuje: po ponownym otwarciu OLX skan
  **wznowi się** od miejsca, w którym stanął.
""")

with st.expander("**Coś nie działa?**"):
    st.markdown("""
| Objaw | Co zrobić |
|---|---|
| Uchwyt „OLX” przy lewej krawędzi się nie pokazuje | Tampermonkey albo skrypt wyłączony (krok 1, pkt 1 i 5) – włącz, odśwież olx.pl |
| Dwa paski / dziwne zachowanie | Włączone dwie wersje skryptu – zostaw tylko 3.1 |
| „chmura: brak dostępu” / „odmowa dostępu” | Klucz w skrypcie wygasł – skopiuj skrypt z tej strony jeszcze raz (Ctrl+A → Ctrl+V → Ctrl+S) |
| „nie udało się wysłać paczki” | Brak internetu – bot spróbuje ponownie sam |
| „OLX odmówił (HTTP 403)” | OLX chwilowo blokuje – nic nie rób, bot spróbuje sam za godzinę |
| Skan stoi długo na jednym dziale | Normalne przy komputerach (najwięcej ofert) – patrz licznik ofert na pasku |
| Tabela nadal czerwona po update | Odczekaj 15 min i odśwież; kafelek „Automat” 🔴 = daj znać administratorowi |
""")
