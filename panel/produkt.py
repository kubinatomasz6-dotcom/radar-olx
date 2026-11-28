"""📦 Profil produktu (/produkt?klucz=…): jeden model na tle całej naszej bazy – realna cena, ile i jak szybko się
sprzedaje, gdzie wypadają ceny ofert, trend, ostatnie sprzedaże, wszystkie oferty teraz (z lupą 🔍). Ten sam wygląd co
🔍 podgląd oferty (panel/podglad.py), bez części o konkretnym ogłoszeniu. Dane: src/podglad.produkt."""
import streamlit as st

from panel import common as C
from panel import widok as W
from src import podglad

C.setup()
klucz = st.query_params.get("klucz", "")


@st.cache_data(ttl=120, max_entries=30, show_spinner="Zbieram dane o produkcie…")
def _dane(k):
    with C.connect() as c:
        return podglad.produkt(c, k)


m = _dane(klucz) if klucz else None
if not m:
    st.page_link("panel/szukaj.py", label="← Szukaj", icon="🔎")
    st.error("Nie znam takiego produktu. Wejdź w niego z 🔎 Szukaj albo z podglądu oferty 🔍.")
    st.stop()

nazwa = W.nazwa_produktu(m)
st.page_link("panel/szukaj.py", label="← Szukaj", icon="🔎")
C.header(f"📦 {nazwa}", f"{C.dzial(m['dzial'])} · profil produktu na podstawie naszej bazy")
W.produkt_kafelki(m)

oferty = m["konkurencja"]
dobre = [a for a in oferty if (a.get("zarobek") or 0) >= 30]
if m.get("cena_sprzedazy"):
    st.info(f"**{nazwa}** sprzedaje się realnie za ok. **{W.zl(m['cena_sprzedazy'])}**"
            + (f", typowo w **{m['mediana_dni_do_sprzedazy']:.0f} dni**" if m.get("mediana_dni_do_sprzedazy") else "")
            + f". Teraz jest {m['ofert_teraz']} ofert"
            + (f", z czego **{len(dobre)}** daje zarobek ≥ 30 zł." if dobre else " – żadna nie jest wyraźnie tańsza."),
            icon="💡")

t1, t2, t3, t4 = st.tabs([f"🏷️ Oferty teraz ({len(oferty)})", "📊 Ceny na rynku", "📈 Cena w czasie",
                          f"🧾 Ostatnie sprzedaże ({len(m['sprzedaze'])})"])
with t1:
    st.caption("Od najtańszej. 🔍 = nasz podgląd oferty z analizą.")
    W.tabela_ofert(oferty, z_zarobkiem=True)
with t2:
    W.wykres_rynku(m)
    st.caption("Każda kropka to jedno ogłoszenie: zielone – sprzedane w 60 dni, pomarańczowe – wystawione teraz.")
with t3:
    W.wykres_trendu(m)
with t4:
    W.tabela_sprzedazy(m)
