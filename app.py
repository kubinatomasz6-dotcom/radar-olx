"""Panel Radar OLX – nawigacja. Strony: panel/*.py, wspólne elementy (dane, karta oferty, motyw): panel/common.py.

Uruchom:  streamlit run app.py   (albo panel.bat) -> http://localhost:8501
Motyw jasny / ciemny: przełącznik w menu bocznym (kolory: .streamlit/config.toml).
Poprzednie wersje panelu: backup/.
"""
import hmac
import os
import time

import streamlit as st

st.set_page_config(page_title="Radar OLX", page_icon=":material/radar:", layout="wide")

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
                os.environ[str(kk).strip()] = str(vv).strip()   # nadpisz: zmienione Secrets działają bez restartu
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


def _lokalnie(h: dict | None = None) -> bool:
    """Panel otwarty na komputerze z botem (localhost), nie z internetu."""
    if ONLINE:
        return False
    if h is None:
        try:
            h = {k.lower(): v for k, v in st.context.headers.items()}
        except Exception:                                # noqa: BLE001
            h = {}
    return not (h.get("cf-connecting-ip") or h.get("x-forwarded-for"))


def _haslo_ok() -> bool:
    """Hasło zespołu (PANEL_HASLO) – online zawsze, lokalnie tylko dla wejść z internetu (np. tunel)."""
    haslo = os.getenv("PANEL_HASLO", "").strip()
    if ONLINE and not haslo:                             # strona w internecie bez hasła = otwarta dla każdego
        st.error("Strona online wymaga PANEL_HASLO w Secrets – ustaw je w ustawieniach aplikacji.")
        return False
    if not haslo or st.session_state.get("_zalogowany"):
        return True
    wylogowany = st.session_state.get("_wyloguj")
    if wylogowany:                                       # po „Wyloguj”: ciasteczko kasujemy, nie wpuszczamy z niego
        st.html("<script>document.cookie='radar_auth=;path=/;max-age=0;SameSite=Lax;Secure';</script>",
                unsafe_allow_javascript=True)
    try:
        h = {k.lower(): v for k, v in st.context.headers.items()}
    except Exception:                                    # noqa: BLE001
        h = {}
    if _lokalnie(h):
        return True                                      # komputer z botem, localhost
    # zapamiętane logowanie (ciasteczko = podpis hasła, nie hasło) – lupa 🔍 otwiera nowe karty bez pytania
    znak = hmac.new(haslo.encode(), b"radar-zalogowany", "sha256").hexdigest()
    try:
        if not wylogowany and hmac.compare_digest(st.context.cookies.get("radar_auth", ""), znak):
            st.session_state["_zalogowany"] = True
            return True
    except Exception:                                    # noqa: BLE001
        pass
    st.html(LOGOWANIE_CSS)
    with st.form("logowanie", border=False):
        st.html(LOGOWANIE_GLOWA)
        podane = st.text_input("Hasło zespołu", type="password", placeholder="••••••••••")
        pamietaj = st.checkbox("Zapamiętaj na tym urządzeniu (30 dni)", value=True)
        if st.form_submit_button("Wejdź  →", type="primary", width="stretch"):
            if hmac.compare_digest(podane.strip(), haslo):
                st.session_state["_zalogowany"] = True
                st.session_state.pop("_wyloguj", None)
                if pamietaj:
                    st.session_state["_ciastko"] = znak
                st.rerun()
            time.sleep(1.5)                              # wolniej przy zgadywaniu
            st.error("Złe hasło.")
        st.html('<p class="rl-stopka">Nie znasz hasła? Zapytaj osobę, która prowadzi Radar.</p>')
    return False


# Ekran logowania wg projektu „Radar OLX – nowe menu” (Claude Design): ciemne tło z kręgami radaru, karta na środku.
_RADAR_SVG = ('<svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="#6E9BFF" stroke-width="1.7" '
              'stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5" '
              'opacity="0.55"/><path d="M12 12 L18.5 5.5"/><circle cx="16" cy="9" r="1.4" fill="#6E9BFF" stroke="none"/></svg>')
