"""Panel Radar OLX – nawigacja. Strony: panel/*.py, wspólne elementy (dane, karta oferty, motyw): panel/common.py.

Uruchom:  streamlit run app.py   (albo panel.bat) -> http://localhost:8501
Motyw jasny / ciemny: przełącznik w menu bocznym (kolory: .streamlit/config.toml).
Poprzednie wersje panelu: backup/.
"""
import hmac
import json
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


def _pamiec_js(znak: str | None) -> None:
    """Zapamiętanie logowania w przeglądarce. znak=None: odczytaj z localStorage i doklej ?rk=… do adresu (jeśli jest),
    "" = wyczyść, inaczej zapisz (ciasteczko + localStorage, rok). Komponent działa w ramce z dostępem do strony
    (allow-same-origin) – zwykły <script> w st.html potrafił nie zapisać ciasteczka."""
    import streamlit.components.v1 as components  # noqa: F401 – starsze wersje Streamlit (bez st.iframe)
    if znak is None:
        js = ("var w=window.parent;try{var t=w.localStorage.getItem('radar_auth');if(t){var u=new URL(w.location.href);"
              "if(!u.searchParams.get('rk')){u.searchParams.set('rk',t);w.location.replace(u.toString());}}}catch(e){}")
    else:
        wiek = 31536000 if znak else 0
        js = ("var w=window.parent,v=%s,c='radar_auth='+v+';path=/;max-age=%d;SameSite=Lax'"
              "+(w.location.protocol==='https:'?';Secure':'');try{w.document.cookie=c}catch(e){}"
              "try{document.cookie=c}catch(e){}try{if(v){w.localStorage.setItem('radar_auth',v)}"
              "else{w.localStorage.removeItem('radar_auth')}}catch(e){}") % (json.dumps(znak), wiek)
    kod = f"<script>(function(){{{js}}})();</script>"
    if hasattr(st, "iframe"):                            # następca components.html (ramka z dostępem do strony)
        st.iframe(kod, height=1)
    else:
        components.html(kod, height=0)


