"""📘 Przewodnik po stronie (28.11) – projekt „Przewodnik” w Claude Design.

Każda sekcja: makieta ekranu z numerami (HTML/CSS, w kolorach motywu) + objaśnienie numerów + wskazówki.
Zrzuty: docs/przewodnik/<id sekcji>*.png (robione skryptem Playwright na lokalnej stronie) – nad schematem.
"""
from __future__ import annotations

from pathlib import Path

import streamlit as st


ZRZUTY = Path(__file__).resolve().parent.parent / "docs" / "przewodnik"

CSS = """<style>
.pw{--pw-r:14px;font-family:var(--body,Inter,system-ui,sans-serif);color:var(--ink);line-height:1.55}
.pw *{box-sizing:border-box}
.pw-hero{border:1px solid var(--line);border-radius:18px;padding:26px 28px;display:flex;flex-wrap:wrap;gap:18px 32px;align-items:center;
  background:linear-gradient(120deg,var(--card) 0%,var(--card) 50%,color-mix(in srgb,var(--acc) 12%,var(--card)) 100%)}
.pw-hero h1{margin:0;font:700 32px/1.1 var(--head,'Space Grotesk',sans-serif);letter-spacing:-.025em}
.pw-hero p{margin:8px 0 0;color:var(--muted);font-size:14.5px;max-width:640px}
.pw-eb{font-size:11.5px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:var(--acc)}
.pw-steps{display:grid;grid-template-columns:repeat(3,minmax(150px,1fr));gap:10px;flex:1;min-width:300px}
.pw-step{background:var(--soft);border-radius:12px;padding:12px 14px;font-size:12.5px;color:var(--muted)}
.pw-step b{display:block;font:600 14px var(--head,'Space Grotesk',sans-serif);color:var(--ink);margin-bottom:2px}
.pw-toc{display:flex;flex-wrap:wrap;gap:6px;margin:16px 0 6px}
.pw-toc a{display:inline-flex;align-items:center;gap:6px;height:32px;padding:0 12px;border-radius:99px;border:1px solid var(--line);
  background:var(--card);color:var(--ink);font-size:12.5px;font-weight:600;text-decoration:none}
.pw-toc a:hover{border-color:var(--acc);text-decoration:none}
.pw-sec{margin-top:26px;scroll-margin-top:70px}
.pw-sh{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap;margin-bottom:12px}
.pw-sh h2{margin:0;font:700 23px var(--head,'Space Grotesk',sans-serif);letter-spacing:-.02em}
.pw-sh .gdzie{font-size:12px;color:var(--muted);border:1px solid var(--line);border-radius:99px;padding:2px 10px}
.pw-lead{margin:0 0 14px;color:var(--muted);font-size:14px;max-width:900px}
.pw-grid{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,1fr);gap:18px;align-items:start}
.pw-shot{border:1px solid var(--line);border-radius:var(--pw-r);background:var(--soft);padding:14px;position:relative;
  box-shadow:var(--shadow)}
.pw-shot img{width:100%;border-radius:10px;display:block}
.pw-cap{font-size:11px;color:var(--muted);margin-top:8px;text-align:right}
.pw-n{display:inline-grid;place-items:center;width:20px;height:20px;border-radius:50%;background:var(--acc);color:#fff;
  font:700 11px var(--body,Inter,sans-serif);flex:none;box-shadow:0 0 0 3px color-mix(in srgb,var(--acc) 25%,transparent)}
.pw-list{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:10px}
.pw-list li{display:flex;gap:10px;font-size:13.5px}
.pw-list li b{color:var(--ink)}
.pw-tip{margin-top:12px;border-radius:12px;padding:10px 14px;font-size:13px;background:var(--acc-soft);border:1px solid color-mix(in srgb,var(--acc) 30%,transparent)}
.pw-tip.warn{background:color-mix(in srgb,#F59E0B 12%,var(--card));border-color:color-mix(in srgb,#F59E0B 35%,transparent)}
/* makiety */
.mk{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px;font-size:11.5px;display:flex;flex-direction:column;gap:8px}
.mk-row{display:flex;gap:6px;align-items:center;flex-wrap:wrap}
.mk-chip{height:22px;padding:0 9px;border-radius:99px;border:1px solid var(--line);display:inline-flex;align-items:center;gap:5px;font-weight:600;white-space:nowrap}
.mk-chip.on{background:var(--acc);border-color:var(--acc);color:#fff}
.mk-chip code{font:600 10px var(--mono,monospace);background:var(--soft);color:var(--muted);border-radius:99px;padding:0 5px}
.mk-chip.on code{background:rgba(255,255,255,.25);color:#fff}
.mk-trk{display:inline-flex;background:var(--soft);border:1px solid var(--line);border-radius:8px;padding:2px;gap:2px}
.mk-trk span{padding:2px 8px;border-radius:6px;color:var(--muted);font-weight:600}
.mk-trk span.on{background:var(--card);color:var(--ink);box-shadow:0 1px 2px rgba(0,0,0,.15)}
.mk-in{flex:1;min-width:80px;height:24px;border:1px solid var(--line);border-radius:7px;padding:0 8px;display:flex;align-items:center;color:var(--muted);background:var(--soft)}
.mk-hero{border:1px solid var(--line);border-radius:9px;padding:9px 10px;display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;
  background:linear-gradient(120deg,var(--card),color-mix(in srgb,var(--acc) 10%,var(--card)))}
.mk-hero .t{font:700 14px var(--head,'Space Grotesk',sans-serif)}
.mk-hero .e{font-size:9px;font-weight:700;color:var(--good);letter-spacing:.04em;text-transform:uppercase}
.mk-k{display:flex;gap:5px}.mk-k div{background:var(--soft);border-radius:6px;padding:3px 7px;font:600 11px var(--mono,monospace)}
.mk-tb{width:100%;border-collapse:collapse;font-size:10.5px}
.mk-tb th{text-align:left;color:var(--muted);font-weight:600;padding:4px 5px;border-bottom:1px solid var(--line);white-space:nowrap}
.mk-tb td{padding:5px;border-bottom:1px solid var(--line);white-space:nowrap}
.mk-tb tr.top td{background:color-mix(in srgb,#F59E0B 13%,var(--card))}
.mk-tb .g{color:var(--good);font-weight:700}.mk-tb .m{color:var(--muted)}
.mk-ph{width:26px;height:18px;border-radius:4px;background:linear-gradient(135deg,var(--line2),var(--soft))}
.mk-exp{border:1px solid var(--line);border-radius:8px;padding:6px 9px;display:flex;justify-content:space-between;font-weight:600}
.mk-card{border:1px solid var(--line);border-radius:9px;padding:9px;display:flex;flex-direction:column;gap:4px}
.mk-big{font:700 15px var(--mono,monospace)}
.mk-btn{height:24px;border-radius:7px;display:inline-flex;align-items:center;justify-content:center;padding:0 10px;font-weight:700;font-size:10.5px;
  border:1px solid var(--line);background:var(--card)}
.mk-btn.p{background:var(--acc);border-color:var(--acc);color:#fff}
.mk-side{display:grid;grid-template-columns:120px 1fr;gap:10px}
.mk-menu{background:var(--soft);border-radius:8px;padding:8px;display:flex;flex-direction:column;gap:4px;font-weight:600}
.mk-menu span{padding:3px 6px;border-radius:6px}.mk-menu .on{background:var(--acc-soft);color:var(--acc)}
.mk-menu .sec{font-size:8.5px;letter-spacing:.06em;color:var(--muted);text-transform:uppercase;padding:4px 6px 0}
.mk-bar{height:8px;border-radius:99px;background:linear-gradient(90deg,#1E9E57,#F59E0B 60%,#D63B3B);position:relative;margin:8px 0 4px}
.mk-bar i{position:absolute;top:-4px;width:3px;height:16px;border-radius:2px;background:var(--ink)}
.mk-pin{display:flex;flex-direction:column;align-items:center;gap:8px;background:#090C11;color:#EEF1F5;border-radius:10px;padding:16px}
.mk-pin .c{display:flex;gap:6px}.mk-pin .c span{width:22px;height:26px;border-radius:6px;border:1.5px solid #6E9BFF;display:grid;place-items:center}
.mk-pin .c span:after{content:"";width:6px;height:6px;border-radius:50%;background:#EEF1F5}
.mk-pin .k{display:grid;grid-template-columns:repeat(3,28px);gap:6px}.mk-pin .k span{width:28px;height:28px;border-radius:50%;
  background:rgba(255,255,255,.06);border:1px solid #232A36;display:grid;place-items:center;font-weight:600}
.mk-ph2{height:90px;border-radius:8px;background:linear-gradient(135deg,var(--line2),var(--soft))}
.mk-chart{height:70px;border-radius:8px;background:
  linear-gradient(transparent 0 0),repeating-linear-gradient(90deg,transparent 0 22px,var(--line) 22px 23px),var(--soft);position:relative;overflow:hidden}
.mk-chart svg{position:absolute;inset:0;width:100%;height:100%}
.pw-gl{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:10px}
.pw-gl div{border:1px solid var(--line);border-radius:12px;padding:10px 13px;background:var(--card);font-size:13px;color:var(--muted)}
.pw-gl b{display:block;color:var(--ink);font-size:13.5px;margin-bottom:2px}
.pw-faq details{border:1px solid var(--line);border-radius:12px;padding:10px 14px;background:var(--card);margin-bottom:8px}
.pw-faq summary{cursor:pointer;font-weight:600;font-size:14px}
.pw-faq p{margin:8px 0 0;font-size:13.5px;color:var(--muted)}
@media (max-width:820px){.pw-grid{grid-template-columns:1fr}.pw-steps{grid-template-columns:1fr}.pw-hero{padding:18px}
  .pw-hero h1{font-size:25px}.mk-side{grid-template-columns:1fr}.mk-tb .x{display:none}}
</style>"""


