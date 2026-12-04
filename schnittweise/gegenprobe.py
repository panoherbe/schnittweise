"""Zwei Gegenproben, unabhängig vom Planer: eigene Listen, eigene Leser.

Gegenprobe 1 (vor dem Versand, am Standort) liest die Ausgabe über die Plan-Sicht, also genau die Bytes, die gesendet
würden, ohne Kopie. Sie sucht in allen Kopf- und Verzeichnisdaten nach den identifizierenden Angaben, die sie selbst
aus dem Original ausliest („Spuren“), und prüft Regeln je Format. Die Bildkacheln durchsucht sie nicht: Der Plan
ändert sie nicht, und eine Bytesuche in komprimierten Daten liefert nur Zufallstreffer.

Gegenprobe 2 (in der Zielablage) kennt keine Klardaten. Sie öffnet die empfangene Datei mit einem Formatleser
(OpenSlide, pydicom, wsidicom) und prüft nach Regeln: kein Label- und Übersichtsbild, Pflichtfelder als Pseudonym,
keine Datums- oder Namensmuster in Metadaten, Bild lesbar.
"""

from __future__ import annotations

import io
import re
from pathlib import Path

import pydicom
import tifffile

from .plan import Plan, PlanSicht

PSEUDONYM = re.compile(r"^PSN-[PBSR]-[0-9A-Z]{10}$")
DATUM = re.compile(r"\b(19[5-9]\d|20[0-4]\d)[-:./]?(0[1-9]|1[0-2])[-:./]?(0[1-9]|[12]\d|3[01])\b|\b\d{2}/\d{2}/\d{2,4}\b")
MINDESTLAENGE = 4
MINDESTLAENGE_ZAHL = 6  # rein numerische Spuren erst ab 6 Ziffern (sonst Zufallstreffer in neuen UIDs)


def _spur(t: str) -> bool:
    t = t.strip()
    return len(t) >= (MINDESTLAENGE_ZAHL if t.isdigit() else MINDESTLAENGE)

# --- DICOM ------------------------------------------------------------------------------------------------------

DICOM_SPUR_WOERTER = {
    "PatientName", "PatientID", "PatientBirthDate", "OtherPatientIDs", "OtherPatientNames", "PatientAddress",
    "AccessionNumber", "StudyID", "ReferringPhysicianName", "RequestingPhysician", "OperatorsName",
    "PerformingPhysicianName", "InstitutionName", "InstitutionAddress", "InstitutionalDepartmentName", "StationName",
    "DeviceSerialNumber", "ContainerIdentifier", "SpecimenIdentifier", "LabelText", "BarcodeValue", "StudyDate",
    "SeriesDate", "AcquisitionDate", "ContentDate", "AcquisitionDateTime", "StudyInstanceUID", "SeriesInstanceUID",
    "SOPInstanceUID", "FrameOfReferenceUID", "SpecimenUID", "PyramidUID", "TextValue",
}
DICOM_PLATZHALTER = {"19000101", "19000101000000", "000000", "0", "YES", "NO"}


def spuren_dicom(dateien: list[Path]) -> set[str]:
    """Identifizierende Werte aus den Köpfen der Originale (bleiben am Standort)."""
    spuren: set[str] = set()
    for pfad in dateien:
        ds = pydicom.dcmread(pfad, stop_before_pixels=True)
        for elem in ds.iterall():
            if elem.tag.is_private_creator:
                continue  # Name eines privaten Datenblocks (etwa „APERIO“), keine Angabe zur Person
            if elem.tag.is_private and isinstance(elem.value, (str, bytes)):
                wert = elem.value.decode("latin-1", "replace") if isinstance(elem.value, bytes) else elem.value
                spuren.update(t for t in re.split(r"[\\^]", wert) if _spur(t))
            elif elem.keyword in DICOM_SPUR_WOERTER and elem.value not in (None, ""):
                werte = elem.value if elem.VM > 1 else [elem.value]
                for w in werte:
                    for t in re.split(r"[\\^]", str(w)):
                        if _spur(t) and t not in DICOM_PLATZHALTER:
                            spuren.add(t)
    return spuren


def _gefunden(spur: str, daten: bytes) -> bool:
    """UIDs nur als ganze UID (nicht als Anfang einer anderen), alles andere als Teilfolge."""
    roh = spur.encode("latin-1", "replace")
    if re.fullmatch(r"\d+(\.\d+)+", spur):
        return re.search(rb"(?<![0-9.])" + re.escape(roh) + rb"(?![0-9.])", daten) is not None
    return roh in daten


