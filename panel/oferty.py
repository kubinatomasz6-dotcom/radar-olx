"""🔎 Wszystkie oferty – wyszukiwarka po całej bazie: gotowe zestawy, proste filtry, Excel, karta oferty.
Widok „Grupami” (domyślny w dziale) = ten sam układ co 💰 Cennik: grupa -> zwijane sekcje -> oferty; „Lista” = jedna tabela."""
import re

import pandas as pd
import streamlit as st

from panel import common as C
from panel import widok as W
from src import jakosc, katalog

C.setup()
NOWE_H = globals().get("NOWE_H")            # okno „wystawione w ostatnich NOWE_H godz.” (ustawia panel/swieze.py)
SWIEZE = globals().get("SWIEZE")            # 🔥 Świeże ogłoszenia (panel/swieze.py): okno czasu do wyboru, sort po zarobku
KP = "sw_" if SWIEZE else "nw_" if NOWE_H else "of_"     # osobne klucze widżetów dla każdej strony
head = st.container()
OKNA = {"6 h": 6, "24 h": 24, "48 h": 48, "7 dni": 168}
if SWIEZE:
    okno = st.segmented_control("Wystawione", list(OKNA), default="48 h", key=KP + "okno",
                                label_visibility="collapsed") or "48 h"
    NOWE_H = OKNA[okno]
df = C.load_offers()
act = df[df.active == 1]
if NOWE_H:
    act = act.assign(wystawiono_ts=pd.to_datetime(act.created_at, errors="coerce", utc=True, format="ISO8601"))
    act = act[act.wystawiono_ts >= pd.Timestamp.now(tz="UTC") - pd.Timedelta(hours=NOWE_H)]
    act = act.assign(wystawiono=act.wystawiono_ts.dt.tz_convert("Europe/Warsaw").dt.strftime("%d.%m %H:%M"))
prof = C.profile_bar({"wszystkie": len(act), **act.profile.value_counts().to_dict()})
pool = act[act.profile == prof] if prof else act

ZESTAWY = {
    "Wszystkie aktywne (bez wątpliwych)": "domyslny",
    "Możliwie opłacalne (jak ranking)": "ranking",
    "🛠️ Uszkodzone / do serwisu": "serwis",
    "🔴 Handlarze i gotowce (komputery)": "handlarz",
    "Bez filtrowania flag": "wszystko",
}

SORT = {**({"Sortuj: najświeższe": (["wystawiono_ts"], [False])} if NOWE_H and not SWIEZE else {}),
        "Sortuj: największy zysk": (["zysk"], [False]),
        **({"najświeższe": (["wystawiono_ts"], [False])} if SWIEZE else {}), "najtaniej vs wartość": (["vs_market_pct"], [True]),
        "najnowsze na OLX": (["na_olx_ts"], [False]), "najtańsze": (["price"], [True]),
        "najtańsze za TB (dyski)": (["pln_per_tb"], [True])}
MOB = C.telefon()
if MOB:                                     # telefon: szukaj + „Filtry” (jak na komputerze, „Więcej filtrów” zwinięte na dole)
    _r = st.columns([3, 1.3], vertical_alignment="center")
    _pop = _r[1].popover("Filtry", icon=":material/tune:", width="stretch")
    _glowne = _pop.container()
    _ceny = _pop.columns(2)
    _dol = _pop.container()
    _wiecej = _pop.expander("Więcej filtrów", icon=":material/tune:")
    f = [_r[0], _glowne, _glowne, _ceny[0], _ceny[1], _dol, None]
    st.html("<style>[data-testid='stPopoverBody'] [data-testid='stHorizontalBlock']{flex-wrap:nowrap !important}"
            "[data-testid='stPopoverBody'] [data-testid='stColumn']{min-width:0 !important;width:auto !important;"
            "flex:1 1 0 !important}</style>")
else:
    f = st.columns([2.4, 1.3, 1.4, 0.9, 0.9, 1, 1.1], vertical_alignment="center")
    _wiecej = f[6].popover("Więcej filtrów", icon=":material/tune:", width="stretch")
with _wiecej:                                    # 28.11: zamiast menu bocznego
    zestaw = ZESTAWY[st.radio("Zestaw", list(ZESTAWY), key=KP + "zestaw",
                              help="Gotowe zestawy – reszta filtrów działa dodatkowo")]
    oceny = st.multiselect("Ocena ceny", list(C.SCORE_LABELS.values()), placeholder="wszystkie", key=KP + "oceny")
    kto = st.radio("Sprzedawca", ["wszyscy", "👤 prywatni", "🏢 firmy"], horizontal=True, key=KP + "kto")
