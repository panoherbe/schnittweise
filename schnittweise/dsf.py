"""FHIR-Zugriff im DSF-Muster: Binary für die Daten, Task für die Nachrichten.

Die Nachrichtenform folgt den DSF-Konventionen: Ein Task an den Server der Gegenseite trägt `message-name` und
`business-key` (die Transfer-Kennung) als Eingaben, dazu die Nutzdaten. Der Empfänger setzt den Task auf `completed`,
sobald er ihn verarbeitet hat.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Iterator

import httpx

SYSTEM_ORG = "http://dsf.dev/sid/organization-identifier"
SYSTEM_NACHRICHT = "http://dsf.dev/fhir/CodeSystem/bpmn-message"
SYSTEM_TRANSFER = "https://github.com/panoherbe/schnittweise/fhir/CodeSystem/transfer"
PROZESS = "https://github.com/panoherbe/schnittweise/bpe/Process/wsiTransfer|0.1"


@dataclass
class Standort:
    organisation: str  # Kennung der Organisation, etwa "standort-a.example"
    basis: str  # FHIR-Basis des DSF-Servers dieses Standorts
    schluessel: str = ""  # nur Stellvertreter: Zugriffsschlüssel (im DSF: Client-Zertifikat)
    zertifikat: tuple[str, str] | None = None  # (Zertifikat, Schlüssel) für mTLS am echten DSF
    pruefen: bool | str = True  # TLS-Prüfung (CA-Datei für Testzertifikate)


@dataclass
class DsfKlient:
    """Spricht mit dem DSF-Server *eines* Standorts im Namen der eigenen Organisation."""

    ziel: Standort
    ich: Standort
    zeitlimit: float = 120.0
    versuche: int = 5
    _http: httpx.Client = field(init=False, repr=False)

    def __post_init__(self) -> None:
        kopf = {"x-organisation-schluessel": self.ich.schluessel} if self.ich.schluessel else {}
        self._http = httpx.Client(
            timeout=httpx.Timeout(self.zeitlimit, connect=10.0),
            headers=kopf,
            cert=self.ich.zertifikat,
            verify=self.ich.pruefen,
        )

    def _mit_wiederholung(self, fn, *args, **kwargs):
        warte = 0.5
        for versuch in range(self.versuche):
            try:
                return fn(*args, **kwargs)
            except (httpx.TransportError, httpx.RemoteProtocolError):
                if versuch == self.versuche - 1:
                    raise
                time.sleep(warte)
                warte = min(warte * 2, 15.0)

    # --- Binary -------------------------------------------------------------------------------------------------

    def binary_hochladen(self, strom: Iterator[bytes], lesen: list[str], bezug: dict | None = None) -> str:
        """Legt einen Teil als Binary auf dem Server des Standorts ab (Datenstrom, ohne Zwischendatei)."""
        kopf = {"Content-Type": "application/octet-stream", "x-lesezugriff": ",".join(lesen)}
        kopf.update({f"x-{k}": str(v) for k, v in (bezug or {}).items()})
        r = self._http.post(f"{self.ziel.basis}/Binary", content=strom, headers=kopf)
        r.raise_for_status()
        ort = r.headers["Location"]
        return ort.split("/_history")[0]

    def binary_lesen(self, url: str, ab: int = 0, bis: int | None = None, block: int = 4 * 1024 * 1024) -> Iterator[bytes]:
        """Liest [ab, bis] (einschließlich) per HTTP-Range als Datenstrom."""
        kopf = {"Accept": "application/octet-stream", "Range": f"bytes={ab}-{'' if bis is None else bis}"}
        with self._http.stream("GET", url, headers=kopf) as r:
            if r.status_code not in (200, 206):
                r.read()
                r.raise_for_status()
            if ab and r.status_code == 200:
                raise RuntimeError("Server ignoriert Range")
            yield from r.iter_bytes(block)

    def binary_groesse(self, url: str) -> int | None:
        r = self._http.get(url, headers={"Range": "bytes=0-0"})
        if r.status_code == 404:
            return None
        r.raise_for_status()
        bereich = r.headers.get("Content-Range", "")
        return int(bereich.rsplit("/", 1)[1]) if "/" in bereich else int(r.headers.get("Content-Length", 0))

    def binaries_des_transfers(self, transfer: str) -> list[str]:
        r = self._mit_wiederholung(self._http.get, f"{self.ziel.basis}/Binary", params={"transfer": transfer})
        r.raise_for_status()
        return [f"{self.ziel.basis}/Binary/{e['resource']['id']}" for e in r.json().get("entry", [])]

    def binary_loeschen(self, url: str) -> None:
        r = self._mit_wiederholung(self._http.delete, url)
        if r.status_code not in (200, 204, 404, 410):
            r.raise_for_status()

    # --- Task ---------------------------------------------------------------------------------------------------

    def nachricht_senden(self, empfaenger: str, nachricht: str, transfer: str, nutzdaten: list[dict]) -> str:
        task = {
            "resourceType": "Task",
            "status": "requested",
            "intent": "order",
            "instantiatesCanonical": PROZESS,
            "authoredOn": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "requester": {"type": "Organization", "identifier": {"system": SYSTEM_ORG, "value": self.ich.organisation}},
            "restriction": {
                "recipient": [{"type": "Organization", "identifier": {"system": SYSTEM_ORG, "value": empfaenger}}]
            },
            "input": [
                {"type": {"coding": [{"system": SYSTEM_NACHRICHT, "code": "message-name"}]}, "valueString": nachricht},
                {"type": {"coding": [{"system": SYSTEM_NACHRICHT, "code": "business-key"}]}, "valueString": transfer},
                *nutzdaten,
            ],
        }
        r = self._mit_wiederholung(self._http.post, f"{self.ziel.basis}/Task", json=task)
        r.raise_for_status()
        return r.json()["id"]

    def offene_nachrichten(self, nachricht: str | None = None) -> list[dict]:
        params = {"status": "requested"}
        if nachricht:
            params["nachricht"] = nachricht
        r = self._mit_wiederholung(self._http.get, f"{self.ziel.basis}/Task", params=params)
        r.raise_for_status()
        return [e["resource"] for e in r.json().get("entry", [])]

    def erledigt(self, task: dict, status: str = "completed") -> None:
        task = dict(task, status=status)
        r = self._mit_wiederholung(self._http.put, f"{self.ziel.basis}/Task/{task['id']}", json=task)
        r.raise_for_status()

    def stand(self) -> dict:
        r = self._http.get(self.ziel.basis.rsplit("/fhir", 1)[0] + "/stand")
        r.raise_for_status()
        return r.json()

    def schliessen(self) -> None:
        self._http.close()


def eingabe(code: str, wert) -> dict:
    """Nutzdaten-Eingabe eines Tasks."""
    typ = {"coding": [{"system": SYSTEM_TRANSFER, "code": code}]}
    if isinstance(wert, str) and wert.startswith("http"):
        return {"type": typ, "valueReference": {"reference": wert}}
    if isinstance(wert, int):
        return {"type": typ, "valueInteger": wert}
    return {"type": typ, "valueString": wert}


def werte(task: dict) -> dict:
    """Eingaben eines Tasks als Wörterbuch (Code → Wert)."""
    erg: dict = {}
    for e in task.get("input", []):
        codes = [c.get("code") for c in e.get("type", {}).get("coding", [])]
        if not codes:
            continue
        wert = e.get("valueString", e.get("valueInteger", e.get("valueReference", {}).get("reference")))
        erg[codes[0]] = wert
    return erg
