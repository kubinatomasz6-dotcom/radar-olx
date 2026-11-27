"""🔎 Szukaj – wszystkie aktywne oferty z filtrami KAŻDEGO podzespołu (cechy: src/filtry.py).

Kafelek działu -> filtry właściwe dla niego (karty: układ/seria/model/VRAM, procesory: gniazdo/generacja, RAM: DDR/
kości/MHz/ECC, dyski: typ/pojemność/kondycja, komputery: CPU/GPU/RAM/dyski/opłaca się rozebrać) + wspólne (cena,
zarobek, dostawa, stan, świeżość). Filtry zapisują się w adresie strony – link można wysłać komuś z zespołu.
Klik w wiersz = karta oferty z wyceną, zdjęciami i podobnymi.
"""
import pandas as pd
import streamlit as st

from panel import common as C
from panel import widok as W
from src import agent_czat, filtry, okazje

C.setup()
C.header("Szukaj", "Wybierz dział i zawęź – zobaczysz oferty i to, za ile takie rzeczy naprawdę się sprzedają")
QP = st.query_params


@st.cache_data(ttl=120, show_spinner="Wczytuję oferty…")
def _dane() -> pd.DataFrame:
    df = C.load_offers()
    a = df[df.active == 1]
    with C.connect() as c:
        d = filtry.atrybuty(c, a)
    sold = d.profile == "komputery"
    ostr = d.wartosc * (1 - okazje.RABAT_SPRZEDAZY) * (1 - okazje.PROWIZJA) - d.total_cost.fillna(d.price)
    d["zarobek"] = ostr.where(~sold, d.zysk).round()
    d["wystawiono"] = pd.to_datetime(d.created_at, utc=True, errors="coerce", format="ISO8601")
    return d


@st.cache_data(ttl=300, show_spinner=False)
def _cena_pozycji(klucz: str) -> dict | None:
    with C.connect() as c:
        r = c.execute("""SELECT nazwa, cena, zrodlo, n_sprzedazy, n_ofert, med_ofert FROM cennik_dzienny
                         WHERE klucz = ? ORDER BY dzien DESC LIMIT 1""", (klucz,)).fetchone()
    return dict(zip(("nazwa", "cena", "zrodlo", "n_sprzedazy", "n_ofert", "med_ofert"), r)) if r else None


def _qp_list(name: str, options: list) -> list:
    raw = QP.get(name)
    if not raw:
        return []
    want = set(str(raw).split("|"))
    return [o for o in options if str(o) in want]


def _fmt(col):
    def f(v):
        if col == "f_typ_dysku":
            return C.TYPE_LABELS.get(v, v)
        if col in ("f_vram", "f_pojemnosc") and isinstance(v, (int, float)):
            return f"{v / 1000:g} TB" if col == "f_pojemnosc" and v >= 1000 else f"{v:g} GB"
        return str(v)
    return f


d = _dane()
dzialy = list(C.PROFILE_UI)
if "sz_dzial" not in st.session_state and QP.get("dzial") in dzialy:
    st.session_state.sz_dzial = QP.get("dzial")
cnt = d.profile.value_counts()
prof = st.segmented_control("Dział", dzialy, key="sz_dzial", default=dzialy[1] if len(dzialy) > 1 else dzialy[0],
                            format_func=lambda p: f"{C.dzial(p)} {cnt.get(p, 0):,}".replace(",", " "),
                            label_visibility="collapsed") or dzialy[0]
v = d[d.profile == prof]
qp_out = {"dzial": prof}