def _dicom_regeln(ds: pydicom.Dataset) -> list[str]:
    befunde = []
    typ = list(ds.get("ImageType", []))
    if len(typ) > 2 and str(typ[2]).upper() in ("LABEL", "OVERVIEW"):
        befunde.append(f"Bildtyp {typ[2]} darf nicht übertragen werden")
    if ds.get("PatientIdentityRemoved") != "YES":
        befunde.append("PatientIdentityRemoved fehlt")
    for wort in ("PatientName", "PatientID", "ContainerIdentifier"):
        if wort in ds and not PSEUDONYM.match(str(ds.data_element(wort).value)):
            befunde.append(f"{wort} ist kein Pseudonym")
    for wort in ("LabelText", "BarcodeValue", "InstitutionName", "InstitutionAddress", "OtherPatientIDsSequence"):
        if wort in ds:
            befunde.append(f"{wort} vorhanden")
    for elem in ds.iterall():
        if elem.tag.is_private:
            befunde.append(f"privates Attribut {elem.tag}")
        elif elem.VR in ("DA", "DT") and elem.value and str(elem.value) not in DICOM_PLATZHALTER:
            befunde.append(f"Datum in {elem.keyword}")
        elif elem.keyword == "SpecimenIdentifier" and elem.value and not PSEUDONYM.match(str(elem.value)):
            befunde.append("SpecimenIdentifier ist kein Pseudonym")
    return befunde


def vorab_dicom(quelle: Path, plan: Plan, spuren: set[str]) -> dict:
    sicht = PlanSicht(quelle, plan)
    try:
        ds = pydicom.dcmread(sicht, stop_before_pixels=True)
        kopf_ende = sicht.tell()
        sicht.seek(0)
        kopf = sicht.read(kopf_ende)
    finally:
        sicht.close()
    befunde = _dicom_regeln(ds)
    befunde += [f"Spur im Kopf: {s[:3]}…" for s in sorted(spuren) if _gefunden(s, kopf)]
    return {"datei": plan.datei, "gelesen_bytes": len(kopf), "befunde": befunde, "bestanden": not befunde}


def ziel_dicom(dateien: list[Path], lesen: bool = True) -> dict:
    befunde: list[str] = []
    beziehungen: dict[str, set[str]] = {"StudyInstanceUID": set(), "SeriesInstanceUID": set(), "FrameOfReferenceUID": set()}
    for pfad in dateien:
        ds = pydicom.dcmread(pfad, stop_before_pixels=True)
        befunde += [f"{pfad.name}: {b}" for b in _dicom_regeln(ds)]
        for wort in beziehungen:
            if wort in ds:
                beziehungen[wort].add(str(ds.data_element(wort).value))
    for wort, werte in beziehungen.items():
        if len(werte) > 1:
            befunde.append(f"{wort} uneinheitlich über die Instanzen ({len(werte)} Werte)")
    lesbar = None
    modalitaeten = {str(pydicom.dcmread(p, stop_before_pixels=True).get("Modality", "SM")) for p in dateien[:1]}
    if lesen and modalitaeten != {"SM"}:
        # Radiologie desselben Falls (etwa postmortale CT): jede Instanz mit pydicom samt Pixeldaten lesen
        try:
            lesbar = all(pydicom.dcmread(p).pixel_array.size > 0 for p in dateien)
        except Exception as e:  # nicht lesbar ist ein Befund
            befunde.append(f"pydicom kann die Pixeldaten nicht lesen: {type(e).__name__}")
            lesbar = False
        art = f"DICOM {sorted(modalitaeten)[0]}"
        return {"format": art, "dateien": len(dateien), "lesbar": lesbar, "befunde": befunde, "bestanden": not befunde}
    try:
        if not lesen:
            raise ImportError  # Leseprüfung abgeschaltet (Regeltests mit synthetischen Minimaldateien)
        from wsidicom import WsiDicom  # Bild über den Standardleser öffnen

        with WsiDicom.open(str(dateien[0].parent)) as wsi:
            region = wsi.read_region((0, 0), 0, (64, 64))
            lesbar = region.size == (64, 64)
            if wsi.labels or wsi.overviews:
                befunde.append("wsidicom findet Label oder Übersicht")
    except ImportError:
        pass
    except Exception as e:  # Datei nicht lesbar ist ein Befund, kein Absturz
        befunde.append(f"wsidicom kann die Serie nicht öffnen: {type(e).__name__}")
        lesbar = False
    return {"format": "DICOM WSI", "dateien": len(dateien), "lesbar": lesbar, "befunde": befunde, "bestanden": not befunde}


