"""Wspólne elementy nowych stron (🏠 Dziś, 🔎 Szukaj): karta oferty prostym językiem, pasek świeżości danych, słowniczek.

Zasady: bez żargonu („za ile sprzedamy” zamiast „wartość”, „zarobek” zamiast „zysk ostrożny”), najważniejsze liczby duże,
reszta pod ❓. Karta = zdjęcie, cena, za ile sprzedamy, zarobek, jak szybko schodzi, dostawa, ostrzeżenia, przycisk OLX.
"""
import html

import pandas as pd
import streamlit as st

from panel import common as C

SLOWNICZEK = {
    "Za ile sprzedamy": "Mediana cen, za które takie same rzeczy NAPRAWDĘ się sprzedały na OLX w ostatnich 60 dniach "
                        "(ogłoszenia zdjęte przed końcem ważności). Gdy sprzedaży mało – szacunek z ofert.",
    "Zarobek": "Ile zostanie po odsprzedaży: cena sprzedaży minus to, co zapłacimy (z dostawą), minus typowy rabat "
               "przy sprzedaży i prowizja – liczone na naszych prawdziwych transakcjach.",
    "Pewność": "pewna = dużo sprzedaży tego modelu; szacunek = mało danych, sprawdź samemu.",
    "Schodzi": "Ile takich sprzedało się w 30 dni – im więcej, tym szybciej odzyskamy pieniądze.",
}
PEWNOSC = {"wysoka": "pewna", "srednia": "dość pewna", "niska": "szacunek", "z części": "z wyceny części"}


def zl(v) -> str:
    return "—" if v is None or (isinstance(v, float) and pd.isna(v)) else f"{v:,.0f} zł".replace(",", " ")


def swiezosc(dane_z: dict) -> float | None:
    """Pasek u góry: z kiedy są dane. Zwraca wiek najstarszego działu w godzinach."""
    ts = [pd.Timestamp(t) for p, t in dane_z.items() if p in C.PROFILE_UI and t]
    if not ts:
        st.error("Brak danych – otwórz kartę olx.pl ze skryptem Tampermonkey.", icon="❌")
        return None
    h = (pd.Timestamp.now(tz="UTC") - min(ts)).total_seconds() / 3600
    kiedy = "mniej niż godzinę" if h < 1 else f"{h:.0f} h" if h < 48 else f"{h / 24:.0f} dni"
    if h <= 2:
        st.success(f"Dane aktualne – sprzed {kiedy}.", icon="✅")
    elif h <= 12:
        st.warning(f"Dane sprzed {kiedy}. Część okazji mogła już zniknąć – przed zakupem kliknij w ogłoszenie.", icon="⏳")
    else:
        st.error(f"Dane sprzed **{kiedy}** – to za stare na okazje. Otwórz kartę olx.pl ze skryptem Tampermonkey "
                 "(bot sam pobierze nowe ogłoszenia).", icon="❌")
    return h


