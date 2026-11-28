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


@st.cache_resource
def _proby_pin() -> list:
    """Czasy złych prób PINu (wspólne dla wszystkich – PIN jest krótki, więc blokujemy zgadywanie)."""
    return []


def _zly_pin() -> None:
    _proby_pin().append(time.time())


def _blokada_pin() -> int:
    """0 albo ile minut jeszcze blokady: 8 złych prób w 10 min -> 10 min przerwy od ostatniej próby."""
    teraz, proby = time.time(), _proby_pin()
    proby[:] = [t for t in proby if teraz - t < 600]
    if len(proby) >= 8:
        return max(1, int((600 - (teraz - proby[-1])) // 60) + 1)
    return 0


def _haslo_ok() -> bool:
    """Hasło zespołu (PANEL_HASLO) – online zawsze, lokalnie tylko dla wejść z internetu (np. tunel)."""
    haslo = os.getenv("PANEL_HASLO", "").strip()
    if ONLINE and not haslo:                             # strona w internecie bez hasła = otwarta dla każdego
        st.error("Strona online wymaga PINu (PANEL_HASLO) w Secrets – ustaw go w ustawieniach aplikacji.")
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
    # ---- klawiatura PIN (28.11): jak w telefonie, sprawdza sama po wpisaniu wszystkich cyfr; urządzenie zapamiętane ----
    # PIN = PANEL_PIN, a bez niego cyfry z PANEL_HASLO (np. „abc123” -> 123) – działa bez zmiany Secrets
    import re as _re
    pin = (os.getenv("PANEL_PIN", "").strip() or "".join(_re.findall(r"\d", haslo)) or haslo)
    blokada = _blokada_pin()
    wpis = st.session_state.get("_pin", "")
    blad = st.session_state.pop("_pin_blad", "")
    if len(wpis) >= len(pin) and not blokada:
        st.session_state["_pin"] = ""
        if hmac.compare_digest(wpis, pin):
            st.session_state["_zalogowany"] = True
            st.session_state["_rk"] = znak
            st.session_state["_ciastko"] = znak          # zapamiętaj urządzenie – PIN tylko za pierwszym razem
            st.session_state.pop("_wyloguj", None)
            st.rerun()
        _zly_pin()
        time.sleep(0.8)                                  # wolniej przy zgadywaniu
        wpis, blad = "", "Zły PIN – spróbuj jeszcze raz"
        blokada = _blokada_pin()
    if blokada:
        blad = f"Za dużo prób – spróbuj za {blokada} min"
    kropki = "".join(f'<span class="{"on" if i < len(wpis) else ""}"></span>' for i in range(len(pin)))
    st.html(LOGOWANIE_CSS)
    st.html(LOGOWANIE_GLOWA.replace("{KROPKI}", kropki).replace("{BLAD}", blad))

    def _cyfra(c: str) -> None:
        st.session_state["_pin"] = (st.session_state.get("_pin", "") + c)[:len(pin)]

    def _cofnij() -> None:
        st.session_state["_pin"] = st.session_state.get("_pin", "")[:-1]

    with st.container(key="pinpad"):
        for rzad in (("1", "2", "3"), ("4", "5", "6"), ("7", "8", "9"), ("", "0", "⌫")):
            kol = st.columns(3)
            for k, x in zip(kol, rzad):
                if x == "⌫":
                    k.button("⌫", key="pin_cofnij", on_click=_cofnij, disabled=bool(blokada), help="Cofnij")
                elif x:
                    k.button(x, key=f"pin_{x}", on_click=_cyfra, args=(x,), disabled=bool(blokada))
    st.html('<p class="rl-stopka">Nie znasz PINu? Zapytaj osobę, która prowadzi Radar.</p>')
    return False


# Ekran logowania wg projektu „Radar OLX – nowe menu” (Claude Design): ciemne tło z kręgami radaru, karta na środku.
_RADAR_SVG = ('<svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="#6E9BFF" stroke-width="1.7" '
              'stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5" '
              'opacity="0.55"/><path d="M12 12 L18.5 5.5"/><circle cx="16" cy="9" r="1.4" fill="#6E9BFF" stroke="none"/></svg>')
LOGOWANIE_GLOWA = """
<div class="rl-glowa">
  <div class="rl-logo" role="img" aria-label="Logo Radar OLX"></div>
  <h1>Radar OLX</h1>
  <p>Wpisz PIN zespołu</p>
  <div class="rl-kropki" aria-label="Wpisane cyfry">{KROPKI}</div>
  <div class="rl-blad" role="alert">{BLAD}</div>
</div>"""
LOGOWANIE_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Space+Grotesk:wght@500;600;700&display=swap');
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="stHeader"] { display: none !important; }
[data-testid="stApp"] {
  background:
    linear-gradient(-38deg, transparent 49.9%, rgba(110,155,255,.18) 50%, transparent 50.2%) no-repeat center / 1400px 1400px,
    repeating-radial-gradient(circle at 50% 50%, transparent 0 199px, rgba(110,155,255,.09) 199px 200px),
    #0B0E13 !important;
}
[data-testid="stMainBlockContainer"], .block-container { max-width: 340px !important; padding-top: 9vh !important; }
.rl-glowa { display: flex; flex-direction: column; align-items: center; gap: 10px; text-align: center; margin-bottom: 14px;
  font-family: Inter, system-ui, sans-serif; }
.rl-logo { width: 56px; height: 56px; border-radius: 16px; background: #1A2030 url("data:image/svg+xml,%3Csvg%20xmlns%3D%22http%3A//www.w3.org/2000/svg%22%20viewBox%3D%220%200%2024%2024%22%20fill%3D%22none%22%20stroke%3D%22%236E9BFF%22%20stroke-width%3D%221.8%22%20stroke-linecap%3D%22round%22%3E%3Ccircle%20cx%3D%2212%22%20cy%3D%2212%22%20r%3D%229%22/%3E%3Ccircle%20cx%3D%2212%22%20cy%3D%2212%22%20r%3D%225%22%20opacity%3D%220.55%22/%3E%3Cpath%20d%3D%22M12%2012%20L18.5%205.5%22/%3E%3Ccircle%20cx%3D%2216%22%20cy%3D%229%22%20r%3D%221.4%22%20fill%3D%22%236E9BFF%22%20stroke%3D%22none%22/%3E%3C/svg%3E") center / 32px no-repeat; }
.rl-glowa h1 { margin: 6px 0 0; padding: 0; font: 700 28px 'Space Grotesk', Inter, sans-serif; letter-spacing: -.02em; color: #EEF1F5; }
.rl-glowa p { margin: 0; font-size: 14px; color: #98A2B3; }
.rl-kropki { display: flex; gap: 16px; margin-top: 14px; min-height: 16px; }
.rl-kropki span { width: 14px; height: 14px; border-radius: 50%; border: 2px solid #6E9BFF; box-sizing: border-box; transition: background .12s; }
.rl-kropki span.on { background: #6E9BFF; }
.rl-blad { min-height: 20px; font-size: 13px; font-weight: 600; color: #F87171; }
/* klawiatura: zawsze 3 kolumny (także na telefonie), okrągłe przyciski */
.st-key-pinpad [data-testid="stHorizontalBlock"] { flex-wrap: nowrap !important; gap: 22px !important; justify-content: center; }
.st-key-pinpad [data-testid="stColumn"] { flex: 0 0 76px !important; width: 76px !important; min-width: 0 !important; }
.st-key-pinpad [data-testid="stVerticalBlock"] { gap: 16px !important; }
.st-key-pinpad button {
  width: 76px !important; height: 76px !important; min-height: 76px !important; border-radius: 50% !important; padding: 0 !important;
  background: rgba(255,255,255,.06) !important; border: 1px solid #262C37 !important; color: #EEF1F5 !important;
  box-shadow: none !important; transition: background .12s, transform .06s;
}
.st-key-pinpad button:hover { background: rgba(110,155,255,.16) !important; border-color: #6E9BFF !important; }
.st-key-pinpad button:active { transform: scale(.94); background: rgba(110,155,255,.28) !important; }
.st-key-pinpad button p { font: 500 28px 'Space Grotesk', Inter, sans-serif !important; color: #EEF1F5 !important; }
.st-key-pin_cofnij button { background: transparent !important; border-color: transparent !important; }
.st-key-pin_cofnij button p { font-size: 22px !important; color: #98A2B3 !important; }
.rl-stopka { margin: 18px 0 0; text-align: center; font-size: 12.5px; color: #98A2B3; font-family: Inter, sans-serif; }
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
