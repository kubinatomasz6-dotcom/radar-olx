"""🔎 Szukaj (28.11, projekt Claude Design „Szukaj – wyszukiwarka”, poprawiony na naszych danych).

Jedno duże pole szuka po NASZYCH 6 działach (C.PROFILE_UI: karty, procesory, RAM, dyski, komputery, płyty główne) – w tytule
i rozpoznanym modelu, odporne na spacje („rtx3060” = „RTX 3060”). Po Enter:
  - modele z cennika (pozycje z największą liczbą trafień, z realną ceną) – klik zawęża do modelu,
  - działy z liczbą trafień, szybkie filtry (Przesyłka OLX, moje miasto, 24 h, zarobek od 50 zł, ukryj wątpliwe –
    ten sam zbiór co w Ofertach: C.ukryte; moje miasto i Przesyłka najpierw – domyślnie włączone),
  - popover „Filtry: <dział>” z cechami TEGO działu (src/filtry.FILTRY – karty: układ/seria/model/VRAM/producent,
    procesory: marka/generacja/gniazdo/model/box, RAM: typ/format/pojemność/kości/MHz/ECC, dyski: typ/pojemność/
    marka/kondycja, komputery: CPU/GPU/RAM/typ RAM/dyski/opłaca się rozebrać, płyty: gniazdo/chipset/format/DDR/
    producent/seria/rodzaj/Wi-Fi) + cena do, stan,
  - kafelki pasujących produktów (realna cena z cennika, ile ofert, najtaniej) -> profil produktu,
  - tabela jak na 🔥 Świeżych (wiersze TOP wyróżnione kolorem). Klik w wiersz = karta oferty.
Zapytanie i dział w adresie strony – link można wysłać komuś z zespołu.
"""
import html
import re

import pandas as pd
import streamlit as st

from panel import common as C
from panel import widok as W
from src import filtry

C.setup()
C.header("Szukaj", "Wpisz model albo słowo – szukam we wszystkich działach")
QP = st.query_params
st.html("""<style>
.st-key-sz_q [data-baseweb="input"]{border-width:2px !important;border-color:var(--acc) !important;
  box-shadow:0 0 0 4px var(--acc-soft) !important;border-radius:14px !important}
.st-key-sz_q input{font-size:18px !important;min-height:54px;font-weight:500}
.sz-prod{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:12px;margin:2px 0 4px}
.sz-prod a{display:flex;flex-direction:column;gap:6px;text-decoration:none !important;color:inherit !important;
  background:var(--card);border:1px solid var(--line);border-radius:16px;padding:12px 14px}
.sz-prod a:hover{border-color:var(--acc)}
.sz-prod .n{font-weight:700;font-size:14.5px}
.sz-prod .c{font-family:var(--head);font-weight:700;font-size:21px;letter-spacing:-.01em}
.sz-prod .c small{font-family:var(--body);font-weight:400;font-size:12px;color:var(--muted);margin-left:6px}
.sz-prod .m{font-family:var(--body);font-size:12px;color:var(--muted)}
</style>""")


def _norm(s: str) -> str:
    return re.sub(r"[^0-9a-ząćęłńóśźż]+", " ", str(s or "").lower()).strip()


@st.cache_resource(ttl=600, max_entries=1, show_spinner="Wczytuję oferty…")      # wspólne, bez kopii – nie zmieniać w miejscu
def _dane() -> pd.DataFrame:
    df = C.load_offers()
    a = df[(df.active == 1) & df.profile.isin(list(C.PROFILE_UI))]          # tylko nasze działy
    with C.connect() as c:
        d = filtry.atrybuty(c, a)
    d["zarobek"] = d.zysk                       # ten sam „Zarobek” co w Świeżych i Ofertach (C._build_offers, D-1)
    d["wystawiono"] = pd.to_datetime(d.created_at, utc=True, errors="coerce", format="ISO8601")
    nazwy = {k: C.pos_name(k) for k in d.pozycja_klucz.dropna().unique()}
    hay = (d.title.fillna("") + " " + d.pozycja_klucz.map(nazwy).fillna("") + " " + d.model_key.fillna("")).map(_norm)
    d["_hay"] = hay
    d["_hay2"] = hay.str.replace(" ", "", regex=False)
    return C.wspolne_napisy(d)                   # pamięć: powtarzające się napisy jako jeden obiekt


@st.cache_data(ttl=300, show_spinner=False)
def _ceny() -> dict:
    """Pozycja cennika -> (nazwa, cena, sprzedanych w 60 dni) z ostatniego dnia."""
    with C.connect() as c:
        try:
            return {k: (n, cena, ns) for k, n, cena, ns in c.execute(
                """SELECT klucz, nazwa, cena, n_sprzedazy FROM cennik_dzienny
                   WHERE dzien = (SELECT MAX(dzien) FROM cennik_dzienny)""")}
        except Exception:      # noqa: BLE001
            return {}