def n(i: int) -> str:
    return f'<span class="pw-n">{i}</span>'


def lista(pozycje: list[tuple[str, str]]) -> str:
    return '<ol class="pw-list">' + "".join(f"<li>{n(i)}<span><b>{t}</b> – {o}</span></li>"
                                             for i, (t, o) in enumerate(pozycje, 1)) + "</ol>"


T_SWIEZE = f"""<div class="mk">
  <div class="mk-hero"><div><div class="e">● Na żywo · aktualizacja 13:16 · 12 min temu</div><div class="t">Świeże ogłoszenia {n(1)}</div></div>
    <div class="mk-k"><div>239</div><div style="color:var(--good)">63</div><div style="color:var(--warn)">+984 zł</div><div style="color:var(--acc)">177</div></div></div>
  <div class="mk-row"><span class="mk-trk"><span>6 h</span><span>24 h</span><span class="on">48 h</span><span>7 dni</span></span>{n(2)}
    <span class="mk-chip">Wszystkie <code>1337</code></span><span class="mk-chip on">🎮 Karty <code>239</code></span><span class="mk-chip">💽 Dyski <code>218</code></span>{n(3)}</div>
  <div class="mk-row"><span class="mk-in">Szukaj: tytuł, model, miasto</span><span class="mk-in">Przesyłka lub Warszawa ▾</span>
    <span class="mk-in">Największy zarobek ▾</span><span class="mk-in" style="flex:.4">cena od</span>{n(4)}</div>
  <div class="mk-row"><span class="mk-trk"><span class="on">📂 Grupami</span><span>📋 Lista</span></span>{n(5)}</div>
  <div class="mk-exp"><span>▾ RTX 40 · 38 ofert · od 890 zł · max zarobek +984 zł</span>{n(6)}</div>
  <table class="mk-tb"><tr><th>🔍</th><th></th><th>Oferta</th><th>Cena</th><th>Zarobek</th><th class="x">Sprzedamy za</th><th class="x">Vs rynek</th><th>Dostawa</th></tr>
    <tr class="top"><td>🔍 {n(7)}</td><td><div class="mk-ph"></div></td><td>MSI RTX 4070 Ti Ventus 12GB</td><td>1 500 zł</td><td class="g">+984 zł</td><td class="x">2 499 zł</td><td class="x">−39%</td><td>📦 OLX</td></tr>
    <tr><td>🔍</td><td><div class="mk-ph"></div></td><td>Gigabyte RTX 4060 8GB</td><td>950 zł</td><td class="g">+86 zł</td><td class="x">1 080 zł</td><td class="x">−8%</td><td>📍 Warszawa</td></tr>
    <tr><td>🔍</td><td><div class="mk-ph"></div></td><td>RTX 4070 Super · ×3 ogłoszeń (duplikaty)</td><td>2 300 zł</td><td class="m">−40 zł</td><td class="x">2 290 zł</td><td class="x">+2%</td><td>odbiór</td></tr></table>
  <div class="mk-row" style="justify-content:space-between"><span class="m" style="color:var(--muted)">Kliknięty wiersz → karta oferty pod tabelą {n(8)}</span></div>
</div>"""