def karta(o: dict, foto: str | None, key: str, negocjuj: bool = False, opis: str | None = None) -> None:
    """Jedna oferta jako karta. o: rekord z src/okazje.lista."""
    with st.container(border=True):
        img, txt = st.columns([1, 2.4], vertical_alignment="top")
        url = C.photo_url(foto, "400x300")
        if url:
            img.image(url, width="stretch")
        else:
            img.markdown("### 📦")
        dz = C.dzial(o["dzial"])
        txt.markdown(f"<div style='font-size:12px;opacity:.7'>{html.escape(dz)} · "
                     f"{html.escape(o.get('dostawa') or '')}{' · ' + html.escape(o['miasto']) if o.get('miasto') else ''}"
                     f"</div><div style='font-weight:700;font-size:15px;line-height:1.3'>{html.escape(o['tytul'])}</div>",
                     unsafe_allow_html=True)
        a, b, c = txt.columns(3)
        if negocjuj:
            a.metric("Teraz", zl(o["cena"]), help="Cena w ogłoszeniu")
            b.metric("Zaproponuj", zl(o.get("cena_docelowa")), help="Przy tej cenie zakup się opłaca")
        else:
            a.metric("Cena", zl(o["cena"]), help="Cena w ogłoszeniu (bez dostawy)")
            b.metric("Sprzedamy za", zl(o.get("wartosc")), help=SLOWNICZEK["Za ile sprzedamy"])
        c.metric("Zarobek", zl(o.get("zysk_ostrozny")), help=SLOWNICZEK["Zarobek"])
        info = []
        if o.get("sprzedanych_30d_modelu") is not None:
            info.append(f"schodzi: {o['sprzedanych_30d_modelu']} szt. / 30 dni")
        if o.get("pewnosc_wyceny"):
            info.append(f"wycena: {PEWNOSC.get(o['pewnosc_wyceny'], o['pewnosc_wyceny'])}")
        if o.get("dni_na_olx") is not None:
            info.append(f"na OLX od {o['dni_na_olx']} dni")
        if o.get("werdykt_ai"):
            info.append(f"agent AI: {o['werdykt_ai']}")
        txt.caption(" · ".join(info))
        for u in o.get("uwagi") or []:
            txt.caption(f"⚠️ {u}")
        bb = txt.columns([1, 1.4])
        bb[0].link_button("Otwórz na OLX ↗", o["link"], width="stretch", type="primary")
        if negocjuj and opis is not None:
            with bb[1].popover("✉️ Wiadomość do sprzedawcy", width="stretch"):
                from src import wiadomosci
                tekst, _ = wiadomosci.generate({"id": o["id"], "profile": o["dzial"], "title": o["tytul"],
                                                "price": o["cena"], "market_median": o.get("wartosc"),
                                                "przesylka": o.get("dostawa") == "Przesyłka OLX",
                                                "lokalnie": o.get("dostawa") != "Przesyłka OLX", "city": o.get("miasto")},
                                               opis, target=o.get("cena_docelowa"))
                st.caption("Skopiuj (ikonka w rogu) i wklej sprzedawcy na OLX. Bot niczego nie wysyła sam.")
                st.code(tekst, language=None, wrap_lines=True)


# ---------------- 🔍 podgląd oferty / 📦 profil produktu – wspólne elementy ----------------
def _kolory() -> tuple[str, str, str, str]:
    """Kolory wykresów z palety motywu (C.viz): sprzedane = niebieski, wystawione = pomarańczowy (para rozróżnialna
    także przy daltonizmie), „ta oferta” = kolor tekstu (wyróżnia się jasnością, nie barwą), realna cena = szary."""
    v = C.viz()
    return v["s1"], v["s2"], ("#EEF1F5" if C.dark() else "#111827"), v["muted"]


def _rk() -> str:
    """Podpis logowania doklejany do linków otwieranych w nowej karcie (lupa 🔍, profil produktu) – nowa karta to nowe
    połączenie, a przeglądarka bywa, że nie odda ciasteczka; app.py czyta ?rk=… i od razu usuwa je z adresu."""
    t = st.session_state.get("_rk")
    return f"&rk={t}" if t else ""


LISTA_CSS = """<style>
.mb-l{display:flex;flex-direction:column;border:1px solid var(--line);border-radius:14px;overflow:hidden;background:var(--card)}
.mb-r{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:10px;align-items:center;padding:10px 12px;
  border-top:1px solid var(--line);text-decoration:none !important;color:inherit !important}
.mb-r:first-child{border-top:0}
.mb-r.top{background:color-mix(in srgb,#F59E0B 8%,var(--card))}
.mb-r img{width:52px;height:40px;object-fit:cover;border-radius:8px;display:block}
.mb-r.zf{grid-template-columns:52px minmax(0,1fr) auto}
.mb-t{font-size:13.5px;font-weight:600;line-height:1.32;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;
  overflow:hidden;color:var(--ink)}
.mb-m{font-size:11.5px;color:var(--muted);margin-top:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.mb-p{text-align:right;white-space:nowrap;padding-left:4px}
.mb-p .c{font-size:14px;font-weight:650;font-variant-numeric:tabular-nums;color:var(--ink)}
.mb-p .z{font-size:12.5px;font-weight:700;font-variant-numeric:tabular-nums;margin-top:2px}
</style>"""


