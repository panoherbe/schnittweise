"""TIFF-basierte WSI (Aperio SVS und TIFF-Pyramiden im selben Aufbau): Pseudonymisierung als Änderungsplan.

Der Planer liest nur die Verzeichnisse (IFDs) und Textfelder. Er

- löst Label- und Übersichtsbild aus der IFD-Kette (der Zeiger der vorigen Seite springt über sie hinweg) und
  überschreibt ihre Bilddaten und Textfelder mit Nullen, damit kein Rest in der Datei bleibt;
- ersetzt in der Bildbeschreibung (Aperio: „Schlüssel = Wert“-Paare) den Dateinamen durch das Pseudonym und entfernt
  Datum, Uhrzeit, Benutzer, Gerätekennung, Barcode; ein neuer, längerer Text wandert ans Dateiende;
- leert identifizierende Standardfelder (Datum, Urheber, Rechnername, Dokumentname).

Die Bildkacheln bleiben unverändert.
"""

from __future__ import annotations

import io
import re
import struct
from pathlib import Path

import tifffile

from ..plan import Ersetzung, Plan, ZaehlLeser, fingerabdruck
from ..pseudonymdienst import Pseudonymdienst

# Standardfelder (ASCII), die geleert werden
FELDER_LEEREN = {269: "DocumentName", 285: "PageName", 306: "DateTime", 315: "Artist", 316: "HostComputer", 42016: "ImageUniqueID"}
# Aperio-Bildbeschreibung: Schlüssel, deren Paar entfernt wird, und Schlüssel, deren Wert das Pseudonym wird
APERIO_ENTFERNEN = {"date", "time", "time zone", "user", "scanscope id", "dsr id", "imageid", "barcode", "rack", "slide", "copyright", "scannerid", "patient", "case"}
APERIO_PSEUDONYM = {"filename"}

ROLLE_LABEL = "label"
ROLLE_UEBERSICHT = "uebersicht"


class Format:
    """Aufbau der TIFF-Variante: klassisch (32 Bit) oder BigTIFF (64 Bit)."""

    def __init__(self, tif: tifffile.TiffFile) -> None:
        f = tif.tiff
        if f.is_ndpi:
            raise ValueError("NDPI: eigener Planer nötig (64-Bit-Erweiterung der Offsets)")
        self.bo = tif.byteorder  # '<' oder '>'
        self.groesse_offset = f.offsetsize  # 4 oder 8
        self.groesse_anzahl = f.tagnosize  # 2 oder 8
        self.groesse_eintrag = f.tagsize  # 12 oder 20
        self.groesse_zaehler = 4 if f.offsetsize == 4 else 8
        self.erster_zeiger = 4 if f.offsetsize == 4 else 8

    def zahl(self, wert: int, groesse: int) -> bytes:
        return struct.pack(self.bo + {2: "H", 4: "I", 8: "Q"}[groesse], wert)


def rolle(seite: tifffile.TiffPage) -> str | None:
    """Label oder Übersicht (Aperio: in der Bildbeschreibung benannt); sonst None."""
    text = (seite.description or "").lower()
    if re.search(r"(^|[\r\n])\s*label\b", text):
        return ROLLE_LABEL
    if re.search(r"(^|[\r\n])\s*macro\b", text):
        return ROLLE_UEBERSICHT
    return None


def _anzahl_eintraege(fh, seite: tifffile.TiffPage, fmt: Format) -> int:
    fh.seek(seite.offset)
    roh = fh.read(fmt.groesse_anzahl)
    return struct.unpack(fmt.bo + ("H" if fmt.groesse_anzahl == 2 else "Q"), roh)[0]


def _zeiger_ort(fh, seite: tifffile.TiffPage, fmt: Format) -> int:
    """Ort des Zeigers auf die nächste Seite (hinter den Einträgen der IFD)."""
    return seite.offset + fmt.groesse_anzahl + _anzahl_eintraege(fh, seite, fmt) * fmt.groesse_eintrag


