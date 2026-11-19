"""Änderungsplan: die pseudonymisierte Datei als Original plus Ersetzungen, ohne Kopie.

Ein Plan beschreibt die Ausgabedatei vollständig durch das unveränderte Original und eine sortierte Liste von
Ersetzungen „Quellbereich [start, ende) → neue Bytes“. Neue Bytes dürfen eine andere Länge haben, etwa ein neuer
DICOM-Kopf vor den Pixeldaten oder eine Bildbeschreibung, die ans Dateiende wandert. Ein leerer Quellbereich
(start == ende) fügt Bytes ein.

Aus Original und Plan entsteht jeder Bereich der Ausgabe auf Abruf:

- als Datenstrom in Teilen für den Transfer (`Segmente.strom`),
- als lesbare und springbare Datei-Sicht für die Gegenprobe mit Standardlesern (`PlanSicht`).

Die Ausgabe wird dabei nie ganz geschrieben. Weil der Plan feststeht, liefert derselbe Bereich bei jedem Abruf
dieselben Bytes; darauf beruht die Wiederaufnahme nach einem Abbruch.
"""

from __future__ import annotations

import base64
import bisect
import hashlib
import io
import json
import os
from dataclasses import dataclass, field
from typing import BinaryIO, Iterator

BLOCK = 8 * 1024 * 1024  # Lesegröße beim Strömen (8 MiB)
KOPF_FINGERABDRUCK = 4 * 1024 * 1024  # so viel vom Dateianfang geht in den Fingerabdruck ein


class PlanFehler(ValueError):
    """Der Plan ist in sich nicht stimmig (Überlappung, falsche Grenzen)."""


class QuelleVeraendert(RuntimeError):
    """Die Quelldatei passt nicht mehr zum Plan; der Schritt bricht ab und plant neu."""


@dataclass(frozen=True)
class Ersetzung:
    """Quellbereich [start, ende) des Originals wird durch neue Bytes ersetzt.

    `fuell` statt `neu`: der Bereich wird mit diesem Byte gefüllt (gleiche Länge), etwa Nullen über einem Labelbild.
    So muss der Plan keine Megabytes an Nullen mitführen.
    """

    start: int
    ende: int
    neu: bytes = b""
    fuell: int | None = None
    grund: str = ""

    def __post_init__(self) -> None:
        if not 0 <= self.start <= self.ende:
            raise PlanFehler(f"ungültiger Bereich [{self.start}, {self.ende})")
        if self.fuell is not None:
            if self.neu:
                raise PlanFehler("entweder neue Bytes oder Füllbyte, nicht beides")
            if not 0 <= self.fuell <= 255:
                raise PlanFehler("Füllbyte außerhalb 0–255")

    @property
    def laenge_alt(self) -> int:
        return self.ende - self.start

    @property
    def laenge_neu(self) -> int:
        return self.laenge_alt if self.fuell is not None else len(self.neu)

    def bytes_neu(self, von: int = 0, bis: int | None = None) -> bytes:
        bis = self.laenge_neu if bis is None else bis
        if self.fuell is not None:
            return bytes([self.fuell]) * (bis - von)
        return self.neu[von:bis]

    def als_dict(self) -> dict:
        d: dict = {"start": self.start, "ende": self.ende, "grund": self.grund}
        if self.fuell is not None:
            d["fuell"] = self.fuell
        else:
            d["neu_b64"] = base64.b64encode(self.neu).decode("ascii")
        return d

    @classmethod
    def aus_dict(cls, d: dict) -> Ersetzung:
        neu = base64.b64decode(d["neu_b64"]) if "neu_b64" in d else b""
        return cls(d["start"], d["ende"], neu, d.get("fuell"), d.get("grund", ""))


def ordnen(ersetzungen: list[Ersetzung]) -> tuple[Ersetzung, ...]:
    """Sortiert und prüft: keine Überlappung; Einfügungen stehen vor einer Ersetzung an derselben Stelle."""
    sortiert = sorted(ersetzungen, key=lambda e: (e.start, e.ende))
    for a, b in zip(sortiert, sortiert[1:]):
        if a.ende > b.start:
            raise PlanFehler(f"Überlappung: [{a.start}, {a.ende}) „{a.grund}“ und [{b.start}, {b.ende}) „{b.grund}“")
        if a.start == a.ende == b.start == b.ende:
            raise PlanFehler(f"zwei Einfügungen an derselben Stelle {a.start}; bitte zusammenfassen")
    return tuple(sortiert)


