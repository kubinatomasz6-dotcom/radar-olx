"""🔧 Ustawienia z panelu (⚙️ Administracja): edycja config.yaml BEZ utraty komentarzy – zmieniana jest tylko wartość
w linii danego klucza. Przed zapisem: podgląd różnic i sprawdzenie (YAML + reguły), potem kopia pliku
(backup/config/) i wpis w historii (tabela ustawienia_historia: kto, kiedy, co, z czego na co).

Zmiana działa od razu: load_config() czyta plik przy każdym użyciu (odbiornik i panel nie trzeba restartować).
Częstotliwości pobierania (szybka / pełny skan) są w skrypcie Tampermonkey (menu ⚙ skryptu), nie tutaj.
"""
from __future__ import annotations

import difflib
import re
import shutil
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config.yaml"
BACKUP = ROOT / "backup" / "config"
KOPIE_MAX = 50                        # tyle ostatnich kopii config.yaml zostaje (starsze usuwane przy zapisie)

SCHEMA = """
CREATE TABLE IF NOT EXISTS ustawienia_historia (
    changed_at TEXT NOT NULL,
    kto        TEXT,
    klucz      TEXT NOT NULL,
    stara      TEXT,
    nowa       TEXT,
    kopia      TEXT              -- plik kopii config.yaml sprzed zmiany (backup/config/)
);
"""


def _p(klucz, sekcja, etykieta, typ="int", lo=None, hi=None, krok=None, pomoc="", opcje=None):
    return {"klucz": klucz, "sekcja": sekcja, "etykieta": etykieta, "typ": typ, "min": lo, "max": hi, "krok": krok,
            "pomoc": pomoc, "opcje": opcje}