def lista_telefon(frame: pd.DataFrame, klucz: str, n: int = 40) -> None:
    """Oferty na telefonie: zwarta lista (miniatura · tytuł w 2 liniach · dostawa, miasto · cena i zarobek),
    klik = nasz podgląd w nowej karcie. Najlepsze (jak TOP w tabeli) z bursztynowym tłem. Kolumny: id, title, price,
    zysk|zarobek, dost, city, foto (opcjonalnie wystawiono)."""
    from panel import common as C
    if frame is None or frame.empty:
        return
    ile = st.session_state.get(klucz, n)
    zyskc = "zysk" if "zysk" in frame else "zarobek"
    rows = []
    for r in frame.head(ile).itertuples():
        z = getattr(r, zyskc, None)
        p = r.price
        top = pd.notna(z) and (z >= C.TOP_ZYSK or (z >= 40 and p and z / p >= C.TOP_ZWROT)) and not (
            pd.notna(getattr(r, "vs_market_pct", None)) and r.vs_market_pct <= -65)
        foto = C.photo_url(getattr(r, "foto", None), "200x150")
        img = f'<img src="{html.escape(foto)}" alt="" loading="lazy">' if foto else ""
        meta = " · ".join(str(x) for x in [getattr(r, "dost", None), getattr(r, "city", None),
                                            getattr(r, "wystawiono", None)] if x and str(x) != "nan")
        zk = ("var(--good)" if z > 0 else "var(--muted)") if pd.notna(z) else "var(--muted)"
        zt = (f"{z:+,.0f} zł".replace(",", " ") if pd.notna(z) and z else "—")
        rows.append(f'<a class="mb-r{" top" if top else ""}{" zf" if foto else ""}" href="{link_oferty(r.id)}" target="_blank" rel="noopener">'
                    f'{img}<div style="min-width:0"><div class="mb-t">{html.escape(str(r.title))}</div>'
                    f'<div class="mb-m">{html.escape(meta)}</div></div>'
                    f'<div class="mb-p"><div class="c">{zl(p)}</div><div class="z" style="color:{zk}">{zt}</div></div></a>')
    st.markdown(LISTA_CSS + '<div class="mb-l">' + "".join(rows) + "</div>", unsafe_allow_html=True)
    if len(frame) > ile:
        if st.button(f"Pokaż kolejne ({len(frame) - ile})", key=klucz + "_wiecej", width="stretch"):
            st.session_state[klucz] = ile + n
            st.rerun()


def link_oferty(oid) -> str:
    return f"/oferta?id={int(oid)}{_rk()}"


def link_produktu(klucz: str) -> str:
    from urllib.parse import quote
    return f"/produkt?klucz={quote(klucz, safe='')}{_rk()}"


def nazwa_produktu(m: dict) -> str:
    """'nvme_gen4 2000 GB' -> 'NVMe Gen4 2 TB'."""
    parts = m["klucz"].split("|")
    if parts[0] == "dyski" and parts[1] == "typ_poj" and len(parts) >= 4:
        gb = float(parts[3])
        return f"{C.TYPE_LABELS.get(parts[2], parts[2])} {gb / 1000:g} TB" if gb >= 1000 else \
            f"{C.TYPE_LABELS.get(parts[2], parts[2])} {gb:g} GB"
    return m["nazwa"]


