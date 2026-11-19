"""DICOM WSI: Kopf pseudonymisiert, Pixeldaten bitgleich, UIDs einheitlich, Label und Übersicht entfernt."""

from __future__ import annotations

import io

import pydicom
import pytest

from schnittweise.formate.dicom import planen_serie
from schnittweise.plan import PlanSicht
from schnittweise.pseudonymdienst import Pseudonymdienst
from tests.hilfen import KLAR, dicom_objekttraeger


@pytest.fixture
def serie(tmp_path):
    ordner = tmp_path / "quelle"
    pixel = dicom_objekttraeger(ordner)
    dienst = Pseudonymdienst(b"testschluessel-nur-fuer-tests", tmp_path / "dienst")
    return ordner, pixel, dienst, planen_serie(sorted(ordner.glob("*.dcm")), dienst)


def test_label_und_uebersicht_werden_nicht_uebertragen(serie):
    _, _, _, erg = serie
    assert len(erg.plaene) == 2
    assert sorted(g for _, g in erg.entfernt) == ["Labelbild (Beschriftung, Barcode)", "Übersichtsbild (zeigt das Label)"]
    assert [p.datei for _, p in erg.plaene] == ["volume-00.dcm", "volume-01.dcm"]


def test_kopf_ohne_klardaten_und_pixel_bitgleich(serie):
    _, pixel, _, erg = serie
    for quelle, plan in erg.plaene:
        sicht = PlanSicht(quelle, plan)
        roh = io.BufferedReader(sicht).read()
        sicht.close()
        kopf = roh[: roh.rfind(b"\xe0\x7f\x10\x00")]
        for wert in KLAR.values():
            assert wert.encode() not in kopf, wert
        assert roh.endswith(pixel[quelle.name]), "Pixeldaten verändert"
        ds = pydicom.dcmread(io.BytesIO(roh))
        assert str(ds.PatientName).startswith("PSN-P-")
        assert ds.PatientID == str(ds.PatientName)
        assert ds.ContainerIdentifier.startswith("PSN-S-")
        assert ds.SpecimenDescriptionSequence[0].SpecimenIdentifier.startswith("PSN-B-")
        assert "LabelText" not in ds and "BarcodeValue" not in ds and "InstitutionName" not in ds
        assert ds.PatientBirthDate == "" and ds.AccessionNumber == ""
        assert ds.DeviceSerialNumber == "0"
        assert ds.PatientIdentityRemoved == "YES"
        assert not any(e.tag.is_private for e in ds.iterall())
        assert ds.file_meta.MediaStorageSOPInstanceUID == ds.SOPInstanceUID
        assert ds.PixelData == pydicom.dcmread(quelle).PixelData


def test_uids_neu_und_einheitlich(serie):
    _, _, _, erg = serie
    kopfe = []
    for quelle, plan in erg.plaene:
        sicht = PlanSicht(quelle, plan)
        kopfe.append((pydicom.dcmread(quelle, stop_before_pixels=True), pydicom.dcmread(sicht, stop_before_pixels=True)))
        sicht.close()
    (alt0, neu0), (alt1, neu1) = kopfe
    for wort in ("StudyInstanceUID", "SeriesInstanceUID", "FrameOfReferenceUID"):
        assert getattr(neu0, wort) == getattr(neu1, wort) != getattr(alt0, wort)
        assert getattr(neu0, wort).startswith("2.25.")
    assert neu0.SOPInstanceUID != neu1.SOPInstanceUID
    assert neu0.ContainerIdentifier == neu1.ContainerIdentifier


def test_planen_liest_nur_den_kopf(tmp_path):
    """20 MB Bilddaten: gelesen werden der Kopf und die ersten 4 MiB für den Fingerabdruck, nicht die Bilddaten."""
    from pydicom.uid import generate_uid

    from tests.hilfen import dicom_instanz

    pfad = tmp_path / "gross.dcm"
    dicom_instanz(pfad, "VOLUME", generate_uid(), generate_uid(), generate_uid(), 8192, frames=100, bildbytes=200_000)
    groesse = pfad.stat().st_size
    assert groesse > 20_000_000
    erg = planen_serie([pfad], Pseudonymdienst(b"testschluessel-nur-fuer-tests"))
    (_, plan), = erg.plaene
    assert plan.gelesen_bytes < 0.25 * groesse
    assert plan.fingerabdruck["groesse"] == groesse


def test_zuordnung_bleibt_beim_dienst(serie, tmp_path):
    _, _, _, erg = serie
    zuordnung = (tmp_path / "dienst" / "zuordnung.jsonl").read_text(encoding="utf-8")
    assert KLAR["PatientID"] in zuordnung  # die Zuordnung liegt nur beim Dienst
    for _, plan in erg.plaene:
        assert KLAR["PatientID"] not in plan.als_json()  # nie im Plan