POLA = [
    _p("preferencje.miasto", "📍 Preferencje", "Twoje miasto (📍)", "str", pomoc="Oferty z tego miasta są wyróżniane."),
    _p("preferencje.daleko_km", "📍 Preferencje", "„Tylko odbiór” dalej niż [km] → na koniec list", lo=0, hi=1000),
    _p("preferencje.dyski_od_zl", "📍 Preferencje", "Dyski tańsze niż [zł] → na koniec list", lo=0, hi=2000),
    _p("wycena.swietna_pct", "💰 Wycena", "Świetna: koszt z dostawą ≤ wartość − [%]", lo=-95, hi=0,
       pomoc="Np. -25 = co najmniej 25% taniej niż realna cena sprzedaży."),
    _p("wycena.dobra_pct", "💰 Wycena", "Dobra: koszt z dostawą ≤ wartość − [%]", lo=-95, hi=0),
    _p("wycena.podejrzana_pct", "💰 Wycena", "Podejrzana: taniej niż wartość o ponad [%]", lo=-99, hi=-10,
       pomoc="Za tanio, żeby było prawdziwe – flaga „podejrzanie tanio”, poza ceną."),
    _p("wycena.swietna_min_pewnosc", "💰 Wycena", "„Świetna” tylko przy pewności wyceny co najmniej", "wybor",
       opcje=["niska", "srednia", "wysoka"]),
    _p("wycena.min_zysk_zl.domyslnie", "💰 Wycena", "Minimalny zysk [zł] (poza komputerami)", lo=0, hi=5000,
       pomoc="Tańszy zysk = flaga „mały zysk”, oferta wypada z możliwie opłacalnych."),
    _p("wycena.okno_sprzedanych_dni", "💰 Wycena", "Sprzedaże z ostatnich [dni] liczą się do ceny", lo=7, hi=365),
    _p("wycena.min_sprzedanych", "💰 Wycena", "Minimum sprzedaży, żeby cena była „ze sprzedaży”", lo=1, hi=100,
       pomoc="Mniej – cena tymczasowo z najtańszej ćwiartki ofert (pewność niska)."),
    _p("wycena.rabat_negocjacji_pct", "💰 Wycena", "Rabat negocjacji od ceny zniknięcia [%]", lo=0, hi=50),
    _p("wycena.odrzuc_gdy_tanszych", "💰 Wycena", "Nie okazja, gdy tyle tańszych tego samego modelu", lo=0, hi=100),
    _p("wycena.odrzuc_odstajace_x", "💰 Wycena", "Ceny odstające ×[…] od mediany grupy nie liczą się", "float",
       lo=1.5, hi=10.0, krok=0.5),
    _p("dostawa.przesylka_olx_zl", "🚚 Dostawa", "Przesyłka OLX [zł]", lo=0, hi=200),
    _p("dostawa.zl_za_km", "🚚 Dostawa", "Dojazd przy „tylko odbiór” [zł za km, tam i z powrotem]", "float",
       lo=0.0, hi=5.0, krok=0.1),
    _p("swietne.min_cena_zl", "🔥 Możliwie opłacalne", "Najniższa cena [zł]", lo=0, hi=10000),
    _p("swietne.max_cena_zl", "🔥 Możliwie opłacalne", "Najwyższa cena [zł] (droższe: flaga „za drogi”)", lo=100,
       hi=100000),
    _p("stary_tani.dyski_max_zl", "🔥 Możliwie opłacalne", "Stary i tani: dyski do [zł]", lo=0, hi=2000),
    _p("stary_tani.procesory_max_zl", "🔥 Możliwie opłacalne", "Stary i tani: procesory do [zł]", lo=0, hi=2000),
    _p("stary_tani.ram_max_zl", "🔥 Możliwie opłacalne", "Stary i tani: RAM do [zł]", lo=0, hi=2000),
    _p("stary_tani.komputery_max_zl", "🔥 Możliwie opłacalne", "Stary i tani: komputery do [zł]", lo=0, hi=5000),
    _p("stary_tani.plyty_max_zl", "🔥 Możliwie opłacalne", "Stary i tani: płyty główne do [zł]", lo=0, hi=2000),
    _p("komputery.reszta_zl", "🖥️ Komputery", "Płyta + zasilacz + obudowa – szacunek [zł]", lo=0, hi=3000),
    _p("komputery.koszt_sprzedazy_pct", "🖥️ Komputery", "Koszty sprzedaży części [%]", lo=0, hi=50),
    _p("komputery.oplacalny_min_zl", "🖥️ Komputery", "Opłacalny: zysk co najmniej [zł]", lo=0, hi=5000),
    _p("komputery.oplacalny_min_pct", "🖥️ Komputery", "…i co najmniej [%] ceny zakupu", lo=0, hi=200),
    _p("komputery.swietny_pct", "🖥️ Komputery", "Świetna okazja od zysku [%]", lo=0, hi=300),
    _p("komputery.min_cena_zl", "🖥️ Komputery", "Tańsze niż [zł] – bez wyceny (kable, „od 100 zł”)", lo=0, hi=3000),
    _p("komputery.podejrzany_pct", "🖥️ Komputery", "Zysk ponad [%] ceny = podejrzany", lo=50, hi=1000),
    _p("komputery.handlarz_min_ofert", "🖥️ Komputery", "Handlarz: co najmniej tyle komputerów naraz", lo=2, hi=100),
    _p("ai.enabled", "🤖 Agent AI", "Agent AI włączony", "bool"),
    _p("ai.auto_sprawdzanie", "🤖 Agent AI", "Automatyczne analizy nowych możliwie opłacalnych", "bool"),
    _p("ai.selekcja_top", "🤖 Agent AI", "Szybka selekcja: ofert z czołówki rankingu", lo=0, hi=100),
    _p("ai.auto_max_na_aktualizacje", "🤖 Agent AI", "Pełnych analiz na aktualizację działu", lo=0, hi=100),
    _p("ai.auto_limit_usd_dzien", "🤖 Agent AI", "Dzienny limit AI [$] (analizy + czat)", "float", lo=0.0, hi=20.0,
       krok=0.25),
    _p("negocjacje.cel_proc_mediany", "✉️ Negocjacje", "Droższa niż rynek: proponuj [%] mediany", lo=50, hi=100),
    _p("negocjacje.upust_gdy_tanio_proc", "✉️ Negocjacje", "Już tania: poproś o [%] mniej", lo=0, hi=50),
    _p("negocjacje.upust_bez_mediany_proc", "✉️ Negocjacje", "Bez mediany: poproś o [%] mniej", lo=0, hi=50),
    _p("negocjacje.min_proc_ceny", "✉️ Negocjacje", "Nigdy mniej niż [%] ceny", lo=50, hi=100),
    _p("aktualnosc.watch_every_min", "🔄 Aktualność", "Obserwowane (⭐) sprawdzane co [min] (0 = wyłączone)", lo=0,
       hi=1440),
]
POLE = {p["klucz"]: p for p in POLA}


def get(cfg: dict, klucz: str):
    cur = cfg
    for k in klucz.split("."):
        if not isinstance(cur, dict) or k not in cur:
            return None
        cur = cur[k]
    return cur


def wartosc(cfg: dict, klucz: str):
    """Obecna wartość w typie pola (int / float / bool / str)."""
    v, typ = get(cfg, klucz), POLE[klucz]["typ"]
    if v is None:
        return None
    return {"int": lambda x: int(x), "float": lambda x: float(x), "bool": bool}.get(typ, str)(v)


