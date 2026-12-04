"""Änderungsplan aus WSI-Anon (EMPAIA): die unveränderte Logik von WSI-Anon über eine aufzeichnende Dateischicht.

WSI-Anon kennt Aperio SVS, Hamamatsu NDPI, MIRAX, Ventana BIF und Philips TIFF/iSyntax. Seine Dateizugriffe laufen
über eine schmale Schicht (`file-api.h`); im Browser ersetzt `js-file.c` sie und zeichnet Änderungen auf. Für den
Server ersetzt `wsianon_plan/plan-file.c` sie auf dieselbe Weise: WSI-Anon läuft „an Ort und Stelle“, schreibt aber
nichts, sondern hinterlässt je Datei eine Liste (Stelle, Bytes). Daraus entsteht hier der Änderungsplan.

Die Bibliothek `libwsianon-plan.so` baut das Dockerfile aus den Quellen von WSI-Anon (Stand EMPAIA 3.10.0, MIT) und
`plan-file.c`; ihr Pfad steht in `SCHNITTWEISE_WSIANON`.
"""

from __future__ import annotations

import ctypes
import io
import os
import re
from dataclasses import dataclass
from pathlib import Path

import tifffile

from ..plan import ZaehlLeser, Ersetzung, Plan, fingerabdruck
from ..pseudonymdienst import Pseudonymdienst

BIBLIOTHEK = os.environ.get("SCHNITTWEISE_WSIANON", "/usr/local/lib/libwsianon-plan.so")
ENDUNGEN = {".svs": "Aperio SVS", ".ndpi": "Hamamatsu NDPI", ".mrxs": "MIRAX", ".bif": "Ventana BIF", ".tiff": "Philips TIFF"}


class WsiAnonFehler(RuntimeError):
    pass


@dataclass
class Geplant:
    quelle: Path
    plan: Plan


class WsiAnonPlaner:
    def __init__(self, bibliothek: str = BIBLIOTHEK) -> None:
        lib = ctypes.CDLL(bibliothek)
        lib.anonymize_wsi_inplace.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_bool, ctypes.c_bool]
        lib.anonymize_wsi_inplace.restype = ctypes.c_int32
        lib.plan_reset.restype = None
        lib.plan_file_count.restype = ctypes.c_size_t
        lib.plan_file_name.argtypes = [ctypes.c_size_t]
        lib.plan_file_name.restype = ctypes.c_char_p
        for name in ("plan_file_original_size", "plan_file_size"):
            getattr(lib, name).argtypes = [ctypes.c_size_t]
            getattr(lib, name).restype = ctypes.c_uint64
        lib.plan_file_truncated.argtypes = [ctypes.c_size_t]
        lib.plan_file_truncated.restype = ctypes.c_int32
        lib.plan_file_bytes_read.argtypes = [ctypes.c_size_t]
        lib.plan_file_bytes_read.restype = ctypes.c_uint64
        lib.plan_change_count.argtypes = [ctypes.c_size_t]
        lib.plan_change_count.restype = ctypes.c_size_t
        for name in ("plan_change_start", "plan_change_length"):
            getattr(lib, name).argtypes = [ctypes.c_size_t, ctypes.c_size_t]
            getattr(lib, name).restype = ctypes.c_uint64
        lib.plan_change_data.argtypes = [ctypes.c_size_t, ctypes.c_size_t]
        lib.plan_change_data.restype = ctypes.POINTER(ctypes.c_ubyte)
        self.lib = lib

    def _aufzeichnen(self, pfad: Path) -> dict[str, dict]:
        lib = self.lib
        lib.plan_reset()
        rc = lib.anonymize_wsi_inplace(str(pfad).encode(), b"", False, False)
        if rc != 0:
            lib.plan_reset()
            raise WsiAnonFehler(f"WSI-Anon meldet {rc} für {pfad.name}")
        erg = {}
        for i in range(lib.plan_file_count()):
            name = lib.plan_file_name(i).decode()
            aenderungen = []
            for j in range(lib.plan_change_count(i)):
                laenge = lib.plan_change_length(i, j)
                daten = ctypes.string_at(lib.plan_change_data(i, j), laenge)
                aenderungen.append((lib.plan_change_start(i, j), daten))
            erg[os.path.realpath(name)] = {
                "groesse_original": lib.plan_file_original_size(i),
                "groesse": lib.plan_file_size(i),
                "neu_geschrieben": bool(lib.plan_file_truncated(i)),
                "gelesen": lib.plan_file_bytes_read(i),  # was WSI-Anon aus dem Original las
                "aenderungen": aenderungen,
            }
        lib.plan_reset()
        return erg

    def planen(self, pfad: Path, dienst: Pseudonymdienst, klar: str | None = None) -> tuple[list[Geplant], dict]:
        """Pläne für alle Dateien des Präparats (bei MIRAX auch die unveränderten) und die Pseudonyme."""
        pfad = pfad.resolve()
        aufzeichnung = self._aufzeichnen(pfad)
        psn = dienst.pseudonym("objekttraeger", klar or pfad.stem)
        dateien = [pfad]
        if pfad.suffix.lower() == ".mrxs":
            ordner = pfad.with_suffix("")
            dateien += sorted(p for p in ordner.iterdir() if p.is_file())
        erg = []
        for quelle in dateien:
            info = aufzeichnung.get(os.path.realpath(quelle))
            ersetzungen = _philips_nachbessern(_ersetzungen(quelle, info)) if info else []
            gelesen_wsianon = info["gelesen"] if info else 0
            gelesen_ergaenzung = [0]
            hinweise = ["Plan aus WSI-Anon (EMPAIA 3.10.0) über aufzeichnende Dateischicht"] if ersetzungen else []
            if quelle.suffix.lower() in (".svs", ".ndpi", ".tif", ".tiff", ".bif"):
                ergaenzt = _tiff_ergaenzen(quelle, ersetzungen, gelesen_ergaenzung)
                if ergaenzt:
                    ersetzungen += ergaenzt
                    hinweise.append("Katalog-Ergänzung: TIFF-Textfelder (DateTime, Artist, …) und NDPI-Kennungen ersetzt")
            if quelle == pfad:
                ziel = f"{psn}{pfad.suffix.lower()}"
            else:
                ziel = f"{psn}/{quelle.name}"  # MIRAX: Ordnername muss zum Namen der .mrxs-Datei passen
            plan = Plan(
                datei=ziel,
                groesse_quelle=quelle.stat().st_size,
                ersetzungen=tuple(ersetzungen),
                format=ENDUNGEN.get(pfad.suffix.lower(), "WSI"),
                hinweise=tuple(hinweise),
            )
            plan.fingerabdruck, gelesen = fingerabdruck(quelle, plan.ersetzungen, mit_zaehler=True)
            # alles, was beim Planen gelesen wurde: WSI-Anon, Katalog-Ergänzung, Fingerabdruck
            plan.gelesen_bytes = gelesen_wsianon + gelesen_ergaenzung[0] + gelesen
            erg.append(Geplant(quelle, plan))
        unbekannt = set(aufzeichnung) - {os.path.realpath(d) for d in dateien}
        if unbekannt:
            raise WsiAnonFehler(f"WSI-Anon schrieb in Dateien außerhalb des Präparats: {sorted(unbekannt)}")
        return erg, {"objekttraeger": psn}


