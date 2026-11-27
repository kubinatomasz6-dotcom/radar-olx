"""Model "do serwisu?" (hybryda: reguły + tekst) – trening, ocena ogłoszeń, etykiety.

Opis i wyniki eksperymentów: H:/fold/03_siec_uszkodzenia (lekcja). Tu jest wersja produkcyjna:
  - etykiety:  data/etykiety/  probka+claude (TEST, 300) · trening+claude_trening (NAUKA, 600)
               + uzytkownik.jsonl (Twoje poprawki i nowe etykiety z panelu Dev; nadpisują po id)
  - model:     models/model_hybryda.pkl  + models/metryki.json (historia treningów)
  - ocena:     score_all() po każdej klasyfikacji (src/classify.py) -> tabela ml_scores
               + flagi: model może PRZEGŁOSOWAĆ reguły z opisu ("uszkodzony_opis") w obie strony;
               stan OLX "Uszkodzone" zostaje nienaruszony (to deklaracja sprzedawcy).

Tekst wejściowy: "[stan: <stan OLX>] <tytuł> . <opis>", ostatnia kolumna cech = czy reguły zgłosiły
uszkodzenie (0/1) – dokładnie tak jak w lekcji.
"""
import json
import pickle
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ETYKIETY = ROOT / "data" / "etykiety"
MODELS = ROOT / "models"
MODEL_PATH = MODELS / "model_hybryda.pkl"
METRYKI_PATH = MODELS / "metryki.json"
USER_LABELS = ETYKIETY / "uzytkownik.jsonl"

SCHEMA = """
CREATE TABLE IF NOT EXISTS ml_scores (
    offer_id  INTEGER PRIMARY KEY REFERENCES offers(id),
    p_serwis  REAL,              -- prawdopodobieństwo "do serwisu" wg modelu
    regula    INTEGER,           -- czy reguły (przed modelem) zgłosiły uszkodzenie
    decyzja   INTEGER,           -- końcowa decyzja (p >= próg, chyba że stan OLX "Uszkodzone")
    model     TEXT,              -- wersja modelu (data treningu)
    scored_at TEXT
);
"""
RULE_FLAGS = ("uszkodzony", "uszkodzony_opis")


