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
    "Schodzi": "Ile takich sprzedało się w oknie wyceny (60 dni) – im więcej, tym szybciej odzyskamy pieniądze.",
}
PEWNOSC = {"wysoka": "pewna", "srednia": "dość pewna", "niska": "szacunek", "z części": "z wyceny części"}


def zl(v) -> str:
    return C.zl(v)                                  # jeden format kwot (spacje niełamiące) – panel/common.py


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
        if o.get("sprzedanych_modelu") is not None:
            info.append(f"schodzi: {o['sprzedanych_modelu']} szt. / {o.get('okno_dni') or 60} dni")
        if o.get("pewnosc_wyceny"):
            info.append(f"wycena: {PEWNOSC.get(o['pewnosc_wyceny'], o['pewnosc_wyceny'])}")
        if o.get("dni_na_olx") is not None:
            info.append(f"na {o.get('serwis') or 'OLX'} od {o['dni_na_olx']} dni")
        if o.get("werdykt_ai"):
            info.append(f"agent AI: {o['werdykt_ai']}")
        txt.caption(" · ".join(info))
        for u in o.get("uwagi") or []:
            txt.caption(f"⚠️ {u}")
        bb = txt.columns([1, 1.4])
        bb[0].link_button(f"Otwórz na {'Vinted' if 'vinted.' in str(o['link']) else 'OLX'} ↗", o["link"], width="stretch", type="primary")
        if negocjuj and opis is not None:
            with bb[1].popover("✉️ Wiadomość do sprzedawcy", width="stretch"):
                from src import wiadomosci
                tekst, _ = wiadomosci.generate({"id": o["id"], "profile": o["dzial"], "title": o["tytul"],
                                                "price": o["cena"], "market_median": o.get("wartosc"),
                                                "przesylka": str(o.get("dostawa") or "").startswith("Przesyłka"),
                                                "lokalnie": not str(o.get("dostawa") or "").startswith("Przesyłka"), "city": o.get("miasto")},
                                               opis, target=o.get("cena_docelowa"))
                st.caption(f"Skopiuj (ikonka w rogu) i wklej sprzedawcy na {o.get('serwis') or 'OLX'}. Bot niczego nie wysyła sam.")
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


def _kiedy(r) -> str | None:
    """Wystawiono na liście telefonu: „5 h temu” w ciągu doby, potem „dd.mm” (bez ISO z datą i strefą)."""
    ts = getattr(r, "wystawiono_ts", None)
    if ts is None or (not isinstance(ts, pd.Timestamp) and pd.isna(ts)):
        ts = getattr(r, "wystawiono", None)
    if ts is None or (not isinstance(ts, str) and pd.isna(ts)):
        return None
    if isinstance(ts, str):
        return ts
    ts = pd.Timestamp(ts)
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts
    h = (pd.Timestamp.now(tz="UTC") - ts).total_seconds() / 3600
    if h < 1:
        return "< 1 h temu"
    if h < 24:
        return f"{int(h)} h temu"
    ts = ts.tz_convert("Europe/Warsaw")
    return f"{ts:%d.%m}" if ts.year == pd.Timestamp.now(tz="Europe/Warsaw").year else f"{ts:%d.%m.%y}"