szukaj = f[0].text_input("Szukaj", placeholder="🔍 Szukaj: tytuł, model, miasto", label_visibility="collapsed")
dostawa = f[1].selectbox("Odbiór", ["Odbiór: wszystkie", "📦 lub 📍", "📦 Przesyłka OLX", f"📍 {C.pref_city()}"],
                         label_visibility="collapsed")
sort = f[2].selectbox("Sortuj", list(SORT), label_visibility="collapsed")
cena_od = f[3].number_input("Cena od", 0, 100000, value=None, step=50, placeholder="cena od", label_visibility="collapsed")
cena_do = f[4].number_input("Cena do", 0, 100000, value=None, step=50, placeholder="cena do", label_visibility="collapsed")
if SWIEZE:
    nowe = False
    tylko_zysk = f[5].toggle("Tylko z zarobkiem", key=KP + "zysk", help="Ukryj ogłoszenia bez wyceny i bez zarobku")
else:
    tylko_zysk = False
    nowe = f[5].checkbox("🆕 nowe", help="Tylko z ostatniej aktualizacji", key=KP + "nowe")

ODRZUCAJ = {"uszkodzony", "uszkodzony_opis", "podejrzana", "podrobka", "podrobka_wg_zdjec", "zuzyty", "kilka_sztuk",
            "slaba_karta", "stary_tani", "karta_koparkowa", "karta_laptopowa", "handlarz"}
fl = pool.fl.map(set)
m = pd.Series(True, index=pool.index)
if zestaw == "domyslny":
    m &= fl.map(lambda x: not (x & ODRZUCAJ))
    if SWIEZE:                                       # „RTX 4090 za 70 zł”: oszustwo/część – nie na górę listy
        m &= ~(pool.vs_market_pct <= -65).fillna(False)
elif zestaw == "ranking":
    rk = C.load_ranking(prof)
    m &= pool.id.isin(set(rk.id) if len(rk) else set())
elif zestaw == "serwis":
    m &= fl.map(lambda x: bool(x & {"uszkodzony", "uszkodzony_opis"}))
elif zestaw == "handlarz":
    m &= fl.map(lambda x: "handlarz" in x)
if szukaj:
    hay = pool.title.fillna("") + " " + pool.model.fillna("") + " " + pool.model_key.fillna("") + " " + pool.city.fillna("")
    m &= hay.str.contains(szukaj, case=False, regex=False)
if cena_od:
    m &= pool.price >= cena_od
if cena_do:
    m &= pool.price <= cena_do
if oceny:
    m &= pool.ocena.isin(oceny)
if dostawa == "📦 lub 📍":
    m &= pool.przesylka | pool.lokalnie
elif dostawa.startswith("📦"):
    m &= pool.przesylka
elif dostawa.startswith("📍"):
    m &= pool.lokalnie
if kto != "wszyscy":
    m &= pool.sprzedawca == ("👤 prywatny" if kto.startswith("👤") else "🏢 firma")
if nowe:
    m &= pool.nowa
if tylko_zysk:
    m &= pool.zysk.fillna(0) > 0
pool = pool.assign(podglad=pool.id.map(W.link_oferty))
by, asc = SORT[sort]
# priorytet (28.11): Warszawa i Przesyłka OLX zawsze na górze, „tylko odbiór” z innych miast niżej – w każdej grupie
# zostaje wybrane sortowanie
d = (pool[m].assign(_daleko=~(pool[m].przesylka | pool[m].lokalnie))
     .sort_values(["_daleko", *by], ascending=[True, *asc], na_position="last").drop(columns="_daleko"))
with head:
    if SWIEZE:
        C.header("Świeże ogłoszenia", f"{len(pool):,} ogłoszeń z {okno}".replace(",", " ")
                 + f" · {int((pool.zysk.fillna(0) > 0).sum()):,} z zarobkiem".replace(",", " ")
                 + (f" · w dziale {C.dzial(prof)}" if prof else "") + f" · {len(d):,} po filtrach".replace(",", " "))
    else:
        C.header(f"Nowe na rynku · ostatnie {NOWE_H} h" if NOWE_H else "Wszystkie oferty", f"{len(pool)} aktywnych {'w dziale ' + C.dzial(prof) if prof else 'we wszystkich działach'}"
                 f" · {len(d)} po filtrach")

