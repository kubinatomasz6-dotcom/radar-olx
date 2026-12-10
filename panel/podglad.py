"""🔍 Podgląd oferty (/oferta?id=…) – projekt od zera (Claude Design „Podgląd oferty – kupić czy nie i za ile”, 28.11).

Kolejność = kolejność decyzji: 1) werdykt + rachunek (zapłacimy → sprzedamy za → zarobek) i JEDNA kwota do
zaproponowania („Zaproponuj ok. X · opłaca się do Y”) z wiadomością do sprzedawcy; oferta zniknięta z OLX – bez kwoty,
bez AI, przycisk OLX wyłączony, 2) pasek: gdzie ta cena leży na tle sprzedanych i wystawionych egzemplarzy,
3) rynek modelu: 4 liczby + tańsze oferty teraz + ostatnie sprzedaże (+ wykresy), 4) opis, jak bot liczył, agent AI.
Dane: src/podglad.dane (to samo co wcześniej – nic nie ucięte)."""
import html
import math
import re

import pandas as pd
import streamlit as st

from panel import common as C
from panel import galeria
from panel import widok as W
from src import podglad

C.setup()
try:
    oid = int(st.query_params.get("id", "0"))
except ValueError:
    oid = 0


@st.cache_data(ttl=60, max_entries=30, show_spinner="Analizuję ofertę…")
def _dane(i):
    with C.connect() as c:
        return podglad.dane(c, i)


e = html.escape


def _obserwuj(i: int, o: dict) -> None:
    """⭐ Obserwuj / ★ Obserwujesz (panel/obserwowane.py) – zapis pod imieniem osoby z osobistego PIN-u."""
    from src import obserwowane as OB
    from src import osoby as O
    osoba = st.session_state.get("_osoba")
    w = C.obserwowane_lista().get(str(i))
    if w:
        kto = w.get("dodal", "?")
        lap, dol = len(w.get("lapki", [])), len(w.get("lapki_dol", []))
        glosy = (f" · 👍 {lap}" if lap else "") + (f" · 👎 {dol}" if dol else "")
        st.page_link("panel/obserwowane.py", label=f"Obserwowane (dodał(a): {kto}{glosy})",
                     icon=":material/star:", width="stretch")
        return
    if not osoba:
        st.button("⭐ Obserwuj", key=f"obs_{i}", width="stretch", disabled=True,
                  help="Zaloguj się swoim osobistym PIN-em (strona Obserwowane), żeby dodawać ogłoszenia"
                       if O.osoby() else "Profile osób nie są jeszcze ustawione (PANEL_OSOBY)")
        return
    if st.button("⭐ Obserwuj", key=f"obs_{i}", width="stretch",
                 help="Dodaj do obserwowanych zespołu – zobaczysz je w zakładce Obserwowane"):
        OB.dodaj(i, osoba, str(o.get("tytul") or ""), o.get("cena"), str(o.get("link") or ""))
        C.obserwowane_lista.clear()
        st.toast("⭐ Dodano do obserwowanych")
        st.rerun()


def _dni_olx(n, sw: str = "OLX") -> str | None:
    """0 -> „dziś na OLX”, 1 -> „1 dzień na OLX”, inaczej „N dni na OLX” (sw: OLX albo Vinted)."""
    if n is None:
        return None
    return f"dziś na {sw}" if n <= 0 else f"1 dzień na {sw}" if n == 1 else f"{n} dni na {sw}"


def _okres(w: dict) -> str:
    """Okres liczby sprzedaży: „w 60 dni” albo „od 04.11”, gdy rejestr zniknięć jest krótszy niż okno wyceny."""
    okno = w.get("okno_dni") or 60
    od = pd.to_datetime(w.get("rejestr_od"), utc=True, errors="coerce")
    if pd.notna(od) and (pd.Timestamp.now(tz="UTC") - od).days < okno:
        return f"od {od.tz_convert('Europe/Warsaw'):%d.%m}"
    return f"w {okno} dni"


