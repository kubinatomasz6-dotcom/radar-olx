"""st.html czyści HTML DOMPurify: tekst z „<litera” wewnątrz <style> powoduje wycięcie całego bloku stylów.
Ten test pilnuje, żeby żaden blok CSS w panelu nie miał nawiasów kątowych (np. w komentarzach)."""
import importlib
import re

import pytest

MODULY = ["panel.common", "panel.logowanie", "panel.widok", "panel.szukaj", "panel.podglad", "panel.cennik", "panel.firma"]


def _bloki():
    for nazwa in MODULY:
        try:
            m = importlib.import_module(nazwa)
        except Exception:
            continue
        for k, v in vars(m).items():
            if isinstance(v, str) and "<style" in v:
                yield f"{nazwa}.{k}", v


@pytest.mark.parametrize("nazwa,css", list(_bloki()))
def test_css_bez_nawiasow(nazwa, css):
    for blok in re.findall(r"<style[^>]*>(.*?)</style>", css, flags=re.S):
        zle = re.findall(r"<[/\w!][^\n]{0,30}", blok)
        assert not zle, f"{nazwa}: nawias kątowy w CSS (DOMPurify wytnie styl): {zle[:3]}"
