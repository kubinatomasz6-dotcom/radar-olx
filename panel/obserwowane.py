"""⭐ Obserwowane – ogłoszenia, które zespół chce śledzić (src/obserwowane.py, zapis w prywatnym repo z danymi).

Każdy z zespołu loguje się swoim PIN-em (src/osoby.py) – wtedy widać, kto dodał, można dać 👍, a zakładka „Moje”
pokazuje tylko jego obserwowane. Dodawanie: przycisk ⭐ w Podglądzie oferty albo link / ID ogłoszenia tutaj.
"""
import html
import os
import re

import pandas as pd
import streamlit as st

from panel import common as C
from panel import widok as W
from src import okazje, obserwowane as OB
from src import osoby as O

C.setup()
C.header("Obserwowane", "Ogłoszenia, które śledzimy – kto dodał, łapki w górę i Twoja lista")


_lista = C.obserwowane_lista


def _po_zmianie(info: str) -> None:
    _lista.clear()
    st.toast(info)
    st.rerun()


# ---- profil (osobisty PIN) ----
osoba = st.session_state.get("_osoba")
if not O.osoby():
    st.info("Profile osób nie są jeszcze ustawione – w Secrets / .env brakuje `PANEL_OSOBY` "
            "(„Imię1:PIN1, Imię2:PIN2, Imię3:PIN3”). Do tego czasu można tylko przeglądać listę.")
elif not osoba:
    # profil = PIN, którym wszedłeś na stronę (app.py). Online bez profilu = wejście wspólnym PIN-em zespołu.
    # Lokalnie (komputer z botem) strona nie pyta o PIN – tylko tu wybór profilu ma sens.
    if os.getenv("RADAR_ONLINE", "").strip() == "1":
        c1, c2 = st.columns([4, 1], vertical_alignment="center")
        c1.info("Jesteś zalogowany wspólnym PIN-em zespołu – bez profilu. Wyloguj się i wejdź **swoim** PIN-em, "
                "żeby dodawać ogłoszenia i dawać łapki.")
        if c2.button("Wyloguj", width="stretch", key="obs_wyloguj"):
            st.session_state.update({"_wyloguj": True, "_zalogowany": False})
            st.session_state.pop("_rk", None)
            st.session_state.pop("_osoba", None)
            st.rerun()
    else:
        imiona = sorted(set(O.osoby().values()))
        wyb = st.segmented_control("Kim jesteś? (panel lokalny nie pyta o PIN)", imiona, key="obs_kto_lok")
        if wyb:
            st.session_state["_osoba"] = wyb
            st.rerun()

# ---- dodawanie ----
df = C.load_offers()


def _znajdz(tekst: str):
    """Link OLX / Vinted albo ID oferty -> wiersz z naszej bazy (None, gdy nie ma)."""
    t = (tekst or "").strip()
    if not t:
        return None
    if t.isdigit():
        hit = df[df.id == int(t)]
        return hit.iloc[0] if len(hit) else None
    czysty = re.sub(r"[?#].*$", "", t).rstrip("/").lower()
    url = df.url.fillna("").str.replace(r"[?#].*$", "", regex=True).str.rstrip("/").str.lower()
    hit = df[url == czysty]
    if not len(hit):                                    # sam koniec adresu (…-IDabc123.html)
        ogon = czysty.rsplit("/", 1)[-1]
        hit = df[url.str.endswith(ogon)] if ogon else hit
    return hit.iloc[0] if len(hit) else None


if osoba:
    with st.container(border=True, key="obs_dodaj"):
        c1, c2 = st.columns([4, 1], vertical_alignment="bottom")
        wpis = c1.text_input("Dodaj ogłoszenie do obserwowanych", key="obs_wpis",
                             placeholder="wklej link z OLX / Vinted albo ID oferty (np. z Podglądu)")
        if c2.button("⭐ Dodaj", type="primary", width="stretch", key="obs_dodaj_btn"):
            r = _znajdz(wpis)
            if r is None:
                st.error("Nie znalazłem tego ogłoszenia w naszej bazie – może jeszcze nie było update'u danych. "
                         "Spróbuj ID z Podglądu oferty albo dodaj je później.")
            else:
                OB.dodaj(int(r.id), osoba, str(r.title or ""), None if pd.isna(r.price) else float(r.price),
                         str(r.url or ""))
                st.session_state.pop("obs_wpis", None)
                _po_zmianie("⭐ Dodano do obserwowanych")
        st.caption("Szybciej: przycisk **⭐ Obserwuj** w Podglądzie każdej oferty.")

# ---- lista ----
lista = _lista()
moje = {k: v for k, v in lista.items() if osoba and v.get("dodal") == osoba}
opcje = [f"Wszystkie · {len(lista)}"] + ([f"Moje · {len(moje)}"] if osoba else [])
wybor = st.segmented_control("Widok", opcje, default=opcje[-1] if moje else opcje[0], key="obs_widok",
                             label_visibility="collapsed") or opcje[0]