def wykres_rynku(m: dict, cena: float | None = None) -> None:
    """Gdzie wypada cena: kropki sprzedanych (60 dni) i wystawionych teraz + linia realnej ceny i tej oferty."""
    import altair as alt
    rows = [{"cena": x, "co": "Sprzedane (60 dni)"} for x in m["ceny_sprzedazy"]] + \
           [{"cena": x, "co": "Wystawione teraz"} for x in m["ceny_ofert"]]
    if not rows:
        st.caption("Za mało danych, żeby pokazać rozkład cen.")
        return
    SPRZEDANE, OFERTY, TA, SZARY = _kolory()
    d = pd.DataFrame(rows)
    hi = d.cena.quantile(.97) * 1.15
    d = d[d.cena <= hi]
    base = alt.Chart(d).mark_circle(size=70, opacity=.65).encode(
        x=alt.X("cena:Q", title="cena [zł]"), y=alt.Y("co:N", title=None),
        color=alt.Color("co:N", scale=alt.Scale(domain=["Sprzedane (60 dni)", "Wystawione teraz"],
                                               range=[SPRZEDANE, OFERTY]), legend=alt.Legend(title=None, orient="top")),
        tooltip=[alt.Tooltip("co:N", title=""), alt.Tooltip("cena:Q", title="cena", format=",.0f")])
    layers = [base]
    lines = []
    if m.get("cena_sprzedazy"):
        lines.append({"x": m["cena_sprzedazy"], "co": f"realna cena {zl(m['cena_sprzedazy'])}", "kolor": SZARY})
    if cena:
        lines.append({"x": cena, "co": f"ta oferta {zl(cena)}", "kolor": TA})
    if lines:
        ld = pd.DataFrame(lines)
        layers.append(alt.Chart(ld).mark_rule(strokeWidth=2.5, strokeDash=[5, 3]).encode(
            x="x:Q", color=alt.Color("kolor:N", scale=None), tooltip=[alt.Tooltip("co:N", title="")]))
        # podpisy linii jako legenda pod wykresem (na wąskim ekranie tekst na wykresie nachodził na siebie)
        st.html('<div style="display:flex;flex-wrap:wrap;gap:4px 16px;font-size:12.5px;color:var(--muted);margin:2px 0 4px">'
                + "".join(f'<span style="display:inline-flex;align-items:center;gap:6px"><i style="display:inline-block;'
                          f'width:14px;height:3px;background:{k}"></i>{html.escape(c)}</span>' for c, k in zip(ld.co, ld.kolor))
                + "</div>")
    st.altair_chart(alt.layer(*layers).properties(height=170), width="stretch")


def wykres_trendu(m: dict) -> None:
    import altair as alt
    t = pd.DataFrame(m["trend"])
    if len(t) < 2:
        st.caption("Za krótka historia, żeby pokazać trend (cennik liczony codziennie).")
        return
    SPRZEDANE, OFERTY, _, _ = _kolory()
    t["dzien"] = pd.to_datetime(t.dzien)
    long = pd.concat([t[["dzien"]].assign(co="Realna cena sprzedaży", cena=t.cena),
                      t[["dzien"]].assign(co="Mediana ofert", cena=t.med_ofert)]).dropna()
    ch = alt.Chart(long).mark_line(point=True, strokeWidth=2).encode(
        x=alt.X("dzien:T", title=None), y=alt.Y("cena:Q", title="zł", scale=alt.Scale(zero=False)),
        color=alt.Color("co:N", scale=alt.Scale(domain=["Realna cena sprzedaży", "Mediana ofert"],
                                               range=[SPRZEDANE, OFERTY]), legend=alt.Legend(title=None, orient="top")),
        tooltip=[alt.Tooltip("dzien:T", title="dzień", format="%d.%m"), alt.Tooltip("co:N", title=""),
                 alt.Tooltip("cena:Q", title="zł", format=",.0f")])
    st.altair_chart(ch.properties(height=220), width="stretch")


def produkt_kafelki(m: dict) -> None:
    k = st.columns(5)
    k[0].metric("Realnie sprzedaje się za", zl(m.get("cena_sprzedazy")), help=SLOWNICZEK["Za ile sprzedamy"])
    k[1].metric("Sprzedanych w 60 dni", f"{m['sprzedazy_60d']:.0f}" if m.get("sprzedazy_60d") is not None else "—")
    k[2].metric("Schodzi w", f"{m['mediana_dni_do_sprzedazy']:.0f} dni" if m.get("mediana_dni_do_sprzedazy") is not None
                else "—", help="Mediana dni od wystawienia do sprzedaży")
    k[3].metric("Ofert teraz", m.get("ofert_teraz", 0))
    tanio = min((a["cena"] for a in m.get("konkurencja") or []), default=None)
    k[4].metric("Najtańsza teraz", zl(tanio))


