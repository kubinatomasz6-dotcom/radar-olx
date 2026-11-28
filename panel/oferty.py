"""Oferty: 🔥 Świeże ogłoszenia (panel/swieze.py, SWIEZE=True – okno 6 h–7 dni) i Wszystkie oferty (cała baza).

Filtry zawsze widoczne (szukaj, odbiór, sortowanie, cena od–do, tylko z zarobkiem); stałe: aktywne bez wątpliwych.
Kolejność: Warszawa / Przesyłka OLX zawsze na górze, potem wybrane sortowanie; duplikaty scalone (C.bez_duplikatow).
Widok „Grupami” (w dziale): grupa -> zwijane serie -> modele -> oferty; „Lista”: jedna tabela. Telefon: lista ofert.
Klik w wiersz (komputer) = karta oferty pod tabelą; lupa 🔍 = nasz podgląd w nowej karcie.
"""
import re

import pandas as pd
import streamlit as st

from panel import common as C
from panel import widok as W
from src import katalog

C.setup()
SWIEZE = bool(globals().get("SWIEZE"))
KP = "sw_" if SWIEZE else "of_"                 # osobne klucze widżetów dla obu stron
MOB = C.telefon()
MAX_ROWS = 1000                                 # tyle wierszy naraz do przeglądarki (5000 = ~5 MB przy każdym kliknięciu)
OKNA = {"6 h": 6, "24 h": 24, "48 h": 48, "7 dni": 168}
# oszustwa, uszkodzone, podróbki, koparki, kilka sztuk, handlarze… – ukryte zawsze (jak dawny zestaw „bez wątpliwych”)
WATPLIWE = {"uszkodzony", "uszkodzony_opis", "podejrzana", "podrobka", "podrobka_wg_zdjec", "zuzyty", "kilka_sztuk",
            "slaba_karta", "stary_tani", "karta_koparkowa", "karta_laptopowa", "handlarz"}


def ile_ofert(n: int) -> str:
    if n == 1:
        return "1 oferta"
    return f"{n} oferty" if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else f"{n} ofert"


@st.cache_data(ttl=120, max_entries=1, show_spinner=False)
def ceny_cennika() -> dict:
    """Cena sprzedaży pozycji z Wycen (ostatni dzień)."""
    with C.connect() as c:
        try:
            return dict(c.execute("SELECT klucz, cena FROM cennik_dzienny WHERE dzien = "
                                  "(SELECT MAX(dzien) FROM cennik_dzienny) AND cena IS NOT NULL"))
        except Exception:      # noqa: BLE001
            return {}


def model_of(k: str) -> str:
    """Model do grupowania: pozycja cennika; komputery bez wariantu RAM."""
    p = k.split("|")
    return f"komputery|model|{p[2]}" if p[0] == "komputery" and len(p) > 3 and p[1] == "pelna" else k


# ---------------- zakres: okno czasu (Świeże) i dział ----------------
head = st.container()
bar = st.container(horizontal=True, key="hx_bar", vertical_alignment="center")
okno = None
if SWIEZE:
    with bar:
        st.html('<span class="hx-l">Okno</span>', width="content")
        okno = st.segmented_control("Wystawione", list(OKNA), default="48 h", key=KP + "okno",
                                    label_visibility="collapsed", width="content") or "48 h"
df = C.load_offers()
act = df[df.active == 1]
if SWIEZE:
    ts = pd.to_datetime(act.created_at, errors="coerce", utc=True, format="ISO8601")
    act = act.assign(wystawiono_ts=ts)[ts >= pd.Timestamp.now(tz="UTC") - pd.Timedelta(hours=OKNA[okno])]
    act = act.assign(wystawiono=act.wystawiono_ts.dt.tz_convert("Europe/Warsaw").dt.strftime("%d.%m %H:%M"))
with bar:
    st.html('<span class="hx-l">Dział</span>', width="content")
    prof = C.profile_bar({"wszystkie": len(act), **act.profile.value_counts().to_dict()})
