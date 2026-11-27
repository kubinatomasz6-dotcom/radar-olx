"""🏠 Dziś – jak najwięcej okazji na PODZESPOŁACH w jednej zwartej tabeli (komputery tylko po włączeniu).
Lista: src/okazje.lista(szeroko=True) – twarde wykluczenia zostają (uszkodzone, podróbki, koparki, podejrzane…),
próg zarobku ustawia użytkownik. 🔍 przy ofercie = nasz podgląd produktu (panel/podglad.py)."""
import pandas as pd
import streamlit as st

from panel import common as C
from panel import widok as W
from src import okazje

C.setup()
C.header("Dziś – okazje", "Podzespoły, które teraz da się kupić taniej, niż realnie się sprzedają")
PODZESPOLY = ["karty_graficzne", "procesory", "ram", "dyski"]


@st.cache_data(ttl=60, show_spinner="Szukam okazji…")
def _okazje(dzialy: tuple, min_zar: int, odbior: bool, budzet: int):
    with C.connect() as c:
        r = okazje.lista(c, budzet=budzet or None, szeroko=True, min_zarobek=min_zar, profile_in=dzialy,
                         z_odbiorem=odbior)
        ids = [o["id"] for o in r["oferty"]]
        foto = {}
        for k in range(0, len(ids), 900):
            part = ids[k:k + 900]
            foto.update(dict(c.execute(f"SELECT id, json_extract(raw_json, '$.photos[0].link') FROM offers "
                                       f"WHERE id IN ({','.join('?' * len(part))})", part)))
    return r, foto


with C.connect() as c:
    W.swiezosc(okazje.dane_z(c))

f = st.columns([3.2, 1.6, 1.4, 1.4], vertical_alignment="bottom")
wyb = f[0].pills("Działy", PODZESPOLY + ["komputery"], selection_mode="multi", default=PODZESPOLY, key="dz_dzialy",
                 format_func=C.dzial, label_visibility="collapsed")
min_zar = f[1].select_slider("Zarobek co najmniej", [0, 20, 30, 50, 100, 200, 500], value=30, key="dz_min",
                             format_func=lambda v: f"{v} zł", help=W.SLOWNICZEK["Zarobek"])
odbior = f[2].toggle("Też „tylko odbiór”", value=True, key="dz_odbior",
                     help="Oferty bez wysyłki spoza Twojego miasta – trzeba podjechać. Wyłącz, by widzieć tylko "
                          "z Przesyłką OLX albo z Twojego miasta.")
budzet = f[3].number_input("Budżet na sztukę", min_value=0, value=0, step=100, key="dz_budzet", help="0 = bez limitu")
if not wyb:
    st.info("Wybierz przynajmniej jeden dział.")
    st.stop()
r, foto = _okazje(tuple(wyb), min_zar, odbior, budzet)
oo = r["oferty"]
now = pd.Timestamp.now(tz="UTC")


def _tabela(rows: list, neg: bool) -> pd.DataFrame:
    return pd.DataFrame({
        "🔍": [f"/oferta?id={o['id']}" for o in rows],
        "foto": [C.photo_url(foto.get(o["id"]), "200x150") for o in rows],
        "Dział": [C.PROFILE_UI.get(o["dzial"], {}).get("icon", "") for o in rows],
        "Oferta": [o["tytul"] for o in rows],
        "Cena": [o["cena"] for o in rows],
        **({"Zaproponuj": [o.get("cena_docelowa") for o in rows]} if neg else {}),
        "Sprzedamy za": [o.get("wartosc") for o in rows],
        "Zarobek": [o.get("zysk_ostrozny") for o in rows],
        "Zwrot": [o.get("roi_proc") for o in rows],
        "Schodzi /30 dni": [o.get("sprzedanych_30d_modelu") for o in rows],
        "Dostawa": [("📦" if o["dostawa"] == "Przesyłka OLX" else "📍" if "moim" in o["dostawa"] else "🚗")
                    + f" {o.get('miasto') or ''}" for o in rows],
        "Wystawione": [("🆕 dziś" if o.get("dni_na_olx") == 0 else f"{o['dni_na_olx']} dni") if o.get("dni_na_olx")
                       is not None else "" for o in rows],
        "Uwagi": [" · ".join(o.get("uwagi") or []) for o in rows],
        "OLX": [o["link"] for o in rows],
    })


CFG = {"🔍": st.column_config.LinkColumn("🔍", display_text="🔍", width=40, help="Nasz podgląd: analiza i porównanie"),
       "foto": st.column_config.ImageColumn("", width=56),
       "Dział": st.column_config.TextColumn("", width=30),
       "Oferta": st.column_config.TextColumn(width="large"),
       "Cena": st.column_config.NumberColumn(format="%.0f zł", width=80),
       "Zaproponuj": st.column_config.NumberColumn(format="%.0f zł", width=90, help="Przy tej cenie zakup się opłaca"),
       "Sprzedamy za": st.column_config.NumberColumn(format="%.0f zł", width=95, help=W.SLOWNICZEK["Za ile sprzedamy"]),
       "Zarobek": st.column_config.NumberColumn(format="%.0f zł", width=80, help=W.SLOWNICZEK["Zarobek"]),
       "Zwrot": st.column_config.NumberColumn(format="%.0f%%", width=60, help="Zarobek ÷ koszt zakupu z dostawą"),
       "Schodzi /30 dni": st.column_config.NumberColumn(format="%d szt.", width=90, help=W.SLOWNICZEK["Schodzi"]),
       "Dostawa": st.column_config.TextColumn(width=120, help="📦 Przesyłka OLX · 📍 Twoje miasto · 🚗 tylko odbiór"),
       "Wystawione": st.column_config.TextColumn(width=80),
       "Uwagi": st.column_config.TextColumn(width="medium"),
       "OLX": st.column_config.LinkColumn("OLX", display_text="↗", width=40)}

kup = [o for o in oo if o["poziom"] == "kupuj"]
neg = [o for o in oo if o["poziom"] == "negocjuj"]
dzis = sum(1 for o in kup if o.get("dni_na_olx") == 0)
st.markdown(f"### 🟢 Kup teraz: {len(kup)}" + (f" · 🆕 {dzis} wystawionych dziś" if dzis else ""))
if kup:
    t = _tabela(kup, False)
    st.dataframe(t, hide_index=True, width="stretch", row_height=40, column_config=CFG,
                 height=min(38 + 40 * len(t), 760))
else:
    st.info("Przy tych ustawieniach nie ma okazji – zmniejsz próg zarobku albo włącz „tylko odbiór”.")
if neg:
    st.markdown(f"### 🤝 Do negocjacji: {len(neg)}")
    st.caption("Za drogie teraz, opłacalne po zbiciu ceny do kwoty z kolumny „Zaproponuj”. Gotowa wiadomość do sprzedawcy "
               "jest w podglądzie 🔍.")
    t = _tabela(neg, True)
    st.dataframe(t, hide_index=True, width="stretch", row_height=40, column_config=CFG,
                 height=min(38 + 40 * len(t), 400))
W.jak_to_dziala()
