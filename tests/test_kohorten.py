"""Kohortenregeln: Merkmale der gespeicherten Suche, Verteilung, und ein Vertragstest gegen einen echten FHIR-Server.

Der Vertragstest läuft, wenn `FHIR_TEST_BASIS` auf einen leeren FHIR-Server (Blaze) ohne Anmeldung zeigt; in der CI ist
das ein Dienstcontainer `samply/blaze:1.13.0`. Er erzeugt synthetische Fälle mit fester Wahrheit, lädt sie und
vergleicht die Treffer der Kohortensuche (mit Seitenwechseln) mit der Wahrheit des Generators.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import httpx
import pytest

from schnittweise.dienste.kohorten import Einstellungen, Fhir, Kriterien, _kriterien_von, _merkmale, auswerten, verteilung
from werkzeuge import fhir_testdaten
from werkzeuge.messen_kohorten import wahrheit

FHIR = os.environ.get("FHIR_TEST_BASIS")


def test_merkmale_hin_und_zurueck():
    k = Kriterien(diagnosen=["C50", "C61"], faerbungen=["HE"], von="2024-01-01", bis="2025-12-31")
    gruppe = {"characteristic": _merkmale(k)}
    assert _kriterien_von(gruppe) == k


def test_obduktion_merkmale_hin_und_zurueck():
    k = Kriterien(diagnosen=["U07.1"], befundart="obduktion", organe=["Lunge", "Herz"])
    assert _kriterien_von({"characteristic": _merkmale(k)}) == k


def test_verteilung():
    o = [{"faerbung": "HE"}, {"faerbung": "HE"}, {"faerbung": "Ki-67"}, {"faerbung": None}]
    assert verteilung(o, "faerbung") == {"HE": 2, "Ki-67": 1, "unbekannt": 1}


@pytest.fixture(scope="module")
def geladen(tmp_path_factory):
    if not FHIR:
        pytest.skip("kein FHIR-Testserver (FHIR_TEST_BASIS)")
    ordner = tmp_path_factory.mktemp("fhir")
    demo = [{"diagnose": "C50.4", "faerbung": "HE", "ort": "aperio/a.svs"}, {"diagnose": "C61", "faerbung": "HE", "ort": "aperio/b.svs"}]
    fhir_testdaten.erzeugen(300, ordner, demo, startwert=77, obduktionen=60)
    with httpx.Client(timeout=120) as http:
        for datei in sorted(ordner.glob("buendel-*.json")):
            r = http.post(FHIR, content=datei.read_bytes(), headers={"Content-Type": "application/fhir+json"})
            r.raise_for_status()
    return ordner / "wahrheit.json"


class FhirOhneAnmeldung(Fhir):
    def token(self) -> str:  # Testserver ohne Anmeldung
        return "test"


@pytest.mark.parametrize("k", [
    {"diagnosen": ["C50"], "faerbungen": [], "von": None, "bis": None},
    {"diagnosen": ["C61"], "faerbungen": ["HE"], "von": None, "bis": None},
    {"diagnosen": ["C34", "C18"], "faerbungen": [], "von": "2024-01-01", "bis": "2025-06-30"},
    {"diagnosen": [], "faerbungen": ["Ki-67"], "von": "2026-11-16", "bis": "2026-11-16"},
    # NATON: Obduktionen nach Todesursache und Organ (T-KOH-OBD)
    {"diagnosen": ["U07.1"], "faerbungen": [], "von": None, "bis": None, "befundart": "obduktion", "organe": ["Lunge"]},
    {"diagnosen": [], "faerbungen": ["HE"], "von": "2024-01-01", "bis": None, "befundart": "obduktion", "organe": ["Herz", "Leber"]},
])
def test_kohorte_gleich_der_wahrheit(geladen, k):
    e = Einstellungen("http://kc", "r", "a", "z", "c", "g", FHIR.rstrip("/"), Path("/wsi"), seitengroesse=50)
    erg = auswerten(FhirOhneAnmeldung(e), Kriterien(**k))
    gefunden = {o["kennung"] for o in erg["objekttraeger"]}
    assert gefunden == wahrheit(geladen, k)


def test_fhir_ausfall_eindeutige_meldung_und_wiederholung(monkeypatch):
    """T-FHIR-AUSFALL: Netzfehler werden mit wachsendem Abstand wiederholt; danach 503 mit Kennung, kein Absturz."""
    from fastapi import HTTPException

    from schnittweise.dienste import kohorten

    monkeypatch.setattr(kohorten, "WIEDERHOLUNGEN", (0.0, 0.0, 0.0))
    anfragen = {"n": 0}
    ausfall = {"bis": 2}

    def antwort(req: httpx.Request) -> httpx.Response:
        anfragen["n"] += 1
        if anfragen["n"] <= ausfall["bis"]:
            raise httpx.ConnectError("FHIR weg", request=req)
        return httpx.Response(200, json={"resourceType": "Bundle", "entry": [{"resource": {"resourceType": "Patient", "id": "p1"}}]})

    e = Einstellungen("http://kc", "r", "a", "z", "c", "g", "http://fhir/fhir", Path("/wsi"))
    f = FhirOhneAnmeldung(e)
    monkeypatch.setattr(f, "_http", lambda: httpx.Client(transport=httpx.MockTransport(antwort)))
    assert [x["id"] for x in f.suche("Patient", [])] == ["p1"]  # zwei Ausfälle, dritter Versuch trägt
    anfragen["n"], ausfall["bis"] = 0, 99
    with pytest.raises(HTTPException) as fehler:
        f.suche("Patient", [])
    assert fehler.value.status_code == 503 and fehler.value.detail["versuche"] == 4
    assert len(fehler.value.detail["kennung"]) == 12 and "FHIR-Service" in fehler.value.detail["fehler"]