def lista_telefon(frame: pd.DataFrame, klucz: str, n: int = 40, z: str | None = None) -> None:
    """Oferty na telefonie: zwarta lista (miniatura · tytuł w 2 liniach · dostawa, miasto · cena i zarobek),
    klik = nasz podgląd w tej samej karcie (D-8), z = skąd (link „wróć”). Najlepsze (jak TOP w tabeli) z bursztynowym
    tłem. Kolumny: id, title, price, zysk|zarobek, dost, city, foto (opcjonalnie wystawiono)."""
    from panel import common as C
    if frame is None or frame.empty:
        return
    skad = z                                                        # `z` niżej = zarobek wiersza
    ile = st.session_state.get(klucz, n)
    zyskc = "zysk" if "zysk" in frame else "zarobek"
    rows = []
    for r in frame.head(ile).itertuples():
        z = getattr(r, zyskc, None)
        p = r.price
        wd = getattr(r, "werdykt_ui", None)
        if isinstance(wd, str):                                     # jeden werdykt (Z-2.2): TOP = 🟢 kupuj
            top = wd == C.W_KUPUJ
        else:
            top = pd.notna(z) and (z >= C.TOP_ZYSK or (z >= 40 and p and z / p >= C.TOP_ZWROT)) and not (
                pd.notna(getattr(r, "vs_market_pct", None)) and r.vs_market_pct <= -65)
        foto = C.photo_url(getattr(r, "foto", None), "200x150")
        img = f'<img src="{html.escape(foto)}" alt="" loading="lazy">' if foto else ""
        dost, miasto = getattr(r, "dost", None), getattr(r, "city", None)
        if miasto and dost and str(miasto) in str(dost):           # „📍 Warszawa” – miasto już jest
            miasto = None
        dup = getattr(r, "dup_opis", None)                         # poprawka po weryfikacji 4: kopie w linii meta
        meta = " · ".join(str(x) for x in [dost, miasto, _kiedy(r), dup] if x and str(x) != "nan")
        zk = ("var(--good)" if z > 0 else "var(--muted)") if pd.notna(z) else "var(--muted)"
        zt = C.zl_signed(z) if pd.notna(z) and z else "—"
        rows.append(f'<a class="mb-r{" top" if top else ""}{" zf" if foto else ""}" href="{link_oferty(r.id, skad)}" {cel()}>'
                    f'{img}<div style="min-width:0"><div class="mb-t">{html.escape(str(r.title))}</div>'
                    f'<div class="mb-m">{C.znaczek_vinted() if getattr(r, "zrodlo", "olx") == "vinted" else ""}{html.escape(meta)}</div></div>'
                    f'<div class="mb-p"><div class="c">{zl(p)}</div><div class="z" style="color:{zk}">{zt}</div></div></a>')
    st.markdown(LISTA_CSS + '<div class="mb-l">' + "".join(rows) + "</div>", unsafe_allow_html=True)
    if len(frame) > ile:
        if st.button(f"Pokaż kolejne ({len(frame) - ile})", key=klucz + "_wiecej", width="stretch"):
            st.session_state[klucz] = ile + n
            st.rerun()


def cel() -> str:
    """Gdzie otwierać nasze linki (D-8): telefon – ta sama karta (bez mnożenia kart, „wstecz” działa), komputer – nowa."""
    return 'target="_self"' if C.telefon() else 'target="_blank" rel="noopener"'


def _skad(z: str | None, zk: str | None = None, zid=None) -> str:
    """Parametry powrotu (Z-3.9): ?z=swieze|oferty|szukaj|wyceny|produkt|oferta (+ zk = klucz produktu, zid = id oferty);
    telefon: &tel=1 – nowa sesja po linku w tej samej karcie od razu wie, że to telefon."""
    from urllib.parse import quote
    out = f"&z={z}" if z else ""
    if zk:
        out += f"&zk={quote(zk, safe='')}"
    if zid:
        out += f"&zid={int(zid)}"
    return out + ("&tel=1" if C.telefon() else "")


def link_oferty(oid, z: str | None = None, zk: str | None = None) -> str:
    return f"/oferta?id={int(oid)}{_skad(z, zk)}{_rk()}"


def linki_ofert(ids: pd.Series, z: str | None = None, zk: str | None = None) -> pd.Series:
    """link_oferty dla całej kolumny naraz (Z-5.2): sufiks liczony raz – `telefon()` czyta nagłówki przeglądarki, a
    wołany per wiersz (20 tys. ofert) kosztował ~2,7 s na każdym przebiegu Ofert „Wszystkie”."""
    sufiks = _skad(z, zk) + _rk()
    return "/oferta?id=" + ids.astype("int64").astype(str) + sufiks


