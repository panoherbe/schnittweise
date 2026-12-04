"""Obduktionsfall (NATON): Sektionsnummer auf Label und in den Metadaten verschwindet, Gewebeschnitt und postmortale CT
desselben Falls tragen danach dasselbe Patienten-Pseudonym (Record Linkage), beide bestehen die Gegenproben.

Testkennung T-WSI-OBD (T-WSI je Format, hier mit einem Obduktionsfall; Katalog in docs/TESTFAELLE.md).
"""

from __future__ import annotations

import io
from pathlib import Path

import pydicom

from schnittweise import gegenprobe
from schnittweise.formate.dicom import planen_serie
from schnittweise.plan import PlanSicht
from schnittweise.pseudonymdienst import Pseudonymdienst
from tests.hilfen import dicom_objekttraeger
from werkzeuge import obduktion_testdaten as obd


def _ausgeben(erg, ziel: Path) -> list[Path]:
    ziel.mkdir(parents=True, exist_ok=True)
    dateien = []
    for quelle, plan in erg.plaene:
        sicht = PlanSicht(quelle, plan)
        (ziel / plan.datei).write_bytes(io.BufferedReader(sicht).read())
        sicht.close()
        dateien.append(ziel / plan.datei)
    return dateien


def test_obduktion_sektionsnummer_weg_und_linkage(tmp_path):
    dicom_objekttraeger(tmp_path / "testbild")
    wsi = obd.gewebeschnitt(tmp_path / "testbild", tmp_path / "dicom")
    ct = obd.pmct(tmp_path / "dicom", schichten=4, groesse=64)
    sektion = obd.FALL["sektionsnummer"]
    quellen_wsi, quellen_ct = sorted(Path(wsi["ordner"]).glob("*.dcm")), sorted(Path(ct["ordner"]).glob("*.dcm"))
    # vorher: Sektionsnummer in Kopf und Label, Label als eigene Instanz
    koepfe = [pydicom.dcmread(p, stop_before_pixels=True) for p in quellen_wsi]
    assert any(str(k.ImageType[2]) == "LABEL" and sektion in str(k.LabelText) for k in koepfe)
    assert all(k.AccessionNumber == sektion for k in koepfe)

    dienst = Pseudonymdienst(b"testschluessel-nur-fuer-tests", tmp_path / "dienst")
    erg_wsi = planen_serie(quellen_wsi, dienst, klar_objekttraeger=f"{sektion}-0-0")
    erg_ct = planen_serie(quellen_ct, dienst, klar_objekttraeger=ct["serie"], einheit="studie")
    assert [g for _, g in erg_wsi.entfernt] == ["Labelbild (Beschriftung, Barcode)"]
    assert {p.format for _, p in erg_ct.plaene} == {"DICOM CT"}

    # Gegenprobe 1 (vor dem Versand) für beide Serien
    for quellen, erg in ((quellen_wsi, erg_wsi), (quellen_ct, erg_ct)):
        spuren = gegenprobe.spuren_dicom(quellen)
        assert sektion in spuren
        assert all(gegenprobe.vorab_dicom(q, p, spuren)["bestanden"] for q, p in erg.plaene)

    # nachher: keine Sektionsnummer, kein Klarname, keine Einrichtung in irgendeinem Byte; Gegenprobe 2 für beide
    aus_wsi, aus_ct = _ausgeben(erg_wsi, tmp_path / "ziel" / "wsi"), _ausgeben(erg_ct, tmp_path / "ziel" / "ct")
    for datei in aus_wsi + aus_ct:
        roh = datei.read_bytes()
        for klar in (sektion, sektion.replace("-", ""), "OBDUKTION", obd.FALL["patient_kennung"], "Rechtsmedizin"):
            assert klar.encode() not in roh, (datei.name, klar)
    assert gegenprobe.ziel_dicom(aus_wsi, lesen=False)["bestanden"]
    ct_probe = gegenprobe.ziel_dicom(aus_ct)
    assert ct_probe["bestanden"] and ct_probe["lesbar"] and ct_probe["format"] == "DICOM CT"

    # Record Linkage: dasselbe Patienten-Pseudonym in Gewebeschnitt und CT, eigene Pseudonyme je Einheit
    pid_wsi = {pydicom.dcmread(p, stop_before_pixels=True).PatientID for p in aus_wsi}
    pid_ct = {pydicom.dcmread(p, stop_before_pixels=True).PatientID for p in aus_ct}
    assert pid_wsi == pid_ct and len(pid_wsi) == 1 and next(iter(pid_wsi)).startswith("PSN-P-")
    assert erg_wsi.pseudonyme["objekttraeger"].startswith("PSN-S-") and erg_ct.pseudonyme["studie"].startswith("PSN-R-")
