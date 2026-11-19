"""Gegenproben: bestehen mit Plan, schlagen ohne Plan an (Gegenfall)."""

from __future__ import annotations

import io

import pytest

from schnittweise import gegenprobe
from schnittweise.formate import tiff
from schnittweise.formate.dicom import planen_serie
from schnittweise.plan import Plan, PlanSicht, fingerabdruck
from schnittweise.pseudonymdienst import Pseudonymdienst
from tests.hilfen import dicom_objekttraeger, svs_objekttraeger

DIENST = Pseudonymdienst(b"testschluessel-nur-fuer-tests")


def _leer(pfad, datei="x") -> Plan:
    plan = Plan(datei, pfad.stat().st_size, ())
    plan.fingerabdruck = fingerabdruck(pfad, ())
    return plan


def _schreiben(quelle, plan, ziel):
    s = PlanSicht(quelle, plan)
    ziel.write_bytes(io.BufferedReader(s).read())
    s.close()


@pytest.fixture
def dicom(tmp_path):
    dicom_objekttraeger(tmp_path / "quelle")
    dateien = sorted((tmp_path / "quelle").glob("*.dcm"))
    return dateien, planen_serie(dateien, DIENST)


def test_dicom_vorab_bestanden_und_gegenfall(dicom):
    dateien, erg = dicom
    spuren = gegenprobe.spuren_dicom(dateien)
    assert "PAT-0815-4711" in spuren and "Mustermann" in spuren
    for quelle, plan in erg.plaene:
        assert gegenprobe.vorab_dicom(quelle, plan, spuren)["bestanden"]
    quelle = erg.plaene[0][0]
    befund = gegenprobe.vorab_dicom(quelle, _leer(quelle), spuren)
    assert not befund["bestanden"]
    assert any("Spur im Kopf" in b for b in befund["befunde"])
    assert any("kein Pseudonym" in b for b in befund["befunde"])


def test_dicom_ziel(dicom, tmp_path):
    _, erg = dicom
    ziel = tmp_path / "ziel"
    ziel.mkdir()
    for quelle, plan in erg.plaene:
        _schreiben(quelle, plan, ziel / plan.datei)
    assert gegenprobe.ziel_dicom(sorted(ziel.glob("*.dcm")), lesen=False)["bestanden"]
    # Gegenfall: ein unverändertes Label gelangt in die Ablage
    label = next(q for q, _ in erg.entfernt if "label" in q.name)
    (ziel / "label.dcm").write_bytes(label.read_bytes())
    befund = gegenprobe.ziel_dicom(sorted(ziel.glob("*.dcm")), lesen=False)
    assert not befund["bestanden"] and any("LABEL" in b for b in befund["befunde"])


def test_tiff_vorab_bestanden_und_gegenfall(tmp_path):
    quelle = tmp_path / "E26-004711-A1-HE.svs"
    svs_objekttraeger(quelle)
    spuren = gegenprobe.spuren_tiff(quelle)
    assert "E26-004711-A1-HE" in spuren and "SS1234" in spuren
    plan, _ = tiff.planen(quelle, DIENST)
    ok = gegenprobe.vorab_tiff(quelle, plan, spuren)
    assert ok["bestanden"], ok["befunde"]
    assert ok["gelesen_bytes"] < quelle.stat().st_size / 4  # nur Kopf-, Verzeichnis- und Textdaten
    befund = gegenprobe.vorab_tiff(quelle, _leer(quelle), spuren)
    assert not befund["bestanden"]
    assert any("Label oder Übersicht" in b for b in befund["befunde"])
    assert any("Spur" in b for b in befund["befunde"])


def test_tiff_ziel(tmp_path):
    pytest.importorskip("openslide")
    quelle = tmp_path / "E26-004711-A1-HE.svs"
    svs_objekttraeger(quelle)
    plan, _ = tiff.planen(quelle, DIENST)
    aus = tmp_path / "aus.svs"
    _schreiben(quelle, plan, aus)
    ok = gegenprobe.ziel_tiff(aus)
    assert ok["bestanden"] and ok["lesbar"], ok["befunde"]
    befund = gegenprobe.ziel_tiff(quelle)  # Gegenfall: das Original
    assert not befund["bestanden"]
    assert any("label" in b for b in befund["befunde"]) and any("Date" in b for b in befund["befunde"])