def fmt(v, typ: str) -> str:
    if typ == "bool":
        return "true" if v else "false"
    if typ == "float":
        v = float(v)
        return f"{v:.1f}" if v == int(v) else f"{v:g}"
    if typ == "int":
        return str(int(v))
    s = str(v)
    return s if re.fullmatch(r"[\w ąćęłńóśźżĄĆĘŁŃÓŚŹŻ.-]+", s) and s.strip() == s and s.lower() not in (
        "true", "false", "null", "yes", "no", "on", "off") else '"' + s.replace('"', '\\"') + '"'


_KEY = re.compile(r"^(\s*)([A-Za-z_]\w*)\s*:(.*)$")


def _line_of(lines: list[str], klucz: str) -> int | None:
    path, stack = klucz.split("."), []
    for i, line in enumerate(lines):
        if line.lstrip().startswith("#"):
            continue
        m = _KEY.match(line)
        if not m:
            continue
        ind = len(m.group(1))
        while stack and stack[-1][0] >= ind:
            stack.pop()
        if [k for _, k in stack] + [m.group(2)] == path:
            return i
        stack.append((ind, m.group(2)))
    return None


def set_in_text(text: str, klucz: str, value) -> str:
    """Podmień wartość w linii klucza; komentarz na końcu linii zostaje (w tej samej kolumnie, jeśli się mieści)."""
    lines = text.split("\n")
    i = _line_of(lines, klucz)
    if i is None:
        raise ValueError(f"nie ma klucza {klucz} w config.yaml")
    m = _KEY.match(lines[i])
    rest = m.group(3)
    cm = re.search(r"\s#", rest)                         # komentarz (wartości tu nie mają znaku #)
    comment, col = (rest[cm.start():].lstrip(), len(m.group(1)) + len(m.group(2)) + 1 + cm.start()) if cm else ("", 0)
    if rest[:cm.start() if cm else None].strip() in ("", "|", ">"):
        raise ValueError(f"{klucz} to sekcja, nie wartość")
    new = f"{m.group(1)}{m.group(2)}: {fmt(value, POLE[klucz]['typ'] if klucz in POLE else 'str')}"
    if comment:
        new += " " * max(2, col - len(new) + 1) if col > len(new) else "  "
        new += comment
    lines[i] = new
    return "\n".join(lines)


def waliduj(cfg: dict) -> list[str]:
    """Reguły między polami (po zmianie)."""
    err = []
    g = lambda k: get(cfg, k)                                     # noqa: E731
    if g("wycena.swietna_pct") is not None and g("wycena.dobra_pct") is not None \
            and g("wycena.swietna_pct") > g("wycena.dobra_pct"):
        err.append("„Świetna” musi być taniej niż „dobra” (np. -25 i -10).")
    if g("wycena.podejrzana_pct") is not None and g("wycena.swietna_pct") is not None \
            and g("wycena.podejrzana_pct") >= g("wycena.swietna_pct"):
        err.append("Próg „podejrzana” musi być niżej niż „świetna” (np. -60 przy -25).")
    if (g("swietne.min_cena_zl") or 0) >= (g("swietne.max_cena_zl") or 10**9):
        err.append("Najniższa cena możliwie opłacalnych musi być mniejsza od najwyższej.")
    for p in POLA:
        v = get(cfg, p["klucz"])
        if v is None or p["typ"] in ("bool", "str", "wybor"):
            if p["typ"] == "wybor" and v is not None and v not in p["opcje"]:
                err.append(f"{p['etykieta']}: dozwolone {', '.join(p['opcje'])}.")
            continue
        if p["min"] is not None and v < p["min"] or p["max"] is not None and v > p["max"]:
            err.append(f"{p['etykieta']}: poza zakresem {p['min']}–{p['max']}.")
    return err


