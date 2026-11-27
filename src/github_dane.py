"""Prywatne repozytorium GitHub jako „chmura” Radaru (bez karty, bez serwera).

    GITHUB_TOKEN       token (fine-grained, tylko to repo: Contents = Read and write)
    GITHUB_REPO_DANE   np. "nazwa-uzytkownika/radar-dane" (repo PRYWATNE)

Co tam leży:
  - release „baza”, plik olx_online.db.gz – odchudzona kopia bazy bota (src/publikacja.py); komputer z botem podmienia
    ją po aktualizacjach, strona online (Streamlit Community Cloud) pobiera najnowszą,
  - plik magazyn.json – magazyn firmy (src/magazyn.py) – jedno źródło prawdy dla strony online i panelu lokalnego,
    każdy zapis = commit (historia zmian za darmo).
Tylko zwykłe HTTP (urllib) – bez dodatkowych pakietów.
"""
from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.github.com"
UPLOADS = "https://uploads.github.com"
TAG = "baza"
ASSET = "olx_online.db.gz"


class Konflikt(Exception):
    """Ktoś zapisał plik w międzyczasie (inny sha) – trzeba wczytać i spróbować jeszcze raz."""


def _env(name: str) -> str:
    """Wartość ze zmiennej środowiskowej bez spacji i niewidocznego BOM (PowerShell potrafi go dokleić)."""
    return os.getenv(name, "").strip().lstrip("﻿").strip()


def wlaczone() -> bool:
    return bool(_env("GITHUB_TOKEN") and _env("GITHUB_REPO_DANE"))


def _repo() -> str:
    return _env("GITHUB_REPO_DANE")


def _req(method: str, url: str, body=None, data: bytes | None = None, accept: str = "application/vnd.github+json",
         ctype: str = "application/json", timeout: float = 60):
    if body is not None:
        data = json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {_env('GITHUB_TOKEN')}", "Accept": accept,
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "radar-olx", "Content-Type": ctype})
    return urllib.request.urlopen(req, timeout=timeout)


def _json(method: str, path: str, body=None):
    with _req(method, API + path, body) as r:
        raw = r.read()
        return json.loads(raw) if raw else None


# ---------------- release = „szuflada” na pliki (bez historii w git – repo nie puchnie) ----------------
def _release(create: bool = False, tag: str = TAG) -> dict | None:
    try:
        return _json("GET", f"/repos/{_repo()}/releases/tags/{tag}")
    except urllib.error.HTTPError as e:
        if e.code != 404 or not create:
            if e.code == 404:
                return None
            raise
    return _json("POST", f"/repos/{_repo()}/releases", {"tag_name": tag, "name": f"Radar: {tag}",
                                                         "body": "Pliki podmieniane automatycznie.", "draft": False})


def pliki(tag: str) -> list[dict]:
    """Wszystkie pliki w szufladzie (stronicowane): [{"id", "name", "size", "updated_at"}]."""
    rel = _release(tag=tag)
    if not rel:
        return []
    out, page = [], 1
    while True:
        part = _json("GET", f"/repos/{_repo()}/releases/{rel['id']}/assets?per_page=100&page={page}") or []
        out += [{"id": a["id"], "name": a["name"], "size": a["size"], "updated_at": a["updated_at"]} for a in part]
        if len(part) < 100:
            return out
        page += 1


def usun(asset_id: int) -> None:
    _json("DELETE", f"/repos/{_repo()}/releases/assets/{asset_id}")


def wyslij_do(tag: str, name: str, path: Path, ctype: str = "application/gzip") -> dict:
    """Wstaw / podmień plik `name` w szufladzie `tag`."""
    rel = _release(create=True, tag=tag)
    for a in pliki(tag):
        if a["name"] == name:
            usun(a["id"])
    with _req("POST", f"{UPLOADS}/repos/{_repo()}/releases/{rel['id']}/assets?name={name}", data=Path(path).read_bytes(),
              ctype=ctype, timeout=900) as r:
        a = json.loads(r.read())
    return {"id": a["id"], "updated_at": a["updated_at"], "size": a["size"]}


def baza_info() -> dict | None:
    """{"id", "updated_at", "size"} najnowszej kopii dla strony albo None."""
    a = next((x for x in pliki(TAG) if x["name"] == ASSET), None)
    return {"id": a["id"], "updated_at": a["updated_at"], "size": a["size"]} if a else None


def wyslij_baze(path: Path) -> dict:
    """Podmień kopię bazy dla strony (stary plik usuwany)."""
    return wyslij_do(TAG, ASSET, path)


def pobierz_baze(asset_id: int, dest: Path) -> Path:
    tmp = Path(dest).with_suffix(".part")
    with _req("GET", f"{API}/repos/{_repo()}/releases/assets/{asset_id}", accept="application/octet-stream",
              timeout=900) as r, tmp.open("wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    tmp.replace(dest)
    return Path(dest)


# ---------------- pliki (magazyn.json) ----------------
def czytaj_plik(path: str) -> tuple[dict | None, str | None]:
    """-> (treść JSON, sha) albo (None, None), gdy pliku jeszcze nie ma."""
    try:
        r = _json("GET", f"/repos/{_repo()}/contents/{path}")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None, None
        raise
    if r.get("content") is None or r.get("encoding") != "base64" or not r.get("content").strip():
        with _req("GET", r["download_url"]) as d:                    # duży plik – przez download_url
            return json.loads(d.read()), r["sha"]
    return json.loads(base64.b64decode(r["content"])), r["sha"]


def zapisz_plik(path: str, data: dict, sha: str | None, opis: str) -> str:
    """Zapis = commit. sha = wersja, którą wczytaliśmy (None = nowy plik). Inny sha na GitHubie -> Konflikt."""
    body = {"message": opis, "content": base64.b64encode(json.dumps(data, ensure_ascii=False, indent=1,
                                                                    default=str).encode()).decode()}
    if sha:
        body["sha"] = sha
    try:
        return _json("PUT", f"/repos/{_repo()}/contents/{path}", body)["content"]["sha"]
    except urllib.error.HTTPError as e:
        if e.code in (409, 422):
            raise Konflikt(path) from e
        raise