def link_produktu(klucz: str, z: str | None = None, zid=None) -> str:
    from urllib.parse import quote
    return f"/produkt?klucz={quote(klucz, safe='')}{_skad(z, zid=zid)}{_rk()}"


POWROT = {"swieze": ("panel/swieze.py", "Świeże ogłoszenia"), "oferty": ("panel/oferty.py", "Wszystkie oferty"),
          "szukaj": ("panel/szukaj.py", "Szukaj"), "wyceny": ("panel/cennik.py", "Wyceny OLX"),
          "produkt": ("panel/produkt.py", "Profil produktu"), "oferta": ("panel/podglad.py", "Podgląd oferty"),
          "obserwowane": ("panel/obserwowane.py", "Obserwowane")}


def powrot(domyslnie: str = "swieze", where=None) -> None:
    """Jeden link „← wróć” (Z-3.9, GL-12, PR-05): do strony z ?z= (skąd przyszedł użytkownik), inaczej `domyslnie`.
    Powrót do profilu produktu / podglądu oferty – z kluczem (?zk=) / id (?zid=)."""
    qp = st.query_params
    z = qp.get("z") or domyslnie
    q = None
    if z == "produkt" and qp.get("zk"):
        q = {"klucz": qp.get("zk")}
    elif z == "oferta" and qp.get("zid"):
        q = {"id": qp.get("zid")}
    elif z in ("produkt", "oferta") or z not in POWROT:
        z = domyslnie
    plik, nazwa = POWROT[z]
    (where or st).page_link(plik, label=f"Wróć: {nazwa}", icon=":material/arrow_back:", query_params=q)


def nazwa_produktu(m: dict) -> str:
    """'nvme_gen4 2000 GB' -> 'NVMe Gen4 2 TB'."""
    parts = m["klucz"].split("|")
    if parts[0] == "dyski" and parts[1] == "typ_poj" and len(parts) >= 4:
        gb = float(parts[3])
        return f"{C.TYPE_LABELS.get(parts[2], parts[2])} {gb / 1000:g} TB" if gb >= 1000 else \
            f"{C.TYPE_LABELS.get(parts[2], parts[2])} {gb:g} GB"
    return m["nazwa"]


# osie wykresów po polsku (Z-3.2): „1 200 zł” (spacja tysięcy), daty „05.11” – bez „1,000”, „Thu 05”, „03 AM”
PL_NUM = "replace(format(datum.value, ',.0f'), ',', ' ')"


def os_zl(**kw):
    """Oś kwot: „1 200 zł”."""
    import altair as alt
    return alt.Axis(labelExpr=PL_NUM + " + ' zł'", **kw)


def os_dni(**kw):
    """Oś dni: „05.11”, poziomo, bez godzin."""
    import altair as alt
    return alt.Axis(**{"format": "%d.%m", "labelAngle": 0, "tickCount": {"interval": "day", "step": 1},
                       "labelOverlap": True, **kw})


