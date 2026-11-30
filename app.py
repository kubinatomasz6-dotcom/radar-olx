"""Panel Radar OLX – nawigacja. Strony: panel/*.py, wspólne elementy (dane, karta oferty, motyw): panel/common.py.

Uruchom:  streamlit run app.py   (albo panel.bat) -> http://localhost:8501
Motyw jasny / ciemny: przełącznik w menu bocznym (kolory: .streamlit/config.toml).
Poprzednie wersje panelu: backup/.
"""
import hashlib
import hmac
import json
import os
import time

import streamlit as st

from src import osoby as O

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
             " (i reszty: GITHUB_TOKEN, GITHUB_REPO_DANE, GITHUB_REPO_KOD, PANEL_PIN / PANEL_OSOBY). "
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
    """Logowanie PIN-em – online zawsze, lokalnie tylko dla wejść z internetu (np. tunel).
    PIN zespołu: PANEL_PIN (albo cyfry ze starego PANEL_HASLO), osobiste PIN-y: PANEL_OSOBY (src/osoby.py).
    PANEL_HASLO nie jest już potrzebne: bez niego klucz do podpisu zapamiętanego logowania liczymy z PIN-ów i tokenu
    GitHub (sekrety serwera, nigdy nie trafiają do przeglądarki)."""
    stare_haslo = os.getenv("PANEL_HASLO", "").strip()
    pin_zespolu = os.getenv("PANEL_PIN", "").strip()
    if not pin_zespolu and stare_haslo:
        import re as _re0
        pin_zespolu = "".join(_re0.findall(r"\d", stare_haslo)) or stare_haslo
    if not (pin_zespolu or O.osoby()):
        if ONLINE:                                       # strona w internecie bez PIN-u = otwarta dla każdego
            st.error("Strona online wymaga PIN-u: w Secrets ustaw PANEL_PIN (PIN zespołu) albo PANEL_OSOBY "
                     "(„Imię:PIN, …”).")
            return False
        return True
    haslo = stare_haslo or hashlib.sha256("|".join(
        ["radar", pin_zespolu, os.getenv("PANEL_OSOBY", ""), os.getenv("GITHUB_TOKEN", "")]).encode()).hexdigest()
    if st.session_state.get("_zalogowany"):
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
    # osobisty PIN (src/osoby.py): podpis osoby w ciasteczku / ?rk= -> zalogowany na jej profil
    osoba = None if wylogowany else (O.z_znaku(haslo, cookie) or O.z_znaku(haslo, rk))
    if osoba:
        podpis = O.znak(haslo, osoba)
        st.session_state.update({"_zalogowany": True, "_osoba": osoba, "_rk": podpis, "_ciastko": podpis})
        return True
    if rk and not wylogowany:                            # stary podpis (hasło zmienione) – wyczyść, nie zapętlaj
        _pamiec_js("")
    elif not wylogowany:
        _pamiec_js(None)                                 # zajrzyj do localStorage i zaloguj, jeśli jest podpis
    # ---- ekran PIN (28.11, v2): klawiatura w przeglądarce (bez przeładowań), sprawdza serwer po ?pin=… ----
    # PIN zespołu = pin_zespolu (wyżej); bez niego wpuszczają tylko osobiste PIN-y (PANEL_OSOBY)
    from panel import logowanie as L
    pin = pin_zespolu
    blokada = _blokada_pin()
    wpis = st.session_state.pop("_pin_proba", None)   # z ukrytego pola (klawiatura w ramce)
    if wpis is None and st.query_params.get("pin") is not None:   # zapas: ?pin=…
        wpis = st.query_params.get("pin")
    st.query_params.pop("pin", None)
    blad = ""
    if wpis is not None:
        st.session_state["_pin_n"] = st.session_state.get("_pin_n", 0) + 1
        wpis = wpis if isinstance(wpis, str) else ""
        osoba = None if blokada else O.kto(wpis)         # osobisty PIN -> profil tej osoby
        if not blokada and (osoba or (pin and hmac.compare_digest(wpis, pin))):
            podpis = O.znak(haslo, osoba) if osoba else znak
            st.session_state["_zalogowany"] = True
            st.session_state["_rk"] = podpis
            st.session_state["_ciastko"] = podpis        # zapamiętaj urządzenie – PIN tylko za pierwszym razem
            if osoba:
                st.session_state["_osoba"] = osoba
            else:
                st.session_state.pop("_osoba", None)
            st.session_state.pop("_wyloguj", None)
            st.rerun()
        if not blokada:
            _zly_pin()
            time.sleep(0.8)                              # wolniej przy zgadywaniu
            blad = "Zły kod – spróbuj jeszcze raz"
            blokada = _blokada_pin()
    if blokada:
        blad = f"Za dużo prób – spróbuj za {blokada} min"
    st.html(L.STRONA_CSS)
    def _pin_wpisany() -> None:
        st.session_state["_pin_proba"] = st.session_state.get("pin_wpis", "")
        st.session_state["pin_wpis"] = ""

    st.text_input("PIN", key="pin_wpis", on_change=_pin_wpisany, label_visibility="collapsed")
    with st.container(key="pinekran"):
        st.iframe(L.strona(len(pin) or max(map(len, O.osoby()), default=3), blad, bool(blokada), st.session_state.get("_pin_n", 0)), height=700)
    return False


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
        st.Page("panel/obserwowane.py", title="Obserwowane", icon=":material/star:", url_path="obserwowane"),
        st.Page("panel/update.py", title="Update danych", icon=":material/sync:", url_path="update"),
    ],
    "Więcej": [
        st.Page("panel/firma.py", title="Nasz Ekwipunek", icon=":material/inventory_2:", url_path="ekwipunek"),
        st.Page("panel/statystyki.py", title="Statystyki", icon=":material/bar_chart:", url_path="statystyki"),
        st.Page("panel/cennik.py", title="Wyceny OLX", icon=":material/sell:", url_path="wyceny"),
        st.Page("panel/administracja.py", title="Strefa testowa", icon=":material/science:",
                url_path="strefa"),
        # bez pozycji w menu – dostępne z linków (Strefa testowa, kafelek świeżości danych, lupa 🔍)
        st.Page("panel/agent.py", title="Zapytaj agenta", icon=":material/forum:", url_path="agent", visibility="hidden"),
        st.Page("panel/architektura.py", title="Architektura", icon="🗺️", url_path="architektura",
                visibility="hidden"),
        st.Page("panel/podglad.py", title="Podgląd oferty", icon="🔍", url_path="oferta", visibility="hidden"),
        st.Page("panel/produkt.py", title="Profil produktu", icon="📦", url_path="produkt", visibility="hidden"),
    ],
}
nav = st.navigation(PAGES, position="hidden")          # menu boczne rysuje C.sidebar_tools (projekt 28.11)
C.sidebar_tools(PAGES, nav, logout=ONLINE or bool(os.getenv("PANEL_HASLO", "").strip() or os.getenv("PANEL_PIN", "")
                                                       .strip() or O.osoby()) and not _lokalnie())
C.asystent(getattr(nav, "title", ""))                                          # 🤖 wysuwane okienko asystenta bazy (lewy dolny róg)
nav.run()