# kolumny (28.11): lupa 🔍 = nasz podgląd; bez Agenta AI, 🆕, pewności, km, sprzedawcy i flag; cechy dysków tylko w Dyskach
cols = ["podglad", *(["wystawiono"] if NOWE_H else []), *(["dzial_short"] if prof is None else []), "title", "price",
        "zysk", "wartosc", "vs_market_pct", "ocena", "model_key"]
if prof == "dyski":
    cols += ["typ", "capacity_gb", "pln_per_tb", "health_pct"]
elif prof in ("ram", "karty_graficzne"):
    cols += ["capacity_gb"]
cols += ["city", "dost", "dni_olx", "url"]
if zestaw == "serwis":
    cols.insert(cols.index("title") + 1, "reason")
cols = C.kolumny(cols, ["podglad", "title", "price", "zysk", "dost"])          # telefon: najważniejsze
# 30 tys. wierszy to ~11 MB do przeglądarki przy każdej zmianie filtra – w tabeli czołówka wg sortowania, w Excelu wszystko
MAX_ROWS = 5000
CFG = {**C.COLS, "reason": "Dlaczego",
       "wystawiono": st.column_config.TextColumn("Wystawiono", width=90, help="Data wystawienia na OLX")}
MODEL_CFG = {"nazwa": st.column_config.TextColumn("Model", width=280),
             "ofert": st.column_config.NumberColumn("Ofert", format="%d", width=70),
             "od": st.column_config.NumberColumn("Najtaniej", format="%.0f zł", width=90),
             "mediana": st.column_config.NumberColumn("Mediana wystawionych", format="%.0f zł", width=150),
             "cena": st.column_config.NumberColumn("Cena sprzedaży (cennik)", format="%.0f zł", width=170),
             "zysk": st.column_config.NumberColumn("Najlepszy zysk", format="%+.0f zł", width=120)}


def model_of(k: str) -> str:
    """Model oferty do grupowania: pozycja cennika; komputery bez wariantu RAM (konfiguracja)."""
    p = k.split("|")
    return f"komputery|model|{p[2]}" if p[0] == "komputery" and len(p) > 3 and p[1] == "pelna" else k


@st.cache_data(ttl=120, show_spinner=False)
def ceny() -> dict:
    """Cena sprzedaży pozycji z 💰 Cennika (ostatnie zdjęcie)."""
    with C.connect() as c:
        try:
            return dict(c.execute("SELECT klucz, cena FROM cennik_dzienny WHERE dzien = "
                                  "(SELECT MAX(dzien) FROM cennik_dzienny) AND cena IS NOT NULL"))
        except Exception:      # noqa: BLE001
            return {}
widok = (st.segmented_control("Widok", ["📂 Grupami", "📋 Lista"], default="📂 Grupami",     # 28.11: też Świeże i telefon
                              key=KP + "widok",
                              label_visibility="collapsed") or "📂 Grupami") if prof else "📋 Lista"
