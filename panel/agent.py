"""🤖 Filtracja Agenta – czat z agentem AI nastawionym na ZYSK TERAZ (src/agent_czat.py, lista okazji: src/okazje.py).

Agent zaczyna od okazji (kupuj / do negocjacji, zysk ostrożny po rabacie i prowizji z transakcji firmy, kiedy oferta była
ostatnio widziana jako aktywna), sprawdza opisy czołówki i odpowiada: kupuj teraz / negocjuj / uważaj. Płatne zapytania
(DeepSeek) – koszt każdej odpowiedzi pod nią, wliczany do wspólnego dziennego limitu AI.
"""
import sqlite3

import pandas as pd
import streamlit as st

from panel import common as C
from src import agent_czat, llm, okazje, sprawdzanie
from src import db as dbmod

C.setup()
C.header("Filtracja Agenta", "Agent szuka zysku teraz: co kupić od razu, co negocjować i na co uważać")

PODPOWIEDZI = {
    "🔥 Najlepsze okazje teraz": "Znajdź najlepsze okazje do kupienia TERAZ we wszystkich działach. Sprawdź opisy "
                                "czołówki i podaj: co kupić od razu, co negocjować (za ile) i na co uważać.",
    "⚡ Szybki obrót": "Które okazje są na modelach, które sprzedają się najszybciej? Chcę kupić teraz i sprzedać "
                      "w kilka dni – podaj zysk ostrożny i jak szybko model schodzi.",
    "💰 Najwyższy zwrot do 1000 zł": "Mam do 1000 zł na jeden zakup. Które oferty dają teraz najwyższy zwrot "
                                     "w procentach? Sprawdź opisy najlepszych.",
    "🤝 Do negocjacji": "Które oferty są opłacalne dopiero po negocjacji? Dla każdej: ile zaproponować, zysk przy tej "
                       "cenie i jeden argument do rozmowy ze sprzedawcą.",
    "🎮 Karty: półki cenowe": "Karty graficzne: rozpisz półki cenowe, w każdej 2–4 modele z realną ceną sprzedaży "
                             "i jak szybko schodzą, na co uważać i najlepsze oferty teraz.",
}


@st.cache_data(ttl=60, show_spinner=False)
def dane_wiek_h() -> float | None:
    """Ile godzin temu najstarszy dział miał ostatnią aktualizację."""
    with C.connect() as c:
        d = okazje.dane_z(c)
    ts = [pd.Timestamp(t) for p, t in d.items() if p in agent_czat.DZIALY and t]
    return (pd.Timestamp.now(tz="UTC") - min(ts)).total_seconds() / 3600 if ts else None


wiek = dane_wiek_h()
if wiek is not None and wiek > 2:
    st.warning(f"Dane działów są sprzed **{wiek:.0f} h** – opłacalne oferty znikają z OLX w godzinę-dwie, więc część "
               "propozycji agenta może już nie istnieć. Otwórz kartę olx.pl ze skryptem Tampermonkey: bot odświeży "
               "dane i sam sprawdzi, czy opłacalne oferty jeszcze są (co pół godziny).", icon="⏳")

if "agent_hist" not in st.session_state:
    st.session_state.agent_hist = []          # [{"role", "content", "narzedzia"?, "koszt"?}]
hist = st.session_state.agent_hist

ok_ai, why = llm.available()
spent = C.ai_spent_today() or 0.0
limit = float(sprawdzanie._cfg().get("auto_limit_usd_dzien", 1.0))
top = st.columns([4, 1], vertical_alignment="center")
pl = lambda x, n: f"{x:.{n}f}".replace(".", ",")
top[0].caption(f"Dziś AI: {pl(spent, 3)} $ z limitu {pl(limit, 2)} $ · odpowiedź zwykle 0,01–{pl(agent_czat.EST_USD + 0.01, 2)} $ i do minuty · "
               f"zysk ostrożny = po rabacie przy sprzedaży {pl(okazje.RABAT_SPRZEDAZY * 100, 1)}% i prowizji "
               f"{pl(okazje.PROWIZJA * 100, 0)}% (z transakcji firmy)")
if top[1].button("🗑️ Nowa rozmowa", width="stretch", disabled=not hist):
    st.session_state.agent_hist = []
    st.rerun()
if not ok_ai:
    st.warning(why)

for m in hist:
    with st.chat_message(m["role"], avatar="🧑" if m["role"] == "user" else "🤖"):
        st.markdown(m["content"])
        if m.get("narzedzia") is not None:
            used = ", ".join(dict.fromkeys(agent_czat.TOOL_LABELS.get(t["narzedzie"], t["narzedzie"])
                                           for t in m["narzedzia"])) or "bez narzędzi"
            st.caption(f"sprawdził: {used} · {m.get('koszt', 0):.4f} $".replace(".", ","))

pick = None
if not hist:
    st.markdown("##### Od czego zacząć")
    pick = st.pills("Podpowiedzi", list(PODPOWIEDZI), label_visibility="collapsed", key="agent_pill")
q = st.chat_input("Zapytaj, np. „karty do 1000 zł, które szybko się sprzedają”", disabled=not ok_ai)
question = q or (PODPOWIEDZI[pick] if pick else None)

if question:
    if spent >= limit:
        st.error(f"Dzienny limit AI ({limit:.2f} $) wykorzystany – czat wróci jutro albo po podniesieniu limitu "
                 "(config.yaml → ai.auto_limit_usd_dzien).")
        st.stop()
    try:
        conn = dbmod.connect(C.DB)
        conn.execute("BEGIN IMMEDIATE")
        conn.rollback()
    except sqlite3.Error:
        st.warning("Ta wersja panelu jest tylko do odczytu – czat działa w panelu na komputerze z bazą.")
        st.stop()
    with st.chat_message("user", avatar="🧑"):
        st.markdown(question)
    with st.chat_message("assistant", avatar="🤖"):
        status = st.status("Agent przegląda dane…", expanded=False)

        def on_tool(name, args):
            a = ", ".join(f"{k}={v}" for k, v in args.items())
            status.update(label=f"{agent_czat.TOOL_LABELS.get(name, name)}: {a}"[:120])
            status.write(f"{agent_czat.TOOL_LABELS.get(name, name)} · {a}")

        try:
            prev = [{"role": m["role"], "content": m["content"]} for m in hist]
            res = agent_czat.answer(conn, C.load_offers(), prev, question, kto=st.session_state.get("ja", ""),
                                    on_tool=on_tool)
        except RuntimeError as e:
            status.update(label="Błąd", state="error")
            st.error(str(e))
            st.stop()
        finally:
            conn.close()
        status.update(label=f"Sprawdzono: {len(res['narzedzia'])} zapytań do danych", state="complete")
    hist += [{"role": "user", "content": question},
             {"role": "assistant", "content": res["odpowiedz"], "narzedzia": res["narzedzia"], "koszt": res["koszt_usd"]}]
    C.ai_spent_today.clear()
    st.session_state.pop("agent_pill", None)
    st.rerun()