NDPI_TEXTFELDER = (65427, 65442)  # Reference, Seriennummer
NDPI_EIGENSCHAFTEN = 65449  # „Schlüssel=Wert“-Liste
NDPI_KENNUNG = re.compile(r"(s/n|serial|barcode|created|updated|reference|user|operator)", re.I)


TIFF_TEXTFELDER = {269: "X", 285: "X", 315: "X", 316: "X", 42016: "X", 306: "1900:01:01 00:00:00"}
# Philips TIFF: Attribute im XML der Bildbeschreibung, die WSI-Anon stehen lässt. DICOM_DERIVATION_DESCRIPTION trägt den
# Quelldateinamen mit Fallnummer, Strichcode und Scanzeit (gefunden an Philips-1.tiff, 04.12.2026)
PHILIPS_ERGAENZUNG = re.compile(rb'(<Attribute\s+Name="(?:DICOM_DERIVATION_DESCRIPTION|PIM_DP_SOURCE_FILE)"[^>]*>)([^<]*)(<)')


def _tiff_ergaenzen(quelle: Path, vorhanden: list[Ersetzung], gelesen: list[int] | None = None) -> list[Ersetzung]:
    """Katalog-Ergänzung nach WSI-Anon für TIFF-basierte Formate (gleiche Länge, nichts doppelt).

    - TIFF-Standardfelder: DateTime wird zum Platzhalter 1900:01:01 00:00:00 (wie WSI-Anon bei NDPI), DocumentName,
      PageName, Artist, HostComputer, ImageUniqueID durch X. WSI-Anon (bis 3.9.0) ließ sie bei Aperio stehen; die Ergänzung bleibt als zweite Sicherung.
    - NDPI: die Eigenschaftsliste (Tag 65449: Erstell- und Änderungsdatum, Seriennummern von Scanner und
      Übersichtskamera) und die Felder 65427/65442, die WSI-Anon unberührt lässt.
    """
    belegt = [(e.start, e.ende) for e in vorhanden]

    def frei(a: int, b: int) -> bool:
        return all(b <= x or a >= y for x, y in belegt)

    erg: list[Ersetzung] = []
    gesehen: set[int] = set()
    werte: dict[bytes, bytes] = {}  # Wert eines TIFF-Textfelds → Ersatz gleicher Länge (für verwaiste Kopien)
    zaehler_tif, zaehler_f = ZaehlLeser(quelle), ZaehlLeser(quelle)  # gelesene Bytes zählen (gelesen[0])
    with tifffile.TiffFile(io.BufferedReader(zaehler_tif, buffer_size=64 * 1024)) as tif, \
            io.BufferedReader(zaehler_f, buffer_size=64 * 1024) as f:
        for seite in tif.pages:
            beschreibung = seite.tags.get(270)
            if beschreibung is not None and beschreibung.valueoffset not in gesehen and "<Attribute" in str(beschreibung.value)[:4096]:
                gesehen.add(beschreibung.valueoffset)
                f.seek(beschreibung.valueoffset)
                xml = f.read(beschreibung.count)
                sauber = _philips_xml_bereinigen(xml)
                ab, bis = beschreibung.valueoffset, beschreibung.valueoffset + len(xml)
                if sauber != xml and frei(ab, bis):
                    erg.append(Ersetzung(ab, bis, neu=sauber, grund="Katalog-Ergänzung Philips-XML"))
            for code in (*TIFF_TEXTFELDER, *NDPI_TEXTFELDER, NDPI_EIGENSCHAFTEN):
                tag = seite.tags.get(code)
                if tag is None or tag.dtype != 2 or tag.valueoffset in gesehen:
                    continue
                gesehen.add(tag.valueoffset)
                f.seek(tag.valueoffset)
                alt = f.read(tag.count)
                neu = bytearray(alt)
                if code == NDPI_EIGENSCHAFTEN:
                    pos = 0
                    for zeile in alt.split(b"\n"):
                        if b"=" in zeile:
                            schluessel, wert = zeile.split(b"=", 1)
                            wert = wert.rstrip(b"\r\0")
                            if NDPI_KENNUNG.search(schluessel.decode("latin-1")) and wert:
                                ab = pos + len(schluessel) + 1
                                neu[ab : ab + len(wert)] = b"X" * len(wert)
                        pos += len(zeile) + 1
                elif code in TIFF_TEXTFELDER and TIFF_TEXTFELDER[code] != "X":
                    wert = alt.rstrip(b"\0")
                    platzhalter = TIFF_TEXTFELDER[code].encode()[: len(wert)]
                    neu[: len(wert)] = platzhalter.ljust(len(wert), b" ")
                else:
                    wert = alt.rstrip(b"\0")
                    neu[: len(wert)] = b"X" * len(wert)
                bis = tag.valueoffset + tag.count
                if code in TIFF_TEXTFELDER and len(alt.rstrip(b"\0")) >= 8:
                    werte[alt.rstrip(b"\0")] = bytes(neu[: len(alt.rstrip(b"\0"))])
                if bytes(neu) != alt and frei(tag.valueoffset, bis):
                    erg.append(Ersetzung(tag.valueoffset, bis, neu=bytes(neu), grund="Katalog-Ergänzung TIFF/NDPI"))
        erg += _verwaiste_kopien(tif, f, werte, belegt + [(e.start, e.ende) for e in erg])
    zaehler_tif.close()  # tifffile schließt einen übergebenen Datenstrom nicht selbst
    if gelesen is not None:
        gelesen[0] += zaehler_tif.gelesen + zaehler_f.gelesen
    return erg


