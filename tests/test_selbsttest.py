"""Selbsttest der Standortwerte (B1): jedes Feld im Schema, beide Beispieldateien mit denselben Feldern, Fehler nennen
das Feld. Testkennung T-DEP (Standortkonfiguration)."""

from __future__ import annotations

import re
from pathlib import Path

from schnittweise.selbsttest import SCHEMA, schema

WURZEL = Path(__file__).resolve().parents[1]


def _datei(name: str) -> dict[str, str]:
    werte = {}
    for zeile in (WURZEL / "betrieb" / name).read_text(encoding="utf-8").splitlines():
        m = re.match(r"#?\s*([A-Z][A-Z0-9_]+)=(.*)$", zeile)
        if m:
            werte[m[1]] = m[2]
    return werte


def _ausfuellen(werte: dict[str, str]) -> dict[str, str]:
    """Geheimnisse wie aus dem Geheimnisspeicher; Ordner und Dateien gibt es im Test nicht."""
    erg = {k: ("x" * 32 if v.startswith("<") else v) for k, v in werte.items()}
    return {k: v for k, v in erg.items() if SCHEMA.get(k, (False, ""))[1] not in ("ordner", "datei")}


def test_beide_standorte_dieselben_felder_wie_das_schema():
    a, b = _datei("standort-a.beispiel.env"), _datei("standort-b.beispiel.env")
    assert set(a) == set(b) == set(SCHEMA)
    unterschiede = {k for k in a if a[k] != b[k]}
    assert unterschiede <= {"KC_REALM", "KC_AUSSTELLER", "DSF_ICH_BASIS", "DSF_ICH_ORG", "DSF_ZIEL_BASIS", "DSF_ZIEL_ORG",
                            "EMPFAENGER_SCHLUESSEL", "DSF_ZERTIFIKAT", "DSF_ZERTIFIKAT_SCHLUESSEL"}


def test_beispiele_bestehen_das_schema():
    for name in ("standort-a.beispiel.env", "standort-b.beispiel.env"):
        assert schema(_ausfuellen(_datei(name))) == []


def test_fehler_nennen_das_feld():
    gut = _ausfuellen(_datei("standort-a.beispiel.env"))
    assert [f["feld"] for f in schema(gut | {"FHIR_BASIS": "fhir:8080"})] == ["FHIR_BASIS"]
    assert [f["feld"] for f in schema({k: v for k, v in gut.items() if k != "KOHORTENDIENST_GEHEIMNIS"})] == ["KOHORTENDIENST_GEHEIMNIS"]
    assert [f["feld"] for f in schema(gut | {"EMPAIA_DICOM_QUELLE": "kopie"})] == ["EMPAIA_DICOM_QUELLE"]
    assert [f["feld"] for f in schema(gut | {"PSEUDONYM_SCHLUESSEL": "<Schlüssel>"})] == ["PSEUDONYM_SCHLUESSEL"]