@dataclass
class Plan:
    """Vollständige Beschreibung einer Ausgabedatei."""

    datei: str  # Name der Datei im Präparat (relativer Pfad, bei Multi-File-Formaten mit Unterordner)
    groesse_quelle: int
    ersetzungen: tuple[Ersetzung, ...]
    fingerabdruck: dict = field(default_factory=dict)
    format: str = ""
    gelesen_bytes: int = 0  # so viel hat das Planen vom Original gelesen
    hinweise: tuple[str, ...] = ()  # Katalogeinträge, die der Plan umsetzt (für Protokoll und Gegenprobe)

    def __post_init__(self) -> None:
        self.ersetzungen = ordnen(list(self.ersetzungen))
        if self.ersetzungen and self.ersetzungen[-1].ende > self.groesse_quelle:
            raise PlanFehler("Ersetzung reicht über das Dateiende hinaus")
        self._segmente: Segmente | None = None

    @property
    def segmente(self) -> Segmente:
        if self._segmente is None:
            self._segmente = Segmente(self)
        return self._segmente

    @property
    def groesse_ziel(self) -> int:
        return self.segmente.groesse

    @property
    def bytes_ersetzt(self) -> int:
        return sum(e.laenge_alt for e in self.ersetzungen)

    def als_dict(self) -> dict:
        return {
            "datei": self.datei,
            "format": self.format,
            "groesse_quelle": self.groesse_quelle,
            "groesse_ziel": self.groesse_ziel,
            "gelesen_bytes": self.gelesen_bytes,
            "fingerabdruck": self.fingerabdruck,
            "hinweise": list(self.hinweise),
            "ersetzungen": [e.als_dict() for e in self.ersetzungen],
        }

    def als_json(self) -> str:
        return json.dumps(self.als_dict(), ensure_ascii=False, indent=1)

    @classmethod
    def aus_dict(cls, d: dict) -> Plan:
        return cls(
            datei=d["datei"],
            groesse_quelle=d["groesse_quelle"],
            ersetzungen=tuple(Ersetzung.aus_dict(e) for e in d["ersetzungen"]),
            fingerabdruck=d.get("fingerabdruck", {}),
            format=d.get("format", ""),
            gelesen_bytes=d.get("gelesen_bytes", 0),
            hinweise=tuple(d.get("hinweise", ())),
        )

    def kennung(self) -> str:
        """Prüfsumme über den Plan selbst (ohne Messwerte): gleiche Kennung heißt gleiche Ausgabe."""
        d = self.als_dict()
        d.pop("gelesen_bytes", None)
        return hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()


class Segmente:
    """Zerlegt die Ausgabe in Abschnitte „aus dem Original“ und „aus einer Ersetzung“.

    Damit lässt sich jeder Bereich der Ausgabe direkt ansteuern (für Teile und für die Datei-Sicht).
    """

    def __init__(self, plan: Plan) -> None:
        self._starts: list[int] = []
        self._eintraege: list[tuple[int, int, str, object]] = []  # (ziel_start, laenge, art, wert)
        pos_q = 0
        pos_z = 0

        def anfuegen(laenge: int, art: str, wert: object) -> None:
            nonlocal pos_z
            if laenge <= 0:
                return
            self._starts.append(pos_z)
            self._eintraege.append((pos_z, laenge, art, wert))
            pos_z += laenge

        for e in plan.ersetzungen:
            anfuegen(e.start - pos_q, "q", pos_q)
            anfuegen(e.laenge_neu, "e", e)
            pos_q = e.ende
        anfuegen(plan.groesse_quelle - pos_q, "q", pos_q)
        self.groesse = pos_z

    def strom(self, quelle: BinaryIO, ab: int = 0, bis: int | None = None, block: int = BLOCK) -> Iterator[bytes]:
        """Liefert die Ausgabe-Bytes [ab, bis) in Blöcken; liest dafür nur die nötigen Stellen des Originals."""
        bis = self.groesse if bis is None else min(bis, self.groesse)
        if ab >= bis:
            return
        i = max(0, bisect.bisect_right(self._starts, ab) - 1)
        pos = ab
        while pos < bis and i < len(self._eintraege):
            z_start, laenge, art, wert = self._eintraege[i]
            von = pos - z_start
            stop = min(laenge, bis - z_start)
            if art == "q":
                quelle.seek(int(wert) + von)  # type: ignore[arg-type]
                rest = stop - von
                while rest > 0:
                    stueck = quelle.read(min(block, rest))
                    if not stueck:
                        raise QuelleVeraendert("Original endet früher als im Plan")
                    rest -= len(stueck)
                    yield stueck
            else:
                e: Ersetzung = wert  # type: ignore[assignment]
                for s in range(von, stop, block):
                    yield e.bytes_neu(s, min(stop, s + block))
            pos = z_start + stop
            i += 1

    def lesen(self, quelle: BinaryIO, ab: int, n: int) -> bytes:
        return b"".join(self.strom(quelle, ab, ab + n))