T_SZUKAJ = f"""<div class="mk">
  <div class="mk-row"><span class="mk-in" style="height:32px;font-size:13px;color:var(--ink)">🔎 rtx 3060</span>{n(1)}</div>
  <div class="mk-row"><span class="mk-chip">RTX 3060 12GB</span><span class="mk-chip">RTX 3060 Ti 8GB</span>{n(2)}</div>
  <div class="mk-row"><span class="mk-chip on">Wszystkie <code>96</code></span><span class="mk-chip">🎮 Karty <code>91</code></span><span class="mk-chip">🖥️ Komputery <code>5</code></span>{n(3)}</div>
  <div class="mk-row"><span class="mk-chip">📦 Przesyłka OLX</span><span class="mk-chip">📍 Warszawa</span><span class="mk-chip">Ostatnie 24 h</span><span class="mk-chip">Zarobek od 50 zł</span>{n(4)}</div>
  <div class="mk-row" style="border:1px solid var(--line);border-radius:8px;padding:6px"><span class="mk-in">VRAM ▾</span><span class="mk-in">Producent ▾</span>{n(5)}</div>
  <div class="mk-row"><div class="mk-card" style="flex:1"><b>RTX 3060 12GB</b><span style="color:var(--muted)">sprzedaje się za ok. 1 250 zł · 82 w 60 dni</span></div>
    <div class="mk-card" style="flex:1"><b>RTX 3060 Ti</b><span style="color:var(--muted)">ok. 1 150 zł · 47 w 60 dni</span></div>{n(6)}</div>
  <table class="mk-tb"><tr><th>🔍</th><th>Oferta</th><th>Cena</th><th>Zarobek</th></tr><tr><td>🔍</td><td>RTX 3060 12GB Gaming OC</td><td>990 zł</td><td class="g">+170 zł</td></tr></table>
</div>"""

T_PODGLAD = f"""<div class="mk">
  <div class="mk-row" style="justify-content:space-between"><span>← Wróć</span><span style="color:var(--muted)">Karty graficzne · Łódź · 📦 Przesyłka OLX</span></div>
  <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px">
    <div><div class="mk-ph2"></div><div class="mk-row" style="margin-top:6px">{n(1)}<span style="color:var(--muted)">zdjęcia z ogłoszenia</span></div></div>
    <div class="mk-card"><b>ASUS Dual RTX 5070 OC 12GB</b><div class="mk-row"><div><div style="color:var(--muted)">Zapłacimy</div><div class="mk-big">1 814 zł</div></div>
      <div><div style="color:var(--muted)">Sprzedamy za</div><div class="mk-big">3 300 zł</div></div><div><div style="color:var(--muted)">Zarobek</div><div class="mk-big" style="color:var(--good)">+1 486</div></div>{n(2)}</div>
      <span style="color:var(--muted)">Opłaca się od ceny ≤ 2 900 zł</span>
      <div class="mk-row"><span class="mk-btn p">Otwórz na OLX ↗</span><span class="mk-btn">Profil produktu</span>{n(3)}</div></div></div>
  <div class="mk-exp"><span>✉ Wiadomość do sprzedawcy – propozycja ok. 1 530 zł</span>{n(4)}</div>
  <div class="pw-tip warn" style="margin:0;padding:6px 10px;font-size:11px">Na co uważać: nowe konto sprzedawcy · brak zdjęcia działania {n(5)}</div>
  <div><div class="mk-bar"><i style="left:22%"></i><i style="left:58%"></i></div><span style="color:var(--muted)">Pasek cen: ta oferta na tle rynku {n(6)}</span></div>
  <div class="mk-row"><div class="mk-card" style="flex:1"><b>Tańsze oferty teraz</b><span style="color:var(--muted)">od 1 650 zł · 4 oferty</span></div>
    <div class="mk-card" style="flex:1"><b>Ostatnie sprzedaże</b><span style="color:var(--muted)">3 200 · 3 350 · 3 290 zł</span></div>{n(7)}</div>
  <div class="mk-exp"><span>▸ Wykresy · Opis · Jak bot to policzył</span>{n(8)}</div>
</div>"""