def _zdjecia() -> tuple[dict, dict]:
    """Miniatury z głównej tabeli ofert (także nieaktywnych): po id i po linku OLX."""
    df = C.load_offers()
    if "foto" not in df:
        return {}, {}
    f = df[["id", "url", "foto"]].dropna(subset=["foto"])
    return dict(zip(f.id, f.foto)), dict(zip(f.url, f.foto))


def tabela_sprzedazy(m: dict) -> None:
    s = pd.DataFrame(m["sprzedaze"])
    if s.empty:
        st.caption("Brak zarejestrowanych sprzedaży tego produktu.")
        return
    s["kiedy"] = pd.to_datetime(s.kiedy, utc=True, errors="coerce").dt.tz_convert("Europe/Warsaw").dt.strftime("%d.%m")
    s["foto"] = s.link.map(_zdjecia()[1])
    st.dataframe(s[["foto", "kiedy", "cena", "dni_na_olx", "obnizki", "stan", "do_ceny", "link"]], hide_index=True,
                 width="stretch", height=C.table_height(len(s), 10, 44), row_height=44,
                 column_config={"foto": st.column_config.ImageColumn("", width=58), "kiedy": "Sprzedane", "cena": st.column_config.NumberColumn("Cena", format="%.0f zł"),
                                "dni_na_olx": st.column_config.NumberColumn("Dni na OLX", format="%.0f"),
                                "obnizki": st.column_config.NumberColumn("Obniżek", format="%d"), "stan": "Stan",
                                "do_ceny": st.column_config.CheckboxColumn("Liczone do ceny",
                                                                           help="Bez uszkodzonych, kompletów itp."),
                                "link": st.column_config.LinkColumn("OLX", display_text="↗", width=40)})


def tabela_ofert(oferty: list, z_zarobkiem: bool = False) -> None:
    if not oferty:
        st.caption("Brak innych aktywnych ofert tego produktu.")
        return
    d = pd.DataFrame(oferty)
    d["🔍"] = d.id.map(link_oferty)
    d["foto"] = d.id.map(_zdjecia()[0])
    d["dost"] = d.przesylka.map(lambda p: "📦 Przesyłka OLX" if p else "odbiór") + " · " + d.miasto.fillna("")
    cols = ["🔍", "foto", "tytul", "cena"] + (["zarobek"] if z_zarobkiem and "zarobek" in d else []) + ["dost", "link"]
    st.dataframe(d[cols], hide_index=True, width="stretch", height=C.table_height(len(d), 14, 44), row_height=44,
                 column_config={"🔍": st.column_config.LinkColumn("🔍", display_text="🔍", width=40),
                                "foto": st.column_config.ImageColumn("", width=58),
                                "tytul": st.column_config.TextColumn("Oferta", width="large"),
                                "cena": st.column_config.NumberColumn("Cena", format="%.0f zł"),
                                "zarobek": st.column_config.NumberColumn("Zarobek", format="%.0f zł",
                                                                         help=SLOWNICZEK["Zarobek"]),
                                "dost": "Dostawa", "link": st.column_config.LinkColumn("OLX", display_text="↗", width=40)})


def jak_to_dziala() -> None:
    with st.expander("❓ Pierwszy raz? Jak to działa (30 sekund)"):
        st.markdown("""
1. **Bot co godzinę przegląda OLX** (karty, procesory, RAM, dyski, komputery) i sprawdza, po ile takie rzeczy
   **naprawdę się sprzedają** – nie po ile są wystawione.
2. **🟢 Kup teraz** – oferty tańsze niż realna cena sprzedaży. *Zarobek* to ile zostanie po odsprzedaży, po
   rabacie i prowizji. Zawsze kliknij „Otwórz na OLX” i przeczytaj opis przed zakupem.
3. **🤝 Do negocjacji** – za drogie teraz, ale opłacalne po zbiciu ceny. Gotowa wiadomość do sprzedawcy jest pod
   przyciskiem ✉️.
4. Szukasz czegoś konkretnego (np. „RTX 3060 do 1000 zł”)? → **🔎 Szukaj**. Kupiłeś coś? → wpisz w **💼 Firma**.
""")
        st.markdown("**Słowniczek**")
        for k, v in SLOWNICZEK.items():
            st.markdown(f"- **{k}** – {v}")
