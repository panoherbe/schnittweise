"""DICOM WSI: pseudonymisierter Kopf als Änderungsplan, Pixeldaten unverändert.

Eine DICOM-WSI ist eine Serie von Instanzen (Ebenen der Pyramide, Label, Übersicht, Vorschau). Je Instanz liest der
Planer nur den Kopf bis zu den Pixeldaten, pseudonymisiert ihn nach dem Basisprofil von DICOM PS3.15 Anhang E (Auszug
für Whole Slide Imaging, Katalog unten) und schreibt ihn neu. Der Plan ersetzt den Bereich [0, Beginn der Pixeldaten)
durch den neuen Kopf; der neue Kopf darf länger oder kürzer sein. Label- und Übersichtsinstanzen werden nicht
übertragen. Neue UIDs vergibt der Pseudonymdienst so, dass alle Instanzen eines Objektträgers zueinander passen.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path

import pydicom
from pydicom.datadict import tag_for_keyword
from pydicom.dataset import Dataset
from pydicom.sequence import Sequence

from ..plan import Ersetzung, Plan, ZaehlLeser, fingerabdruck
from ..pseudonymdienst import Pseudonymdienst

PIXELDATEN_LE = b"\xe0\x7f\x10\x00"  # Tag (7FE0,0010) in Little Endian
UID_WURZEL_HINWEIS = "2.25"

# Katalog DICOM WSI (Auszug Basisprofil PS3.15 Anhang E, Tabelle E.1-1). Aktionen:
#   X entfernen · Z leeren (Typ 2) · D Platzhalter (Typ 1) · P Pseudonym · U neue UID
KATALOG: dict[str, tuple[str, str]] = {
    # Patient
    "PatientName": ("P", "Pseudonym des Patienten"),
    "PatientID": ("P", "Pseudonym des Patienten"),
    "PatientBirthDate": ("Z", "Geburtsdatum"),
    "PatientSex": ("Z", "Geschlecht"),
    "PatientBirthTime": ("X", "Geburtszeit"),
    "PatientBirthName": ("X", "Geburtsname"),
    "PatientAge": ("X", "Alter"),
    "PatientSize": ("X", "Größe"),
    "PatientWeight": ("X", "Gewicht"),
    "PatientAddress": ("X", "Anschrift"),
    "PatientTelephoneNumbers": ("X", "Telefon"),
    "PatientMotherBirthName": ("X", "Geburtsname der Mutter"),
    "PatientComments": ("X", "Freitext"),
    "AdditionalPatientHistory": ("X", "Freitext"),
    "OtherPatientIDsSequence": ("X", "weitere Kennungen"),
    "OtherPatientNames": ("X", "weitere Namen"),
    "IssuerOfPatientID": ("X", "Herausgeber der Kennung"),
    "IssuerOfPatientIDQualifiersSequence": ("X", "Herausgeber der Kennung"),
    "EthnicGroup": ("X", "Herkunft"),
    "Occupation": ("X", "Beruf"),
    "MedicalRecordLocator": ("X", "Aktenort"),
    "CountryOfResidence": ("X", "Wohnland"),
    "RegionOfResidence": ("X", "Wohnregion"),
    "ResponsiblePerson": ("X", "verantwortliche Person"),
    "ResponsibleOrganization": ("X", "verantwortliche Organisation"),
    # Studie, Serie, Auftrag
    "StudyDate": ("Z", "Datum"),
    "StudyTime": ("Z", "Uhrzeit"),
    "AccessionNumber": ("Z", "Auftragsnummer"),
    "StudyID": ("Z", "Studienkennung"),
    "ReferringPhysicianName": ("Z", "Einsender"),
    "StudyDescription": ("X", "Freitext"),
    "SeriesDescription": ("X", "Freitext"),
    "ImageComments": ("X", "Freitext"),
    "SeriesDate": ("X", "Datum"),
    "SeriesTime": ("X", "Uhrzeit"),
    "AcquisitionDate": ("X", "Datum"),
    "AcquisitionTime": ("X", "Uhrzeit"),
    "InstanceCreationDate": ("X", "Datum"),
    "InstanceCreationTime": ("X", "Uhrzeit"),
    "InstanceCreatorUID": ("X", "Kennung des Erzeugers"),
    "TimezoneOffsetFromUTC": ("X", "Zeitzone"),
    "RequestAttributesSequence": ("X", "Auftragsangaben"),
    "RequestingPhysician": ("X", "anfordernde Person"),
    "PerformingPhysicianName": ("X", "ausführende Person"),
    "PerformingPhysicianIdentificationSequence": ("X", "ausführende Person"),
    "OperatorsName": ("X", "Bedienende"),
    "OperatorIdentificationSequence": ("X", "Bedienende"),
    "PhysiciansOfRecord": ("X", "Behandelnde"),
    "NameOfPhysiciansReadingStudy": ("X", "Befundende"),
    "AdmissionID": ("X", "Aufnahmenummer"),
    "PerformedProcedureStepID": ("X", "Schrittkennung"),
    "PerformedProcedureStepDescription": ("X", "Freitext"),
    "PerformedProcedureStepStartDate": ("X", "Datum"),
    "PerformedProcedureStepStartTime": ("X", "Uhrzeit"),
    "RequestedProcedureID": ("X", "Auftragskennung"),
    # Einrichtung und Gerät
    "InstitutionName": ("X", "Einrichtung"),
    "InstitutionAddress": ("X", "Anschrift der Einrichtung"),
    "InstitutionalDepartmentName": ("X", "Abteilung"),
    "InstitutionCodeSequence": ("X", "Einrichtung"),
    "StationName": ("X", "Gerätename"),
    "DeviceSerialNumber": ("D", "Seriennummer des Scanners (Typ 1)"),
    "ContributingEquipmentSequence": ("X", "Geräte mit Einrichtung und Seriennummer"),
    # Bildzeitpunkt (Typ 1 im WSI-Modul)
    "AcquisitionDateTime": ("D", "Aufnahmezeitpunkt"),
    "ContentDate": ("D", "Datum"),
    "ContentTime": ("D", "Uhrzeit"),
    "FrameAcquisitionDateTime": ("D", "Aufnahmezeitpunkt je Bild"),
    # Präparat und Label
    "ContainerIdentifier": ("P", "Objektträger-Kennung → Pseudonym"),
    "SpecimenIdentifier": ("P", "Proben-Kennung → Pseudonym"),
    "IssuerOfTheContainerIdentifierSequence": ("X", "Herausgeber der Kennung"),
    "IssuerOfTheSpecimenIdentifierSequence": ("X", "Herausgeber der Kennung"),
    "AlternateContainerIdentifierSequence": ("X", "weitere Kennungen"),
    "SpecimenShortDescription": ("X", "Freitext"),
    "SpecimenDetailedDescription": ("X", "Freitext"),
    "LabelText": ("X", "Text auf dem Label"),
    "TextValue": ("T", "Freitext in Präparateangaben: Kennungsfelder → Pseudonym, sonst REMOVED"),
    "BarcodeValue": ("X", "Barcode"),
    # UIDs: neu, über alle Instanzen einheitlich
    "StudyInstanceUID": ("U", "UID"),
    "SeriesInstanceUID": ("U", "UID"),
    "SOPInstanceUID": ("U", "UID"),
    "FrameOfReferenceUID": ("U", "UID"),
    "SynchronizationFrameOfReferenceUID": ("U", "UID"),
    "ReferencedSOPInstanceUID": ("U", "UID"),
    "ReferencedFrameOfReferenceUID": ("U", "UID"),
    "SpecimenUID": ("U", "UID"),
    "DimensionOrganizationUID": ("U", "UID"),
    "ConcatenationUID": ("U", "UID"),
    "PyramidUID": ("U", "UID"),
    "UID": ("U", "UID"),
}

PLATZHALTER = {
    "AcquisitionDateTime": "19000101000000",
    "FrameAcquisitionDateTime": "19000101000000",
    "ContentDate": "19000101",
    "ContentTime": "000000",
    "DeviceSerialNumber": "0",
}

# Inhaltselemente der Präparatevorbereitung (SpecimenPreparationStepContentItemSequence): Kennungen im Textwert
KONZEPT_PROBEN_KENNUNG = "121041"  # DCM „Specimen Identifier“
KONZEPT_BEHAELTER_KENNUNG = "111700"  # DCM „Specimen Container Identifier“

ENTFERNTE_BILDTYPEN = {"LABEL": "Labelbild (Beschriftung, Barcode)", "OVERVIEW": "Übersichtsbild (zeigt das Label)"}


def _tags(aktion: str) -> dict[int, str]:
    erg = {}
    for wort, (a, _) in KATALOG.items():
        if a == aktion:
            t = tag_for_keyword(wort)
            if t is None:
                raise KeyError(f"unbekanntes DICOM-Schlüsselwort {wort}")
            erg[t] = wort
    return erg


TAGS_X, TAGS_Z, TAGS_D, TAGS_P, TAGS_U = (_tags(a) for a in "XZDPU")


@dataclass
class DicomErgebnis:
    """Pläne je behaltener Instanz und was nicht übertragen wird."""

    plaene: list[tuple[Path, Plan]] = field(default_factory=list)
    entfernt: list[tuple[Path, str]] = field(default_factory=list)
    pseudonyme: dict[str, str] = field(default_factory=dict)
    beziehungen: dict[str, str] = field(default_factory=dict)


def _bildtyp(ds: Dataset) -> str:
    werte = list(ds.get("ImageType", []))
    return str(werte[2]).upper() if len(werte) > 2 else ""


def _pixeldaten_beginn(fh: io.BufferedReader, nach_kopf: int) -> int:
    """Beginn des Pixeldaten-Elements. pydicom spult bei stop_before_pixels dorthin zurück; geprüft wird es hier."""
    fh.seek(nach_kopf)
    if fh.read(4) == PIXELDATEN_LE:
        return nach_kopf
    fh.seek(max(0, nach_kopf - 16))
    fenster = fh.read(48)
    i = fenster.find(PIXELDATEN_LE)
    if i < 0:
        raise ValueError("Pixeldaten-Element nicht gefunden (nur Little Endian wird unterstützt)")
    return max(0, nach_kopf - 16) + i


def _pseudonymisieren(ds: Dataset, dienst: Pseudonymdienst, klar_objekttraeger: str | None = None,
                      einheit: str = "objekttraeger") -> dict[str, str]:
    patient_klar = str(ds.get("PatientID", "") or ds.get("PatientName", "") or "unbekannt")
    psn = {"patient": dienst.pseudonym("patient", patient_klar)}
    traeger_klar = klar_objekttraeger or str(ds.get("ContainerIdentifier", "") or "")
    psn[einheit] = dienst.pseudonym(einheit, traeger_klar or str(ds.get("StudyInstanceUID", "")))
    if einheit != "objekttraeger":
        psn["objekttraeger"] = psn[einheit]  # Feld ContainerIdentifier (falls vorhanden) bekommt das Pseudonym der Einheit

    def proben_psn(wert: str) -> str:
        p = dienst.pseudonym("probe", wert)
        psn.setdefault("probe", p)
        return p

    def rueckruf(d: Dataset, elem) -> None:
        tag = int(elem.tag)
        if tag in TAGS_X:
            del d[elem.tag]
        elif tag in TAGS_Z:
            elem.value = Sequence([]) if elem.VR == "SQ" else ""
        elif tag in TAGS_D:
            elem.value = PLATZHALTER[TAGS_D[tag]]
        elif tag in TAGS_U:
            if elem.VM > 1:
                elem.value = [dienst.uid(str(v)) for v in elem.value]
            elif elem.value:
                elem.value = dienst.uid(str(elem.value))
        elif tag in TAGS_P:
            wort = TAGS_P[tag]
            if wort in ("PatientName", "PatientID"):
                elem.value = psn["patient"]
            elif wort == "ContainerIdentifier":
                elem.value = psn["objekttraeger"]
            elif wort == "SpecimenIdentifier" and elem.value:
                elem.value = proben_psn(str(elem.value))
        elif elem.keyword == "TextValue":
            konzept = d.get("ConceptNameCodeSequence") or [{}]
            code = str(konzept[0].get("CodeValue", ""))
            if code == KONZEPT_PROBEN_KENNUNG and elem.value:
                elem.value = proben_psn(str(elem.value))
            elif code == KONZEPT_BEHAELTER_KENNUNG and elem.value:
                elem.value = psn["objekttraeger"]
            elif elem.value:
                elem.value = "REMOVED"  # übriger Freitext (Datum, Kennungen, Bemerkungen): Inhalt unbekannt
        elif elem.VR in ("DA", "DT", "TM") and elem.value:
            # Alle übrigen Datums- und Zeitangaben (etwa FrameReferenceDateTime je Bild) als Platzhalter
            elem.value = {"DA": "19000101", "DT": "19000101000000", "TM": "000000"}[elem.VR]

    ds.remove_private_tags()
    ds.walk(rueckruf)
    ds.PatientIdentityRemoved = "YES"
    ds.DeidentificationMethod = "schnittweise: PS3.15 Basisprofil (Auszug WSI), Pseudonyme"  # LO, ≤ 64 Zeichen
    code = Dataset()
    code.CodeValue = "113100"
    code.CodingSchemeDesignator = "DCM"
    code.CodeMeaning = "Basic Application Confidentiality Profile"
    ds.DeidentificationMethodCodeSequence = Sequence([code])
    ds.LongitudinalTemporalInformationModified = "REMOVED"
    return psn


def _kopf_schreiben(ds: pydicom.FileDataset) -> tuple[bytes, list[str]]:
    hinweise = []
    for t in [t for t in ds.keys() if t.element == 0 and t.group != 2]:
        del ds[t]  # veraltete Gruppenlängen stimmen nach Änderungen nicht mehr
    if getattr(ds, "preamble", None) and any(ds.preamble):
        ds.preamble = b"\0" * 128
        hinweise.append("Präambel geleert (sie kann Daten einer zweiten Dateisicht tragen)")
    ds.file_meta.MediaStorageSOPInstanceUID = ds.SOPInstanceUID
    puffer = io.BytesIO()
    ds.save_as(puffer, enforce_file_format=True)
    return puffer.getvalue(), hinweise


def planen_serie(dateien: list[Path], dienst: Pseudonymdienst, klar_objekttraeger: str | None = None,
                 einheit: str = "objekttraeger") -> DicomErgebnis:
    """Plant alle Instanzen eines Objektträgers (oder einer Serie der Radiologie, einheit="studie").

    Label und Übersicht werden nicht übertragen. Das Patienten-Pseudonym hängt nur an der Patientenkennung, deshalb
    tragen Gewebeschnitte und eine Studie der Radiologie desselben Falls dasselbe Pseudonym (Record Linkage)."""
    erg = DicomErgebnis()
    behalten: list[tuple[Path, Plan, int, str]] = []
    for pfad in sorted(dateien):
        zaehler = ZaehlLeser(pfad)
        fh = io.BufferedReader(zaehler, buffer_size=64 * 1024)
        try:
            ds = pydicom.dcmread(fh, stop_before_pixels=True)
            beginn = _pixeldaten_beginn(fh, fh.tell())
        finally:
            fh.close()
        typ = _bildtyp(ds)
        if typ in ENTFERNTE_BILDTYPEN:
            erg.entfernt.append((pfad, ENTFERNTE_BILDTYPEN[typ]))
            continue
        psn = _pseudonymisieren(ds, dienst, klar_objekttraeger, einheit)
        for k, v in psn.items():
            erg.pseudonyme.setdefault(k, v)
        kopf, hinweise = _kopf_schreiben(ds)
        ersetzung = Ersetzung(0, beginn, neu=kopf, grund="DICOM-Kopf pseudonymisiert (PS3.15 Basisprofil, Auszug)")
        abdruck, gelesen_abdruck = fingerabdruck(pfad, (ersetzung,), mit_zaehler=True)
        breite = int(ds.get("TotalPixelMatrixColumns", 0) or ds.get("Columns", 0) or 0)
        plan = Plan(
            datei="",  # Zielname wird unten vergeben
            groesse_quelle=pfad.stat().st_size,
            ersetzungen=(ersetzung,),
            fingerabdruck=abdruck,
            format="DICOM WSI" if str(ds.get("Modality", "SM")) == "SM" else f"DICOM {ds.get('Modality')}",
            gelesen_bytes=zaehler.gelesen + gelesen_abdruck,
            hinweise=tuple(["Kopf neu (Länge alt " f"{beginn} → neu {len(kopf)} Bytes)", *hinweise]),
        )
        behalten.append((pfad, plan, breite, typ or "VOLUME"))
        for wort in ("StudyInstanceUID", "SeriesInstanceUID", "FrameOfReferenceUID", "PyramidUID"):
            if wort in ds:
                erg.beziehungen.setdefault(wort, str(ds.data_element(wort).value))
        erg.beziehungen.setdefault("ContainerIdentifier", psn["objekttraeger"])

    # Zielnamen ohne Hinweise auf die Quelle: Rolle und Ebene, größte Ebene zuerst
    behalten.sort(key=lambda x: (x[3] != "VOLUME", -x[2]))
    for i, (pfad, plan, _breite, typ) in enumerate(behalten):
        plan.datei = f"{typ.lower()}-{i:02d}.dcm"
        erg.plaene.append((pfad, plan))
    return erg