T_PRODUKT = f"""<div class="mk">
  <div class="mk-hero"><div class="t">RTX 3060 12GB {n(1)}</div><div class="mk-k"><div>1 250 zł</div><div>82 / 60 dni</div></div></div>
  <div class="mk-row"><div class="mk-card" style="flex:1"><b>Ceny sprzedaży</b><span style="color:var(--muted)">mediana · rozrzut · trend</span></div>
    <div class="mk-card" style="flex:1"><b>Oferty teraz</b><span style="color:var(--muted)">ile · najtańsza · mediana</span></div>
    <div class="mk-card" style="flex:1"><b>Jak się sprzedaje</b><span style="color:var(--muted)">tempo · dni do sprzedaży</span></div>{n(2)}</div>
  <div class="mk-row"><div class="mk-chart" style="flex:1"><svg viewBox="0 0 100 40" preserveAspectRatio="none"><polyline fill="none" stroke="var(--acc)" stroke-width="1.5" points="0,28 15,25 30,27 45,20 60,22 75,16 100,18"/></svg></div>
    <div class="mk-chart" style="flex:1"><svg viewBox="0 0 100 40" preserveAspectRatio="none"><g fill="var(--good)"><rect x="5" y="20" width="9" height="20"/><rect x="25" y="12" width="9" height="28"/><rect x="45" y="24" width="9" height="16"/><rect x="65" y="8" width="9" height="32"/><rect x="85" y="16" width="9" height="24"/></g></svg></div>{n(3)}</div>
  <table class="mk-tb"><tr><th>Sprzedano</th><th>Tytuł</th><th>Cena</th></tr><tr><td>27.11</td><td>RTX 3060 12GB Gaming X</td><td>1 230 zł</td></tr></table>{n(4)}
</div>"""

T_EKW = f"""<div class="mk">
  <div class="mk-row"><span class="mk-chip on">Na stanie <code>14</code></span><span class="mk-chip">Niewystawione <code>5</code></span><span class="mk-chip">Wystawione <code>8</code></span>
    <span class="mk-chip">Sprzedane <code>31</code></span>{n(1)}<span style="margin-left:auto" class="mk-btn p">+ Dodaj {n(2)}</span></div>
  <table class="mk-tb"><tr><th>Nazwa</th><th>Status</th><th>Kupione za</th><th class="x">Wystawione za</th><th>Zysk</th></tr>
    <tr style="outline:2px solid var(--acc)"><td>RTX 3070 Gaming OC</td><td>wystawione</td><td>1 050 zł</td><td class="x">1 390 zł</td><td class="g">+340 zł</td></tr>
    <tr><td>Ryzen 5 5600</td><td>w magazynie</td><td>280 zł</td><td class="x">—</td><td class="m">—</td></tr></table>{n(3)}
  <div class="mk-row"><span class="mk-btn">Sprzedane</span><span class="mk-btn">Edytuj</span><span class="mk-btn">Rezerwacja</span><span class="mk-btn">Zwrot / strata</span><span class="mk-btn">Usuń</span>{n(4)}</div>
  <div class="mk-row"><div class="mk-k"><div>kapitał w towarze 6 420 zł</div><div style="color:var(--good)">zysk 30 dni +2 180 zł</div></div>{n(5)}</div>
  <div class="mk-exp"><span>▸ Dodatki: Excel · Kapitał startowy · Wycena bota · Historia zmian</span>{n(6)}</div>
</div>"""

T_STAT = f"""<div class="mk">
  <div class="mk-row"><span class="mk-chip on">Karty</span><span class="mk-chip">Dyski</span><span class="mk-chip">RAM</span>{n(1)}
    <span class="mk-trk" style="margin-left:auto"><span>7 dni</span><span class="on">30 dni</span><span>90 dni</span><span>Całość</span></span>{n(2)}</div>
  <div class="mk-row"><span class="mk-chip on">🏆 Co się sprzedaje</span><span class="mk-chip">📦 Podaż i popyt</span><span class="mk-chip">💰 Ceny i okazje</span><span class="mk-chip">🔄 Ruch na rynku</span>{n(3)}</div>
  <div class="mk-chart" style="height:90px"><svg viewBox="0 0 100 40" preserveAspectRatio="none"><polyline fill="none" stroke="var(--acc)" stroke-width="1.4" points="0,30 10,26 20,28 30,22 40,24 50,18 60,20 70,14 80,17 90,12 100,15"/></svg></div>{n(4)}
</div>"""

