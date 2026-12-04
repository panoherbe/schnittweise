"""DICOMweb an einem Bildarchiv (QIDO-RS, WADO-RS, STOW-RS), unabhängig vom Hersteller des Archivs.

Am Prototyp ist das Archiv beider Standorte dcm4chee-arc 5.33.1 wie in Kaapana 0.7.1 (Basis
`http://archiv-a:8080/dcm4chee-arc/aets/KAAPANA/rs`); jede andere DICOMweb-Basis (etwa Orthanc `…/dicom-web`)
funktioniert genauso, weil nur die Standardpfade `studies`, `series`, `instances` benutzt werden.
"""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlsplit

import httpx


def _auth_basis():
    import requests

    return requests.auth.AuthBase


class TokenAuth(_auth_basis()):
    """Bearer-Token für requests (wsidicom nutzt requests): holt das Token bei jeder Anfrage aus `quelle`."""

    def __init__(self, quelle) -> None:
        self.quelle = quelle

    def __call__(self, anfrage):
        anfrage.headers["Authorization"] = f"Bearer {self.quelle()}"
        return anfrage


def klient(basis: str, token=None):
    """WsiDicomWebClient für eine volle DICOMweb-Basis (Host und Pfad getrennt, wie wsidicom sie erwartet).

    `token`: Funktion, die ein gültiges Bearer-Token liefert (Zugriffsschicht vor dem Archiv, wie bei Kaapana)."""
    from wsidicom import WsiDicomWebClient

    teile = urlsplit(basis.rstrip("/"))
    praefix = teile.path.strip("/") or None
    return WsiDicomWebClient.create_client(f"{teile.scheme}://{teile.netloc}", qido_prefix=praefix, wado_prefix=praefix,
                                           auth=TokenAuth(token) if token else None)


def stow(basis: str, dateien: list[Path]) -> int:
    """DICOM-Instanzen per STOW-RS ins Archiv (multipart/related, als Datenstrom)."""
    grenze = "schnittweise-" + os.urandom(8).hex()

    def strom():
        for d in dateien:
            yield f"--{grenze}\r\nContent-Type: application/dicom\r\n\r\n".encode()
            with open(d, "rb") as f:
                while stueck := f.read(8 * 1024 * 1024):
                    yield stueck
            yield b"\r\n"
        yield f"--{grenze}--\r\n".encode()

    r = httpx.post(
        f"{basis.rstrip('/')}/studies",
        content=strom(),
        headers={"Content-Type": f'multipart/related; type="application/dicom"; boundary={grenze}', "Accept": "application/dicom+json"},
        timeout=600,
    )
    r.raise_for_status()
    return len(dateien)


def wert(eintrag: dict, tag: str):
    """Erster Wert eines Attributs aus einer DICOM-JSON-Antwort (QIDO-RS), Personennamen als Text."""
    v = (eintrag.get(tag) or {}).get("Value") or [None]
    return v[0].get("Alphabetic") if isinstance(v[0], dict) else v[0]


def metadaten(basis: str, studie: str) -> list[dict]:
    """WADO-RS: alle Attribute aller Instanzen einer Studie (ohne Pixeldaten)."""
    r = httpx.get(f"{basis.rstrip('/')}/studies/{studie}/metadata", headers={"Accept": "application/dicom+json"}, timeout=120)
    r.raise_for_status()
    return r.json()


def studien(basis: str, **filter: str) -> list[dict]:
    """QIDO-RS: Studien mit Filter (etwa PatientID=…), mit Modalitäten und Anzahl der Instanzen."""
    params = dict(filter) | {"includefield": "00080061,00201208,00080050,00081030,0020000D"}
    r = httpx.get(f"{basis.rstrip('/')}/studies", params=params, headers={"Accept": "application/dicom+json"}, timeout=60)
    if r.status_code == 204:
        return []
    r.raise_for_status()
    return r.json() if r.content else []