def _fmt(col):
    def f(v):
        if col == "f_typ_dysku":
            return C.TYPE_LABELS.get(v, v)
        if col in ("f_vram", "f_pojemnosc") and isinstance(v, (int, float)):
            return f"{v / 1000:g} TB" if col == "f_pojemnosc" and v >= 1000 else f"{v:g} GB"
        return str(v)
    return f


def _rozpoznana(k) -> bool:
    return isinstance(k, str) and not k.endswith("nierozpoznane")


d = _dane()
ceny = _ceny()

# ---------------- pole wyszukiwania ----------------
if "sz_q" not in st.session_state:
    st.session_state.sz_q = QP.get("q", "")
q = st.text_input("Szukaj", key="sz_q", label_visibility="collapsed",
                  placeholder="Model albo słowo: RTX 3060, 5800X3D, DDR5 32GB, Dell Optiplex…  (Enter)")
tokens = _norm(q).split()
with st.container(horizontal=True, key="hx_bar0", vertical_alignment="center"):       # Etap 3: OLX / Vinted / Mix
    st.html('<span class="hx-l">Źródło</span>', width="content")
    zrodlo = C.zrodlo_bar("sz_zrodlo")
v = C.filtr_zrodla(d, zrodlo)
if tokens:
    m = pd.Series(True, index=v.index)
    for t in tokens:
        m &= v._hay.str.contains(t, regex=False) | v._hay2.str.contains(t, regex=False)
    v = v[m]

# modele z cennika (po Enter): pozycje z największą liczbą trafień – klik zawęża do modelu
if tokens and len(v):
    top_k = v[v.pozycja_klucz.map(_rozpoznana).astype(bool)].pozycja_klucz.value_counts().head(6)
    if len(top_k) > 1:
        def _lab(k):
            c = ceny.get(k)
            return f"{C.pos_name(k)} · " + (f"{W.zl(c[1])} · " if c and c[1] else "") + f"{top_k[k]} ofert"
        model = st.pills("Modele z cennika", list(top_k.index), key="sz_model_" + "_".join(tokens)[:60],
                         format_func=_lab)
        if model:
            v = v[v.pozycja_klucz == model]

# ---------------- działy z liczbą trafień + szybkie filtry + sortowanie ----------------
cnt = v.profile.value_counts()
dzialy = ["wszystkie"] + [p for p in C.PROFILE_UI if cnt.get(p, 0)]
if "sz_dzial" not in st.session_state:
    st.session_state.sz_dzial = QP.get("dzial") if QP.get("dzial") in C.PROFILE_UI else "wszystkie"
if st.session_state.sz_dzial not in dzialy:
    st.session_state.sz_dzial = "wszystkie"
MIASTO = f"📍 {C.pref_city()}"
NAJPIERW = f"{C.pref_city()} i przesyłka najpierw"
PRZESYLKA = "Tylko przesyłka"                    # Przesyłka OLX albo Vinted
SZYBKIE = [PRZESYLKA, MIASTO, "Ostatnie 24 h", "Zarobek od 50 zł", "Ukryj wątpliwe", NAJPIERW]
if "sz_szybkie" in st.session_state:             # etykiety z poprzedniej wersji strony („Przesyłka OLX”) – wypadają
    st.session_state.sz_szybkie = [x for x in (st.session_state.sz_szybkie or []) if x in SZYBKIE]
# Z-3.8 (SZ-02, SZ-05): działy w osobnym wierszu (nic nie ucina), szybkie filtry i sortowanie w drugim
prof = st.pills("Dział", dzialy, key="sz_dzial", label_visibility="collapsed",
                   format_func=lambda p: (f"Wszystkie {C.liczba(len(v))}" if p == "wszystkie"
                                          else f"{C.dzial(p)} {C.liczba(cnt.get(p, 0))}")) or "wszystkie"
r1 = st.columns([5, 1.4], vertical_alignment="center")
szybkie = r1[0].pills("Szybkie filtry", SZYBKIE, selection_mode="multi", default=["Ukryj wątpliwe", NAJPIERW],
                      key="sz_szybkie", label_visibility="collapsed")
# sortowanie po 1–2 cechach z kierunkiem (C.sortowanie); „Data wystawienia” = chronologicznie
CECHY = {"Zarobek": "zarobek", "Data wystawienia": "wystawiono", "Cena": "price", "Sprzedamy za": "wartosc",
         "Vs rynek": "vs_market_pct", "Dni wystawione": "dni_olx"}
by, asc = C.sortowanie(CECHY, "sz_sort", gdzie=r1[1], domyslna="Zarobek")
if prof != "wszystkie":
    v = v[v.profile == prof]

