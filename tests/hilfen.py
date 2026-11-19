"""Erzeugt kleine, synthetische Testdateien (erfundene Angaben, keine echten Personen)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pydicom
from pydicom.dataset import Dataset, FileDataset, FileMetaDataset
from pydicom.encaps import encapsulate
from pydicom.sequence import Sequence
from pydicom.uid import JPEGBaseline8Bit, generate_uid

WSI_KLASSE = "1.2.840.10008.5.1.4.1.1.77.1.6"  # VL Whole Slide Microscopy Image Storage

# Erfundene Klardaten, nach denen die Gegenproben suchen
KLAR = {
    "PatientName": "Mustermann^Erika",
    "PatientID": "PAT-0815-4711",
    "PatientBirthDate": "19640812",
    "AccessionNumber": "E26-004711",
    "ContainerIdentifier": "E26-004711-A1-HE",
    "SpecimenIdentifier": "E26-004711-A1",
    "InstitutionName": "Institut fuer Beispielpathologie",
    "DeviceSerialNumber": "SN-998877",
    "LabelText": "E26-004711 A1 HE Mustermann",
    "BarcodeValue": "E26004711A1",
    "StudyDate": "20260314",
}


def _code(wert: str, schema: str, bedeutung: str) -> Dataset:
    c = Dataset()
    c.CodeValue = wert
    c.CodingSchemeDesignator = schema
    c.CodeMeaning = bedeutung
    return c


def dicom_instanz(
    pfad: Path, typ: str, studie: str, serie: str, rahmen: str, breite: int, frames: int = 3, bildbytes: int = 200
) -> bytes:
    """Schreibt eine Instanz und gibt ihre Pixeldaten-Bytes (gekapselt) zurück."""
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = WSI_KLASSE
    sop = generate_uid()
    meta.MediaStorageSOPInstanceUID = sop
    meta.TransferSyntaxUID = JPEGBaseline8Bit
    ds = FileDataset(str(pfad), {}, file_meta=meta, preamble=b"\0" * 128)
    ds.SOPClassUID = WSI_KLASSE
    ds.SOPInstanceUID = sop
    ds.StudyInstanceUID = studie
    ds.SeriesInstanceUID = serie
    ds.FrameOfReferenceUID = rahmen
    ds.ImageType = ["ORIGINAL", "PRIMARY", typ, "NONE"]
    ds.Modality = "SM"
    ds.PatientName = KLAR["PatientName"]
    ds.PatientID = KLAR["PatientID"]
    ds.PatientBirthDate = KLAR["PatientBirthDate"]
    ds.PatientSex = "F"
    ds.StudyDate = KLAR["StudyDate"]
    ds.StudyTime = "101500"
    ds.AccessionNumber = KLAR["AccessionNumber"]
    ds.StudyID = "4711"
    ds.ReferringPhysicianName = "Dr^Einsender"
    ds.InstitutionName = KLAR["InstitutionName"]
    ds.Manufacturer = "Beispielhersteller"
    ds.ManufacturerModelName = "Scanner 1"
    ds.DeviceSerialNumber = KLAR["DeviceSerialNumber"]
    ds.SoftwareVersions = "1.0"
    ds.AcquisitionDateTime = "20260314101500"
    ds.ContentDate = "20260314"
    ds.ContentTime = "101500"
    ds.ContainerIdentifier = KLAR["ContainerIdentifier"]
    ds.LabelText = KLAR["LabelText"]
    ds.BarcodeValue = KLAR["BarcodeValue"]
    probe = Dataset()
    probe.SpecimenIdentifier = KLAR["SpecimenIdentifier"]
    probe.SpecimenUID = generate_uid()
    schritt = Dataset()
    inhalt = Dataset()
    inhalt.ValueType = "TEXT"
    inhalt.ConceptNameCodeSequence = Sequence([_code("121041", "DCM", "Specimen Identifier")])
    inhalt.TextValue = KLAR["SpecimenIdentifier"]
    zeit = Dataset()
    zeit.ValueType = "DATETIME"
    zeit.ConceptNameCodeSequence = Sequence([_code("111702", "DCM", "DateTime of processing")])
    zeit.DateTime = "20260313080000"
    schritt.SpecimenPreparationStepContentItemSequence = Sequence([inhalt, zeit])
    probe.SpecimenPreparationSequence = Sequence([schritt])
    ds.SpecimenDescriptionSequence = Sequence([probe])
    ds.add_new(0x00091010, "LO", "privat: Scannerprotokoll Mustermann")
    ds.Rows = 16
    ds.Columns = 16
    ds.TotalPixelMatrixColumns = breite
    ds.TotalPixelMatrixRows = breite
    ds.NumberOfFrames = frames
    ds.SamplesPerPixel = 3
    ds.PhotometricInterpretation = "YBR_FULL_422"
    ds.BitsAllocated = 8
    ds.BitsStored = 8
    ds.HighBit = 7
    ds.PixelRepresentation = 0
    ds.PlanarConfiguration = 0
    rng = np.random.default_rng(breite)
    bilder = [
        b"\xff\xd8" + rng.integers(0, 255, bildbytes + i, dtype=np.uint8).tobytes() + b"\xff\xd9" for i in range(frames)
    ]
    ds.PixelData = encapsulate(bilder)
    ds["PixelData"].VR = "OB"
    ds.save_as(pfad, enforce_file_format=True)
    roh = pfad.read_bytes()
    return roh[roh.rfind(b"\xe0\x7f\x10\x00") :]


def dicom_objekttraeger(ordner: Path) -> dict[str, bytes]:
    """Ein Objektträger: zwei Ebenen, Label, Übersicht. Liefert Pixeldaten-Bytes je Dateiname."""
    ordner.mkdir(parents=True, exist_ok=True)
    studie, serie, rahmen = generate_uid(), generate_uid(), generate_uid()
    pixel = {}
    for name, typ, breite in [
        ("scan_E26-004711_lvl0.dcm", "VOLUME", 4096),
        ("scan_E26-004711_lvl1.dcm", "VOLUME", 1024),
        ("scan_E26-004711_label.dcm", "LABEL", 400),
        ("scan_E26-004711_overview.dcm", "OVERVIEW", 800),
    ]:
        pixel[name] = dicom_instanz(ordner / name, typ, studie, serie, rahmen, breite)
    return pixel


# --- Aperio-artige TIFF-Pyramide ---------------------------------------------------------------------------------

SVS_KLAR = {
    "Filename": "E26-004711-A1-HE",
    "Date": "03/14/26",
    "Time": "10:15:00",
    "User": "4f2c9a1e-0000-4711-8899-mustermann",
    "ScanScope ID": "SS1234",
    "Barcode": "E26004711A1",
    "DateTime": "2026:03:14 10:15:00",
}


def svs_objekttraeger(pfad: Path, breite: int = 1024, bigtiff: bool = False) -> dict[str, np.ndarray]:
    """Kleine SVS-artige Datei: Ebenen unkomprimiert, Label LZW, Übersicht JPEG (wie echte Aperio-Dateien)."""
    import tifffile

    rng = np.random.default_rng(7)
    ebene0 = rng.integers(0, 255, (breite, breite, 3), dtype=np.uint8)
    ebene1 = ebene0[::2, ::2].copy()
    vorschau = ebene0[::8, ::8].copy()
    label = rng.integers(0, 255, (100, 200, 3), dtype=np.uint8)
    uebersicht = rng.integers(0, 255, (200, 400, 3), dtype=np.uint8)
    kopf = "Aperio Image Library v12.0.15"
    k = SVS_KLAR
    beschreibung0 = (
        f"{kopf}\r\n{breite}x{breite} [0,0 {breite}x{breite}] (256x256) RAW"
        f"|AppMag = 20|MPP = 0.5|Filename = {k['Filename']}|Date = {k['Date']}|Time = {k['Time']}"
        f"|User = {k['User']}|ScanScope ID = {k['ScanScope ID']}|Barcode = {k['Barcode']}|Left = 25.6"
    )
    with tifffile.TiffWriter(pfad, bigtiff=bigtiff) as tw:
        gemeinsam = dict(photometric="rgb", metadata=None, software=False)
        tw.write(ebene0, tile=(256, 256), description=beschreibung0, datetime=k["DateTime"], **gemeinsam)
        tw.write(vorschau, description=f"{kopf}\r\n{breite}x{breite} -> {breite // 8}x{breite // 8} - ", **gemeinsam)
        tw.write(ebene1, tile=(256, 256), description=f"{kopf}\r\n{breite}x{breite} -> {breite // 2}x{breite // 2}", **gemeinsam)
        tw.write(label, description=f"{kopf}\nlabel 200x100", subfiletype=1, compression="lzw", **gemeinsam)
        tw.write(uebersicht, description=f"{kopf}\nmacro 400x200", subfiletype=9, compression="jpeg", **gemeinsam)
    return {"ebene0": ebene0, "ebene1": ebene1, "vorschau": vorschau, "label": label, "uebersicht": uebersicht}