def ensure(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------- etykiety
def _pair(oferty: str, etykiety: str, zbior: str) -> dict[int, dict]:
    if not (ETYKIETY / oferty).exists() or not (ETYKIETY / etykiety).exists():
        return {}
    meta = {json.loads(l)["n"]: json.loads(l) for l in open(ETYKIETY / oferty, encoding="utf-8")}
    out = {}
    for l in open(ETYKIETY / etykiety, encoding="utf-8"):
        e = json.loads(l)
        m = meta[e["n"]]
        out[m["id"]] = {"id": m["id"], "uszkodzony": e["uszkodzony"], "uwaga": e.get("uwaga", ""), "zbior": zbior,
                        "regula": m["regula"], "zrodlo": "claude"}
    return out


def labels() -> dict[int, dict]:
    """Wszystkie etykiety: id -> {uszkodzony, zbior (nauka|test), regula, uwaga, zrodlo}."""
    lab = {**_pair("trening.jsonl", "claude_trening.jsonl", "nauka"),
           # 151 ogłoszeń "nieuszkodzone na OLX, a wykryte jako uszkodzone" – sprawdzone ręcznie (04.11)
           **_pair("trening2.jsonl", "claude_trening2.jsonl", "nauka"),
           **_pair("probka.jsonl", "claude.jsonl", "test")}
    if USER_LABELS.exists():
        for l in open(USER_LABELS, encoding="utf-8"):
            u = json.loads(l)
            prev = lab.get(u["id"], {})
            lab[u["id"]] = {**prev, "id": u["id"], "uszkodzony": u["uszkodzony"], "uwaga": u.get("uwaga", prev.get("uwaga", "")),
                            "zbior": prev.get("zbior", u.get("zbior", "nauka")), "regula": prev.get("regula", u.get("regula", 0)),
                            "zrodlo": "Ty" if prev else "Ty (nowa)"}
    return lab


def save_user_label(offer_id: int, damaged: int, regula: int | None = None, uwaga: str = "") -> None:
    """Poprawka/nowa etykieta z panelu (ostatnia wygrywa)."""
    ETYKIETY.mkdir(parents=True, exist_ok=True)
    with open(USER_LABELS, "a", encoding="utf-8") as f:
        f.write(json.dumps({"id": int(offer_id), "uszkodzony": int(damaged), "regula": regula, "uwaga": uwaga,
                            "at": _now()}, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------- tekst i cechy
def texts(conn: sqlite3.Connection, ids) -> dict[int, str]:
    ids = [int(i) for i in ids]
    out = {}
    for k in range(0, len(ids), 900):
        part = ids[k:k + 900]
        for oid, cond, title, desc in conn.execute(
                f"SELECT id, condition, COALESCE(title, ''), COALESCE(description, '') FROM offers "
                f"WHERE id IN ({','.join('?' * len(part))})", part):
            out[oid] = (f"[stan: {cond}] " if cond else "") + f"{title} . {desc}"
    return out


def _features(bundle: dict, texts_: list[str], reguly: list[int]):
    import numpy as np
    from scipy.sparse import csr_matrix, hstack
    tf = hstack([bundle["slowa"].transform(texts_), bundle["litery"].transform(texts_)])
    return hstack([tf, csr_matrix(np.array(reguly, dtype=float)[:, None])]).tocsr()


def _metrics(y, pred) -> dict:
    tp = sum(1 for a, b in zip(y, pred) if a and b)
    fp = sum(1 for a, b in zip(y, pred) if not a and b)
    fn = sum(1 for a, b in zip(y, pred) if a and not b)
    tn = sum(1 for a, b in zip(y, pred) if not a and not b)
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precyzja": round(prec, 4), "czulosc": round(rec, 4),
            "f1": round(2 * prec * rec / (prec + rec), 4) if prec + rec else 0.0}


# ---------------------------------------------------------------- trening
def train(conn: sqlite3.Connection, C: float = 2.0) -> dict:
    """Ucz na zbiorze "nauka", próg z walidacji krzyżowej, wynik na "test". Zwraca paczkę (bez zapisu)."""
    import numpy as np
    from scipy.sparse import csr_matrix, hstack
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import StratifiedKFold, cross_val_predict

    lab = labels()
    txt = texts(conn, lab.keys())
    nauka = [l for l in lab.values() if l["zbior"] == "nauka" and l["id"] in txt]
    test = [l for l in lab.values() if l["zbior"] == "test" and l["id"] in txt]
    X_t = [txt[l["id"]] for l in nauka]; y = [l["uszkodzony"] for l in nauka]; r = [int(l["regula"] or 0) for l in nauka]
    T_t = [txt[l["id"]] for l in test]; yt = [l["uszkodzony"] for l in test]; rt = [int(l["regula"] or 0) for l in test]

    slowa = TfidfVectorizer(lowercase=True, ngram_range=(1, 2), min_df=2, sublinear_tf=True)
    litery = TfidfVectorizer(lowercase=True, analyzer="char_wb", ngram_range=(3, 5), min_df=3, sublinear_tf=True)
    X = hstack([slowa.fit_transform(X_t), litery.fit_transform(X_t),
                csr_matrix(np.array(r, dtype=float)[:, None])]).tocsr()
    bundle = {"slowa": slowa, "litery": litery}
    model = LogisticRegression(C=C, class_weight="balanced", max_iter=3000)
    p_cv = cross_val_predict(model, X, y, cv=StratifiedKFold(5, shuffle=True, random_state=1), method="predict_proba")[:, 1]
    yy = np.array(y)

    def f1(t):
        p = p_cv >= t
        tp, fp, fn = (p & (yy == 1)).sum(), (p & (yy == 0)).sum(), (~p & (yy == 1)).sum()
        return 2 * tp / (2 * tp + fp + fn) if tp else 0.0

    prog = float(max(np.arange(0.2, 0.96, 0.05), key=f1))
    model.fit(X, y)
    p_test = model.predict_proba(_features(bundle, T_t, rt))[:, 1] if test else []
    names = list(slowa.get_feature_names_out())
    coef = model.coef_[0]
    words = sorted(zip(coef[:len(names)], names))
    version = datetime.now().strftime("%Y-%m-%d %H:%M")
    bundle.update(model=model, prog=prog, wersja=version, C=C)
    report = {
        "wersja": version, "prog": round(prog, 2), "C": C, "n_nauka": len(nauka), "n_test": len(test),
        "uszkodzonych_nauka": int(sum(y)), "waga_reguly": round(float(coef[-1]), 2),
        "test_model": _metrics(yt, [int(p >= prog) for p in p_test]),
        "test_reguly": _metrics(yt, rt),
        "slowa_serwis": [w for _, w in words[-20:][::-1]], "slowa_sprawny": [w for _, w in words[:20]],
        "bledy": [{"id": l["id"], "prawda": l["uszkodzony"], "p": round(float(p), 3), "tekst": " ".join(t.split())[:200]}
                  for l, t, p in zip(test, T_t, p_test) if int(p >= prog) != l["uszkodzony"]],
        "progi": [{"prog": round(float(t), 2), **_metrics(yt, [int(p >= t) for p in p_test])}
                  for t in np.arange(0.2, 0.96, 0.05)] if test else [],
    }
    return {"bundle": bundle, "raport": report}


def save(result: dict) -> None:
    MODELS.mkdir(parents=True, exist_ok=True)
    with open(MODEL_PATH, "wb") as f:
        pickle.dump(result["bundle"], f)
    hist = history()
    hist.append(result["raport"])
    METRYKI_PATH.write_text(json.dumps(hist[-30:], ensure_ascii=False, indent=1), encoding="utf-8")


def history() -> list[dict]:
    try:
        return json.loads(METRYKI_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def load_model():
    try:
        with open(MODEL_PATH, "rb") as f:
            return pickle.load(f)
    except (OSError, pickle.UnpicklingError, ModuleNotFoundError, AttributeError, ImportError):
        return None


# ---------------------------------------------------------------- ocena ogłoszeń
def score_all(conn: sqlite3.Connection) -> int:
    """Oceń wszystkie właściwe oferty i popraw flagi. Bez modelu (lub bez sklearn) nic nie robi."""
    bundle = load_model()
    if bundle is None:
        return 0
    ensure(conn)
    rows = conn.execute("""SELECT c.offer_id, c.flags, o.condition FROM classification c JOIN offers o ON o.id = c.offer_id
                           WHERE c.is_target = 1""").fetchall()
    if not rows:
        return 0
    flags = {oid: json.loads(f or "[]") for oid, f, _ in rows}
    cond = {oid: (c or "") for oid, _, c in rows}
    reg = {oid: int(any(x in fl for x in RULE_FLAGS)) for oid, fl in flags.items()}
    txt = texts(conn, flags.keys())
    ids = [i for i in flags if i in txt]
    try:
        p = bundle["model"].predict_proba(_features(bundle, [txt[i] for i in ids], [reg[i] for i in ids]))[:, 1]
    except Exception:          # noqa: BLE001 – model z innej wersji biblioteki itp.: zostają same reguły
        return 0
    prog, now, out = bundle["prog"], _now(), []
    for oid, pi in zip(ids, p):
        fl = flags[oid]
        olx_says = cond[oid].lower().startswith("uszkodz")
        decision = int(pi >= prog or olx_says)
        new = [f for f in fl if f not in ("uszkodzony_opis", "ml_sprawny")]
        if decision and not olx_says and "uszkodzony" not in new:
            new.append("uszkodzony_opis")          # model: do serwisu (opis), choć reguły mogły nie zauważyć
        if not decision:
            new = [f for f in new if f != "uszkodzony"]
            if reg[oid]:
                new.append("ml_sprawny")           # reguły zgłosiły, model przegłosował
        if new != fl:
            conn.execute("UPDATE classification SET flags = ? WHERE offer_id = ?", (json.dumps(new, ensure_ascii=False), oid))
        out.append((oid, round(float(pi), 4), reg[oid], decision, bundle.get("wersja"), now))
    conn.executemany("INSERT OR REPLACE INTO ml_scores (offer_id, p_serwis, regula, decyzja, model, scored_at) "
                     "VALUES (?, ?, ?, ?, ?, ?)", out)
    return len(out)


def bootstrap(conn: sqlite3.Connection) -> bool:
    """Pierwszy raz: brak modelu, są etykiety -> wytrenuj i zapisz."""
    if MODEL_PATH.exists() or not (ETYKIETY / "claude_trening.jsonl").exists():
        return False
    save(train(conn))
    return True