d = _dane(oid) if oid else None
if not d:
    W.powrot("swieze")
    st.error("Nie ma takiej oferty w naszej bazie.")
    st.stop()
o, w, m = d["oferta"], d["werdykt"], d["model"]
cena = o["cena"] or 0
KOLOR = {"green": "#10B981", "orange": "#F59E0B", "red": "#EF4444"}.get(w.get("kolor"), "#98A2B3")

st.html("""<style>
.pg-crumb{display:flex;flex-wrap:wrap;align-items:center;gap:8px;font-size:13px;color:var(--muted)}
.pg-chips{display:flex;flex-wrap:wrap;gap:6px}
.pg-chips span{font-size:12px;font-weight:600;background:var(--soft);border-radius:99px;padding:3px 10px}
.pg-t{font-family:var(--head);font-size:26px;font-weight:700;letter-spacing:-.02em;line-height:1.25;margin:10px 0 0}
.pg-c{display:flex;flex-wrap:wrap;align-items:baseline;gap:6px 12px;margin-top:6px}
.pg-c b{font-family:var(--head);font-size:38px;letter-spacing:-.02em}
.pg-c span{font-size:13px;color:var(--muted)}
.pg-w{background:var(--card);border:1px solid var(--line);border-radius:18px;overflow:hidden;margin-top:12px}
.pg-wh{display:flex;align-items:center;gap:10px;padding:14px 18px;background:var(--soft);border-bottom:1px solid var(--line)}
.pg-wh .k{width:12px;height:12px;border-radius:50%;flex:none}
.pg-wh .l{font-weight:700;font-size:16px}.pg-wh .s{font-size:12.5px;color:var(--muted)}
.pg-wh .p{margin-left:auto;font-size:12px;font-weight:600;border-radius:99px;padding:3px 10px;white-space:nowrap}
.pg-r{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;padding:16px 18px}
.pg-r .a{font-size:12px;color:var(--muted)}.pg-r .v{font-family:var(--head);font-weight:700;font-size:24px;margin-top:2px}
.pg-r .b{font-size:11.5px;color:var(--muted)}
.pg-ok{display:flex;align-items:center;gap:10px;margin:0 18px 16px;padding:12px 14px;border-radius:14px;
  background:color-mix(in srgb,var(--acc) 10%,transparent);border:1px solid color-mix(in srgb,var(--acc) 30%,transparent);font-size:13.5px}
.pg-sec{background:var(--card);border:1px solid var(--line);border-radius:18px;padding:18px 20px}
.pg-h{font-family:var(--head);font-size:18px;font-weight:700;margin:0}
.pg-hs{font-size:13px;color:var(--muted)}.pg-hs b{color:var(--ink)}
.pg-bar{position:relative;height:56px;margin:12px 8px 0}
.pg-bar .t{position:absolute;left:0;right:0;top:27px;height:10px;border-radius:99px;background:var(--soft)}
.pg-bar .q{position:absolute;top:27px;height:10px;border-radius:99px;background:color-mix(in srgb,var(--acc) 30%,transparent)}
.pg-bar .z{position:absolute;transform:translateX(-50%);display:flex;flex-direction:column;align-items:center;gap:3px;white-space:nowrap}
.pg-bar .z span{font-size:11.5px;font-weight:600}
.pg-bar .z i{display:block;border-radius:99px}
.pg-sk{display:flex;justify-content:space-between;font-family:var(--mono);font-size:11.5px;color:var(--muted)}
.pg-leg{display:flex;flex-wrap:wrap;gap:6px 16px;margin-top:10px;font-size:12.5px;color:var(--muted)}
.pg-leg .lg{display:inline-flex;align-items:center;gap:6px;white-space:nowrap}
.pg-leg .lg i{display:inline-block;width:10px;height:10px;border-radius:3px}.pg-leg b{color:var(--ink);font-weight:650}
.pg-kaf{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}
.pg-kaf div{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:12px 14px}
.pg-kaf small{font-size:12px;color:var(--muted)}.pg-kaf b{display:block;font-family:var(--head);font-size:22px;margin-top:2px}
.pg-li{background:var(--card);border:1px solid var(--line);border-radius:16px;overflow:hidden}
.pg-li .h{padding:12px 16px;font-weight:700;font-size:14px;border-bottom:1px solid var(--line)}
.pg-li .h span{font-weight:400;color:var(--muted)}
.pg-li a,.pg-li .r{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:10px;padding:9px 16px;border-top:1px solid var(--line);
  text-decoration:none !important;color:inherit !important}
.pg-li a:first-of-type,.pg-li .r:first-of-type{border-top:0}
.pg-li .n{display:block;font-size:13.5px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pg-li .m{display:block;font-size:12px;color:var(--muted)}
.pg-li .c{font-family:var(--mono);font-weight:600;font-size:13.5px}
@media (max-width:640px){.pg-t{font-size:21px}.pg-c b{font-size:30px}.pg-r{grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;padding:14px}
  .pg-r .v{font-size:18px}.pg-kaf{grid-template-columns:repeat(2,minmax(0,1fr))}.pg-wh .p{display:none}}
</style>""")

