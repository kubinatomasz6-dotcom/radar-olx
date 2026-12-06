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
    W.powrot("szukaj")
    st.error("Nie znam takiego produktu. Wejdź w niego z 🔎 Szukaj albo z podglądu oferty 🔍.")
    st.stop()

nazwa = W.nazwa_produktu(m)
W.powrot("szukaj")                                   # Z-3.9: jeden link „wróć” wg ?z= (skąd przyszedł użytkownik)
C.header(f"📦 {nazwa}", f"{C.dzial(m['dzial'])} · profil produktu na podstawie naszej bazy")
oferty = m["konkurencja"]
if not oferty and not (m.get("sprzedaze_wszystkie") or m["sprzedaze"]):   # PR-01: pusty produkt – jeden komunikat
    st.info(f"Brak ofert i sprzedaży modelu **{nazwa}** w naszej bazie – nie da się go wycenić. Wróć, gdy pojawi "
            "się na OLX (cennik liczony codziennie).", icon=":material/info:")
    st.stop()
W.produkt_kafelki(m)
# zarobek tylko przy znanej cenie sprzedaży (PR-04); komputery – zarobek z wyceny części
z_zarobkiem = bool(m.get("cena_sprzedazy")) or m.get("dzial") == "komputery"
for a in oferty if not z_zarobkiem else []:
    a["zarobek"] = None

dobre = [a for a in oferty if (a.get("zarobek") or 0) >= 30]
if m.get("cena_sprzedazy"):
    st.info(f"**{nazwa}** sprzedaje się realnie za ok. **{W.zl(m['cena_sprzedazy'])}**"
            + (f", typowo w **{m['mediana_dni_do_sprzedazy']:.0f} dni**" if m.get("mediana_dni_do_sprzedazy") else "")
            + f". Teraz jest {m['ofert_teraz']} ofert"
            + (f", z czego **{len(dobre)}** daje zarobek ≥ 30 zł." if dobre else " – żadna nie jest wyraźnie tańsza."),
            icon="💡")

# ---------------- statystyki (28.11: cała szerokość – obok ofert panele liczb, niżej wykresy i sprzedaże) ----------------
import pandas as pd  # noqa: E402

sp = pd.Series(m.get("ceny_sprzedazy") or [], dtype=float)
of = pd.Series([a["cena"] for a in oferty], dtype=float)
sw = pd.DataFrame(m.get("sprzedaze_wszystkie") or m["sprzedaze"])
if len(sw):
    sw["kiedy"] = pd.to_datetime(sw.kiedy, utc=True, errors="coerce")
teraz = pd.Timestamp.now(tz="UTC")


def _q(s: pd.Series, q: float):
    return W.zl(s.quantile(q)) if len(s) else "—"


def _proc(n: int, z: int) -> str:
    return f"{n / z * 100:.0f}%" if z else "—"


def _panel(tytul: str, wiersze: list) -> str:
    return (f'<div class="pp-p"><div class="t">{tytul}</div>'
            + "".join(f'<div class="r"><span>{a}</span><b>{b}</b></div>' for a, b in wiersze) + "</div>")


st.html("""<style>
.pp-p{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:12px 16px;margin-bottom:12px}
.pp-p .t{font-family:var(--head);font-weight:700;font-size:15px;margin-bottom:6px}
.pp-p .r{display:flex;justify-content:space-between;gap:12px;padding:5px 0;border-top:1px solid var(--line);font-size:13px}
.pp-p .r:first-of-type{border-top:0}.pp-p .r span{color:var(--muted)}
.pp-p .r b{font-variant-numeric:tabular-nums;font-weight:600;text-align:right}
</style>""")
lewa, prawa = st.columns([1.7, 1], gap="large")
with lewa:
    st.markdown(f"**Oferty teraz ({len(oferty)})** · od najtańszej · 🔍 = nasz podgląd z analizą")
    W.tabela_ofert(oferty, z_zarobkiem=z_zarobkiem, z="produkt", zk=klucz)
