"""📜 Dziennik błędów odbiornika i wątków w tle (import, ranking, analizy AI) – plik bledy.jsonl OBOK BAZY (testy mają
własny). Wcześniej błędy szły tylko do okna odbiornika. Panel: ⚙️ Administracja → 📜 Dziennik."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

KEEP = 500


def path() -> Path:
    from . import db
    return Path(db.DB_PATH).parent / "bledy.jsonl"


def blad(gdzie: str, e: BaseException | str) -> None:
    """Zapisz błąd. Nigdy nie rzuca wyjątku (dziennik nie może zatrzymać bota)."""
    tekst = e if isinstance(e, str) else f"{e.__class__.__name__}: {e}"
    try:
        p = path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "gdzie": gdzie,
                                "tekst": str(tekst)[:600]}, ensure_ascii=False) + "\n")
        if p.stat().st_size > 300_000:
            p.write_text("\n".join(p.read_text(encoding="utf-8").splitlines()[-KEEP:]) + "\n", encoding="utf-8")
    except Exception:          # noqa: BLE001
        pass


def bledy(n: int = 300) -> list[dict]:
    """Ostatnie błędy (najnowsze pierwsze)."""
    try:
        lines = path().read_text(encoding="utf-8").splitlines()[-n:]
    except OSError:
        return []
    out = []
    for line in reversed(lines):
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out