pool = act[act.profile == prof] if prof else act

# ---------------- filtry (zawsze widoczne; telefon: po dwa w rzędzie) ----------------
SORT = {"Największy zarobek": (["zysk"], [False]),
        "Najnowsze": (["wystawiono_ts" if SWIEZE else "na_olx_ts"], [False]),
        "Najtaniej vs rynek": (["vs_market_pct"], [True]),
        "Najtańsze": (["price"], [True]),
        **({"Zł za TB": (["pln_per_tb"], [True])} if prof == "dyski" else {})}
DOSTAWA = ["Każda dostawa", "Przesyłka lub " + C.pref_city(), "Przesyłka OLX", C.pref_city()]
if MOB:
    with st.container(key="flt_m"):
        f = [st.container(), *st.columns(2), *st.columns(2), st.container()]
    st.html("<style>.st-key-flt_m [data-testid='stHorizontalBlock']{flex-wrap:nowrap !important;gap:8px !important}"
            ".st-key-flt_m [data-testid='stColumn']{min-width:0 !important;width:auto !important;flex:1 1 0 !important}"
            ".st-key-flt_m [data-testid='stVerticalBlock']{gap:.5rem !important}</style>")
else:
    f = st.columns([2.6, 1.5, 1.5, 0.9, 0.9, 1.3], vertical_alignment="center")
szukaj = f[0].text_input("Szukaj", placeholder="🔍 Szukaj: tytuł, model, miasto", label_visibility="collapsed",
                         key=KP + "q")
dostawa = f[1].selectbox("Dostawa", DOSTAWA, label_visibility="collapsed", key=KP + "dost")
sort = f[2].selectbox("Sortuj", list(SORT), label_visibility="collapsed", key=KP + "sort")
cena_od = f[3].number_input("Cena od", 0, 100000, value=None, step=50, placeholder="cena od",
                            label_visibility="collapsed", key=KP + "od")
cena_do = f[4].number_input("Cena do", 0, 100000, value=None, step=50, placeholder="cena do",
                            label_visibility="collapsed", key=KP + "do")
tylko_zysk = f[5].toggle("Tylko z zarobkiem", key=KP + "zysk", help="Ukryj ogłoszenia bez wyceny i bez zarobku")

m = pool.fl.map(lambda x: not (set(x) & WATPLIWE))
m &= ~(pool.vs_market_pct <= -65).fillna(False)            # „RTX 4090 za 70 zł”: oszustwo albo część
if szukaj:
    hay = pool.title.fillna("") + " " + pool.model.fillna("") + " " + pool.model_key.fillna("") + " " + pool.city.fillna("")
    m &= hay.str.contains(szukaj, case=False, regex=False)
if cena_od:
    m &= pool.price >= cena_od
if cena_do:
    m &= pool.price <= cena_do
if dostawa == DOSTAWA[1]:
    m &= pool.przesylka | pool.lokalnie
elif dostawa == DOSTAWA[2]:
    m &= pool.przesylka
elif dostawa == DOSTAWA[3]:
    m &= pool.lokalnie
if tylko_zysk:
    m &= pool.zysk.fillna(0) > 0
by, asc = SORT[sort]
d = pool[m].assign(podglad=pool.id[m].map(W.link_oferty), _daleko=~(pool.przesylka[m] | pool.lokalnie[m]))
d = d.sort_values(["_daleko", *by], ascending=[True, *asc], na_position="last").drop(columns="_daleko")
d = C.bez_duplikatow(d)                         # ta sama oferta wystawiona kilka razy -> jedna