def _philips_xml_bereinigen(xml: bytes) -> bytes:
    """Werte der Philips-Attribute aus PHILIPS_ERGAENZUNG durch X gleicher Länge (XML bleibt gültig)."""
    def ersetzen(m: re.Match) -> bytes:
        wert = m.group(2)
        if not wert or wert == b"%FILENAME%" or not set(wert) - set(b"X"):
            return m.group(0)
        return m.group(1) + b"X" * len(wert) + m.group(3)
    return PHILIPS_ERGAENZUNG.sub(ersetzen, xml)


def _philips_nachbessern(ersetzungen: list[Ersetzung]) -> list[Ersetzung]:
    """WSI-Anon schreibt das Philips-XML als einen Block neu; in diesem Block die übrigen Kennungen ergänzen."""
    erg = []
    for e in ersetzungen:
        if e.neu and b"<Attribute" in e.neu:
            neu = _philips_xml_bereinigen(e.neu)
            if neu != e.neu:
                e = Ersetzung(e.start, e.ende, neu=neu, grund=f"{e.grund} + Katalog-Ergänzung Philips-XML")
        erg.append(e)
    return erg


def _verwaiste_kopien(tif, f, werte: dict[bytes, bytes], belegt: list[tuple[int, int]]) -> list[Ersetzung]:
    """Dieselben Kennungswerte außerhalb der Bilddaten, etwa in verwaisten älteren Kopien der Verzeichnisdaten.

    Ventana BIF (gefunden an Ventana-1.bif, 04.12.2026) enthält ältere Kopien der Verzeichniswerte mit der
    Aufnahmezeit, auf die kein Verzeichnis mehr zeigt: Kein TIFF-Leser sieht sie, WSI-Anon bereinigt sie deshalb nicht.
    Gesucht wird nur außerhalb der Bilddaten (Kacheln und Streifen aller Seiten), in Blöcken mit Überlappung."""
    if not werte:
        return []
    bild = sorted((o, o + n) for seite in tif.pages for o, n in zip(seite.dataoffsets, seite.databytecounts) if n)
    groesse = f.seek(0, 2)
    luecken, pos = [], 0
    for ab, bis in bild:
        if ab > pos:
            luecken.append((pos, ab))
        pos = max(pos, bis)
    if pos < groesse:
        luecken.append((pos, groesse))
    laengste = max(len(w) for w in werte)
    erg, gesehen = [], set()
    for ab, bis in luecken:
        p = ab
        while p < bis:
            ende = min(bis, p + 8 * 1024 * 1024)
            f.seek(p)
            block = f.read(min(bis, ende + laengste) - p)
            for alt, neu in werte.items():
                i = block.find(alt)
                while i >= 0:
                    start = p + i
                    if start not in gesehen and all(start + len(alt) <= x or start >= y for x, y in belegt):
                        gesehen.add(start)
                        erg.append(Ersetzung(start, start + len(alt), neu=neu, grund="Katalog-Ergänzung: verwaiste Kopie"))
                    i = block.find(alt, i + 1)
            p = ende
    return erg