# --- TIFF / SVS -------------------------------------------------------------------------------------------------

TIFF_SPUR_FELDER = {269, 285, 306, 315, 316, 42016}
APERIO_SPUR_SCHLUESSEL = {"filename", "date", "time", "user", "scanscope id", "barcode", "imageid", "dsr id", "slide", "rack"}


NDPI_TEXTFELDER = {65427, 65442}  # Reference, Seriennummer des Scanners
NDPI_EIGENSCHAFTEN = 65449  # Liste „Schlüssel=Wert“ (Created, Updated, NDP.S/N, Macro.S/N, …)
NDPI_QUELLE = 65421  # SourceLens: −1 Übersicht (Makro)
# Schlüssel, deren Werte Personen, Proben, Geräte oder Zeitpunkte kennzeichnen. Nicht: technische Zeiten wie
# EXPOSURE_TIME oder SCANNING_TIME_IN_SEC (Fehlalarm im Messlauf vom 18.11.2026); echte Datumswerte findet _echtes_datum.
EIGENSCHAFT_SPUR = re.compile(
    r"(s/n|serial|barcode|created|updated|reference|user|operator|slide_?(id|name)|project_?name|datetime|"
    r"(^|[._])date($|[._])|creationdate)",
    re.I,
)
BESCHREIBEND = re.compile(r"_(type|width|height|format|quality|compression|level|count)$", re.I)  # nur Bildangaben


def _kennungsschluessel(schluessel: str) -> bool:
    return bool(EIGENSCHAFT_SPUR.search(schluessel)) and not BESCHREIBEND.search(schluessel.strip())


def _werte_aus_liste(text: str) -> set[str]:
    erg = set()
    for zeile in text.replace("\r", "\n").split("\n"):
        if "=" in zeile:
            k, w = (x.strip() for x in zeile.split("=", 1))
            if _kennungsschluessel(k) and _spur(w) and not _platzhalter(w):
                erg.add(w)
    return erg


def _platzhalter(wert: str) -> bool:
    """Ersatzwerte gelten als bereinigt: nur X, Nullen, Leerzeichen und Trennzeichen oder Datum 1900/00."""
    w = wert.strip().strip("\0")
    return not w or set(w) <= set("X0 :./-_") or w.startswith(("1900", "01/01/00", "01/01/1900"))


# Ventana BIF: Kennungen als Attribute im XMP (Tag 700); Philips TIFF: Attribute im XML der Bildbeschreibung
VENTANA_XMP = re.compile(r"\b(JP2FileName|UnitNumber|UserName|Barcode1D|Barcode2D|BaseName|BuildDate)\s*=\s*[\"']([^\"']*)[\"']")
PHILIPS_ATTRIBUT = re.compile(
    r'<Attribute\s+Name="(PIM_DP_UFS_BARCODE|DICOM_ACQUISITION_DATETIME|DICOM_DEVICE_SERIAL_NUMBER|PIIM_DP_SCANNER_OPERATOR_ID|'
    r'PIIM_DP_SCANNER_RACK_NUMBER|PIIM_DP_SCANNER_SLOT_NUMBER|PIM_DP_SOURCE_FILE|DICOM_DATE_OF_LAST_CALIBRATION)"[^>]*>([^<]*)<')
PHILIPS_BILD = re.compile(r'PIM_DP_IMAGE_TYPE"[^>]*>(LABELIMAGE|MACROIMAGE)<.*?PIM_DP_IMAGE_DATA"[^>]*>([^<]*)<', re.S)


def _philips_werte(xml: str) -> set[str]:
    """Kennungswerte aus dem Philips-XML; der Strichcode steht dort Base64-kodiert, gesucht wird auch der Klartext."""
    import base64
    import binascii

    erg = set()
    for name, w in PHILIPS_ATTRIBUT.findall(xml):
        w = w.replace("&quot;", "").strip().strip('"')
        if _spur(w) and not _platzhalter(w):
            erg.add(w)
            if name == "PIM_DP_UFS_BARCODE":
                try:
                    klar = base64.b64decode(w, validate=True).decode("utf-8")
                except (binascii.Error, UnicodeDecodeError):
                    klar = ""
                if _spur(klar):
                    erg.add(klar)
    return erg


MIRAX_KENNUNGEN = {"SLIDE_NAME", "SLIDE_ID", "PROJECT_NAME", "SLIDE_CREATIONDATETIME", "SLIDE_UTC_CREATIONDATETIME",
                   "SCANNER_HARDWARE_ID", "SCANNER_ID"}