class PlanSicht(io.RawIOBase):
    """Die Ausgabe als lesbare, springbare Datei (nur lesend), berechnet aus Original und Plan.

    Standardleser wie tifffile oder pydicom öffnen sie wie eine Datei. So prüft die Gegenprobe genau die Bytes, die
    gesendet würden, ohne dass eine Kopie entsteht.
    """

    def __init__(self, original: str | os.PathLike, plan: Plan) -> None:
        super().__init__()
        self._fh = open(original, "rb")
        self._seg = plan.segmente
        self._pos = 0
        self.name = plan.datei

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self._pos

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        if whence == io.SEEK_SET:
            self._pos = offset
        elif whence == io.SEEK_CUR:
            self._pos += offset
        elif whence == io.SEEK_END:
            self._pos = self._seg.groesse + offset
        else:
            raise ValueError(whence)
        self._pos = max(0, self._pos)
        return self._pos

    def readinto(self, puffer) -> int:  # type: ignore[override]
        n = min(len(puffer), max(0, self._seg.groesse - self._pos))
        if n == 0:
            return 0
        daten = self._seg.lesen(self._fh, self._pos, n)
        puffer[: len(daten)] = daten
        self._pos += len(daten)
        return len(daten)

    def close(self) -> None:
        if not self.closed:
            self._fh.close()
        super().close()

    @property
    def size(self) -> int:
        return self._seg.groesse


class ZaehlLeser(io.RawIOBase):
    """Liest eine Datei und zählt die gelesenen Bytes (Beleg: „Megabytes statt Gigabytes“ beim Planen)."""

    def __init__(self, pfad: str | os.PathLike) -> None:
        super().__init__()
        self._fh = open(pfad, "rb")
        self.gelesen = 0
        self.name = os.fspath(pfad)

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        return self._fh.seek(offset, whence)

    def tell(self) -> int:
        return self._fh.tell()

    def readinto(self, puffer) -> int:  # type: ignore[override]
        n = self._fh.readinto(puffer)
        self.gelesen += n or 0
        return n or 0

    def close(self) -> None:
        if not self.closed:
            self._fh.close()
        super().close()


def fingerabdruck(
    pfad: str | os.PathLike,
    ersetzungen: tuple[Ersetzung, ...] | list[Ersetzung],
    mit_zaehler: bool = False,
) -> dict | tuple[dict, int]:
    """Größe, Änderungszeit und Prüfsumme über Dateikopf und alle ersetzten Bereiche.

    Ändert sich eines davon, passt der Plan nicht mehr (`pruefe_quelle`). Mit `mit_zaehler` kommt die Zahl der dafür
    gelesenen Bytes mit.
    """
    st = os.stat(pfad)
    h = hashlib.sha256()
    gelesen = 0
    with open(pfad, "rb") as f:
        kopf = f.read(min(KOPF_FINGERABDRUCK, st.st_size))
        h.update(kopf)
        gelesen += len(kopf)
        for e in sorted(ersetzungen, key=lambda e: e.start):
            if e.laenge_alt:
                f.seek(e.start)
                rest = e.laenge_alt
                while rest > 0:
                    stueck = f.read(min(BLOCK, rest))
                    if not stueck:
                        break
                    h.update(stueck)
                    gelesen += len(stueck)
                    rest -= len(stueck)
    abdruck = {"groesse": st.st_size, "mtime_ns": st.st_mtime_ns, "sha256_kopf_und_ersetzt": h.hexdigest()}
    return (abdruck, gelesen) if mit_zaehler else abdruck


def pruefe_quelle(pfad: str | os.PathLike, plan: Plan) -> None:
    """Bricht ab, wenn sich die Quelldatei seit dem Planen verändert hat (Größe, Kopfdaten, ersetzte Bereiche)."""
    if not plan.fingerabdruck:
        raise QuelleVeraendert("Plan ohne Fingerabdruck")
    jetzt = fingerabdruck(pfad, plan.ersetzungen)
    alt = plan.fingerabdruck
    if jetzt["groesse"] != alt["groesse"] or jetzt["sha256_kopf_und_ersetzt"] != alt["sha256_kopf_und_ersetzt"]:
        raise QuelleVeraendert(f"{plan.datei}: Quelle verändert seit dem Planen")


def sha256_strom(teile: Iterator[bytes]) -> tuple[str, int]:
    h = hashlib.sha256()
    n = 0
    for t in teile:
        h.update(t)
        n += len(t)
    return h.hexdigest(), n