def _ersetzung(ab: int, bis: int, inhalt: bytes, grund: str) -> Ersetzung:
    if inhalt and inhalt.count(inhalt[:1]) == len(inhalt) and len(inhalt) == bis - ab:
        return Ersetzung(ab, bis, fuell=inhalt[0], grund=grund)  # etwa Bilddaten, mit „0“ überschrieben
    return Ersetzung(ab, bis, neu=bytes(inhalt), grund=grund)


def _ersetzungen(quelle: Path, info: dict) -> list[Ersetzung]:
    """Aufgezeichnete Schreibvorgänge → überlappungsfreie Ersetzungen (spätere Schreibvorgänge gewinnen)."""
    alt = info["groesse_original"]
    neu = info["groesse"]
    aenderungen = info["aenderungen"]
    grund = "WSI-Anon"
    if info["neu_geschrieben"]:
        inhalt = bytearray(neu)
        for start, daten in aenderungen:
            inhalt[start : start + len(daten)] = daten
        return [Ersetzung(0, alt, neu=bytes(inhalt), grund="Datei neu geschrieben (WSI-Anon)")]
    bereiche: list[list[int]] = []
    for a, b in sorted((s, s + len(d)) for s, d in aenderungen):
        if bereiche and a <= bereiche[-1][1]:
            bereiche[-1][1] = max(bereiche[-1][1], b)
        else:
            bereiche.append([a, b])
    erg: list[Ersetzung] = []
    anhang = bytearray(max(0, neu - alt))
    with open(quelle, "rb") as f:
        for a, b in bereiche:
            puffer = bytearray(b - a)
            original = b""
            if a < alt:
                f.seek(a)
                original = f.read(min(b, alt) - a)
                puffer[: len(original)] = original
            for s, d in aenderungen:
                x, y = max(a, s), min(b, s + len(d))
                if x < y:
                    puffer[x - a : y - a] = d[x - s : y - s]
            innen = min(b, alt) - a if a < alt else 0
            if innen > 0 and bytes(puffer[:innen]) != original[:innen]:
                erg.append(_ersetzung(a, a + innen, bytes(puffer[:innen]), grund))
            if b > alt:
                ab = max(a, alt)
                anhang[ab - alt : b - alt] = puffer[ab - a : b - a]
    if anhang:
        erg.append(Ersetzung(alt, alt, neu=bytes(anhang), grund="am Dateiende angefügt (WSI-Anon)"))
    return erg


def verfuegbar(bibliothek: str = BIBLIOTHEK) -> bool:
    return Path(bibliothek).exists()