if widok == "📂 Grupami" and len(d):
    # ten sam układ co 💰 Cennik: GRUPA (przełącznik) -> zwijane SEKCJE (seria / generacja…) -> oferty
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
    events, chosen_parts = [], []
    for grp in wybrane:
        if len(wybrane) > 1:
            st.html(f'<div class="sec" style="margin:14px 0 4px">{grp}</div>')
        sekcje = list(dict.fromkeys(kk[kk.grupa == grp].sekcja))
        for sek in sekcje:
            g = d[(d.grupa == grp) & (d.sekcja == sek)].head(2000)
            best = g.zysk.max()
            label = (f"**{sek or 'inne'}** · {len(g)} ofert · od {C.zl(g.price[g.price > 1].min())}"
                     + (f" · najlepszy zysk {C.zl_signed(best)}" if pd.notna(best) else ""))
            with st.expander(label, expanded=bool(szukaj) or len(sekcje) == 1):
                key = KP + "t_" + re.sub(r"\W", "_", f"{prof}_{grp}_{sek}")
                if MOB:                              # telefon: w serii lista ofert zamiast tabel
                    W.lista_telefon(g.assign(foto=g.foto if "foto" in g else None), key + "_mb", n=20)
                    chosen_parts.append(g.head(0))
                    continue
                # dodatkowy szczebel jak w Cenniku: modele serii (klik = tylko jego oferty niżej)
                mk = g.pozycja_klucz.map(model_of)
                mt = (g.assign(model=mk).groupby("model")
                      .agg(ofert=("id", "size"), od=("price", lambda x: x[x > 1].min()), mediana=("price", "median"),
                           zysk=("zysk", "max")).reset_index())
                mt["s"] = mt.model.map(lambda k: (1,) if k.endswith("|nierozpoznane") else (0, *katalog.describe(k)[2]))
                mt = mt.sort_values("s").reset_index(drop=True)
                mt["nazwa"] = mt.model.map(C.pos_name)
                mt["cena"] = mt.model.map(ceny())
                if len(mt) > 1:
                    evm = st.dataframe(mt[["nazwa", "ofert", "od", "mediana", "cena", "zysk"]], hide_index=True,
                                       width="stretch", height=C.table_height(len(mt), 8), row_height=C.ROW_H,
                                       on_select="rerun", selection_mode="single-row", key=key + "_m",
                                       column_config=MODEL_CFG)
                    mrows = evm.selection.rows if evm and evm.selection else []
                    if mrows:
                        wybrany = mt.model.iloc[mrows[0]]
                        g = g[mk == wybrany]
                        key += "_" + re.sub(r"\W", "_", wybrany)
                        st.caption(f"Oferty modelu **{C.pos_name(wybrany)}** ({len(g)}) · odznacz model, żeby "
                                   f"zobaczyć całą serię")
                    else:
                        st.caption("Kliknij model, żeby zobaczyć tylko jego oferty · niżej wszystkie oferty serii")
                ev = st.dataframe(C.styled(g[cols], wyroznij=bool(SWIEZE)), hide_index=True, width="stretch",
                                  height=C.table_height(len(g), 15), row_height=C.ROW_H, on_select="rerun",
                                  selection_mode="multi-row", column_config=CFG, key=key)
                prev = set(st.session_state.get(key + "_sel", []))
                part, r_g = C.selected(g, ev, key + "_sel")
                chosen_parts.append(part)
                if r_g is not None and set(part.id) - prev:          # ostatnio kliknięta oferta – do karty
                    st.session_state[KP + "cur"] = int(r_g.id)
    chosen = pd.concat(chosen_parts) if chosen_parts else d.head(0)
    cur = st.session_state.get(KP + "cur")
    r = chosen[chosen.id == cur].iloc[0] if cur in set(chosen.id) else (chosen.iloc[-1] if len(chosen) else None)
    shown = d
elif MOB:                                        # telefon: lista ofert zamiast szerokiej tabeli
    W.lista_telefon(d.assign(foto=d.foto if "foto" in d else None), KP + "mb")
    shown, chosen, r = d, d.head(0), None
else:
    shown = d.head(MAX_ROWS)
    sel = st.dataframe(C.styled(shown[cols], wyroznij=bool(SWIEZE)), hide_index=True, width="stretch",
                       height=C.table_height(len(shown), 30 if SWIEZE else 24),
                       row_height=C.ROW_H, on_select="rerun", selection_mode="multi-row", column_config=CFG,
                       key=KP + "tab")
    chosen, r = C.selected(shown, sel, KP + "sel")
pcs = prof in (None, "komputery")                         # kosztorys AI na żądanie – tylko komputery
a = st.columns([2.6, 1.6, 1.3, 1.1] if pcs else [3, 1.3, 1.3], vertical_alignment="center")
a[0].caption(f"{len(d)} ofert" + (f" · w tabeli pierwsze {MAX_ROWS} wg sortowania – zawęź filtry (Excel ma wszystkie)"
                                  if len(d) > MAX_ROWS else "") + f" · zaznaczone {len(chosen)} · karta ostatnio "
                                                                  f"zaznaczonej pod tabelą")
if pcs:
    with a[1]:
        C.kosztorys_button(chosen, KP + "kz")
with a[-2]:
    C.check_button(d.id, f"panel: {'Świeże' if SWIEZE else 'Nowe' if NOWE_H else 'Oferty'} – "
                         f"{C.dzial(prof) if prof else 'wszystkie'}", KP + "chk")
a[-1].download_button("⬇️ Excel", lambda: C.to_excel(d[[c for c in cols if c in C.EXCEL_NAMES]], C.EXCEL_NAMES),
                     file_name=f"{'swieze' if SWIEZE else 'nowe' if NOWE_H else 'oferty'}_{prof or 'wszystkie'}_{pd.Timestamp.now():%Y-%m-%d_%H%M}.xlsx",
                     mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", width="stretch",
                     help="Plik powstaje po kliknięciu (przy tysiącach ofert kilka sekund)")
if r is not None:
    if zestaw == "serwis":
        with C.connect() as c:
            t, desc = c.execute("SELECT title, description FROM offers WHERE id = ?", (int(r.id),)).fetchone()
        why = jakosc.damage_reason(t) or jakosc.damage_reason(desc)
        if why:
            st.warning(f"Dlaczego „do serwisu”: {why}")
    C.offer_detail(r, df)