# ---------------- nawigacja ----------------
nav = st.columns([1.2, 3], vertical_alignment="center")
W.powrot("swieze", nav[0])                          # Z-3.9: „wróć” wg ?z= (Świeże, Wszystkie, Szukaj, Profil…)
Z_ = (st.query_params.get("z"), st.query_params.get("zk"))   # inne oferty z tej strony wracają tam, skąd przyszliśmy
SW = o.get("serwis") or "OLX"                      # Etap 3: ogłoszenie z OLX albo z Vinted
widziana = f"aktywne na {SW}" if o["aktywna"] else f"już zniknęło z {SW}"
nav[1].html(f'<div class="pg-crumb" style="justify-content:flex-end">{e(C.dzial(o["dzial"]))}'
            + (f' · {e(W.nazwa_produktu(m))}' if m else "")
            + f' · <span style="color:{"var(--good)" if o["aktywna"] else "var(--muted)"};font-weight:600">● {widziana}</span></div>')

# ---------------- zdjęcia | tytuł, cena, werdykt ----------------
left, right = st.columns([1, 1.25], gap="large")
with left:
    # galeria (panel/galeria.py): duże zdjęcie, strzałki, miniatury, klawiatura, palec, pełny ekran z powiększeniem
    zd = [u for u in (o["zdjecia"] or []) if isinstance(u, str)][:24]
    st.iframe(galeria.html([C.photo_url(u, "1000x750") for u in zd], [C.photo_url(u, "160x120") for u in zd],
                           [C.photo_url(u, "1600x1200") for u in zd], str(o.get("tytul") or ""), C.dark()))