T_WYCENY = f"""<div class="mk">
  <div class="mk-row"><span class="mk-chip on">Karty</span><span class="mk-chip">Procesory</span>{n(1)}<span class="mk-trk" style="margin-left:auto"><span class="on">RTX 30</span><span>RTX 40</span><span>RX 6000</span></span>{n(2)}</div>
  <table class="mk-tb"><tr><th>🔍</th><th>Model</th><th>Sprzedaje się za</th><th class="x">Sprzedanych 60 dni</th><th>Ofert teraz</th></tr>
    <tr><td>🔍 {n(3)}</td><td>RTX 3060 12GB</td><td>1 250 zł</td><td class="x">82</td><td>41</td></tr>
    <tr><td>🔍</td><td>RTX 3070 8GB</td><td>1 390 zł</td><td class="x">64</td><td>37</td></tr></table>
  <div class="mk-chart"><svg viewBox="0 0 100 40" preserveAspectRatio="none"><g fill="var(--acc)" opacity=".55"><circle cx="8" cy="22" r="1.4"/><circle cx="20" cy="18" r="1.4"/><circle cx="31" cy="25" r="1.4"/><circle cx="44" cy="20" r="1.4"/><circle cx="58" cy="16" r="1.4"/><circle cx="71" cy="21" r="1.4"/><circle cx="86" cy="17" r="1.4"/></g><polyline fill="none" stroke="var(--acc)" stroke-width="1.2" points="0,22 25,21 50,19 75,19 100,18"/></svg></div>{n(4)}
</div>"""

T_UPDATE = f"""<div class="mk">
  <div class="mk-row"><div class="mk-card" style="flex:1"><b style="color:var(--good)">● Automat w chmurze</b><span style="color:var(--muted)">ostatnio 13:16</span></div>
    <div class="mk-card" style="flex:1"><b>Karty · Dyski · RAM</b><span style="color:var(--muted)">pełny skan: dziś</span></div>{n(1)}</div>
  <div class="mk-exp"><span>Jak zaktualizować oferty – poradnik</span>{n(2)}</div>
  <div class="mk-row" style="background:var(--soft);border-radius:8px;padding:8px;font-family:var(--mono,monospace)">// ==UserScript== Radar OLX v3.1 …<span class="mk-btn" style="margin-left:auto">⧉ kopiuj</span>{n(3)}</div>
</div>"""

T_START = f"""<div class="mk-side">
  <div class="mk-pin"><b>Radar OLX</b><span style="font-size:10px;color:#98A2B3">Wpisz kod zespołu</span><div class="c"><span></span><span></span><span></span></div>
    <div class="k"><span>1</span><span>2</span><span>3</span><span>4</span><span>5</span><span>6</span></div>{n(1)}</div>
  <div class="mk-menu"><div style="display:flex;gap:6px;align-items:center"><b>Radar OLX</b></div>
    <span style="border:1px solid var(--line);background:var(--card)">● dane sprzed 12 min {n(2)}</span>
    <span class="sec">Główne {n(3)}</span><span class="on">Świeże ogłoszenia</span><span>Wszystkie oferty</span><span>Szukaj</span><span>Update danych</span>
    <span class="sec">Więcej</span><span>Nasz Ekwipunek</span><span>Statystyki</span><span>Wyceny OLX</span><span>Przewodnik</span>
    <span class="sec">Motyw · Wyloguj {n(4)}</span></div>
</div>"""

T_TEL = f"""<div class="mk" style="max-width:250px;margin:0 auto;border-radius:22px;padding:14px 10px">
  <div class="mk-hero"><div class="t">Świeże</div><div class="mk-k"><div>239</div><div style="color:var(--good)">63</div></div></div>{n(1)}
  <div class="mk-row" style="flex-wrap:nowrap;overflow:hidden"><span class="mk-chip on">Wszystkie</span><span class="mk-chip">Karty</span><span class="mk-chip">Dyski</span><span class="mk-chip">RAM</span>{n(2)}</div>
  <div class="mk-row"><span class="mk-in">Dostawa ▾</span><span class="mk-in">Sortuj ▾</span>{n(3)}</div>
  <div class="mk-card"><div class="mk-row" style="flex-wrap:nowrap"><div class="mk-ph" style="width:38px;height:30px"></div><div style="flex:1"><b>RTX 4070 Ti Ventus</b><div style="color:var(--muted)">Łódź · 📦</div></div>
    <div style="text-align:right"><b>1 500 zł</b><div style="color:var(--good);font-weight:700">+984</div></div></div></div>{n(4)}
</div>"""

