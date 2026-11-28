"""🔍 Podgląd oferty (/oferta?id=…): jedno ogłoszenie – werdykt prostym językiem, ryzyka, analiza agenta AI i porównanie
z naszą bazą tego samego produktu (ten sam wygląd co 📦 profil produktu, panel/produkt.py). Dane: src/podglad.dane."""
import pandas as pd
import streamlit as st

from panel import common as C
from panel import widok as W
from src import podglad

C.setup()
try:
    oid = int(st.query_params.get("id", "0"))
except ValueError:
    oid = 0


@st.cache_data(ttl=60, show_spinner="Analizuję ofertę…")
def _dane(i):
    with C.connect() as c:
        return podglad.dane(c, i)


d = _dane(oid) if oid else None
st.page_link("panel/swieze.py", label="← Świeże ogłoszenia", icon=":material/local_fire_department:")
if not d:
    st.error("Nie ma takiej oferty w naszej bazie.")
    st.stop()
o, w, m = d["oferta"], d["werdykt"], d["model"]

# ---------------- nagłówek: zdjęcia | tytuł, cena, werdykt ----------------
left, right = st.columns([1, 1.35], gap="large")
with left:
    if o["zdjecia"]:
        st.image(C.photo_url(o["zdjecia"][0], "800x600"), width="stretch")
        if len(o["zdjecia"]) > 1:
            st.image([C.photo_url(u, "200x150") for u in o["zdjecia"][1:7]], width=88)
    else:
        st.markdown("### 📦 brak zdjęć")
with right:
    znaczki = [C.dzial(o["dzial"]), o.get("stan") or "", "📦 Przesyłka OLX" if o["przesylka"] else "tylko odbiór",
               o.get("miasto") or "", f"na OLX od {o['dni_na_olx']} dni" if o.get("dni_na_olx") is not None else "",
               "🟢 aktywne" if o["aktywna"] else "⚫ już zniknęło z OLX"]
    st.caption(" · ".join(z for z in znaczki if z))
    st.markdown(f"## {o['tytul']}")
    st.markdown(f"# {W.zl(o['cena'])}")
    with st.container(border=True):
        st.markdown(f"### {w['etykieta']}")
        k = st.columns(4)
        k[0].metric("Sprzedamy za", W.zl(w.get("wartosc")), help=W.SLOWNICZEK["Za ile sprzedamy"])
        k[1].metric("Zapłacimy", W.zl(w.get("koszt_z_dostawa")), help=f"Cena + dostawa/dojazd: {w.get('dostawa') or '—'}")
        k[2].metric("Zarobek", W.zl(w.get("zarobek")), help=W.SLOWNICZEK["Zarobek"])
        k[3].metric("Zwrot", f"{w['roi_proc']:.0f}%" if w.get("roi_proc") is not None else "—")
        info = [f"wycena: {W.PEWNOSC.get(w.get('pewnosc'), w.get('pewnosc') or '—')}"]
        if w.get("sprzedanych_30d") is not None:
            info.append(f"schodzi {w['sprzedanych_30d']} szt. / 30 dni")
        if w.get("cena_docelowa") and w["cena_docelowa"] < (o["cena"] or 0):
            info.append(f"opłaca się od {W.zl(w['cena_docelowa'])}")
        st.caption(" · ".join(info))
    b = st.columns([1, 1, 1])
    b[0].link_button("Otwórz na OLX ↗", o["link"], type="primary", width="stretch")
    if m:
        b[1].link_button(f"📦 {W.nazwa_produktu(m)}", W.link_produktu(m["klucz"]), width="stretch",
                         help="Profil produktu: wszystkie oferty, sprzedaże i ceny tego modelu")
    with b[2].popover("✉️ Wiadomość", width="stretch"):
        from src import wiadomosci
        tekst, _ = wiadomosci.generate({"id": o["id"], "profile": o["dzial"], "title": o["tytul"], "price": o["cena"],
                                        "market_median": w.get("wartosc"), "przesylka": o["przesylka"],
                                        "lokalnie": not o["przesylka"], "city": o.get("miasto")}, o["opis"],
                                       target=w.get("cena_docelowa") if (w.get("cena_docelowa") or 0) < (o["cena"] or 0)
                                       else None)
        st.caption("Skopiuj (ikonka w rogu) i wklej sprzedawcy na OLX.")
        st.code(tekst, language=None, wrap_lines=True)