def aperio_beschreibung(text: str, psn_objekttraeger: str) -> tuple[str, list[str]]:
    """Neue Aperio-Beschreibung und die entfernten bzw. ersetzten Schlüssel."""
    teile = text.split("|")
    neu, geaendert = [teile[0]], []
    for paar in teile[1:]:
        schluessel = paar.split("=", 1)[0].strip().lower()
        if schluessel in APERIO_ENTFERNEN:
            geaendert.append(paar.split("=", 1)[0].strip())
            continue
        if schluessel in APERIO_PSEUDONYM:
            neu.append(f"{paar.split('=', 1)[0].rstrip()} = {psn_objekttraeger}")
            geaendert.append(paar.split("=", 1)[0].strip())
            continue
        neu.append(paar)
    return "|".join(neu), geaendert


class _Schreiber:
    """Sammelt Ersetzungen; Werte, die nicht an ihren alten Platz passen, wandern ans Dateiende."""

    def __init__(self, fmt: Format, groesse: int) -> None:
        self.fmt = fmt
        self.groesse = groesse
        self.ersetzungen: list[Ersetzung] = []
        self.anhang = bytearray()

    def ascii(self, tag: tifffile.TiffTag, neu: bytes, grund: str) -> None:
        """Schreibt ein ASCII-Feld neu (`neu` ohne abschließende Null)."""
        fmt = self.fmt
        neu = neu + b"\0"
        zaehler_ort = tag.offset + 4
        wert_ort = zaehler_ort + fmt.groesse_zaehler
        alt_inline = tag.count <= fmt.groesse_offset
        if len(neu) <= fmt.groesse_offset:
            eintrag = fmt.zahl(len(neu), fmt.groesse_zaehler) + neu.ljust(fmt.groesse_offset, b"\0")
            self.ersetzungen.append(Ersetzung(zaehler_ort, wert_ort + fmt.groesse_offset, neu=eintrag, grund=grund))
            if not alt_inline:
                self.ersetzungen.append(Ersetzung(tag.valueoffset, tag.valueoffset + tag.count, fuell=0, grund=grund))
        elif not alt_inline and len(neu) <= tag.count:
            self.ersetzungen.append(
                Ersetzung(zaehler_ort, zaehler_ort + fmt.groesse_zaehler, neu=fmt.zahl(len(neu), fmt.groesse_zaehler), grund=grund)
            )
            rest = neu + b"\0" * (tag.count - len(neu))
            self.ersetzungen.append(Ersetzung(tag.valueoffset, tag.valueoffset + tag.count, neu=rest, grund=grund))
        else:
            if (self.groesse + len(self.anhang)) % 2:
                self.anhang += b"\0"  # Werte beginnen an geraden Stellen
            ort = self.groesse + len(self.anhang)
            self.anhang += neu
            eintrag = fmt.zahl(len(neu), fmt.groesse_zaehler) + fmt.zahl(ort, fmt.groesse_offset)
            self.ersetzungen.append(Ersetzung(zaehler_ort, wert_ort + fmt.groesse_offset, neu=eintrag, grund=grund))
            if not alt_inline:
                self.ersetzungen.append(Ersetzung(tag.valueoffset, tag.valueoffset + tag.count, fuell=0, grund=grund))

    def nullen(self, ab: int, laenge: int, grund: str) -> None:
        if laenge > 0:
            self.ersetzungen.append(Ersetzung(ab, ab + laenge, fuell=0, grund=grund))

    def zeiger(self, ort: int, wert: int, grund: str) -> None:
        g = self.fmt.groesse_offset
        self.ersetzungen.append(Ersetzung(ort, ort + g, neu=self.fmt.zahl(wert, g), grund=grund))

    def fertig(self) -> list[Ersetzung]:
        erg = _zusammenfassen(self.ersetzungen)
        if self.anhang:
            erg.append(Ersetzung(self.groesse, self.groesse, neu=bytes(self.anhang), grund="neue Textwerte am Dateiende"))
        return erg


def _zusammenfassen(ersetzungen: list[Ersetzung]) -> list[Ersetzung]:
    """Doppelte Nullungen (etwa geteilte Kacheln) zusammenlegen; andere Überlappungen bleiben ein Fehler."""
    nullen = sorted((e for e in ersetzungen if e.fuell == 0), key=lambda e: e.start)
    sonst = [e for e in ersetzungen if e.fuell != 0]
    zusammen: list[Ersetzung] = []
    for e in nullen:
        if zusammen and e.start <= zusammen[-1].ende:
            letzte = zusammen[-1]
            zusammen[-1] = Ersetzung(letzte.start, max(letzte.ende, e.ende), fuell=0, grund=letzte.grund)
        else:
            zusammen.append(e)
    return zusammen + sonst


