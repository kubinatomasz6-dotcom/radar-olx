"""Panel Radar OLX – nawigacja. Strony: panel/*.py, wspólne elementy (dane, karta oferty, motyw): panel/common.py.

Uruchom:  streamlit run app.py   (albo panel.bat) -> http://localhost:8501
Motyw jasny / ciemny: przełącznik w menu bocznym (kolory: .streamlit/config.toml).
Poprzednie wersje panelu: backup/.
"""
import hmac
import os
import time

import streamlit as st

st.set_page_config(page_title="Radar OLX", page_icon="📡", layout="wide")

# Streamlit Cloud: Secrets trafiają do os.environ dopiero po odczycie st.secrets – a cały kod (online, github_dane,
# hasło) czyta os.getenv. Przepisujemy je więc na samym początku (lokalnie brak secrets.toml – nic się nie dzieje).
def _sekrety_do_env() -> list[str]:
    """Secrets -> os.environ (także z sekcji, np. [radar]). -> nazwy (bez wartości) – do komunikatu."""
    try:
        items = list(st.secrets.items())
    except Exception:                                    # noqa: BLE001 – brak pliku sekretów (lokalnie)
        return []
    out = []
    for k, v in items:
        for kk, vv in (v.items() if hasattr(v, "items") else [(k, v)]):
            if isinstance(vv, (str, int, float, bool)):
                os.environ.setdefault(str(kk).strip(), str(vv).strip())
                out.append(str(kk))
    return out


SEKRETY = _sekrety_do_env()
if os.path.isdir("/mount/src") and os.getenv("RADAR_ONLINE", "").strip() != "1":   # Streamlit Cloud bez konfiguracji
    st.error("Strona nie jest skonfigurowana: w **Manage app → ⋮ → Settings → Secrets** brakuje `RADAR_ONLINE = \"1\"`"
             " (i reszty: GITHUB_TOKEN, GITHUB_REPO_DANE, GITHUB_REPO_KOD, PANEL_HASLO). "
             f"Widzę teraz w Secrets: {', '.join(SEKRETY) or 'nic'}.")
    st.stop()

# Strona online (Streamlit Community Cloud, Secrets: RADAR_ONLINE=1 + GITHUB_*): baza z prywatnego repo – PRZED
# importem panelu, bo ścieżka bazy ustala się przy imporcie (src/online.py).
ONLINE = os.getenv("RADAR_ONLINE", "").strip() == "1"
if ONLINE:
    from src import online
    with st.spinner("Wczytuję najnowsze dane Radaru…"):
        online.przygotuj()
    if not online.baza().exists():
        b = online.STAN["blad"] or ""
        st.error("Nie udało się pobrać danych z chmury. " + (
            "GitHub odrzucił klucz – sprawdź GITHUB_TOKEN w Manage app → Settings → Secrets (ma być taki sam jak w .env)."
            if "401" in b or "403" in b else
            "Nie ma jeszcze kopii bazy – poczekaj na pierwszy przebieg automatu (zakładka Update)." if "404" in b or not b
            else f"({b})"))
        st.stop()


def _haslo_ok() -> bool:
    """Hasło zespołu (PANEL_HASLO) – online zawsze, lokalnie tylko dla wejść z internetu (np. tunel)."""
    haslo = os.getenv("PANEL_HASLO", "").strip()
    if ONLINE and not haslo:                             # strona w internecie bez hasła = otwarta dla każdego
        st.error("Strona online wymaga PANEL_HASLO w Secrets – ustaw je w ustawieniach aplikacji.")
        return False
    if not haslo or st.session_state.get("_zalogowany"):
        return True
    try:
        h = {k.lower(): v for k, v in st.context.headers.items()}
    except Exception:                                    # noqa: BLE001
        h = {}
    if not ONLINE and not (h.get("cf-connecting-ip") or h.get("x-forwarded-for")):
        return True                                      # komputer z botem, localhost
    # zapamiętane logowanie (ciasteczko = podpis hasła, nie hasło) – lupa 🔍 otwiera nowe karty bez pytania
    znak = hmac.new(haslo.encode(), b"radar-zalogowany", "sha256").hexdigest()
    try:
        if hmac.compare_digest(st.context.cookies.get("radar_auth", ""), znak):
            st.session_state["_zalogowany"] = True
            return True
    except Exception:                                    # noqa: BLE001
        pass
    st.markdown("## 📡 Radar OLX")
    with st.form("logowanie"):
        podane = st.text_input("Hasło zespołu", type="password")
        if st.form_submit_button("Wejdź", type="primary"):
            if hmac.compare_digest(podane.strip(), haslo):
                st.session_state["_zalogowany"] = True
                st.session_state["_ciastko"] = znak
                st.rerun()
            time.sleep(1.5)                              # wolniej przy zgadywaniu
            st.error("Złe hasło.")
    return False


if not _haslo_ok():
    st.stop()
if st.session_state.get("_ciastko"):                     # po zalogowaniu: zapamiętaj w przeglądarce na 30 dni
    st.html("<script>document.cookie='radar_auth=%s;path=/;max-age=2592000;SameSite=Lax;Secure';</script>"
            % st.session_state.pop("_ciastko"), unsafe_allow_javascript=True)

from panel import common as C  # noqa: E402  (po set_page_config)

# Jedna kategoria (decyzja 07.11). Ranking okazji schowany (plik panel/ranking.py zostaje), Sprawozdanie rynkowe
# zastąpione czatem agenta (stara strona: backup/panel_2026-11-07/). 16.11: Obserwowane usunięte z panelu (plik
# panel/obserwowane.py i tabela watchlist zostają), Architektura bez zakładki – tylko z linku /architektura.
# 27.11 nowy układ dla zespołu: na górze 4 strony do codziennej pracy, niżej „Więcej” (wszystkie dane jak dotąd).
PAGES = {
    "Radar OLX": [
        st.Page("panel/dzis.py", title="Dziś – okazje", icon="🏠", default=True),
        st.Page("panel/szukaj.py", title="Szukaj", icon="🔎", url_path="szukaj"),
        st.Page("panel/firma.py", title="Firma – magazyn", icon="💼", url_path="firma"),
        st.Page("panel/agent.py", title="Zapytaj agenta", icon="🤖", url_path="agent"),
        st.Page("panel/update.py", title="Update danych", icon="🔄", url_path="update"),
    ],
    "Więcej": [
        st.Page("panel/cennik.py", title="Cennik (ceny sprzedaży)", icon="💰"),
        st.Page("panel/statystyki.py", title="Statystyki", icon="📊"),
        st.Page("panel/nowe.py", title="Nowe na rynku (48 h)", icon="🆕"),
        st.Page("panel/oferty.py", title="Tabela wszystkich ofert", icon="📋"),
        st.Page("panel/administracja.py", title="Administracja", icon="⚙️"),
        st.Page("panel/architektura.py", title="Architektura", icon="🗺️", url_path="architektura",
                visibility="hidden"),
        st.Page("panel/podglad.py", title="Podgląd oferty", icon="🔍", url_path="oferta", visibility="hidden"),
        st.Page("panel/produkt.py", title="Profil produktu", icon="📦", url_path="produkt", visibility="hidden"),
    ],
}
nav = st.navigation(PAGES)
C.sidebar_tools([p for group in PAGES.values() for p in group])
nav.run()