with head:
    n_zysk = int((pool.zysk.fillna(0) > 0).sum())
    best = d.zysk.max() if len(d) else None
    zakres = f"Wystawione w ostatnich <b>{okno}</b>" if SWIEZE else "Wszystkie aktywne oferty"
    C.hero("Świeże ogłoszenia" if SWIEZE else "Wszystkie oferty",
           zakres + (f" · {C.esc(C.dzial(prof))}" if prof else "") + f" · {C.esc(C.pref_city())} i Przesyłka OLX na górze",
           [(f"{len(pool):,}".replace(",", " "), f"ogłoszeń z {okno}" if SWIEZE else "aktywnych ofert", ""),
            (f"{n_zysk:,}".replace(",", " "), "z zarobkiem", "zy"),
            (f"+{best:,.0f} zł".replace(",", " ") if best is not None and best == best and best > 0 else "—",
             "najlepszy zarobek", "top"),
            (f"{len(d):,}".replace(",", " "), "po filtrach", "ak")])

# ---------------- kolumny tabeli ----------------
cols = ["podglad", "foto", *(["wystawiono"] if SWIEZE else []), *(["dzial_short"] if prof is None else []),
        "title", "price", "zysk", "wartosc", "vs_market_pct", "ocena", "model_key"]
if prof == "dyski":
    cols += ["typ", "capacity_gb", "pln_per_tb", "health_pct"]
elif prof in ("ram", "karty_graficzne"):
    cols += ["capacity_gb"]
cols += ["city", "dost", "dni_olx", "url"]
CFG = {**C.COLS, "wystawiono": st.column_config.TextColumn("Wystawiono", width=90, help="Data wystawienia na OLX")}
MODEL_CFG = {"nazwa": st.column_config.TextColumn("Model", width=280),
             "ofert": st.column_config.NumberColumn("Ofert", format="%d", width=70),
             "od": st.column_config.NumberColumn("Najtaniej", format="%.0f zł", width=90),
             "mediana": st.column_config.NumberColumn("Mediana wystawionych", format="%.0f zł", width=150),
             "cena": st.column_config.NumberColumn("Realna cena", format="%.0f zł", width=110),
             "zysk": st.column_config.NumberColumn("Najlepszy zarobek", format="%+.0f zł", width=130)}


def tabela(frame: pd.DataFrame, key: str, wiersze: int) -> tuple:
    ev = st.dataframe(C.styled(frame[cols], wyroznij=True), hide_index=True, width="stretch",
                      height=C.table_height(len(frame), wiersze, 44), row_height=44, on_select="rerun",
                      selection_mode="single-row", column_config=CFG, key=key)
    rows = ev.selection.rows if ev and ev.selection else []
    return frame.iloc[rows[0]] if rows else None


# ---------------- widok: Grupami (seria -> modele -> oferty) albo Lista ----------------
widok = (st.segmented_control("Widok", ["📂 Grupami", "📋 Lista"], default="📂 Grupami", key=KP + "widok",
                              label_visibility="collapsed") or "📂 Grupami") if prof else "📋 Lista"
wybrana = None
if not len(d):
    st.info("Nic nie pasuje do filtrów – zmień okno czasu, dział albo wyczyść cenę i szukaj.")