with right:
    chipy = [o.get("stan"), o.get("miasto"), f"Przesyłka {SW}" if o["przesylka"] else "tylko odbiór",
             _dni_olx(o.get("dni_na_olx"), SW),
             ("firma" if o.get("firma") else "sprzedawca prywatny")]
    hist = o.get("historia_ceny") or []
    zmiana = (f"cena zmieniana {len(hist) - 1}×, była {W.zl(hist[0]['cena'])}" if len(hist) > 1
              else "cena bez zmian od wystawienia")
    dost = w.get("dostawa") or ""
    plus = dost.split("+", 1)[1].strip() if "+" in dost else ""
    if not o["aktywna"]:                            # Z-2.7: zniknęła z OLX – nie do kupienia, bez kwoty i bez AI
        wid = pd.to_datetime(o.get("widziana"), utc=True, errors="coerce")
        st.error(f"Ogłoszenie zniknęło z {SW}" + (f" {wid.tz_convert('Europe/Warsaw'):%d.%m}" if pd.notna(wid) else "")
                 + " – nie do kupienia. Rachunek niżej tylko dla porównania.", icon=":material/block:")
    st.html('<div class="pg-chips">' + "".join(f"<span>{e(str(c))}</span>" for c in chipy if c) + "</div>"
            f'<div class="pg-t">{e(o["tytul"])}</div>'
            f'<div class="pg-c"><b>{W.zl(cena)}</b><span>{("+" + e(plus) + " dostawa · ") if plus else ""}{e(zmiana)}</span></div>')

    etyk = (w.get("etykieta") or "").split(" ", 1)[-1]
    docel = w.get("cena_docelowa")
    if docel and docel < cena:
        pod = f"Opłaca się dopiero po zbiciu ceny o ok. {round((1 - docel / cena) * 100)}%"
    elif (w.get("zarobek") or 0) > 0:
        pod = "Zarobek liczony ostrożnie: po rabacie przy sprzedaży i prowizji"
    else:
        pod = "Bez wyraźnego zarobku przy tej cenie"
    pew = w.get("pewnosc")
    pew_k = {"wysoka": "var(--good)", "srednia": "var(--warn)", "niska": "var(--bad)"}.get(pew, "var(--muted)")
    zar = w.get("zarobek")
    zk = "var(--good)" if zar and zar > 0 else "var(--bad)" if zar and zar < 0 else "var(--ink)"
    s30 = w.get("sprzedanych")                          # liczba z okna wyceny (okno_dni, Z-4.6)
    okres = _okres(w)
    sp_opis = f"{s30} sprzedanych {okres}" if s30 is not None else "wycena bota"
    poz = w.get("poziomy") or []
    if pew == "niska" and w.get("zrodlo") == "sprzedaz" and len(poz) > 1:     # Z-4.4: mało sprzedaży modelu
        sp_opis = f"wycena z {s30 or 0} sprzedaży + poziom „{poz[0].get('poziom')}”"
    kor = w.get("korekty") or []                        # Z-4.3 (PG-04): skąd różnica względem ceny z Wycen
    xs = [float(x) for k in kor for x in re.findall(r"×([\d.]+)", k)]
    if kor and xs and w.get("wartosc"):
        sp_opis = (f"{C.zl(w['wartosc'] / math.prod(xs))} · " + ", ".join(k.replace(".", ",") for k in kor)
                   + f" · {sp_opis}")
    # Z-2.6: jedna kwota do zaproponowania (negocjacje.kwota_startowa) + górna granica opłacalności (cena docelowa)
    from src import negocjacje, wiadomosci
    kw = negocjacje.kwota_startowa(cena, docel, (m or {}).get("cena_sprzedazy"))         if w.get("wartosc") or zar is not None else None             # komputery: wycena z części (zarobek)
    if not o["aktywna"]:
        ok = ""
    elif kw is None:                                  # PG-09: bez wyceny nie podajemy kwoty
        ok = ('<div class="pg-ok"><b style="color:var(--muted)">?</b><div style="flex:1">Wycena nieznana – oceń '
              'ręcznie (bot nie ma z czym porównać tej oferty)</div></div>')
    else:
        gr = (f' · opłaca się do <b>{W.zl(docel)}</b> (górna granica)' if docel and docel < cena
              else " · opłaca się już przy obecnej cenie" if (zar or 0) > 0 else "")
        ok = (f'<div class="pg-ok"><b style="color:var(--acc)">✓</b><div style="flex:1">Zaproponuj ok. '
              f'<b>{W.zl(kw)}</b>{gr}</div></div>')
    st.html(f'<div class="pg-w"><div class="pg-wh"><span class="k" style="background:{KOLOR}"></span>'
            f'<div><div class="l">{e(etyk)}</div><div class="s">{e(pod)}</div></div>'
            f'<span class="p" style="color:{pew_k};background:color-mix(in srgb,{pew_k} 12%,transparent)">wycena: '
            f'{e(W.PEWNOSC.get(pew, pew or "—"))}</span></div>'
            f'<div class="pg-r"><div><div class="a">Zapłacimy</div><div class="v">{W.zl(w.get("koszt_z_dostawa"))}</div>'
            f'<div class="b">cena + {e("dostawa" if o["przesylka"] else "dojazd")}</div></div>'
            f'<div><div class="a">Sprzedamy za</div><div class="v">{W.zl(w.get("wartosc"))}</div>'
            f'<div class="b">{e(sp_opis)}</div></div>'
            f'<div><div class="a">Zarobek</div><div class="v" style="color:{zk}">{C.zl_signed(zar)}</div>'
            f'<div class="b">po prowizji i rabacie</div></div></div>{ok}</div>')

    def _napisz() -> None:
        """Jedno kliknięcie = jedno wywołanie AI (negocjacje.napisz); wynik w sekcji „Wiadomość do sprzedawcy”."""
        with st.spinner("AI pisze wiadomość…"):
            try:
                st.session_state[f"msg_{oid}"] = ("ai", negocjacje.napisz(o, w, m))
            except Exception as ex:                             # noqa: BLE001 – brak klucza / błąd API -> szablon
                st.session_state[f"msg_{oid}"] = ("blad", str(ex)[:200])

    # PG-11 (D-6): „Napisz do sprzedawcy (AI)” obok „Otwórz na OLX” – od razu, bez rozwijania sekcji; oferta zniknięta
    # z OLX – bez przycisku (Z-2.7). Poprawka po weryfikacji 5: najwyżej 2 przyciski w rzędzie (pełne etykiety na PC) –
    # z profilem produktu przycisk AI idzie do osobnego wiersza pod spodem, bez profilu stoi obok „Otwórz na OLX”.
    b = st.columns(2)                                               # OLX · (Profil produktu albo AI)
    b[0].link_button(f"Otwórz na {C.serwis(o['link'])} ↗", o["link"], type="primary", width="stretch", disabled=not o["aktywna"],
                     help=None if o["aktywna"] else f"Ogłoszenie zniknęło z {SW}")
    ai_miejsce = (st.container() if m else b[1]) if o["aktywna"] else None
    if m:
        if C.telefon():                             # D-8: telefon – ta sama karta (bez mnożenia kart)
            b[-1].page_link("panel/produkt.py", label=f"Profil produktu: {W.nazwa_produktu(m)}", width="stretch",
                           query_params={"klucz": m["klucz"], "z": "oferta", "zid": str(oid)})
        else:
            b[-1].link_button(f"Profil produktu: {W.nazwa_produktu(m)}", W.link_produktu(m["klucz"], "oferta", oid),
                             width="stretch")
    if o["aktywna"] and ai_miejsce.button("✉️ Napisz do sprzedawcy (AI)", key=f"msg_top_{oid}", width="stretch",
                                          help="AI czyta opis i dane z naszej bazy i pisze wiadomość, która zbija "
                                               "cenę (jedno kliknięcie = jedno zapytanie do AI)"):
        _napisz()
    _obserwuj(oid, o)
    # ✉️ wiadomość do sprzedawcy (28.11): pisze AI na podstawie opisu i wszystkich danych, zawsze celuje w niższą cenę;
    # kwota tylko w ramce wyżej (Z-2.6). Oferta zniknięta z OLX – bez wiadomości i bez wywołania AI (Z-2.7).
    if o["aktywna"]:
        with st.expander("Wiadomość do sprzedawcy", icon=":material/mail:",
                         expanded=bool(st.session_state.get(f"msg_{oid}"))):
            if st.button("Napisz wiadomość (AI)", key=f"msg_btn_{oid}", type="primary", icon=":material/auto_awesome:",
                         help="AI czyta opis i dane z naszej bazy i pisze wiadomość, która zbija cenę"):
                _napisz()
            stan_msg = st.session_state.get(f"msg_{oid}")
            tekst = None
            if not stan_msg:                                    # domyślnie pusto – wiadomość pisze dopiero AI
                st.caption("Kliknij „✉️ Napisz do sprzedawcy (AI)” wyżej albo „Napisz wiadomość (AI)” – AI przeczyta opis i "
                           "dane z naszej bazy i napisze wiadomość.")
            elif stan_msg[0] == "ai":
                tekst = stan_msg[1]
                st.caption("Napisane przez AI – przeczytaj przed wysłaniem. Kliknij ponownie, żeby dostać inną wersję.")
            else:                                               # tylko gdy AI zawiodło: zapasowy szablon
                st.warning(f"AI niedostępne ({stan_msg[1]}) – poniżej zapasowy szablon.", icon=":material/info:")
                tekst, _ = wiadomosci.generate({"id": o["id"], "profile": o["dzial"], "title": o["tytul"], "price": o["cena"],
                                                "market_median": w.get("wartosc"), "przesylka": o["przesylka"],
                                                "lokalnie": not o["przesylka"], "city": o.get("miasto")}, o["opis"],
                                               target=kw)
            if tekst:
                st.code(tekst, language=None, wrap_lines=True)