pokaz = moje if wybor.startswith("Moje") else lista

if not pokaz:
    st.info("Na razie nic tu nie ma. Dodaj ogłoszenie przyciskiem **⭐ Obserwuj** w Podglądzie oferty"
            + (" albo linkiem powyżej." if osoba else " (po zalogowaniu swoim PIN-em)."))
    st.stop()

idx = df.set_index("id")
wiersze = sorted(pokaz.items(), key=lambda kv: kv[1].get("kiedy", ""), reverse=True)       # najnowsze…
wiersze = sorted(wiersze, key=lambda kv: len(kv[1].get("lapki", [])) - len(kv[1].get("lapki_dol", [])),
                 reverse=True)                                                        # bilans 👍 − 👎 na górze


def _kiedy(iso: str) -> str:
    t = pd.to_datetime(iso, utc=True, errors="coerce")
    return "" if pd.isna(t) else t.tz_convert("Europe/Warsaw").strftime("%d.%m %H:%M")


for oid, w in wiersze:
    i = int(oid)
    r = idx.loc[i] if i in idx.index else None
    if isinstance(r, pd.DataFrame):
        r = r.iloc[0]
    tytul = (r.title if r is not None else None) or w.get("tytul") or f"Oferta {i}"
    cena = r.price if r is not None else w.get("cena")
    aktywna = bool(r.active) if r is not None else None
    zysk = r.zysk if r is not None and "zysk" in r else None
    werdykt = (r.werdykt_ui if r is not None and "werdykt_ui" in r else None) or ""
    foto = (r.foto if r is not None and "foto" in r else None) or ""
    lapki, dol = w.get("lapki", []), w.get("lapki_dol", [])
    with st.container(border=True, key=f"obs_o_{i}"):
        if C.telefon():
            kol = st.columns([1, 3])
        else:
            kol = st.columns([1, 5, 2])
        if isinstance(foto, str) and foto.startswith("http"):
            kol[0].image(foto, width="stretch")
        info = (f'<a href="{W.link_oferty(i, "obserwowane")}" {W.cel()} style="font-weight:700;color:var(--ink);'
                f'text-decoration:none">{html.escape(str(tytul))}</a><br>'
                f'<span style="font-size:1.15rem;font-weight:700">{C.zl(cena) if cena is not None else "—"}</span>')
        if zysk is not None and not pd.isna(zysk):
            kolor = "var(--ok, #12805c)" if zysk > 0 else "var(--bad, #c0392b)"
            info += f' &nbsp;<span style="color:{kolor};font-weight:600">{C.zl_signed(zysk)}</span>'
        if werdykt:
            info += f' &nbsp;<span>{html.escape(str(werdykt))}</span>'
        stan_o = ("" if aktywna is None else "" if aktywna else
                  f' · <span style="color:var(--bad, #c0392b)">zniknęło z {okazje.serwis(r.url)}</span>')
        info += (f'<br><span style="color:var(--muted)">dodane przez: <b>{html.escape(str(w.get("dodal", "?")))}</b>'
                 f' · {_kiedy(w.get("kiedy", ""))}{stan_o}</span>')
        glosy = [f"👍 {len(lapki)}: {', '.join(lapki)}" if lapki else "",
                 f"👎 {len(dol)}: {', '.join(dol)}" if dol else ""]
        if any(glosy):
            info += f'<br><span style="color:var(--muted)">{html.escape(" · ".join(x for x in glosy if x))}</span>'
        kol[1].markdown(info, unsafe_allow_html=True)
        akcje = kol[-1] if not C.telefon() else kol[1]
        if osoba:
            b1, b2 = akcje.columns(2)
            gora, wdol = osoba in lapki, osoba in dol
            if b1.button(f"👍 {len(lapki)}", key=f"obs_l_{i}", type="primary" if gora else "secondary",
                         width="stretch", help="Cofnij łapkę" if gora else "Łapka w górę – warto kupić"):
                OB.lapka(i, osoba)
                _po_zmianie("👍 Zapisano")
            if b2.button(f"👎 {len(dol)}", key=f"obs_d_{i}", type="primary" if wdol else "secondary",
                         width="stretch", help="Cofnij łapkę" if wdol else "Łapka w dół – nie warto"):
                OB.lapka(i, osoba, w_dol=True)
                _po_zmianie("👎 Zapisano")
            if w.get("dodal") == osoba and akcje.button("Usuń", key=f"obs_u_{i}", width="stretch",
                                                        help="Usuń z obserwowanych (tylko Ty możesz – Ty dodałeś)"):
                OB.usun(i, osoba)
                _po_zmianie("Usunięto z obserwowanych")
        elif lapki or dol:
            akcje.caption(f"👍 {len(lapki)} · 👎 {len(dol)}")
        if r is not None and isinstance(r.url, str) and r.url:
            akcje.link_button(f"{okazje.serwis(r.url)} ↗", r.url, width="stretch", disabled=aktywna is False)