SEKCJE = [
    ("start", "🚀", "Na start: logowanie i menu", "każda strona",
     "Radar co chwilę zbiera ogłoszenia z OLX w pięciu działach (Dyski, Karty, Procesory, RAM, Komputery), wycenia je na "
     "podstawie tego, za ile takie rzeczy naprawdę się sprzedają, i pokazuje, na czym można zarobić.",
     T_START, [("Kod zespołu", "przy pierwszym wejściu na nowym urządzeniu stukasz 3 cyfry (działa też klawiatura). "
                "Dobre pola robią się zielone i od razu wchodzisz; potem urządzenie jest zapamiętane na rok"),
               ("Świeżość danych", "kafelek na górze menu: zielony = dane z ostatnich godzin. Kliknięcie prowadzi do "
                "„Update danych”"),
               ("Główne i Więcej", "na górze 4 strony do codziennej pracy, niżej narzędzia: Ekwipunek, Statystyki, "
                "Wyceny, Przewodnik i Strefa dodatkowa"),
               ("Motyw i Wyloguj", "na dole menu: jasny / ciemny / automatyczny; „Wyloguj” kasuje zapamiętanie urządzenia")],
     "Na telefonie menu chowa się pod ikoną ☰ w lewym górnym rogu."),
    ("swieze", "🔥", "Świeże ogłoszenia", "Główne → Świeże ogłoszenia",
     "Strona startowa. Wszystko, co pojawiło się na OLX w wybranym oknie czasu, od razu z wyceną. To tu szukamy okazji "
     "codziennie.",
     T_SWIEZE, [("Nagłówek", "stan danych (Na żywo / Dane nieświeże) i 4 liczby: ile ogłoszeń w oknie, ile z zarobkiem, "
                 "najlepszy zarobek w tabeli i ile zostało po filtrach"),
                ("Okno czasu", "6 h / 24 h / 48 h / 7 dni – od kiedy ogłoszenie jest wystawione"),
                ("Dział", "chip z liczbą ofert w działe; wybrany jest niebieski. „Wszystkie” = cały rynek"),
                ("Filtry", "szukaj w tytule/modelu/mieście, dostawa (Każda · Przesyłka lub Warszawa · Przesyłka OLX · "
                 "Warszawa), sortowanie (Największy zarobek, Najnowsze, Najtaniej vs rynek, Najtańsze, a w dyskach "
                 "Zł za TB), cena od–do i przełącznik „Tylko z zarobkiem”"),
                ("Grupami / Lista", "po wybraniu działu: Grupami = seria → modele → oferty; Lista = jedna tabela"),
                ("Seria", "rozwiń, żeby zobaczyć modele serii; kliknij model w małej tabeli, a niżej zostaną tylko jego "
                 "oferty. Zwinięte serie nic nie ładują – strona działa szybko"),
                ("Lupa 🔍", "otwiera pełny Podgląd oferty w nowej karcie. Miniatura to pierwsze zdjęcie z ogłoszenia"),
                ("Kliknięcie wiersza", "pokazuje kartę oferty pod tabelą, bez wychodzenia ze strony")],
     "Kolory w tabeli: <b>bursztynowy wiersz = TOP</b> (zarobek ≥ 150 zł albo ≥ 40 zł przy zwrocie ≥ 25%), zielony zarobek "
     "= na plusie, szary = bez zarobku. Oferty z Warszawy i z Przesyłką OLX są zawsze na górze. To samo ogłoszenie "
     "wystawione kilka razy pokazuje się raz, z dopiskiem „×N ogłoszeń (duplikaty)”."),
    ("oferty", "📋", "Wszystkie oferty", "Główne → Wszystkie oferty",
     "To samo co Świeże, ale bez okna czasu – wszystkie aktywne ogłoszenia w bazie (ok. 49 tys.). Filtry, kolory, lupa i "
     "widok Grupami działają identycznie.",
     None, [("Pierwsze 1000", "lista pokazuje najpierw 1000 ofert wg sortowania; przycisk „Pokaż … więcej” dociąga "
             "kolejne"),
            ("Kiedy używać", "gdy szukasz konkretnego modelu niezależnie od daty albo chcesz zobaczyć cały rynek serii")],
     "Zamiast przewijać tysiące wierszy, wybierz dział i widok Grupami – to najszybsza droga do modelu."),
    ("szukaj", "🔎", "Szukaj", "Główne → Szukaj",
     "Wyszukiwarka po wszystkich działach naraz. Wpisz model jak w Google – wielkość liter i spacje nie mają znaczenia "
     "(„rtx3060” = „RTX 3060”).",
     T_SZUKAJ, [("Pole wyszukiwania", "wpisz i naciśnij Enter"),
                ("Podpowiedzi modeli", "modele z naszego cennika pasujące do wpisu – kliknij, żeby zawęzić do jednego"),
                ("Działy", "ile trafień w każdym dziale; kliknij, żeby zostawić jeden"),
                ("Szybkie filtry", "Przesyłka OLX, 📍 Warszawa, Ostatnie 24 h, Zarobek od 50 zł, Ukryj wątpliwe"),
                ("Filtry działu", "parametry działu (np. pojemność, typ dysku, VRAM) – zawsze widoczne w ramce"),
                ("Kafelki produktów", "za ile model się sprzedaje i jak szybko; kliknięcie → Profil produktu")],
     None),
    ("podglad", "🔍", "Podgląd oferty", "lupa 🔍 przy każdej ofercie",
     "Jedna oferta na pełnym ekranie: czy kupić i za ile. Otwiera się w nowej karcie, więc lista zostaje tam, gdzie była.",
     T_PODGLAD, [("Zdjęcia", "galeria z ogłoszenia (działa też dla ofert, które już zniknęły z OLX)"),
                 ("Werdykt", "Zapłacimy (cena + dostawa/dojazd), Sprzedamy za (realna cena sprzedaży) i Zarobek; pod "
                  "spodem „Opłaca się od” – cena, przy której zakup ma sens"),
                 ("Przyciski", "Otwórz na OLX ↗ i Profil produktu (wszystko o tym modelu)"),
                 ("Wiadomość do sprzedawcy", "rozwiń i kliknij „Napisz wiadomość (AI)”: AI czyta opis i nasze dane "
                  "rynkowe i pisze wiadomość z konkretną niższą kwotą. Kliknij ponownie = inna wersja. Zawsze przeczytaj "
                  "przed wysłaniem"),
                 ("Na co uważać", "ryzyka wykryte w ogłoszeniu (np. koparka, brak zdjęć, podejrzanie tanio)"),
                 ("Pasek cen", "gdzie ta cena leży na tle ofert i sprzedaży"),
                 ("Rynek", "tańsze oferty, które są teraz na OLX, i ostatnie sprzedaże tego modelu"),
                 ("Szczegóły", "wykresy, pełny opis i „jak bot to policzył” – skąd wzięła się wycena")],
     "Jeśli AI nie odpowie (np. brak klucza), pokaże się żółte ostrzeżenie i zapasowy szablon wiadomości."),
    ("produkt", "📦", "Profil produktu", "Podgląd → „Profil produktu” albo lupa w Wycenach",
     "Wszystko o jednym modelu (np. RTX 3060 12GB) – dla każdego podzespołu z cennika.",
     T_PRODUKT, [("Nagłówek", "nazwa, za ile się sprzedaje i ile sztuk zeszło w 60 dni"),
                 ("Trzy panele", "ceny sprzedaży, oferty dostępne teraz i tempo sprzedaży"),
                 ("Wykresy", "historia cen i sprzedaż tygodniowa obok siebie"),
                 ("Ostatnie sprzedaże", "lista z datą i ceną – najlepszy dowód, ile da się wziąć")],
     None),
    ("ekwipunek", "🗃️", "Nasz Ekwipunek", "Więcej → Nasz Ekwipunek",
     "Magazyn firmy: co kupiliśmy, co wisi na OLX, co sprzedane i z jakim zyskiem. Nasze zakupy nie wpływają na wyceny "
     "bota.",
     T_EKW, [("Zakładki statusów", "Na stanie, Niewystawione, Wystawione, Zarezerwowane, Sprzedane, Zwroty / straty, "
              "Wszystko – z liczbą pozycji"),
             ("Dodaj", "nowa pozycja: nazwa, dział, za ile kupione, link do ogłoszenia, notatka"),
             ("Zaznacz wiersz", "kliknij pozycję w tabeli, żeby pod nią pojawił się pasek akcji"),
             ("Pasek akcji", "Wystaw / Sprzedane (z ceną), Edytuj, Rezerwacja, Zwrot / strata, Usuń (z potwierdzeniem)"),
             ("Liczby", "kapitał w towarze, zysk, obrót; „Więcej statystyk” rozwija szczegóły"),
             ("Dodatki", "Excel (eksport), Kapitał startowy, Wycena bota (ile nasz towar jest wart dziś), Historia zmian")],
     None),
    ("statystyki", "📊", "Statystyki", "Więcej → Statystyki",
     "Jak zachowuje się rynek: co schodzi, ile jest ofert, jak zmieniają się ceny.",
     T_STAT, [("Dział", "wybierz dział (i wycinek, jeśli jest)"),
              ("Okres", "7 dni / 30 dni / 90 dni / Całość"),
              ("Zakładki", "🏆 Co się sprzedaje, 📦 Podaż i popyt, 💰 Ceny i okazje, 🔄 Ruch na rynku"),
              ("Wykresy", "najedź (albo stuknij na telefonie), żeby zobaczyć dokładne wartości. Przerwy w zbieraniu "
               "danych są uzupełniane – podpis pod wykresem mówi, kiedy")],
     None),
    ("wyceny", "🏷️", "Wyceny OLX", "Więcej → Wyceny OLX",
     "Nasz cennik: za ile realnie sprzedaje się każdy model. Na tych liczbach opiera się „Sprzedamy za” i „Zarobek”.",
     T_WYCENY, [("Dział", "wybierz dział"), ("Grupa", "seria / rodzina modeli"),
                ("Lupa 🔍", "przy każdym modelu – otwiera Profil produktu"),
                ("Historia sprzedaży", "każda kropka to jedna sprzedaż, linia to dzienna mediana")],
     None),
    ("update", "🔄", "Update danych", "Główne → Update danych (albo kafelek świeżości w menu)",
     "Skąd biorą się dane. Bot działa w przeglądarce (Tampermonkey) na karcie OLX i wysyła oferty do chmury; automat "
     "w chmurze (GitHub) przelicza je i strona sama się odświeża.",
     T_UPDATE, [("Stan", "kafelki: czy automat w chmurze działa i kiedy był ostatni pełny skan każdego działu"),
                ("Poradnik", "Tampermonkey → Create a new script → Ctrl+V skopiowanego skryptu → Zapisz"),
                ("Skrypt", "przycisk kopiowania w rogu ramki ze skryptem")],
     "Żeby dane były świeże, zostaw kartę OLX z botem otwartą (np. na noc). Komputer nie musi mieć otwartej tej strony."),
    ("telefon", "📱", "Na telefonie", "każda strona",
     "Strona sama przełącza się na układ telefonu: zamiast szerokich tabel są listy kart.",
     T_TEL, [("Nagłówek", "liczby po dwie w rzędzie"),
             ("Działy", "chipy w jednym rzędzie – przesuń palcem w bok"),
             ("Filtry", "po dwa w rzędzie, zawsze widoczne"),
             ("Karta oferty", "zdjęcie, tytuł, miasto, cena i zarobek; stuknięcie = Podgląd. W widoku Grupami modele "
              "są chipami nad listą")],
     None),
]