with prawa:
    zar = [a.get("zarobek") for a in oferty if a.get("zarobek") is not None]
    przes = sum(1 for a in oferty if a.get("przesylka"))
    waw = sum(1 for a in oferty if (a.get("miasto") or "").strip().lower() == C.pref_city().lower())
    st.html(_panel("Ceny sprzedaży", [
        ("Najtaniej sprzedane", _q(sp, 0)), ("Tańsza ćwiartka do", _q(sp, .25)), ("Mediana (realna cena)", _q(sp, .5)),
        ("Droższa ćwiartka od", _q(sp, .75)), ("Najdrożej sprzedane", _q(sp, 1)),
        ("Sprzedaży w bazie", f"{len(sp)}")]))
    st.html(_panel("Ceny wystawionych teraz", [
        ("Najtańsza", _q(of, 0)), ("Mediana", _q(of, .5)), ("Najdroższa", _q(of, 1)),
        ("Z przesyłką (OLX / Vinted)", f"{przes} ({_proc(przes, len(oferty))})"), (f"W mieście {C.pref_city()}", str(waw)),
        ("Z zarobkiem ≥ 30 zł", f"{len(dobre)}" + (f" · najlepszy {C.zl_signed(max(zar))}" if zar and max(zar) > 0 else ""))]))
    if len(sw):
        po_obn = int((sw.obnizki.fillna(0) > 0).sum())
        t7 = int((sw.kiedy >= teraz - pd.Timedelta(days=7)).sum())
        t30 = int((sw.kiedy >= teraz - pd.Timedelta(days=30)).sum())
        uzyw = int(sw.stan.fillna("").str.lower().str.contains("używ").sum())
        dni = sw.dni_na_olx.dropna()
        st.html(_panel("Jak się sprzedaje", [
            ("Wisi na OLX do sprzedaży (mediana)", f"{dni.median():.0f} dni" if len(dni) else "—"),
            ("Najszybsza ćwiartka sprzedaży", f"do {dni.quantile(.25):.0f} dni" if len(dni) else "—"),
            ("Sprzedanych po obniżce ceny", _proc(po_obn, len(sw))),
            ("Sprzedaży w ostatnie 7 dni", str(t7)), ("Sprzedaży w ostatnie 30 dni", f"{t30} (~{t30 / 4.3:.0f} / tydz.)"),
            ("Używane / nowe", f"{_proc(uzyw, len(sw))} / {_proc(len(sw) - uzyw, len(sw))}")]))

w1, w2 = st.columns(2, gap="large")
with w1:
    st.markdown("**Ceny na rynku** · niebieskie – sprzedane (nasza baza), pomarańczowe – wystawione teraz")
    W.wykres_rynku(m)
with w2:
    st.markdown("**Cena w czasie** · realna cena sprzedaży i mediana ofert")
    W.wykres_trendu(m)

s1, s2 = st.columns([1.7, 1], gap="large")
with s1:
    st.markdown(f"**Ostatnie sprzedaże ({len(m['sprzedaze'])} z {len(sw)})**")
    W.tabela_sprzedazy(m)
with s2:
    st.markdown("**Sprzedaże tygodniowo**")
    if len(sw) and sw.kiedy.notna().any():
        import altair as alt
        tyg = (sw.dropna(subset=["kiedy"]).assign(tydz=lambda x: x.kiedy.dt.tz_convert("Europe/Warsaw").dt.to_period("W")
                                                  .dt.start_time).groupby("tydz").size().reset_index(name="n"))
        st.altair_chart(alt.Chart(tyg).mark_bar(size=18, cornerRadiusTopLeft=4, cornerRadiusTopRight=4,
                                                color=C.viz()["s1"])
                        .encode(x=alt.X("tydz:T", title=None, axis=alt.Axis(format="%d.%m", labelAngle=0)),
                                y=alt.Y("n:Q", title=None, axis=alt.Axis(tickCount=4, format="d")),
                                tooltip=[alt.Tooltip("tydz:T", title="Tydzień od", format="%d.%m"),
                                         alt.Tooltip("n:Q", title="Sprzedanych")])
                        .properties(height=220), width="stretch")
        st.caption("Uwaga: przerwy w skanach (np. 21–26.11) przesuwają sprzedaże na tydzień, w którym je wykryto.")
    else:
        st.caption("Brak sprzedaży z datą.")
