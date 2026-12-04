"""Ein Obduktionsfall (NATON) als Testdaten: Gewebeschnitt (DICOM WSI) und postmortale CT (PMCT), beide simuliert.

- **Gewebeschnitt:** die Pyramide eines offenen OpenSlide-Testbilds (DICOM WSI, CC0) mit neuen UIDs und einem
  simulierten Obduktionskopf: Patientenkennung und -name, Sektionsnummer als Auftragsnummer, Präparate- und
  Objektträgerkennung aus der Sektionsnummer, Einrichtung „Rechtsmedizin Standort A (simuliert)“, Studienbeschreibung
  mit Sektionsnummer und Organ. Label und Übersicht des Testbilds fallen weg; dafür ein eigenes Labelbild, in das die
  Sektionsnummer als Text und als Strichcode-Zeile eingebrannt ist (wie auf einem echten Objektträger).
- **Zweiter Schnitt als Aperio SVS:** Pixel eines offenen Aperio-Testbilds, Sektionsnummer in Dateiname, Titel,
  Strichcode und Bildbeschreibung, Aufnahmezeit im TIFF-Feld DateTime, Label mit eingebrannter Sektionsnummer.
- **PMCT:** eine synthetische CT-Serie (Phantom aus Ellipsen: Körper, Lungen, Wirbelsäule; Hounsfield-Werte), derselbe
  Patient, dieselbe Sektionsnummer, Modalität CT. Sie steht für die Radiologie desselben Falls im RACOON-Archiv.

Beide liegen danach als Serie im Datenverzeichnis (`dicom/<SeriesInstanceUID>/`, Quelle des Transfers) und per STOW-RS
im Bildarchiv des Standorts. Rückgabe: der Demo-Eintrag für `fhir_testdaten.py` (Obduktion, Todesursache, Organ, UIDs).

    python werkzeuge/obduktion_testdaten.py --quelle /daten/wsi/dicom/<Serie> --wsi /daten/wsi --archiv <DICOMweb-Basis>
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

import numpy as np
import pydicom
from PIL import Image, ImageDraw, ImageFont
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.sequence import Sequence
from pydicom.uid import ExplicitVRLittleEndian, generate_uid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

FALL = {
    "patient_kennung": "SIM-P-0900417",
    "patient_name": "OBDUKTION^SIMULIERT^ACHT",
    "geburt": "19510312",
    "geschlecht": "M",
    "sektionsnummer": "SN-2026-0417",
    "todesursache": "U07.1",
    "organ": "Lunge",
    "datum": "2026-11-16",
    "einrichtung": "Rechtsmedizin Standort A (simuliert)",
}
CT_SOP = "1.2.840.10008.5.1.4.1.1.2"  # CT Image Storage


def _kopf(ds: Dataset, studie: str, serie: str, rahmen: str) -> None:
    f = FALL
    ds.PatientID = f["patient_kennung"]
    ds.PatientName = f["patient_name"]
    ds.PatientBirthDate = f["geburt"]
    ds.PatientSex = f["geschlecht"]
    ds.AccessionNumber = f["sektionsnummer"]
    ds.StudyID = f["sektionsnummer"][-4:]
    ds.InstitutionName = f["einrichtung"]
    ds.ReferringPhysicianName = "RECHTSMEDIZIN^SIMULIERT"
    ds.StudyDate = ds.ContentDate = f["datum"].replace("-", "")
    ds.StudyTime = ds.ContentTime = "101500"
    ds.StudyInstanceUID, ds.SeriesInstanceUID = studie, serie
    if "FrameOfReferenceUID" in ds or ds.get("Modality") == "CT":
        ds.FrameOfReferenceUID = rahmen


def gewebeschnitt(quelle: Path, ziel_wurzel: Path) -> dict:
    """Pyramide des Testbilds mit Obduktionskopf; Label mit eingebrannter Sektionsnummer statt Label und Übersicht."""
    f = FALL
    studie, serie, rahmen, pyramide = generate_uid(), generate_uid(), generate_uid(), generate_uid()
    ziel = ziel_wurzel / serie
    ziel.mkdir(parents=True, exist_ok=True)
    volumen = None
    for pfad in sorted(quelle.glob("*.dcm")):
        ds = pydicom.dcmread(pfad)
        typ = [str(x).upper() for x in ds.get("ImageType", [])]
        if len(typ) > 2 and typ[2] in ("LABEL", "OVERVIEW", "THUMBNAIL"):
            continue
        _kopf(ds, studie, serie, rahmen)
        ds.SOPInstanceUID = ds.file_meta.MediaStorageSOPInstanceUID = generate_uid()
        ds.ContainerIdentifier = f"{f['sektionsnummer']}-L1"
        ds.StudyDescription = f"Obduktion {f['sektionsnummer']}, {f['organ']}, HE"
        ds.SeriesDescription = f"{f['sektionsnummer']} {f['organ']} HE"
        for sp in ds.get("SpecimenDescriptionSequence", []):
            sp.SpecimenIdentifier = f"{f['sektionsnummer']}-L"
            sp.SpecimenUID = generate_uid()
        if "PyramidUID" in ds:
            ds.PyramidUID = pyramide
        ds.save_as(ziel / f"{ds.SOPInstanceUID}.dcm", enforce_file_format=True)
        if volumen is None or int(ds.get("TotalPixelMatrixColumns", 0)) < int(volumen.get("TotalPixelMatrixColumns", 0)):
            volumen = ds  # die kleinste Ebene dient als Vorlage für das Label
    label = _label(volumen)
    label.save_as(ziel / f"{label.SOPInstanceUID}.dcm", enforce_file_format=True)
    return {"studie": studie, "serie": serie, "ordner": str(ziel), "instanzen": len(list(ziel.glob("*.dcm")))}


def _label(vorlage: Dataset) -> Dataset:
    """Labelinstanz (ImageType LABEL) mit Sektionsnummer im Bild, unkomprimiert RGB."""
    f = FALL
    bild = Image.new("RGB", (640, 320), (246, 246, 240))
    zeichnen = ImageDraw.Draw(bild)
    try:
        schrift = ImageFont.truetype("DejaVuSans-Bold.ttf", 44)
        klein = ImageFont.truetype("DejaVuSans.ttf", 30)
    except OSError:
        schrift = klein = ImageFont.load_default()
    zeichnen.text((24, 24), f["sektionsnummer"], fill=(10, 10, 10), font=schrift)
    zeichnen.text((24, 96), f"{f['organ']} L1  HE", fill=(10, 10, 10), font=klein)
    zeichnen.text((24, 140), "Rechtsmedizin A", fill=(10, 10, 10), font=klein)
    x = 24
    for i, z in enumerate(f["sektionsnummer"].encode()):  # Strichcode-Zeile (nur Optik)
        for bit in range(8):
            breite = 3 if (z >> bit) & 1 else 1
            zeichnen.rectangle([x, 220, x + breite - 1, 290], fill=(0, 0, 0))
            x += breite + 2
    ds = copy.deepcopy(vorlage)
    for wort in ("PixelData", "ExtendedOffsetTable", "ExtendedOffsetTableLengths", "PerFrameFunctionalGroupsSequence",
                 "ICCProfile", "OpticalPathSequence"):
        if wort in ds:
            del ds[wort]
    ds.file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds.ImageType = ["ORIGINAL", "PRIMARY", "LABEL", "NONE"]
    ds.SOPInstanceUID = ds.file_meta.MediaStorageSOPInstanceUID = generate_uid()
    ds.Rows, ds.Columns = bild.height, bild.width
    ds.TotalPixelMatrixRows, ds.TotalPixelMatrixColumns = bild.height, bild.width
    ds.NumberOfFrames = 1
    ds.SamplesPerPixel, ds.PhotometricInterpretation, ds.PlanarConfiguration = 3, "RGB", 0
    ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 8, 8, 7, 0
    ds.LossyImageCompression = "00"
    ds.DimensionOrganizationType = "TILED_FULL"
    ds.LabelText = f"{FALL['sektionsnummer']} {FALL['organ']} L1"
    ds.BarcodeValue = FALL["sektionsnummer"].replace("-", "")
    ds.SpecimenLabelInImage = "YES"
    ds.BurnedInAnnotation = "YES"
    op = Dataset()
    op.OpticalPathIdentifier = "1"
    op.IlluminationTypeCodeSequence = Sequence([_code("111744", "DCM", "Brightfield illumination")])
    op.IlluminationColorCodeSequence = Sequence([_code("414298005", "SCT", "Full Spectrum")])
    ds.OpticalPathSequence = Sequence([op])
    ds.NumberOfOpticalPaths = 1
    ds.PixelData = np.asarray(bild, dtype=np.uint8).tobytes()
    ds["PixelData"].VR = "OB"
    return ds


def _code(wert: str, schema: str, text: str) -> Dataset:
    c = Dataset()
    c.CodeValue, c.CodingSchemeDesignator, c.CodeMeaning = wert, schema, text
    return c


def pmct(ziel_wurzel: Path, schichten: int = 24, groesse: int = 256) -> dict:
    """Synthetische postmortale CT: Phantom (Körper, Lungen, Wirbelsäule) in Hounsfield-Werten."""
    f = FALL
    studie, serie, rahmen = generate_uid(), generate_uid(), generate_uid()
    ziel = ziel_wurzel / serie
    ziel.mkdir(parents=True, exist_ok=True)
    y, x = np.mgrid[0:groesse, 0:groesse]
    m = groesse / 2
    for i in range(schichten):
        hu = np.full((groesse, groesse), -1000, dtype=np.int16)  # Luft
        koerper = ((x - m) / (0.42 * groesse)) ** 2 + ((y - m) / (0.30 * groesse)) ** 2 <= 1
        hu[koerper] = 40
        for sx in (-0.18, 0.18):
            lunge = ((x - m - sx * groesse) / (0.13 * groesse)) ** 2 + ((y - m + 0.02 * groesse) / (0.20 * groesse)) ** 2 <= 1
            hu[lunge & koerper] = -820 + 15 * (i % 5)
        wirbel = ((x - m) / (0.05 * groesse)) ** 2 + ((y - m - 0.18 * groesse) / (0.05 * groesse)) ** 2 <= 1
        hu[wirbel] = 700
        ds = Dataset()
        ds.file_meta = FileMetaDataset()
        ds.file_meta.MediaStorageSOPClassUID = CT_SOP
        ds.file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
        ds.SOPClassUID = CT_SOP
        ds.SOPInstanceUID = ds.file_meta.MediaStorageSOPInstanceUID = generate_uid()
        ds.Modality = "CT"
        _kopf(ds, studie, serie, rahmen)
        ds.StudyDescription = f"Postmortale CT (PMCT) {f['sektionsnummer']}"
        ds.SeriesDescription = "PMCT Ganzkörper (synthetisch)"
        ds.BodyPartExamined = "WHOLEBODY"
        ds.SeriesNumber, ds.InstanceNumber = 1, i + 1
        ds.ImageType = ["ORIGINAL", "PRIMARY", "AXIAL"]
        ds.Manufacturer = "schnittweise (synthetisch)"
        ds.ImagePositionPatient = [-m, -m, float(-i * 5)]
        ds.ImageOrientationPatient = [1, 0, 0, 0, 1, 0]
        ds.PixelSpacing, ds.SliceThickness = [1.5, 1.5], 5.0
        ds.Rows = ds.Columns = groesse
        ds.SamplesPerPixel, ds.PhotometricInterpretation = 1, "MONOCHROME2"
        ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 16, 16, 15, 1
        ds.RescaleIntercept, ds.RescaleSlope, ds.RescaleType = 0, 1, "HU"
        ds.WindowCenter, ds.WindowWidth = -600, 1500
        ds.PixelData = hu.tobytes()
        ds["PixelData"].VR = "OW"
        ds.save_as(ziel / f"{ds.SOPInstanceUID}.dcm", enforce_file_format=True)
    return {"studie": studie, "serie": serie, "ordner": str(ziel), "instanzen": schichten}


def gewebeschnitt_svs(quelle_svs: Path, ziel_ordner: Path) -> dict:
    """Zweiter Schnitt desselben Falls als Aperio SVS: Pixel des offenen Testbilds (Ebene 0), Sektionsnummer in
    Dateiname, Titel, Strichcode und Bildbeschreibung, Aufnahmezeit im TIFF-Feld DateTime, Label (LZW) mit
    eingebrannter Sektionsnummer, Übersicht (JPEG) mit dem Label darauf."""
    import tifffile

    f = FALL
    with tifffile.TiffFile(quelle_svs) as t:
        ebene0 = t.pages[0].asarray()[..., :3]
    h, w = ebene0.shape[:2]
    ebene1 = ebene0[::2, ::2].copy()
    label = np.asarray(_labelbild().resize((400, 200)), dtype=np.uint8)
    uebersicht_bild = Image.new("RGB", (800, 300), (238, 238, 232))
    uebersicht_bild.paste(_labelbild().resize((240, 120)), (20, 90))
    uebersicht = np.asarray(uebersicht_bild, dtype=np.uint8)
    name = f"{f['sektionsnummer']}-L2"
    kopf = "Aperio Image Library v12.0.15"
    beschreibung0 = (f"{kopf}\r\n{w}x{h} [0,0 {w}x{h}] (240x240) JPEG/RGB Q=90|AppMag = 20|MPP = 0.499|Filename = {name}"
                     f"|Title = Obduktion {f['sektionsnummer']} {f['organ']}|Date = 11/16/26|Time = 10:15:00"
                     f"|User = rechtsmedizin.a|ScanScope ID = SS1234|Barcode = {f['sektionsnummer'].replace('-', '')}L2")
    ziel_ordner.mkdir(parents=True, exist_ok=True)
    pfad = ziel_ordner / f"{name}.svs"
    with tifffile.TiffWriter(pfad) as tw:
        gemeinsam = dict(photometric="rgb", metadata=None, software=False)
        tw.write(ebene0, tile=(240, 240), compression="jpeg", compressionargs={"level": 90}, description=beschreibung0,
                 datetime="2026:11:16 10:15:00", **gemeinsam)
        tw.write(ebene0[::16, ::16].copy(), compression="jpeg", compressionargs={"level": 90}, description=f"{kopf}\r\n{w}x{h} -> {w // 16}x{h // 16} - ", **gemeinsam)
        tw.write(ebene1, tile=(240, 240), compression="jpeg", compressionargs={"level": 90}, description=f"{kopf}\r\n{w}x{h} -> {w // 2}x{h // 2}", **gemeinsam)
        tw.write(label, description=f"{kopf}\nlabel 400x200", subfiletype=1, compression="lzw", **gemeinsam)
        tw.write(uebersicht, description=f"{kopf}\nmacro 800x300", subfiletype=9, compression="jpeg", compressionargs={"level": 90}, **gemeinsam)
    return {"pfad": str(pfad), "ort": f"{ziel_ordner.name}/{pfad.name}"}


def _labelbild() -> Image.Image:
    bild = Image.new("RGB", (640, 320), (246, 246, 240))
    z = ImageDraw.Draw(bild)
    try:
        gross, klein = ImageFont.truetype("DejaVuSans-Bold.ttf", 44), ImageFont.truetype("DejaVuSans.ttf", 30)
    except OSError:
        gross = klein = ImageFont.load_default()
    z.text((24, 24), FALL["sektionsnummer"], fill=(10, 10, 10), font=gross)
    z.text((24, 96), f"{FALL['organ']} L2  HE", fill=(10, 10, 10), font=klein)
    z.text((24, 140), "Rechtsmedizin A", fill=(10, 10, 10), font=klein)
    return bild


def anlegen(quelle: Path, wsi: Path, archiv: str | None, quelle_svs: Path | None = None) -> dict:
    from schnittweise.dicomweb import stow

    wsi_erg = gewebeschnitt(quelle, wsi / "dicom")
    ct = pmct(wsi / "dicom")
    if archiv:
        for e in (wsi_erg, ct):
            e["im_archiv"] = stow(archiv, sorted(Path(e["ordner"]).glob("*.dcm")))
    svs = gewebeschnitt_svs(quelle_svs, wsi / "obduktion") if quelle_svs else None
    return {
        "svs_ort": svs["ort"] if svs else None,
        "obduktion": True, "patient_kennung": FALL["patient_kennung"], "sektionsnummer": FALL["sektionsnummer"],
        "todesursache": FALL["todesursache"], "organ": FALL["organ"], "faerbung": "HE", "datum": FALL["datum"],
        "dicom": True, "studie": wsi_erg["studie"], "serie": wsi_erg["serie"],
        "ct_studie": ct["studie"], "ct_serie": ct["serie"], "dicomweb": archiv or "",
        "instanzen": {"gewebeschnitt": wsi_erg["instanzen"], "pmct": ct["instanzen"]},
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--quelle", type=Path, required=True, help="Ordner einer offenen DICOM-WSI-Serie (Testbild)")
    ap.add_argument("--wsi", type=Path, required=True, help="Datenverzeichnis des Standorts")
    ap.add_argument("--archiv", help="DICOMweb-Basis des Bildarchivs (STOW-RS)")
    a = ap.parse_args()
    print(json.dumps(anlegen(a.quelle, a.wsi, a.archiv), ensure_ascii=False, indent=1))