def planen(pfad: Path, dienst: Pseudonymdienst, datei: str | None = None) -> tuple[Plan, dict]:
    """Plan für eine TIFF-basierte WSI. Rückgabe: Plan und Pseudonyme (Objektträger)."""
    zaehler = ZaehlLeser(pfad)
    fh = io.BufferedReader(zaehler, buffer_size=64 * 1024)
    groesse = pfad.stat().st_size
    hinweise: list[str] = []
    with tifffile.TiffFile(fh) as tif:
        fmt = Format(tif)
        seiten = list(tif.pages)
        erste = seiten[0]
        beschreibung = erste.description or ""
        ist_aperio = beschreibung.startswith("Aperio")
        # Klartext des Objektträgers: Aperio-Dateiname, sonst der Dateiname
        m = re.search(r"\|\s*Filename\s*=\s*([^|\r\n]*)", beschreibung)
        klar = (m.group(1).strip() if m else "") or pfad.stem
        psn = {"objekttraeger": dienst.pseudonym("objekttraeger", klar)}
        s = _Schreiber(fmt, groesse)

        behalten = [x for x in seiten if rolle(x) is None]
        entfernen = [x for x in seiten if rolle(x) is not None]
        if not behalten or behalten[0] is not erste:
            raise ValueError("erste Seite ist Label oder Übersicht; nicht unterstützt")
        # 1. IFD-Kette neu verketten: jede behaltene Seite zeigt auf die nächste behaltene
        for i, x in enumerate(seiten):
            if rolle(x) is not None:
                continue
            naechste = next((y for y in seiten[i + 1 :] if rolle(y) is None), None)
            ziel = naechste.offset if naechste is not None else 0
            alt_naechste = seiten[i + 1].offset if i + 1 < len(seiten) else 0
            if ziel != alt_naechste:
                s.zeiger(_zeiger_ort(fh, x, fmt), ziel, "Label/Übersicht aus der Seitenkette gelöst")
        # 2. Label und Übersicht: Bilddaten und Textfelder mit Nullen überschreiben
        for x in entfernen:
            r = rolle(x)
            for ab, n in zip(x.dataoffsets, x.databytecounts):
                s.nullen(ab, n, f"{'Labelbild' if r == ROLLE_LABEL else 'Übersichtsbild'} gelöscht")
            for tag in x.tags.values():
                if tag.dtype == 2 and tag.count > fmt.groesse_offset:
                    s.nullen(tag.valueoffset, tag.count, "Text der entfernten Seite gelöscht")
            hinweise.append(f"{'Labelbild' if r == ROLLE_LABEL else 'Übersichtsbild'} entfernt ({x.shape[1]}×{x.shape[0]})")
        # 3. Behaltene Seiten: Bildbeschreibung und Standardfelder
        for x in behalten:
            for tag in list(x.tags.values()):
                if tag.dtype != 2:
                    continue
                if tag.code == 270 and ist_aperio:
                    neu, geaendert = aperio_beschreibung(str(tag.value), psn["objekttraeger"])
                    if neu != tag.value:
                        s.ascii(tag, neu.encode("latin-1", "replace"), "Bildbeschreibung pseudonymisiert")
                        for k in geaendert:
                            hinweis = f"Beschreibung: {k}"
                            if hinweis not in hinweise:
                                hinweise.append(hinweis)
                elif tag.code in FELDER_LEEREN and str(tag.value).strip("\0 "):
                    s.ascii(tag, b"", f"{FELDER_LEEREN[tag.code]} geleert")
                    if f"Feld {FELDER_LEEREN[tag.code]} geleert" not in hinweise:
                        hinweise.append(f"Feld {FELDER_LEEREN[tag.code]} geleert")
        ersetzungen = s.fertig()
    fh.close()
    abdruck, gelesen = fingerabdruck(pfad, ersetzungen, mit_zaehler=True)
    plan = Plan(
        datei=datei or f"{psn['objekttraeger']}{pfad.suffix.lower()}",
        groesse_quelle=groesse,
        ersetzungen=tuple(ersetzungen),
        fingerabdruck=abdruck,
        format="Aperio SVS" if ist_aperio else "TIFF",
        gelesen_bytes=zaehler.gelesen + gelesen,
        hinweise=tuple(hinweise),
    )
    return plan, psn
