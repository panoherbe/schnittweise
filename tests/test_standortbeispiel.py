"""Die Beispieldatei der Standortwerte (betrieb/standort-a.beispiel.env) nennt jede Einstellung, die der Kohortendienst
liest, und keine, die er nicht kennt; Geheimnisse stehen dort nur als Platzhalter."""

from __future__ import annotations

import re
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[1]
BEISPIEL = WURZEL / "betrieb" / "standort-a.beispiel.env"
DIENST = WURZEL / "schnittweise" / "dienste" / "kohorten.py"
GEHEIM = {"KOHORTENDIENST_GEHEIMNIS", "PSEUDONYM_SCHLUESSEL", "DSF_ICH_SCHLUESSEL"}


def _beispiel() -> dict[str, str]:
    werte = {}
    for zeile in BEISPIEL.read_text(encoding="utf-8").splitlines():
        m = re.match(r"#?\s*([A-Z][A-Z0-9_]+)=(.*)$", zeile)
        if m:
            werte[m[1]] = m[2]
    return werte


def _gelesen() -> set[str]:
    quelle = DIENST.read_text(encoding="utf-8")
    start = quelle.index("def aus_umgebung")
    ende = quelle.index("@property", start)
    return set(re.findall(r'os\.environ(?:\.get\(|\[)"([A-Z0-9_]+)"', quelle[start:ende]))


def test_jede_einstellung_im_beispiel():
    assert _gelesen() - set(_beispiel()) == set()


def test_nichts_unbekanntes_im_beispiel():
    assert set(_beispiel()) - _gelesen() == set()


def test_geheimnisse_nur_als_platzhalter():
    werte = _beispiel()
    for name in GEHEIM:
        assert werte[name].startswith("<") and werte[name].endswith(">"), name