MIRAX_MUSTER = re.compile(r"(barcode|serial|s/n|user|operator)", re.I)


def _echtes_datum(text: str) -> bool:
    """Ein Datum, das kein Platzhalter ist (WSI-Anon setzt 01/01/00, 1900:01:01 oder 01/01/1900)."""
    return any(not _platzhalter(m.group(0)) for m in DATUM.finditer(text))


def spuren_mirax(slidedat: Path) -> set[str]:
    erg = set()
    for zeile in slidedat.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        if "=" in zeile:
            k, w = (x.strip() for x in zeile.split("=", 1))
            if (k.upper() in MIRAX_KENNUNGEN or (MIRAX_MUSTER.search(k) and not BESCHREIBEND.search(k))) and _spur(w) and not _platzhalter(w):
                erg.add(w)
    return erg


def spuren_tiff(pfad: Path) -> set[str]:
    spuren: set[str] = set()
    with tifffile.TiffFile(pfad) as tif:
        for seite in tif.pages:
            for tag in seite.tags.values():
                if tag.code in NDPI_TEXTFELDER and isinstance(tag.value, str) and _spur(tag.value.strip("\0 ")):
                    spuren.add(tag.value.strip("\0 "))
                elif tag.code == NDPI_EIGENSCHAFTEN and isinstance(tag.value, str):
                    spuren |= _werte_aus_liste(tag.value)
                elif tag.code in TIFF_SPUR_FELDER and isinstance(tag.value, str):
                    wert = tag.value.strip("\0 ")
                    if _spur(wert):
                        spuren.add(wert)
                elif tag.code == 700 and isinstance(tag.value, (bytes, str)):
                    xmp = tag.value.decode("utf-8", "replace") if isinstance(tag.value, bytes) else tag.value
                    spuren.update(w for _, w in VENTANA_XMP.findall(xmp) if _spur(w) and not _platzhalter(w))
                elif tag.code == 270 and isinstance(tag.value, str) and "<Attribute" in tag.value:
                    spuren |= _philips_werte(tag.value)
                elif tag.code == 270 and isinstance(tag.value, str):
                    for paar in tag.value.split("|")[1:]:
                        if "=" in paar:
                            k, w = (x.strip() for x in paar.split("=", 1))
                            if k.lower() in APERIO_SPUR_SCHLUESSEL and _spur(w):
                                spuren.add(w)
    return spuren


def _seite_ist_label_oder_uebersicht(seite: tifffile.TiffPage) -> bool:
    quelle = seite.tags.get(NDPI_QUELLE)
    if quelle is not None and quelle.value == -1:
        return True  # NDPI: Übersichtsbild (zeigt das Label)
    text = (seite.description or "").lower()
    return bool(re.search(r"(^|[\r\n])\s*(label|macro)\b", text))