def _haslo_ok() -> bool:
    """Hasło zespołu (PANEL_HASLO) – online zawsze, lokalnie tylko dla wejść z internetu (np. tunel)."""
    haslo = os.getenv("PANEL_HASLO", "").strip()
    if ONLINE and not haslo:                             # strona w internecie bez hasła = otwarta dla każdego
        st.error("Strona online wymaga PANEL_HASLO w Secrets – ustaw je w ustawieniach aplikacji.")
        return False
    if not haslo or st.session_state.get("_zalogowany"):
        return True
    wylogowany = st.session_state.get("_wyloguj")
    if wylogowany:                                       # po „Wyloguj”: zapamiętanie kasujemy, nie wpuszczamy z niego
        _pamiec_js("")
    try:
        h = {k.lower(): v for k, v in st.context.headers.items()}
    except Exception:                                    # noqa: BLE001
        h = {}
    if _lokalnie(h):
        return True                                      # komputer z botem, localhost
    # zapamiętane logowanie (podpis hasła, nie hasło) – raz na urządzenie, lupa 🔍 otwiera nowe karty bez pytania.
    # 1) ciasteczko radar_auth (przychodzi z połączeniem), 2) zapas: ten sam podpis z localStorage przeglądarki,
    #    który skrypt dokleja do adresu jako ?rk=… (gdy ciasteczko nie dotarło, np. przez ramkę Streamlit Cloud).
    znak = hmac.new(haslo.encode(), b"radar-zalogowany", "sha256").hexdigest()
    rk = st.query_params.get("rk")
    if rk is not None:
        st.query_params.pop("rk", None)
    try:
        cookie = st.context.cookies.get("radar_auth", "")
    except Exception:                                    # noqa: BLE001
        cookie = ""
    cookie = cookie if isinstance(cookie, str) else ""
    rk = rk if isinstance(rk, str) else ""
    if not wylogowany and (hmac.compare_digest(cookie, znak) or (rk and hmac.compare_digest(rk, znak))):
        st.session_state["_zalogowany"] = True
        st.session_state["_rk"] = znak                   # do linków w nowej karcie (panel/widok._rk)
        st.session_state["_ciastko"] = znak              # odśwież zapamiętanie (rok od ostatniej wizyty)
        return True
    if rk and not wylogowany:                            # stary podpis (hasło zmienione) – wyczyść, nie zapętlaj
        _pamiec_js("")
    elif not wylogowany:
        _pamiec_js(None)                                 # zajrzyj do localStorage i zaloguj, jeśli jest podpis
    st.html(LOGOWANIE_CSS)
    with st.form("logowanie", border=False):
        st.html(LOGOWANIE_GLOWA)
        podane = st.text_input("Hasło zespołu", type="password", placeholder="••••••••••")
        pamietaj = st.checkbox("Zapamiętaj na tym urządzeniu", value=True,
                               help="Hasło wpisujesz raz – przeglądarka pamięta logowanie przez rok od ostatniej wizyty.")
        if st.form_submit_button("Wejdź  →", type="primary", width="stretch"):
            if hmac.compare_digest(podane.strip(), haslo):
                st.session_state["_zalogowany"] = True
                st.session_state["_rk"] = znak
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
  <div class="rl-logo" role="img" aria-label="Logo Radar OLX"></div>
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
.rl-logo { width: 56px; height: 56px; border-radius: 16px; background: #1A2030 url("data:image/svg+xml,%3Csvg%20xmlns%3D%22http%3A//www.w3.org/2000/svg%22%20viewBox%3D%220%200%2024%2024%22%20fill%3D%22none%22%20stroke%3D%22%236E9BFF%22%20stroke-width%3D%221.8%22%20stroke-linecap%3D%22round%22%3E%3Ccircle%20cx%3D%2212%22%20cy%3D%2212%22%20r%3D%229%22/%3E%3Ccircle%20cx%3D%2212%22%20cy%3D%2212%22%20r%3D%225%22%20opacity%3D%220.55%22/%3E%3Cpath%20d%3D%22M12%2012%20L18.5%205.5%22/%3E%3Ccircle%20cx%3D%2216%22%20cy%3D%229%22%20r%3D%221.4%22%20fill%3D%22%236E9BFF%22%20stroke%3D%22none%22/%3E%3C/svg%3E") center / 32px no-repeat; }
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
if st.session_state.get("_ciastko"):                     # po zalogowaniu: zapamiętaj w przeglądarce (rok)
    _pamiec_js(st.session_state.pop("_ciastko"))

from panel import common as C  # noqa: E402  (po set_page_config)

# Jedna kategoria (decyzja 07.11). Ranking okazji schowany (plik panel/ranking.py zostaje), Sprawozdanie rynkowe
# zastąpione czatem agenta (stara strona: backup/panel_2026-11-07/). 16.11: Obserwowane usunięte z panelu (plik
# panel/obserwowane.py i tabela watchlist zostają), Architektura bez zakładki – tylko z linku /architektura.
# 27.11 nowy układ dla zespołu: na górze 4 strony do codziennej pracy, niżej „Więcej” (wszystkie dane jak dotąd).
PAGES = {
    "Główne": [
        st.Page("panel/swieze.py", title="Świeże ogłoszenia", icon=":material/local_fire_department:", default=True),
        st.Page("panel/oferty.py", title="Wszystkie oferty", icon=":material/table_rows:", url_path="oferty"),
        st.Page("panel/szukaj.py", title="Szukaj", icon=":material/search:", url_path="szukaj"),
    ],
    "Więcej": [
        st.Page("panel/firma.py", title="Nasz Ekwipunek", icon=":material/inventory_2:", url_path="ekwipunek"),
        st.Page("panel/statystyki.py", title="Statystyki", icon=":material/bar_chart:", url_path="statystyki"),
        st.Page("panel/cennik.py", title="Wyceny OLX", icon=":material/sell:", url_path="wyceny"),
        st.Page("panel/administracja.py", title="Strefa dodatkowa (testowa)", icon=":material/science:",
                url_path="strefa"),
        # bez pozycji w menu – dostępne z linków (Strefa dodatkowa, kafelek świeżości danych, lupa 🔍)
        st.Page("panel/dzis.py", title="Dziś – okazje", icon=":material/bolt:", url_path="dzis", visibility="hidden"),
        st.Page("panel/nowe.py", title="Nowe na rynku (48 h)", icon=":material/fiber_new:", url_path="nowe",
                visibility="hidden"),
        st.Page("panel/agent.py", title="Zapytaj agenta", icon=":material/forum:", url_path="agent", visibility="hidden"),
        st.Page("panel/update.py", title="Update danych", icon=":material/sync:", url_path="update", visibility="hidden"),
        st.Page("panel/architektura.py", title="Architektura", icon="🗺️", url_path="architektura",
                visibility="hidden"),
        st.Page("panel/podglad.py", title="Podgląd oferty", icon="🔍", url_path="oferta", visibility="hidden"),
        st.Page("panel/produkt.py", title="Profil produktu", icon="📦", url_path="produkt", visibility="hidden"),
    ],
}
nav = st.navigation(PAGES, position="hidden")          # menu boczne rysuje C.sidebar_tools (projekt 28.11)
C.sidebar_tools(PAGES, nav, logout=ONLINE or bool(os.getenv("PANEL_HASLO", "").strip()) and not _lokalnie())
nav.run()