# ---------------- ryzyka ----------------
if w["ryzyka"]:
    st.warning("**Na co uważać:**\n" + "\n".join(f"- {r}" for r in w["ryzyka"]), icon="⚠️")
else:
    st.success("Bot nie widzi sygnałów ryzyka – i tak przeczytaj opis i obejrzyj zdjęcia.", icon="✅")

# ---------------- porównanie z naszą bazą ----------------
if m:
    st.subheader(f"Na tle naszej bazy: {W.nazwa_produktu(m)}")
    W.produkt_kafelki(m)
    zdania = []
    if m.get("taniej_sprzedanych_proc") is not None:
        zdania.append(f"taniej niż ta oferta sprzedało się **{m['taniej_sprzedanych_proc']}%** egzemplarzy")
    zdania.append(f"teraz **{m['taniej_ofert']}** innych ofert jest tańszych" if m["taniej_ofert"]
                  else "to **najtańsza** aktywna oferta tego produktu")
    st.markdown("Ta oferta: " + ", ".join(zdania) + ".")
    t1, t2, t3, t4 = st.tabs(["📊 Ceny na rynku", "📈 Cena w czasie", f"🧾 Ostatnie sprzedaże ({len(m['sprzedaze'])})",
                              f"🏷️ Inne oferty ({len(m['konkurencja'])})"])
    with t1:
        W.wykres_rynku(m, o["cena"])
        st.caption("Zielone – sprzedane w 60 dni, pomarańczowe – wystawione teraz, czerwona linia – ta oferta.")
    with t2:
        W.wykres_trendu(m)
    with t3:
        W.tabela_sprzedazy(m)
    with t4:
        W.tabela_ofert(m["konkurencja"])
else:
    st.info("Bot nie rozpoznał modelu tej oferty, więc nie ma z czym porównać (sprawdź tytuł i opis).")

# ---------------- szczegóły: agent AI, wycena, opis ----------------
st.subheader("Szczegóły")
a, b2 = st.columns(2, gap="large")
with a:
    if d["ai"]:
        ai = d["ai"]
        with st.container(border=True):
            st.markdown(f"**🤖 Agent AI: {ai.get('werdykt', '')}**")
            if ai.get("uzasadnienie"):
                st.markdown(ai["uzasadnienie"])
            for key, lab in (("ryzyka", "Ryzyka"), ("wady", "Wady"), ("pytania_do_sprzedawcy", "Zapytaj sprzedawcę")):
                if ai.get(key):
                    st.markdown(f"*{lab}:*\n" + "\n".join(f"- {x}" for x in ai[key]))
            if ai.get("proponowana_cena_zl"):
                st.caption(f"Agent proponuje cenę: {W.zl(ai['proponowana_cena_zl'])}")
    else:
        st.caption("🤖 Agent AI jeszcze nie analizował tej oferty.")
    with st.expander("🧮 Jak bot policzył „sprzedamy za”"):
        for p in w["poziomy"]:
            st.markdown(f"- poziom **{p.get('poziom')}**: {W.zl(p.get('wartosc'))} (z {p.get('ofert', 0):.0f} porównań)")
        if w["korekty"]:
            st.markdown("Korekty: " + ", ".join(w["korekty"]))
        st.caption(f"Źródło: {'realne sprzedaże' if w.get('zrodlo') == 'sprzedaz' else 'ceny ofert (mało sprzedaży)'}"
                   f" · dostawa: {w.get('dostawa') or '—'}")
with b2:
    with st.expander("📝 Opis sprzedawcy", expanded=True):
        st.text(o["opis"][:3000] or "(brak opisu)")
    s = [f"Sprzedawca: {o.get('sprzedawca') or '—'}" + (" (firma)" if o.get("firma") else "")]
    if o.get("ofert_sprzedawcy"):
        s.append(f"ma teraz {o['ofert_sprzedawcy']} ogłoszeń w naszych działach")
    st.caption(" · ".join(s))
    if len(o["historia_ceny"]) > 1:
        h = pd.DataFrame(o["historia_ceny"])
        h["kiedy"] = pd.to_datetime(h.kiedy, utc=True, errors="coerce").dt.tz_convert("Europe/Warsaw").dt.strftime("%d.%m")
        st.caption("Historia ceny: " + " → ".join(f"{W.zl(c)} ({k})" for k, c in zip(h.kiedy, h.cena)))
    if o["cechy"]:
        st.caption("Rozpoznane: " + " · ".join(f"{k}: {v}" for k, v in list(o["cechy"].items())[:10]))