def _luecken(groesse: int, bereiche: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Alles außer den Bilddaten: die Bereiche, in denen Kopf-, Verzeichnis- und Textdaten liegen können."""
    erg, pos = [], 0
    for ab, bis in sorted(bereiche):
        if ab > pos:
            erg.append((pos, ab))
        pos = max(pos, bis)
    if pos < groesse:
        erg.append((pos, groesse))
    return erg


def vorab_tiff(quelle: Path, plan: Plan, spuren: set[str]) -> dict:
    befunde: list[str] = []
    gelesen = 0
    bilddaten = []
    with tifffile.TiffFile(io.BufferedReader(PlanSicht(quelle, plan))) as tif:  # eigene Sicht; tifffile schließt sie
        for i, seite in enumerate(tif.pages):
            if _seite_ist_label_oder_uebersicht(seite):
                befunde.append(f"Seite {i} ist Label oder Übersicht")
            for art, daten in PHILIPS_BILD.findall(seite.description or ""):
                if len(daten.strip()) > 64 and set(daten.strip()) - set("0A=/"):
                    befunde.append(f"Seite {i}: Philips-{art} im XML noch vorhanden")
            bilddaten += [(ab, ab + n) for ab, n in zip(seite.dataoffsets, seite.databytecounts) if n]
    sicht = PlanSicht(quelle, plan)
    try:
        suchbar = [s.encode("latin-1", "replace") for s in spuren]
        laengste = max((len(s) for s in suchbar), default=1)
        for ab, bis in _luecken(plan.groesse_ziel, bilddaten):
            # in Blöcken mit Überlappung, damit keine Spur an einer Blockgrenze durchrutscht
            pos = ab
            while pos < bis:
                ende = min(bis, pos + 8 * 1024 * 1024)
                sicht.seek(pos)
                block = sicht.read(min(bis, ende + laengste) - pos)
                gelesen += len(block)
                for s in spuren:
                    if _gefunden(s, block):
                        befunde.append(f"Spur in Kopf- oder Verzeichnisdaten bei {pos}: {s[:3]}…")
                pos = ende
    finally:
        sicht.close()
    return {"datei": plan.datei, "gelesen_bytes": gelesen, "befunde": sorted(set(befunde)), "bestanden": not befunde}


def vorab_mirax(geplant: list[tuple[Path, Plan]], spuren: set[str]) -> dict:
    """MIRAX: Text- und Indexdateien (Slidedat.ini, Index.dat) der Ausgabe gegen die Spuren; Bilddaten nicht."""
    befunde, gelesen = [], 0
    for quelle, plan in geplant:
        if quelle.name.lower() not in ("slidedat.ini", "index.dat"):
            continue
        sicht = PlanSicht(quelle, plan)
        try:
            daten = sicht.read(plan.groesse_ziel)
        finally:
            sicht.close()
        gelesen += len(daten)
        befunde += [f"Spur in {quelle.name}: {s[:3]}…" for s in sorted(spuren) if _gefunden(s, daten)]
    return {"datei": "MIRAX", "gelesen_bytes": gelesen, "befunde": befunde, "bestanden": not befunde}


def ziel_tiff(pfad: Path) -> dict:
    befunde: list[str] = []
    lesbar = None
    try:
        import openslide
    except ImportError:
        openslide = None
    if openslide is not None:
        with openslide.OpenSlide(str(pfad)) as s:
            for name in s.associated_images:
                if name in ("label", "macro"):
                    befunde.append(f"Begleitbild „{name}“ vorhanden")
            for k, v in s.properties.items():
                kl = k.lower()
                if _platzhalter(v):
                    continue
                if kl.startswith("aperio.") and kl.split(".", 1)[1] in APERIO_SPUR_SCHLUESSEL - {"filename"}:
                    befunde.append(f"Feld {k} vorhanden")
                elif kl == "aperio.filename" and not PSEUDONYM.match(v):
                    befunde.append("aperio.Filename ist kein Pseudonym")
                elif kl.endswith("slide_id"):
                    continue  # MIRAX: WSI-Anon setzt eine Zufallskennung; Gegenprobe 1 prüft, dass die alte fehlt
                elif kl.startswith(("hamamatsu.", "mirax.", "ventana.", "philips.")) and _kennungsschluessel(kl.split(".", 1)[1]):
                    befunde.append(f"Feld {k} nicht bereinigt")
                elif kl in ("tiff.datetime", "tiff.artist", "tiff.hostcomputer", "tiff.documentname") and v.strip():
                    befunde.append(f"Feld {k} nicht leer")
                elif _echtes_datum(v) and not kl.startswith(("openslide.", "tiff.resolution")):
                    befunde.append(f"Datumsmuster in {k}")
            breite, hoehe = s.level_dimensions[0]
            region = s.read_region((breite // 2, hoehe // 2), 0, (64, 64))
            lesbar = region.size == (64, 64)
    else:
        with tifffile.TiffFile(pfad) as tif:
            for i, seite in enumerate(tif.pages):
                if _seite_ist_label_oder_uebersicht(seite):
                    befunde.append(f"Seite {i} ist Label oder Übersicht")
            lesbar = tif.pages[0].shape is not None
    return {"format": "TIFF/SVS", "lesbar": lesbar, "befunde": befunde, "bestanden": not befunde and lesbar is not False}


def ziel(ordner: Path, eintraege: list[dict]) -> dict:
    """Gegenprobe 2 für ein Präparat in der Zielablage (Signatur passt zu `transfer.Empfaenger.pruefen`)."""
    dicom = [ordner / e["name"] for e in eintraege if str(e.get("format", "")).startswith("DICOM")]
    andere = [ordner / e["name"] for e in eintraege if not str(e.get("format", "")).startswith("DICOM")]
    teile = []
    if dicom:
        teile.append(ziel_dicom(dicom))
    for pfad in andere:
        if pfad.parent != ordner and not pfad.name.endswith(".mrxs"):
            continue  # Begleitdateien eines Multi-File-Formats: über das Öffnen der Hauptdatei geprüft
        teile.append(dict(ziel_tiff(pfad), datei=pfad.name))
    return {"teile": teile, "bestanden": all(t["bestanden"] for t in teile)}