# ---------------- filtry działu (popover z cechami tego działu) ----------------
if prof != "wszystkie":
    spec = filtry.FILTRY.get(prof, [])
    aktywne = sum(1 for col, _, _ in spec if st.session_state.get(f"sz_{prof}_{col}"))
    aktywne += bool(st.session_state.get(f"sz_{prof}_cena_do")) + bool(st.session_state.get(f"sz_{prof}_stan"))
    # 28.11: filtry działu zawsze widoczne (bez menu do rozwijania), na telefonie po dwa w rzędzie
    with st.container(border=True, key="sz_flt"):
        st.markdown(f"**Filtry: {C.dzial(prof)}**" + (f" · aktywne: {aktywne}" if aktywne else "")
                    + " · wartości z ofert pasujących do wyszukiwania")
        wybory = {}
        cols = st.columns(2 if C.telefon() else 3)
        for i, (col, lab, rodzaj) in enumerate(spec):
            w, key = cols[i % len(cols)], f"sz_{prof}_{col}"
            if rodzaj == "lista":
                cn = v[col].value_counts()
                opts = (cn.index.tolist() if col == "model_key"
                        else sorted(v[col].dropna().unique().tolist(), key=lambda x: (str(type(x)), x)))
                for x in st.session_state.get(key) or []:              # wybrane zostają, nawet gdy wypadły z trafień
                    if x not in opts:
                        opts.append(x)
                wybory[col] = w.multiselect(lab, opts, key=key, placeholder="wszystkie",
                                            format_func=lambda x, f=_fmt(col), cn=cn: f"{f(x)} · {cn.get(x, 0)}")
            elif rodzaj == "od":
                s = v[col].dropna()
                if s.empty:
                    continue
                hi = int(s.quantile(.98)) if col != "f_kondycja" else 100
                wybory[col] = w.number_input(lab, min_value=0, max_value=max(hi, 1), value=None, step=max(1, hi // 20),
                                             key=key, placeholder="bez limitu")
            else:
                wybory[col] = w.toggle(lab, key=key)
        g = st.columns(3)
        if C.telefon():
            st.html("<style>.st-key-sz_flt [data-testid='stHorizontalBlock']{flex-wrap:nowrap !important;gap:8px !important}"
                    ".st-key-sz_flt [data-testid='stColumn']{min-width:0 !important;width:auto !important;"
                    "flex:1 1 0 !important}</style>")
        cena_do = g[0].number_input("Cena do [zł]", min_value=0, value=None, step=50, key=f"sz_{prof}_cena_do",
                                    placeholder="bez limitu")
        stan = g[1].multiselect("Stan", sorted(v.stan.dropna().unique()), key=f"sz_{prof}_stan", placeholder="każdy")
        niezn = g[2].toggle("Też nierozpoznane", key=f"sz_{prof}_niezn",
                            help="Np. karta bez podanego VRAM w tytule. Wyłączone = tylko pewne dopasowania.")
    v = filtry.zastosuj(v, prof, {k: x for k, x in wybory.items() if x}, niezn)
    if cena_do:
        v = v[v.price <= cena_do]
    if stan:
        v = v[v.stan.isin(stan)]

if PRZESYLKA in szybkie:
    v = v[v.przesylka]
if MIASTO in szybkie:
    v = v[v.lokalnie]
if "Ostatnie 24 h" in szybkie:
    v = v[v.wystawiono >= pd.Timestamp.now(tz="UTC") - pd.Timedelta(hours=24)]
if "Zarobek od 50 zł" in szybkie:
    v = v[v.zarobek >= 50]
ukr = v.iloc[0:0]
if "Ukryj wątpliwe" in szybkie:                 # ten sam zbiór co w Świeżych i Ofertach (D-3, jakosc.UKRYTE_W_PANELU)
    h = C.ukryte(v)
    ukr, v = v[h], v[~h]
QP.from_dict({k: x for k, x in {"q": q.strip(), "dzial": prof if prof != "wszystkie" else ""}.items() if x})

# ---------------- pasujące produkty (z cennika) ----------------
if tokens and len(v):
    poz = (v[v.pozycja_klucz.map(_rozpoznana).astype(bool)].groupby("pozycja_klucz")
           .agg(n=("id", "size"), od=("price", lambda x: x[x > 1].min())).sort_values("n", ascending=False).head(4))
    poz = poz[poz.index.map(lambda k: bool(ceny.get(k) and ceny[k][1]))]
    if len(poz):
        kafle = []
        for k, r in poz.iterrows():
            _, cena, ns = ceny[k]
            sprz = f" · {ns:.0f} sprzedanych/60 dni" if ns else ""
            kafle.append(f'<a href="{W.link_produktu(k, "szukaj")}" {W.cel()}><span class="n">'
                         f'{html.escape(C.pos_name(k))}</span><span class="c">{W.zl(cena)}<small>realna cena sprzedaży'
                         f'</small></span><span class="m">{int(r.n)} {"oferta" if int(r.n) == 1 else "oferty" if int(r.n) % 10 in (2, 3, 4) and int(r.n) % 100 not in (12, 13, 14) else "ofert"} · najtaniej {W.zl(r.od)}{sprz}</span></a>')
        st.markdown('<div class="sec" style="margin-top:6px">Pasujące produkty</div><div class="sz-prod">'
                    + "".join(kafle) + "</div>", unsafe_allow_html=True)

# ---------------- wyniki ----------------
najpierw = NAJPIERW in szybkie                # priorytet: moje miasto i przesyłka (OLX/Vinted) na górze (D-7, domyślnie tak)
v = (v.assign(_daleko=~(v.przesylka | v.lokalnie))
     .sort_values((["_daleko"] if najpierw else []) + by, ascending=([True] if najpierw else []) + asc,
                  na_position="last").drop(columns="_daleko"))
n_przed = len(v)
# ta sama oferta wystawiona kilka razy -> jedna; flagi wszystkich kopii (też ukrytych) – najgorsza wygrywa (Z-4.5)
v = C.bez_duplikatow(v, pula=ukr, ukryj="Ukryj wątpliwe" in szybkie)
opis = (f" dla „{q.strip()}”" if q.strip() else "") + (f" · {C.dzial(prof)}" if prof != "wszystkie" else "")
st.markdown(f"### {C.liczba(len(v))} ofert{opis}")
opis_ukrytych = C.ukryte_opis(ukr, n_przed - len(v))
if opis_ukrytych:
    st.caption(opis_ukrytych + (" · wyłącz „Ukryj wątpliwe”, żeby je zobaczyć" if len(ukr) else ""))
if not len(v):
    st.info("Nic nie pasuje. Usuń część słów albo filtrów (np. „Ukryj wątpliwe”, „Tylko przesyłka”).")
    st.stop()
t = v.head(500)
view = pd.DataFrame({"podglad": W.linki_ofert(t.id, "szukaj"),
                     "foto": t.foto.map(lambda u: C.photo_url(u, "200x150")),
                     "wystawiono": t.wystawiono.dt.tz_convert("Europe/Warsaw").dt.tz_localize(None),   # data – sortowanie
                     **({"zr": C.znak_zrodla(t)} if zrodlo == "Mix" else {}),
                     "title": t.title, "dup": t.dup if "dup" in t else "", "price": t.price, "wartosc": t.wartosc, "zysk": t.zarobek,
                     "werdykt_ui": t.werdykt_ui, "dni_olx": t.dni_olx, "city": t.city, "dost": C.dost_ikona(t),
                     "url": t.url}, index=t.index)
if C.telefon():                                  # telefon: lista zamiast tabeli
    W.lista_telefon(t.assign(zysk=t.zarobek), "sz_mb", z="szukaj")
    st.stop()
ev = C.tabela(view, wyroznij=True, height=C.table_height(len(view), 18, 46), row_height=46, on_select="rerun",
              selection_mode="single-row", key=f"sz_tab_{prof}",
              cfg={"podglad": st.column_config.LinkColumn("🔍", display_text="🔍", width=40,
                                                          help="Nasz podgląd: analiza i porównanie z bazą"),
                   "foto": st.column_config.ImageColumn("", width=60),
                   "wystawiono": C.COLS["wystawiono"],
                   "title": st.column_config.TextColumn("Oferta", width="large"),
                   "dup": C.COLS["dup"],
                   "price": st.column_config.NumberColumn("Cena", format="%.0f zł"),
                   "wartosc": st.column_config.NumberColumn("Sprzedamy za", format="%.0f zł",
                                                            help=W.SLOWNICZEK["Za ile sprzedamy"]),
                   "zysk": st.column_config.NumberColumn("Zarobek", format="%+.0f zł", help=W.SLOWNICZEK["Zarobek"]),
                   "werdykt_ui": C.COLS["werdykt_ui"],
                   "dni_olx": C.COLS["dni_olx"],
                   "city": st.column_config.TextColumn("Miasto", width=130),
                   "dost": C.COLS["dost_ik"],                         # SZ-05: tylko ikona, miasto obok
                   "zr": C.COLS["zr"], "url": C.COLS["url"]})
if len(v) > 500:
    st.caption(f"Pokazano 500 z {len(v)} – zawęź wyszukiwanie albo filtry.")
rows = ev.selection.rows
if rows:
    st.divider()
    C.offer_detail(t.iloc[rows[0]], C.load_offers())
else:
    st.caption("Kliknij wiersz, żeby zobaczyć szczegóły: jak bot wycenił, zdjęcia, opis, podobne oferty.")