SLOWNIK = [("Zarobek", "Sprzedamy za − (cena + dostawa / dojazd). Komputery: zysk ze sprzedaży części"),
           ("Sprzedamy za", "za ile ten model realnie się sprzedaje (komputery: suma części)"),
           ("Vs rynek", "koszt z dostawą względem wartości rynkowej; minus = taniej niż rynek. Poniżej −65% oferta "
            "jest uznana za wątpliwą i schowana"),
           ("Ocena ceny", "🟢 świetna · 🟡 dobra · ⚪ droga"),
           ("TOP", "bursztynowy wiersz: zarobek ≥ 150 zł albo ≥ 40 zł przy zwrocie ≥ 25%"),
           ("Dostawa", "📦 OLX = Kup z Przesyłką OLX · 📍 Warszawa = odbiór w naszym mieście · odbiór = tylko osobiście"),
           ("Dni na OLX", "ile dni ogłoszenie wisi – długo wiszące łatwiej zbić"),
           ("Zł za TB", "dyski: cena za terabajt – szybkie porównanie pojemności"),
           ("Wątpliwe", "ogłoszenia z podejrzanymi sygnałami (koparka, uszkodzone, za tanio) – ukryte domyślnie"),
           ("Duplikaty", "ta sama oferta wystawiona kilka razy – pokazana raz z dopiskiem ×N")]