# ---------------- ryzyka ----------------
if w["ryzyka"]:
    st.warning("**Na co uważać:** " + " · ".join(w["ryzyka"]), icon=":material/warning:")

# ---------------- gdzie jest ta cena na rynku ----------------
if m and (m.get("ceny_sprzedazy") or m.get("ceny_ofert")):
    sp = pd.Series(m.get("ceny_sprzedazy") or [], dtype=float)
    of = pd.Series(m.get("ceny_ofert") or [], dtype=float)
    wsz = pd.concat([sp, of])
    znaczniki = [("opłaca się do", docel, "var(--acc)", True, False) if docel and docel < cena else None,
                 ("realna cena", m.get("cena_sprzedazy"), "var(--good)", False, False),
                 ("ta oferta", cena, "var(--ink)", True, True),
                 ("mediana ofert", m.get("mediana_ofert"), "var(--warn)", False, False)]
    znaczniki = [z for z in znaczniki if z and z[1]]
    lo = min(wsz.quantile(.05), *[z[1] for z in znaczniki]) * 0.95
    hi = max(wsz.quantile(.95), *[z[1] for z in znaczniki]) * 1.05
    x = lambda v: max(0.0, min(100.0, (v - lo) / (hi - lo) * 100)) if hi > lo else 50.0   # noqa: E731
    pas = (f'<div class="q" style="left:{x(sp.quantile(.25)):.1f}%;width:{x(sp.quantile(.75)) - x(sp.quantile(.25)):.1f}%"'
           f' title="połowa sprzedaży mieściła się w tym przedziale"></div>' if len(sp) >= 4 else "")
    # 28.11: na pasku same kreski, podpisy w legendzie pod spodem (na telefonie podpisy nachodziły na siebie)
    zn = "".join(f'<div class="z" style="left:{x(v):.1f}%;top:{14 if ta else 20}px"><i style="width:{5 if ta else 3}px;'
                 f'height:{36 if ta else 24}px;background:{k}"></i></div>' for lab, v, k, gora, ta in znaczniki)
    leg = "".join(f'<span class="lg"><i style="background:{k}"></i>{e(lab)} <b>{W.zl(v)}</b></span>'
                  for lab, v, k, gora, ta in znaczniki)
    zd = []
    if m.get("taniej_sprzedanych_proc") is not None:
        zd.append(f"taniej sprzedało się <b>{m['taniej_sprzedanych_proc']}%</b> egzemplarzy")
    zd.append(f"teraz <b>{m['taniej_ofert']}</b> tańszych ofert tego modelu" if m["taniej_ofert"]
              else "to <b>najtańsza</b> oferta tego modelu teraz")
    st.html(f'<div class="pg-sec"><div style="display:flex;flex-wrap:wrap;align-items:baseline;gap:6px 14px">'
            f'<h2 class="pg-h">Gdzie jest ta cena na rynku</h2><span class="pg-hs">{" · ".join(zd)}</span></div>'
            f'<div class="pg-bar"><div class="t"></div>{pas}{zn}</div>'
            f'<div class="pg-sk"><span>{W.zl(lo)}</span><span>{W.zl(hi)}</span></div>'
            f'<div class="pg-leg">{leg}</div></div>')