LOGOWANIE_GLOWA = f"""
<div class="rl-glowa">
  <div class="rl-logo">{_RADAR_SVG}</div>
  <h1>Radar OLX</h1>
  <p>Panel zespołu – wpisz hasło, żeby wejść.</p>
</div>"""
LOGOWANIE_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Space+Grotesk:wght@600;700&display=swap');
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="stHeader"] { display: none !important; }
[data-testid="stApp"] {
  background:
    linear-gradient(-38deg, transparent 49.9%, rgba(110,155,255,.18) 50%, transparent 50.2%) no-repeat center / 1400px 1400px,
    repeating-radial-gradient(circle at 50% 50%, transparent 0 199px, rgba(110,155,255,.09) 199px 200px),
    #0B0E13 !important;
}
[data-testid="stMainBlockContainer"], .block-container { max-width: 440px !important; padding-top: 12vh !important; }
[data-testid="stForm"] {
  background: rgba(18,22,29,.94); border: 1px solid #262C37 !important; border-radius: 24px;
  padding: 34px 30px 24px !important; box-shadow: 0 30px 80px rgba(0,0,0,.45); font-family: Inter, system-ui, sans-serif;
}
.rl-glowa { display: flex; flex-direction: column; align-items: center; gap: 12px; text-align: center; margin-bottom: 8px; }
.rl-logo { width: 56px; height: 56px; border-radius: 16px; background: #1A2030; display: flex; align-items: center; justify-content: center; }
.rl-glowa h1 { margin: 0; padding: 0; font: 700 28px 'Space Grotesk', Inter, sans-serif; letter-spacing: -.02em; color: #EEF1F5; }
.rl-glowa p { margin: 0; font-size: 14px; color: #98A2B3; }
[data-testid="stForm"] label, [data-testid="stForm"] label p { color: #C9D0DA !important; font-weight: 600; font-size: 13px; }
[data-testid="stForm"] [data-baseweb="input"] { background: #0F1217 !important; border: 1px solid #343B48 !important; border-radius: 14px !important; }
[data-testid="stForm"] [data-baseweb="input"] > div { background: transparent !important; }
[data-testid="stForm"] input { color: #EEF1F5 !important; min-height: 48px; font-size: 16px; background: transparent !important; }
[data-testid="stForm"] [data-baseweb="input"] button { background: transparent !important; color: #98A2B3 !important; }
[data-testid="stFormSubmitButton"] button {
  min-height: 50px; border: 0 !important; border-radius: 14px !important; background: #6E9BFF !important;
  color: #0B0E13 !important; font-weight: 700 !important; font-size: 15px !important;
}
[data-testid="stFormSubmitButton"] button:hover { background: #8FB0FF !important; }
[data-testid="stFormSubmitButton"] button p { color: #0B0E13 !important; font-weight: 700 !important; }
[data-testid="stCheckbox"] span[role="checkbox"], [data-testid="stCheckbox"] label > span:first-child { border-color: #6E9BFF !important; }
.rl-stopka { margin: 6px 0 0; text-align: center; font-size: 12.5px; color: #98A2B3; }
</style>"""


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
    "Na co dzień": [
        st.Page("panel/dzis.py", title="Dziś – okazje", icon=":material/bolt:", default=True),
        st.Page("panel/szukaj.py", title="Szukaj", icon=":material/search:", url_path="szukaj"),
        st.Page("panel/firma.py", title="Firma – magazyn", icon=":material/inventory_2:", url_path="firma"),
        st.Page("panel/agent.py", title="Zapytaj agenta", icon=":material/forum:", url_path="agent"),
        st.Page("panel/update.py", title="Update danych", icon=":material/sync:", url_path="update"),
    ],
    "Więcej": [
        st.Page("panel/cennik.py", title="Cennik (ceny sprzedaży)", icon=":material/sell:"),
        st.Page("panel/statystyki.py", title="Statystyki", icon=":material/bar_chart:"),
        st.Page("panel/nowe.py", title="Nowe na rynku (48 h)", icon=":material/fiber_new:"),
        st.Page("panel/oferty.py", title="Wszystkie oferty", icon=":material/table_rows:"),
        st.Page("panel/administracja.py", title="Administracja", icon=":material/settings:"),
        st.Page("panel/architektura.py", title="Architektura", icon="🗺️", url_path="architektura",
                visibility="hidden"),
        st.Page("panel/podglad.py", title="Podgląd oferty", icon="🔍", url_path="oferta", visibility="hidden"),
        st.Page("panel/produkt.py", title="Profil produktu", icon="📦", url_path="produkt", visibility="hidden"),
    ],
}
nav = st.navigation(PAGES, position="hidden")          # menu boczne rysuje C.sidebar_tools (projekt 28.11)
C.sidebar_tools(PAGES, nav, logout=ONLINE or bool(os.getenv("PANEL_HASLO", "").strip()) and not _lokalnie())
nav.run()