elif widok == "📂 Grupami":
    kk = d[["grupa", "sekcja", "pozycja_klucz"]].drop_duplicates("pozycja_klucz").copy()
    kk["s"] = kk.pozycja_klucz.map(lambda k: (1,) if k.endswith("|nierozpoznane") else (0, *katalog.describe(k)[2]))
    kk = kk.sort_values("s")
    grupy = list(dict.fromkeys(kk.grupa))
    gkey = KP + f"grp_{prof}"
    if szukaj or len(grupy) == 1:
        wybrane = grupy
    else:
        if st.session_state.get(gkey) not in grupy:
            st.session_state[gkey] = grupy[0]
        n_g = d.groupby("grupa").size()
        st.segmented_control("Grupa", grupy, key=gkey, label_visibility="collapsed", width="stretch",
                             format_func=lambda x: f"{x} · {n_g.get(x, 0)}")
        wybrane = [st.session_state.get(gkey) or grupy[0]]
    for grp in wybrane:
        if len(wybrane) > 1:
            st.html(f'<div class="sec" style="margin:14px 0 4px">{grp}</div>')
        sekcje = list(dict.fromkeys(kk[kk.grupa == grp].sekcja))
        for sek in sekcje:
            g = d[(d.grupa == grp) & (d.sekcja == sek)].head(2000)
            best = g.zysk.max()
            label = (f"**{sek or 'inne'}** · {ile_ofert(len(g))} · od {C.zl(g.price[g.price > 1].min())}"
                     + (f" · max zarobek {C.zl_signed(best)}" if pd.notna(best) else ""))
            key = KP + "t_" + re.sub(r"\W", "_", f"{prof}_{grp}_{sek}")
            ex = st.expander(label, expanded=bool(szukaj) or len(sekcje) == 1, key=key + "_ex", on_change="rerun")
            with ex:
                if ex.open is False:                              # zwinięta seria nic nie wysyła do przeglądarki
                    continue
                mk = g.pozycja_klucz.map(model_of)                # modele serii: klik = tylko jego oferty niżej
                mt = (g.assign(model=mk).groupby("model")
                      .agg(ofert=("id", "size"), od=("price", lambda x: x[x > 1].min()), mediana=("price", "median"),
                           zysk=("zysk", "max")).reset_index())
                mt["s"] = mt.model.map(lambda k: (1,) if k.endswith("|nierozpoznane") else (0, *katalog.describe(k)[2]))
                mt = mt.sort_values("s").reset_index(drop=True)
                mt["nazwa"], mt["cena"] = mt.model.map(C.pos_name), mt.model.map(ceny_cennika())
                if MOB:                                           # telefon: ten sam poziom modeli – jako chipy
                    if len(mt) > 1:
                        opis = {r.model: f"{r.nazwa} · {r.ofert} · od {C.zl(r.od)}" for r in mt.itertuples()}
                        wyb = st.pills("Model", list(mt.model), key=key + "_mp", format_func=opis.get,
                                       label_visibility="collapsed")
                        if wyb:
                            g = g[mk == wyb]
                    W.lista_telefon(g, key + "_mb", n=20)
                    continue
                if len(mt) > 1:
                    evm = st.dataframe(mt[["nazwa", "ofert", "od", "mediana", "cena", "zysk"]], hide_index=True,
                                       width="stretch", height=C.table_height(len(mt), 8), row_height=C.ROW_H,
                                       on_select="rerun", selection_mode="single-row", key=key + "_m",
                                       column_config=MODEL_CFG)
                    mrows = evm.selection.rows if evm and evm.selection else []
                    if mrows:
                        wybrany = mt.model.iloc[mrows[0]]
                        g, key = g[mk == wybrany], key + "_" + re.sub(r"\W", "_", wybrany)
                        st.caption(f"Oferty modelu **{C.pos_name(wybrany)}** · odznacz model, żeby zobaczyć całą serię")
                r_g = tabela(g, key, 15)
                if r_g is not None:
                    wybrana = r_g
elif MOB:
    W.lista_telefon(d, KP + "mb")
else:
    ile = st.session_state.get(KP + "ile", MAX_ROWS)
    wybrana = tabela(d.head(ile), KP + "tab", 30)
    if len(d) > ile:
        k1, k2 = st.columns([3, 1], vertical_alignment="center")
        k1.caption(f"Pokazano {ile} z {len(d)} wg sortowania – zawęź filtry albo dociągnij kolejne.")
        if k2.button(f"Pokaż {min(MAX_ROWS, len(d) - ile)} więcej", key=KP + "wiecej", width="stretch"):
            st.session_state[KP + "ile"] = ile + MAX_ROWS
            st.rerun()

if wybrana is not None:                          # komputer: karta zaznaczonej oferty pod tabelą
    st.divider()
    C.offer_detail(wybrana, df)