# ---------------- rynek modelu ----------------
if m:
    st.html(f'<h2 class="pg-h" style="margin-top:6px">Rynek {e(W.nazwa_produktu(m))}</h2>')
    md = m.get("mediana_dni_do_sprzedazy")
    s60 = m.get("sprzedazy_60d")
    kafle = [("Realna cena sprzedaży", W.zl(m.get("cena_sprzedazy"))),
             (f"Sprzedanych {okres}", f"{s60:.0f}" if s60 is not None else "—"),
             ("Schodzi średnio w", f"{md:.1f} dnia".replace(".", ",") if md is not None else "—"),
             ("Ofert teraz", str(m.get("ofert_teraz") or 0))]
    st.html('<div class="pg-kaf">' + "".join(f"<div><small>{a}</small><b>{v}</b></div>" for a, v in kafle) + "</div>")
    tansze = sorted([k for k in m["konkurencja"] if (k.get("cena") or 0) < cena], key=lambda k: k["cena"])
    l1, l2 = st.columns(2, gap="medium")
    l1.html(f'<div class="pg-li"><div class="h">Najtańsze teraz <span>({min(6, len(tansze))} z {max(m.get("taniej_ofert") or 0, len(tansze))})</span></div>'
            + ("".join(f'<a href="{W.link_oferty(k["id"], *Z_)}" {W.cel()}><span style="min-width:0">'
                       f'<span class="n">{e(k["tytul"])}</span><span class="m">{e(k.get("miasto") or "")} · '
                       f'{({"Vinted": "Vinted", "Allegro Lokalnie": "Wysyłka Allegro"}.get(C.serwis(k.get("link")), "Przesyłka OLX")) if k.get("przesylka") else "odbiór"}</span></span>'
                       f'<span class="c">{W.zl(k["cena"])}</span></a>' for k in tansze[:6])
               or '<div class="r"><span class="m">Brak tańszych ofert – ta jest najtańsza.</span><span></span></div>')
            + "</div>")
    sprz = m["sprzedaze"]

    def _sprz_opis(s: dict) -> str:
        kiedy = pd.to_datetime(s.get("kiedy"), utc=True, errors="coerce")
        wykryto = pd.to_datetime(s.get("wykryto"), utc=True, errors="coerce")
        if pd.notna(kiedy) and pd.notna(wykryto) and (wykryto - kiedy) > pd.Timedelta(days=1):   # Z-4.2: przedział
            data = (f"zniknęła między {kiedy.tz_convert('Europe/Warsaw'):%d.%m} "
                    f"a {wykryto.tz_convert('Europe/Warsaw'):%d.%m}")
        else:
            data = f"{kiedy.tz_convert('Europe/Warsaw'):%d.%m}" if pd.notna(kiedy) else ""
        czesci = [data,
                  (s.get("stan") or "").lower(),
                  f"wisiała {s['dni_na_olx']:.0f} dni" if s.get("dni_na_olx") else ""]
        return " · ".join(c for c in czesci if c)

    l2.html(f'<div class="pg-li"><div class="h">Ostatnie sprzedaże <span>({(s60 or len(sprz)):.0f} {okres})</span></div>'
            + ("".join(f'<div class="r"><span class="m" style="color:var(--ink)">{e(_sprz_opis(s))}</span>'
                       f'<span class="c">{W.zl(s["cena"])}</span></div>' for s in sprz[:6])
               or '<div class="r"><span class="m">Brak sprzedaży w naszej bazie.</span><span></span></div>')
            + "</div>")
    # Z-5.3 (GL-10): wykresy i tabele liczone dopiero po otwarciu (on_change="rerun" -> `.open`), jak serie w Ofertach;
    # zwinięty expander nic nie wysyła do przeglądarki („rozwiń wszystko” = wykresy tylko tu, nie przy każdym wejściu)
    ex_w = st.expander("Wykresy: ceny na rynku i cena w czasie", icon=":material/show_chart:", key=f"pg_wyk_{oid}",
                       on_change="rerun")
    with ex_w:
        if ex_w.open is not False:                # None = bez śledzenia stanu: liczymy jak dawniej
            W.wykres_rynku(m, cena)
            W.wykres_trendu(m)
            n_spr = round(s60) if s60 else len(sprz)
            n_inne = len(m.get("ceny_ofert") or [])
            t1, t2 = st.tabs([f"Ostatnie {len(sprz)} z {n_spr} sprzedaży" if n_spr > len(sprz) else f"Sprzedaże ({len(sprz)})",
                              f"Inne oferty ({n_inne}) – pierwsze {len(m['konkurencja'])}" if n_inne > len(m["konkurencja"])
                              else f"Inne oferty ({n_inne})"])
            with t1:
                W.tabela_sprzedazy(m)
            with t2:
                W.tabela_ofert(m["konkurencja"], z=Z_[0], zk=Z_[1])