def wykres_rynku(m: dict, cena: float | None = None, okres: str | None = None) -> None:
    """Gdzie wypada cena: kropki sprzedanych i wystawionych teraz + linia realnej ceny i tej oferty.
    okres: podpis sprzedanych jak w reszcie strony („od 04.11”, „w 60 dni”); brak = „Sprzedane”."""
    import altair as alt
    sprz = f"Sprzedane ({okres})" if okres else "Sprzedane"
    rows = [{"cena": x, "co": sprz} for x in m["ceny_sprzedazy"]] + \
           [{"cena": x, "co": "Wystawione teraz"} for x in m["ceny_ofert"]]
    if not rows:
        st.caption("Za mało danych, żeby pokazać rozkład cen.")
        return
    SPRZEDANE, OFERTY, TA, SZARY = _kolory()
    d = pd.DataFrame(rows)
    hi = d.cena.quantile(.97) * 1.15
    d = d[d.cena <= hi]
    base = alt.Chart(d).mark_circle(size=70, opacity=.65).encode(
        x=alt.X("cena:Q", title=None, axis=os_zl(tickCount=6)), y=alt.Y("co:N", title=None),
        color=alt.Color("co:N", scale=alt.Scale(domain=[sprz, "Wystawione teraz"],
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
    if long.dzien.nunique() < 2 or long.cena.nunique() < 2:      # PR-02: 1 dzień / 1 wartość – oś bez sensu
        st.caption("Za krótka historia, żeby pokazać trend (cennik liczony codziennie).")
        return
    ch = alt.Chart(long).mark_line(point=True, strokeWidth=2).encode(
        x=alt.X("dzien:T", title=None, axis=os_dni()),
        y=alt.Y("cena:Q", title=None, scale=alt.Scale(zero=False), axis=os_zl(tickCount=5)),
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
    s["do_ceny"] = s.do_ceny.map(lambda v: "✓" if v else "—")       # Z-4.2 (PG-10): czytelnie zamiast pola wyboru
    C.tabela(s[["foto", "kiedy", "cena", "dni_na_olx", "obnizki", "stan", "do_ceny", "link"]],
             fmt={"cena": C.zl, "dni_na_olx": lambda v: "—" if pd.isna(v) else f"{v:.0f}",
                  "obnizki": lambda v: "—" if pd.isna(v) else f"{v:.0f}"},
             height=C.table_height(len(s), 10, 44), row_height=44,
             cfg={"foto": st.column_config.ImageColumn("", width=58),
                  "kiedy": st.column_config.TextColumn("Sprzedane", help="Ostatni dzień, kiedy ogłoszenie było widać "
                                                                         "na OLX (zniknęło po nim)"), "cena": st.column_config.NumberColumn("Cena", format="%.0f zł"),
                                "dni_na_olx": st.column_config.NumberColumn("Dni na OLX", format="%.0f"),
                                "obnizki": st.column_config.NumberColumn("Obniżek", format="%d"), "stan": "Stan",
                                "do_ceny": st.column_config.TextColumn("Liczone do ceny", width=110,
                                                                       help="✓ = liczy się do ceny; — = tylko w "
                                                                            "statystykach (uszkodzone, komplety itp.)"),
                                "link": C.COLS["url"]})


def tabela_ofert(oferty: list, z_zarobkiem: bool = False, z: str | None = None, zk: str | None = None) -> None:
    if not oferty:
        st.caption("Brak innych aktywnych ofert tego produktu.")
        return
    d = pd.DataFrame(oferty)
    d["🔍"] = linki_ofert(d.id, z, zk)
    d["foto"] = d.id.map(_zdjecia()[0])
    d["dost"] = d.przesylka.map(lambda p: "📦" if p else "odbiór")      # PR-04: Dostawa ikoną, miasto osobno
    d["miasto"] = d.miasto.fillna("—") if "miasto" in d else "—"
    cols = (["🔍", "foto", "tytul", "cena"] + (["zysk"] if z_zarobkiem and "zarobek" in d else [])
            + ["miasto", "dost", "link"])
    d = d.rename(columns={"zarobek": "zysk"})       # format i kolor zarobku jak w innych tabelach (C.COLS["zysk"])
    C.tabela(d[cols], fmt={"cena": C.zl}, height=C.table_height(len(d), 14, 44), row_height=44,
             # szerokości na lewą kolumnę Profilu (~690 px na 1440): Miasto i Dostawa bez ucinania (weryfikacja etapu 3)
             cfg={"🔍": st.column_config.LinkColumn("🔍", display_text="🔍", width=40),
                  "foto": st.column_config.ImageColumn("", width=58),
                  "tytul": st.column_config.TextColumn("Oferta", width=190),
                  "cena": st.column_config.NumberColumn("Cena", format="%.0f zł", width=80),
                  "zysk": C.COLS["zysk"], "miasto": st.column_config.TextColumn("Miasto", width=110),
                  "dost": C.COLS["dost_ik"], "link": C.COLS["url"]})