def plan(changes: dict, path: Path | None = None) -> dict:
    """Co się zmieni: {"tekst": nowy plik, "zmiany": [(klucz, stara, nowa)], "diff": unified diff, "bledy": [...]}."""
    path = path or CONFIG
    text = path.read_text(encoding="utf-8")
    cfg = yaml.safe_load(text) or {}
    new, rows = text, []
    for k, v in changes.items():
        if k not in POLE:
            raise ValueError(f"tego ustawienia nie zmienia się z panelu: {k}")
        old = wartosc(cfg, k)
        if old == v or (POLE[k]["typ"] == "float" and old is not None and abs(float(old) - float(v)) < 1e-9):
            continue
        new = set_in_text(new, k, v)
        rows.append((k, old, v))
    try:
        after = yaml.safe_load(new) or {}
        errs = waliduj(after)
        for k, _, v in rows:                                     # plik czyta się tak, jak chcieliśmy
            got = wartosc(after, k)
            if got != v and not (POLE[k]["typ"] == "float" and abs(float(got) - float(v)) < 1e-9):
                errs.append(f"{k}: po zapisie byłoby {got!r} zamiast {v!r} – nic nie zapisano.")
    except yaml.YAMLError as e:
        errs = [f"config.yaml po zmianie nie jest poprawny: {e}"]
    diff = "\n".join(difflib.unified_diff(text.split("\n"), new.split("\n"), "config.yaml (teraz)",
                                          "config.yaml (po zapisie)", n=0, lineterm=""))
    return {"tekst": new, "zmiany": rows, "diff": diff, "bledy": errs}


def _backup(path: Path, backup_dir: Path) -> Path:
    backup_dir.mkdir(parents=True, exist_ok=True)
    dst = backup_dir / f"config_{datetime.now():%Y-%m-%d_%H%M%S}.yaml"
    n = 1
    while dst.exists():
        dst = backup_dir / f"config_{datetime.now():%Y-%m-%d_%H%M%S}_{n}.yaml"
        n += 1
    shutil.copy2(path, dst)
    for old in sorted(backup_dir.glob("config_*.yaml"))[:-KOPIE_MAX]:
        old.unlink(missing_ok=True)
    return dst


def _log(conn, kto: str, rows, kopia: str) -> None:
    if conn is None:
        return
    from . import db
    conn.executescript(SCHEMA)
    now = db.now_iso()
    conn.executemany("INSERT INTO ustawienia_historia VALUES (?, ?, ?, ?, ?, ?)",
                     [(now, kto or None, k, None if o is None else str(o), None if v is None else str(v), kopia)
                      for k, o, v in rows])
    conn.commit()


def zapisz(changes: dict, kto: str = "", conn=None, path: Path | None = None, backup_dir: Path | None = None) -> list:
    """Zapisz zmiany (po sprawdzeniu). -> [(klucz, stara, nowa)]; pusta lista = nic się nie zmieniło."""
    path, backup_dir = path or CONFIG, backup_dir or BACKUP
    p = plan(changes, path)
    if p["bledy"]:
        raise ValueError(" ".join(p["bledy"]))
    if not p["zmiany"]:
        return []
    kopia = _backup(path, backup_dir)
    path.write_text(p["tekst"], encoding="utf-8")
    _log(conn, kto, p["zmiany"], kopia.name)
    return p["zmiany"]


def kopie(backup_dir: Path | None = None) -> list[dict]:
    backup_dir = backup_dir or BACKUP
    return [{"plik": f.name, "kiedy": datetime.fromtimestamp(f.stat().st_mtime), "kb": f.stat().st_size / 1024}
            for f in sorted(backup_dir.glob("config_*.yaml"), reverse=True)]


def przywroc(plik: str, kto: str = "", conn=None, path: Path | None = None, backup_dir: Path | None = None) -> list:
    """Przywróć config.yaml z kopii (obecny trafia najpierw do kopii). -> [(klucz, było, będzie)] dla pól panelu."""
    path, backup_dir = path or CONFIG, backup_dir or BACKUP
    src = backup_dir / Path(plik).name
    if not src.is_file():
        raise ValueError(f"nie ma kopii {plik}")
    text = src.read_text(encoding="utf-8")
    new_cfg = yaml.safe_load(text) or {}
    old_cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    rows = [(k, wartosc(old_cfg, k), wartosc(new_cfg, k)) for k in POLE if wartosc(old_cfg, k) != wartosc(new_cfg, k)]
    kopia = _backup(path, backup_dir)
    path.write_text(text, encoding="utf-8")
    _log(conn, kto, rows or [("(cały plik)", None, src.name)], kopia.name)
    return rows


def historia(conn, n: int = 100) -> list[dict]:
    try:
        rows = conn.execute("SELECT changed_at, kto, klucz, stara, nowa, kopia FROM ustawienia_historia "
                            "ORDER BY changed_at DESC LIMIT ?", (n,)).fetchall()
    except Exception:          # noqa: BLE001
        return []
    return [{"kiedy": c, "kto": k, "klucz": kl, "etykieta": POLE.get(kl, {}).get("etykieta", kl), "stara": o,
             "nowa": v, "kopia": kp} for c, k, kl, o, v, kp in rows]