else:
    st.info("Bot nie rozpoznał modelu tej oferty, więc nie ma z czym porównać (sprawdź tytuł i opis).")

# ---------------- opis, jak bot liczył, agent AI ----------------
a, b2 = st.columns(2, gap="medium")
with a:
    with st.expander("Opis sprzedawcy", expanded=True, icon=":material/description:"):
        st.text(o["opis"][:3000] or "(brak opisu)")
        s = [f"Sprzedawca: {o.get('sprzedawca') or '—'} ({'firma' if o.get('firma') else 'prywatny'})"]
        if o.get("ofert_sprzedawcy"):
            s.append(f"{o['ofert_sprzedawcy']} ogłoszeń w naszych działach")
        st.caption(" · ".join(s))
with b2:
    with st.expander("Jak bot policzył „sprzedamy za”", icon=":material/calculate:"):
        for p in w["poziomy"]:
            st.markdown(f"- poziom **{p.get('poziom')}**: {W.zl(p.get('wartosc'))} (z {p.get('ofert', 0):.0f} porównań)")
        if w["korekty"]:
            st.markdown("Korekty: " + ", ".join(w["korekty"]))
        st.caption(f"Źródło: {'realne sprzedaże' if w.get('zrodlo') == 'sprzedaz' else 'ceny ofert (mało sprzedaży)'}"
                   f" · dostawa: {w.get('dostawa') or '—'}")
        if o["cechy"]:
            st.caption("Rozpoznane: " + " · ".join(f"{k}: {v}" for k, v in list(o["cechy"].items())[:10]))
        if len(hist) > 1:
            h = pd.DataFrame(hist)
            h["kiedy"] = pd.to_datetime(h.kiedy, utc=True, errors="coerce").dt.tz_convert("Europe/Warsaw").dt.strftime("%d.%m")
            st.caption("Historia ceny: " + " → ".join(f"{W.zl(c)} ({k})" for k, c in zip(h.kiedy, h.cena)))
    if d["ai"]:
        ai = d["ai"]
        with st.expander(f"Agent AI: {ai.get('werdykt', '')}", icon=":material/smart_toy:"):
            if ai.get("uzasadnienie"):
                st.markdown(ai["uzasadnienie"])
            for key, lab in (("ryzyka", "Ryzyka"), ("wady", "Wady"), ("pytania_do_sprzedawcy", "Zapytaj sprzedawcę")):
                if ai.get(key):
                    st.markdown(f"*{lab}:*\n" + "\n".join(f"- {x}" for x in ai[key]))
            if ai.get("proponowana_cena_zl"):
                st.caption(f"Agent proponuje cenę: {W.zl(ai['proponowana_cena_zl'])}")