# ---------------- filtry podzespołu ----------------
wybory = {}
spec = filtry.FILTRY.get(prof, [])
cols = st.columns(3)
for i, (col, lab, rodzaj) in enumerate(spec):
    w = cols[i % 3]
    key = f"sz_{prof}_{col}"
    if rodzaj == "lista":
        opts = sorted(v[col].dropna().unique().tolist(), key=lambda x: (str(type(x)), x))
        if col == "model_key":                                   # modele: najczęstsze na górze
            opts = v[col].value_counts().index.tolist()
        if key not in st.session_state:
            st.session_state[key] = _qp_list(col, opts)
        wybory[col] = w.multiselect(lab, opts, key=key, format_func=_fmt(col), placeholder="wszystkie")
        if wybory[col]:
            qp_out[col] = "|".join(str(x) for x in wybory[col])
    elif rodzaj == "od":
        s = v[col].dropna()
        if s.empty:
            continue
        hi = int(s.quantile(.98)) if col != "f_kondycja" else 100
        wybory[col] = w.number_input(lab, min_value=0, max_value=max(hi, 1), value=int(QP.get(col, 0) or 0),
                                     step=max(1, hi // 20), key=key)
        if wybory[col]:
            qp_out[col] = str(wybory[col])
    else:
        wybory[col] = w.toggle(lab, value=QP.get(col) == "1", key=key)
        if wybory[col]:
            qp_out[col] = "1"
niezn = st.toggle("Pokaż też oferty, w których bot nie rozpoznał wybranej cechy", key=f"sz_{prof}_niezn",
                  help="Np. karta bez podanego VRAM w tytule. Wyłączone = tylko pewne dopasowania.")
v = filtry.zastosuj(v, prof, wybory, niezn)

# ---------------- filtry wspólne ----------------
with st.container(border=True):
    g = st.columns([2, 1.3, 1.3, 1.6, 1.4], vertical_alignment="bottom")
    q = g[0].text_input("Szukaj w tytule", value=QP.get("q", ""), key=f"sz_{prof}_q", placeholder="np. gaming, OC, Dell…")
    cena_do = g[1].number_input("Cena do [zł]", min_value=0, value=int(QP.get("cena_do", 0) or 0), step=50,
                                key=f"sz_{prof}_cena_do", help="0 = bez limitu")
    zar = g[2].number_input("Zarobek od [zł]", value=int(QP.get("zarobek", 0) or 0), step=20, key=f"sz_{prof}_zar",
                            help=W.SLOWNICZEK["Zarobek"] + " 0 = pokaż wszystko.")
    dost = g[3].segmented_control("Dostawa", ["wszystko", "📦 Przesyłka OLX", "📍 moje miasto"], default="wszystko",
                                  key=f"sz_{prof}_dost") or "wszystko"
    swiez = g[4].segmented_control("Wystawione", ["kiedykolwiek", "24 h", "7 dni"], default="kiedykolwiek",
                                   key=f"sz_{prof}_swiez") or "kiedykolwiek"
    h = st.columns([1, 1, 2])
    stan = h[0].multiselect("Stan", sorted(v.stan.dropna().unique()), key=f"sz_{prof}_stan", placeholder="każdy")
    ukryj = h[1].toggle("Ukryj wątpliwe", value=True, key=f"sz_{prof}_ukryj",
                        help="Uszkodzone, z koparki, podróbki, kilka sztuk, handlarze, podejrzanie tanie.")
    sort = h[2].segmented_control("Sortuj", ["największy zarobek", "najtańsze", "najnowsze"],
                                  default="największy zarobek", key=f"sz_{prof}_sort") or "największy zarobek"
if q.strip():
    v = v[v.title.fillna("").str.lower().str.contains(q.strip().lower(), regex=False)]
    qp_out["q"] = q.strip()
if cena_do:
    v = v[v.price <= cena_do]
    qp_out["cena_do"] = str(cena_do)
if zar:
    v = v[v.zarobek >= zar]
    qp_out["zarobek"] = str(zar)
if dost.startswith("📦"):
    v = v[v.przesylka]
elif dost.startswith("📍"):
    v = v[v.lokalnie]
if swiez != "kiedykolwiek":
    v = v[v.wystawiono >= pd.Timestamp.now(tz="UTC") - pd.Timedelta(hours=24 if swiez == "24 h" else 168)]
if stan:
    v = v[v.stan.isin(stan)]
if ukryj:
    v = v[v.fl.map(lambda x: not (set(x) & agent_czat.WATPLIWE))
          & ~(v.vs_market_pct < agent_czat.PODEJRZANIE_TANIO).fillna(False)]
QP.from_dict(qp_out)

# ---------------- wynik ----------------
by, asc = {"największy zarobek": ("zarobek", False), "najtańsze": ("price", True),
           "najnowsze": ("wystawiono", False)}[sort]
v = v.sort_values(by, ascending=asc, na_position="last")
klucze = v.pozycja_klucz.dropna().unique()
top = st.columns([2, 3], vertical_alignment="center")
top[0].markdown(f"### {len(v):,} ofert".replace(",", " "))
if len(klucze) == 1 and not str(klucze[0]).endswith("nierozpoznane"):
    cp = _cena_pozycji(klucze[0])
    if cp and cp["cena"]:
        top[1].info(f"**{cp['nazwa']}** sprzedaje się realnie za **{W.zl(cp['cena'])}** · "
                    f"{cp['n_sprzedazy'] or 0:.0f} sprzedaży w 60 dni · {cp['n_ofert'] or 0} ofert teraz", icon="💰")
        top[1].link_button(f"📦 Profil produktu: {cp['nazwa']}", W.link_produktu(klucze[0]), width="stretch")
elif len(v):
    top[1].caption("Wybierz jeden model w filtrach, żeby zobaczyć, za ile realnie się sprzedaje.")
t = v.head(400)
view = pd.DataFrame({"🔍": t.id.map(W.link_oferty), "foto": t.foto.map(lambda u: C.photo_url(u, "200x150")),
                     "Oferta": t.title, "Cena": t.price,
                     "Sprzedamy za": t.wartosc, "Zarobek": t.zarobek, "Dostawa": t.dost,
                     "Na OLX (dni)": t.dni_olx, "OLX": t.url})
ev = st.dataframe(view, hide_index=True, width="stretch", height=C.table_height(len(view), 16, 46), row_height=46,
                  on_select="rerun", selection_mode="single-row", key=f"sz_tab_{prof}",
                  column_config={"🔍": st.column_config.LinkColumn("🔍", display_text="🔍", width=40,
                                                                   help="Nasz podgląd: analiza i porównanie z bazą"),
                                 "foto": st.column_config.ImageColumn("", width=60),
                                 "Oferta": st.column_config.TextColumn(width="large"),
                                 "Cena": st.column_config.NumberColumn(format="%.0f zł"),
                                 "Sprzedamy za": st.column_config.NumberColumn(format="%.0f zł",
                                                                               help=W.SLOWNICZEK["Za ile sprzedamy"]),
                                 "Zarobek": st.column_config.NumberColumn(format="%.0f zł", help=W.SLOWNICZEK["Zarobek"]),
                                 "Na OLX (dni)": st.column_config.NumberColumn(format="%.0f"),
                                 "OLX": st.column_config.LinkColumn(display_text="↗", width=40)})
if len(v) > 400:
    st.caption(f"Pokazano 400 z {len(v)} – zawęź filtry.")
rows = ev.selection.rows
if rows:
    st.divider()
    C.offer_detail(t.iloc[rows[0]], C.load_offers())
else:
    st.caption("Kliknij wiersz, żeby zobaczyć szczegóły: jak bot wycenił, zdjęcia, opis, podobne oferty.")