FAQ = [("Strona pokazuje „Dane nieświeże”", "Bot nie wysłał danych od ponad 2 godzin. Wejdź w Update danych i sprawdź, "
        "czy karta OLX z botem jest otwarta."),
       ("Strona znowu pyta o kod", "Przeglądarka skasowała zapamiętanie (tryb prywatny, czyszczenie danych) albo ktoś "
        "kliknął „Wyloguj”. Wpisz kod raz – urządzenie znów będzie zapamiętane."),
       ("Wiadomość AI pokazuje szablon z ostrzeżeniem", "AI nie odpowiedziało (brak klucza albo przerwa po stronie "
        "DeepSeek). Spróbuj za chwilę; szablon da się wysłać, ale jest mniej dopasowany."),
       ("Na OLX nie ma Przesyłki, a u nas jest 📦", "Dostawa to stan z ostatniego skanu – sprzedawca mógł ją wyłączyć. "
        "Przycisk „Kup teraz” OLX pokazuje po zalogowaniu."),
       ("Oferty nie ma już na OLX", "Zniknięte oferty zostają w bazie (do statystyk i wycen) – w Podglądzie widać, że "
        "jest nieaktywna."),
       ("Strona działa wolno", "Wybierz dział i widok Grupami zamiast przewijać „Wszystkie” – ładuje się tylko to, co "
        "otworzysz.")]


def _glowa(sid, ik, tytul, gdzie, lead) -> str:
    return (f'<section class="pw-sec" id="pw-{sid}"><div class="pw-sh"><h2>{ik} {tytul}</h2>'
            f'<span class="gdzie">{gdzie}</span></div><p class="pw-lead">{lead}</p></section>')


def _cialo(makieta, pozycje, tip) -> str:
    tresc = lista(pozycje) + (f'<div class="pw-tip">{tip}</div>' if tip else "")
    if not makieta:
        return f'<div class="pw">{tresc}</div>'
    return (f'<div class="pw"><div class="pw-grid"><div class="pw-shot">{makieta}<div class="pw-cap">Schemat – numery '
            f'odpowiadają opisom obok</div></div><div>{tresc}</div></div></div>')


def _hero() -> str:
    toc = "".join(f'<a href="#pw-{s[0]}">{s[1]} {s[2].split(":")[0]}</a>' for s in SEKCJE)
    toc += '<a href="#pw-slownik">📖 Słowniczek</a><a href="#pw-faq">❓ Pytania</a>'
    return ('<div class="pw"><div class="pw-hero"><div style="flex:1;min-width:260px"><div class="pw-eb">Przewodnik · Radar OLX</div>'
            '<h1>Jak korzystać ze strony</h1><p>Wszystkie funkcje po kolei: prawdziwy zrzut ekranu, pod nim schemat z '
            'numerami i opis każdego numeru. Na końcu słowniczek kolumn i częste pytania.</p></div>'
            '<div class="pw-steps"><div class="pw-step"><b>1. Znajdź</b>Świeże ogłoszenia → dział → sortuj po zarobku</div>'
            '<div class="pw-step"><b>2. Sprawdź</b>Lupa 🔍 → werdykt, ryzyka, rynek</div>'
            '<div class="pw-step"><b>3. Negocjuj</b>Napisz wiadomość (AI) → przeczytaj → wyślij na OLX</div></div></div>'
            f'<nav class="pw-toc">{toc}</nav></div>')


def _koniec() -> str:
    slow = ('<section class="pw-sec" id="pw-slownik"><div class="pw-sh"><h2>📖 Słowniczek kolumn</h2></div><div class="pw-gl">'
            + "".join(f"<div><b>{a}</b>{b}</div>" for a, b in SLOWNIK) + "</div></section>")
    faq = ('<section class="pw-sec pw-faq" id="pw-faq"><div class="pw-sh"><h2>❓ Częste pytania</h2></div>'
           + "".join(f"<details><summary>{q}</summary><p>{a}</p></details>" for q, a in FAQ) + "</section>")
    return f'<div class="pw">{slow}{faq}</div>'


def html(zrzuty: dict | None = None) -> str:
    """Cała strona jako jeden HTML (projekt w Claude Design); zrzuty: id sekcji -> lista src obrazków."""
    out = CSS + _hero()
    for sid, ik, tytul, gdzie, lead, mk, poz, tip in SEKCJE:
        out += '<div class="pw">' + _glowa(sid, ik, tytul, gdzie, lead) + "</div>"
        for src in (zrzuty or {}).get(sid, []):
            out += f'<div class="pw"><div class="pw-shot" style="margin-bottom:14px"><img src="{src}" alt="Zrzut: {tytul}"></div></div>'
        out += _cialo(mk, poz, tip)
    return out + _koniec()


if st.runtime.exists():
    st.html(CSS + _hero())
    for sid, ik, tytul, gdzie, lead, mk, poz, tip in SEKCJE:
        st.html(_glowa(sid, ik, tytul, gdzie, lead))
        for zrzut in sorted(ZRZUTY.glob(f"{sid}*.png")):          # np. swieze.png, swieze_grupy.png
            szer = {"telefon": 340, "start": 720}.get(sid, "stretch")
            st.image(str(zrzut), caption=f"Zrzut ekranu – {tytul}", width=szer)
        st.html(_cialo(mk, poz, tip))
    st.html(_koniec())
