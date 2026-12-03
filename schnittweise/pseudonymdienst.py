"""Pseudonymdienst des Standorts (im Prototyp simuliert).

Im Betrieb liefert eine Treuhandstelle (etwa mit gPAS) die Pseudonyme über eine schmale Schnittstelle. Hier steht
ein Stellvertreter mit derselben Schnittstelle: Pseudonyme und neue DICOM-UIDs entstehen per HMAC-SHA256 aus einem
geheimen Schlüssel des Standorts. Der Schlüssel steht nie im Code; er kommt aus einer Datei oder einer
Umgebungsvariablen. Dieselbe Eingabe ergibt immer dasselbe Pseudonym, deshalb bleiben Beziehungen zwischen den
Dateien eines Präparats erhalten (Record Linkage), ohne dass Klardaten den Standort verlassen.

Die Zuordnungstabelle (Klardaten → Pseudonym) bleibt beim Dienst (`zuordnung.jsonl` im Ablageort des Dienstes); sie
geht nie in eine Datei, einen Plan oder den Transfer.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
from pathlib import Path

EBENEN = {"patient": "P", "probe": "B", "objekttraeger": "S", "studie": "R"}  # R: Radiologie desselben Falls


class Pseudonymdienst:
    def __init__(self, schluessel: bytes, ablage: str | os.PathLike | None = None) -> None:
        if len(schluessel) < 16:
            raise ValueError("Schlüssel zu kurz (mindestens 16 Bytes)")
        self._schluessel = schluessel
        self._ablage = Path(ablage) if ablage else None
        self._sperre = threading.Lock()
        self._bekannt: set[tuple[str, str]] = set()

    @classmethod
    def aus_umgebung(cls, ablage: str | os.PathLike | None = None) -> Pseudonymdienst:
        """Schlüssel aus `SCHNITTWEISE_PSEUDONYM_SCHLUESSEL_DATEI` (bevorzugt) oder `…_SCHLUESSEL` (hex)."""
        datei = os.environ.get("SCHNITTWEISE_PSEUDONYM_SCHLUESSEL_DATEI")
        if datei:
            return cls(Path(datei).read_bytes().strip(), ablage)
        roh = os.environ.get("SCHNITTWEISE_PSEUDONYM_SCHLUESSEL")
        if roh:
            return cls(bytes.fromhex(roh), ablage)
        raise RuntimeError("kein Pseudonym-Schlüssel gesetzt (Datei oder Umgebungsvariable)")

    def _mac(self, *teile: str) -> bytes:
        return hmac.new(self._schluessel, "\x1f".join(teile).encode("utf-8"), hashlib.sha256).digest()

    def pseudonym(self, ebene: str, klartext: str) -> str:
        """Pseudonym je Ebene: Patient, Probe, Objektträger, Studie (Radiologie). Beispiel: PSN-S-4K7Q2M9X1D."""
        if ebene not in EBENEN:
            raise ValueError(f"unbekannte Ebene {ebene}")
        mac = self._mac("pseudonym", ebene, klartext)
        zeichen = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford Base32, ohne I, L, O, U
        zahl = int.from_bytes(mac[:8], "big")
        code = "".join(zeichen[(zahl >> (5 * i)) & 31] for i in range(10))[::-1]
        psn = f"PSN-{EBENEN[ebene]}-{code}"
        self._merken(ebene, klartext, psn)
        return psn

    def uid(self, alte_uid: str) -> str:
        """Neue DICOM-UID im Wurzelbogen 2.25 (aus 128 Bit), für dieselbe alte UID immer dieselbe neue."""
        mac = self._mac("uid", alte_uid)
        return "2.25." + str(int.from_bytes(mac[:16], "big"))

    def _merken(self, ebene: str, klartext: str, psn: str) -> None:
        if not self._ablage or (ebene, klartext) in self._bekannt:
            return
        self._ablage.mkdir(parents=True, exist_ok=True)
        zeile = json.dumps({"ebene": ebene, "klartext": klartext, "pseudonym": psn}, ensure_ascii=False)
        with self._sperre, open(self._ablage / "zuordnung.jsonl", "a", encoding="utf-8") as f:
            f.write(zeile + "\n")
            self._bekannt.add((ebene, klartext))
