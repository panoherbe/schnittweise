"""FHIR-Zugriff im DSF-Muster: Binary für die Daten, Task für die Nachrichten.

Die Nachrichtenform folgt den DSF-Konventionen: Ein Task an den Server der Gegenseite trägt `message-name` und
`business-key` (die Transfer-Kennung) als Eingaben, dazu die Nutzdaten. Der Empfänger setzt den Task auf `completed`,
sobald er ihn verarbeitet hat.

Zwei Gegenstellen:
- **echter DSF** (2.1.x, `compose.dsf.yaml`; erkennbar am Client-Zertifikat im Standort): mTLS über den DSF-Proxy, die
  Organisation erkennt der Server am Fingerabdruck des Zertifikats. Jeder Teil bekommt eine DocumentReference mit
  Lese-Tags (eigener Standort und Empfängerin) als Sicherheitskontext; das Binary wird roh mit `X-Security-Context`
  hochgeladen und als Large Object gespeichert. Tasks folgen dem Task-Profil und der ActivityDefinition aus
  `betrieb/dsf-echt/fhir/` (`requested` → `in-progress` → `completed`/`failed`). Löschen ist `DELETE` und danach
  `$permanent-delete`.
- **Stellvertreter** (`dienste/dsf_stellvertreter.py`) für Tests und die Schnellprobe: dieselben Wege mit einem
  Zugriffsschlüssel statt Zertifikat.
"""

from __future__ import annotations

import ssl
import time
from dataclasses import dataclass, field
from typing import Iterator

import httpx

SYSTEM_ORG = "http://dsf.dev/sid/organization-identifier"
SYSTEM_NACHRICHT = "http://dsf.dev/fhir/CodeSystem/bpmn-message"
SYSTEM_TRANSFER = "http://panoherbe.com/fhir/CodeSystem/wsi-transfer"
PROZESS = "http://panoherbe.com/bpe/Process/wsiTransfer|0.1"
TASK_PROFIL = "http://panoherbe.com/fhir/StructureDefinition/task-wsi-transfer|0.1"
LESE_TAG = "http://dsf.dev/fhir/CodeSystem/read-access-tag"
LESE_ORG = "http://dsf.dev/fhir/StructureDefinition/extension-read-access-organization"
SID_TRANSFER = "http://panoherbe.com/sid/wsi-transfer"
SID_TEIL = "http://panoherbe.com/sid/wsi-transfer-teil"
FHIR_JSON = "application/fhir+json"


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
        self.echt = self.ich.zertifikat is not None
        if self.echt:
            # httpx 0.28 übergeht `cert=`, wenn `verify` ein Pfad ist: TLS-Kontext mit Client-Zertifikat selbst bauen
            tls = ssl.create_default_context(cafile=self.ich.pruefen if isinstance(self.ich.pruefen, str) else None)
            tls.load_cert_chain(*self.ich.zertifikat)
            kopf, pruefen = {"Accept": FHIR_JSON}, tls
        else:
            kopf = {"x-organisation-schluessel": self.ich.schluessel} if self.ich.schluessel else {}
            pruefen = self.ich.pruefen
        self._http = httpx.Client(timeout=httpx.Timeout(self.zeitlimit, connect=10.0), headers=kopf, verify=pruefen)

    def _mit_wiederholung(self, fn, *args, **kwargs):
        """Wiederholt bei Netzfehlern und bei 502/503/504 (Proxy erreichbar, Server dahinter startet gerade neu)."""
        warte = 0.5
        for versuch in range(self.versuche):
            try:
                r = fn(*args, **kwargs)
                if r.status_code in (502, 503, 504) and versuch < self.versuche - 1:
                    time.sleep(warte)
                    warte = min(warte * 2, 15.0)
                    continue
                return r
            except (httpx.TransportError, httpx.RemoteProtocolError):
                if versuch == self.versuche - 1:
                    raise
                time.sleep(warte)
                warte = min(warte * 2, 15.0)

    # --- Binary -------------------------------------------------------------------------------------------------

    def binary_hochladen(self, strom: Iterator[bytes], lesen: list[str], bezug: dict | None = None) -> str:
        """Legt einen Teil als Binary auf dem Server des Standorts ab (Datenstrom, ohne Zwischendatei)."""
        if self.echt:
            return self._binary_hochladen_echt(strom, lesen, bezug or {})
        kopf = {"Content-Type": "application/octet-stream", "x-lesezugriff": ",".join(lesen)}
        kopf.update({f"x-{k}": str(v) for k, v in (bezug or {}).items()})
        r = self._http.post(f"{self.ziel.basis}/Binary", content=strom, headers=kopf)
        r.raise_for_status()
        ort = r.headers["Location"]
        return ort.split("/_history")[0]

    def _lese_tags(self, lesen: list[str]) -> list[dict]:
        tags = [{"system": LESE_TAG, "code": "LOCAL"}]
        for org in lesen:
            tags.append({
                "extension": [{"url": LESE_ORG, "valueIdentifier": {"system": SYSTEM_ORG, "value": org}}],
                "system": LESE_TAG, "code": "ORGANIZATION",
            })
        return tags

    def _binary_hochladen_echt(self, strom: Iterator[bytes], lesen: list[str], bezug: dict) -> str:
        transfer, teil = str(bezug.get("transfer", "")), str(bezug.get("teil", ""))
        kontext = {
            "resourceType": "DocumentReference",
            "meta": {"tag": self._lese_tags(lesen)},
            "status": "current",
            "identifier": [{"system": SID_TRANSFER, "value": transfer}, {"system": SID_TEIL, "value": f"{transfer}/{teil}"}],
            "content": [{"attachment": {"contentType": "application/octet-stream", "title": f"Teil {teil}"}}],
        }
        r = self._mit_wiederholung(
            self._http.post, f"{self.ziel.basis}/DocumentReference", json=kontext,
            headers={"Content-Type": FHIR_JSON, "Prefer": "return=representation"},
        )
        r.raise_for_status()
        kontext = r.json()
        r = self._http.post(
            f"{self.ziel.basis}/Binary", content=strom,
            # return=minimal: sonst schickt DSF das ganze Binary als Base64 zurück (bei 200 MiB etwa 270 MB, gemessen)
            headers={"Content-Type": "application/octet-stream", "X-Security-Context": f"DocumentReference/{kontext['id']}",
                     "Prefer": "return=minimal"},
        )
        r.raise_for_status()
        url = r.headers["Location"].split("/_history")[0]
        kontext["content"][0]["attachment"]["url"] = url  # damit ein Neustart den Teil wiederfindet
        r = self._mit_wiederholung(
            self._http.put, f"{self.ziel.basis}/DocumentReference/{kontext['id']}", json=kontext,
            headers={"Content-Type": FHIR_JSON},
        )
        r.raise_for_status()
        # Der Sicherheitskontext reist als Fragment mit (nie an den Server gesendet): DSF liefert Binary bei jedem
        # Lesen samt Nutzdaten (auch mit _summary), so braucht das Löschen keinen Abruf von bis zu 200 MiB.
        return f"{url}#DocumentReference/{kontext['id']}"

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
        # DSF verlangt bei „a-b“ ein b größer a; „0-1“ liefert Content-Range mit der Gesamtgröße
        r = self._http.get(url, headers={"Accept": "application/octet-stream", "Range": "bytes=0-1"})
        if r.status_code in (404, 410):
            return None
        r.raise_for_status()
        bereich = r.headers.get("Content-Range", "")
        return int(bereich.rsplit("/", 1)[1]) if "/" in bereich else int(r.headers.get("Content-Length", 0))

    def binaries_des_transfers(self, transfer: str) -> list[str]:
        if self.echt:
            r = self._mit_wiederholung(
                self._http.get, f"{self.ziel.basis}/DocumentReference",
                params={"identifier": f"{SID_TRANSFER}|{transfer}", "_count": "1000"},
            )
            r.raise_for_status()
            erg = []
            for e in r.json().get("entry", []):
                res = e["resource"]
                url = res.get("content", [{}])[0].get("attachment", {}).get("url")
                if url:
                    erg.append(f"{url}#DocumentReference/{res['id']}")
            return erg
        r = self._mit_wiederholung(self._http.get, f"{self.ziel.basis}/Binary", params={"transfer": transfer})
        r.raise_for_status()
        return [f"{self.ziel.basis}/Binary/{e['resource']['id']}" for e in r.json().get("entry", [])]

    def _endgueltig_loeschen(self, url: str) -> None:
        url = url.split("#", 1)[0]
        r = self._mit_wiederholung(self._http.delete, url)
        if r.status_code not in (200, 204, 404, 410):
            r.raise_for_status()
        r = self._mit_wiederholung(
            self._http.post, f"{url}/$permanent-delete", content=b"", headers={"Content-Type": FHIR_JSON}
        )
        if r.status_code not in (200, 204, 404, 410):
            r.raise_for_status()

    def binary_loeschen(self, url: str) -> None:
        if self.echt:
            binary, _, kontext = url.partition("#")
            self._endgueltig_loeschen(binary)
            if kontext.startswith("DocumentReference/"):
                self._endgueltig_loeschen(f"{self.ziel.basis}/{kontext}")
            return
        r = self._mit_wiederholung(self._http.delete, url)
        if r.status_code not in (200, 204, 404, 410):
            r.raise_for_status()

    def binaries_zaehlen(self) -> int:
        """Wie viele Binary-Ressourcen liegen gerade auf diesem Server (Messgröße, nur echter DSF)?"""
        r = self._http.get(f"{self.ziel.basis}/Binary", params={"_summary": "count"})
        r.raise_for_status()
        return int(r.json().get("total", 0))

    # --- Task ---------------------------------------------------------------------------------------------------

    def nachricht_senden(self, empfaenger: str, nachricht: str, transfer: str, nutzdaten: list[dict]) -> str:
        if self.echt:  # Adressen anderer Server als Text, nicht als Referenz: der DSF löst Referenzen nicht über das WAN auf
            nutzdaten = [
                {"type": n["type"], "valueString": n["valueReference"]["reference"]} if "valueReference" in n else n
                for n in nutzdaten
            ]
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
        if self.echt:
            task["meta"] = {"profile": [TASK_PROFIL]}
            r = self._mit_wiederholung(
                self._http.post, f"{self.ziel.basis}/Task", json=task,
                headers={"Content-Type": FHIR_JSON, "Prefer": "return=representation"},
            )
        else:
            r = self._mit_wiederholung(self._http.post, f"{self.ziel.basis}/Task", json=task)
        if r.status_code >= 400:
            raise httpx.HTTPStatusError(f"Task {nachricht}: {r.status_code} {r.text[:600]}", request=r.request, response=r)
        return r.json()["id"]

    def offene_nachrichten(self, nachricht: str | None = None) -> list[dict]:
        if self.echt:
            r = self._mit_wiederholung(
                self._http.get, f"{self.ziel.basis}/Task",
                params={"status": "requested", "_count": "500", "_sort": "_lastUpdated"},
            )
            r.raise_for_status()
            tasks = [e["resource"] for e in r.json().get("entry", []) if e.get("resource", {}).get("resourceType") == "Task"]
            return [t for t in tasks if not nachricht or werte(t).get("message-name") == nachricht]
        params = {"status": "requested"}
        if nachricht:
            params["nachricht"] = nachricht
        r = self._mit_wiederholung(self._http.get, f"{self.ziel.basis}/Task", params=params)
        r.raise_for_status()
        return [e["resource"] for e in r.json().get("entry", [])]

    def erledigt(self, task: dict, status: str = "completed") -> None:
        if self.echt:
            # DSF erlaubt requested → in-progress → completed/failed und requested → failed
            status = "failed" if status in ("failed", "cancelled") else "completed"
            schritte = ["failed"] if status == "failed" else ["in-progress", "completed"]
            for st in schritte:
                task = dict(task, status=st)
                r = self._mit_wiederholung(
                    self._http.put, f"{self.ziel.basis}/Task/{task['id']}", json=task,
                    headers={"Content-Type": FHIR_JSON, "Prefer": "return=representation"},
                )
                if r.status_code >= 400:
                    raise httpx.HTTPStatusError(f"Task {task['id']} → {st}: {r.status_code} {r.text[:400]}", request=r.request, response=r)
                task = r.json()
            return
        task = dict(task, status=status)
        r = self._mit_wiederholung(self._http.put, f"{self.ziel.basis}/Task/{task['id']}", json=task)
        r.raise_for_status()

    def stand(self) -> dict:
        r = self._http.get(self.ziel.basis.rsplit("/fhir", 1)[0] + "/stand")
        r.raise_for_status()
        return r.json()

    def schliessen(self) -> None:
        self._http.close()


INT32 = 2**31 - 1  # FHIR integer ist 32 Bit; Byte-Positionen großer WSI liegen darüber (gemessen: DSF lehnt ab, 403)


def eingabe(code: str, wert) -> dict:
    """Nutzdaten-Eingabe eines Tasks; ganze Zahlen über 2^31 − 1 als decimal (FHIR integer ist 32 Bit)."""
    typ = {"coding": [{"system": SYSTEM_TRANSFER, "code": code}]}
    if isinstance(wert, str) and wert.startswith("http"):
        return {"type": typ, "valueReference": {"reference": wert}}
    if isinstance(wert, int):
        return {"type": typ, ("valueInteger" if -INT32 - 1 <= wert <= INT32 else "valueDecimal"): wert}
    return {"type": typ, "valueString": wert}


def werte(task: dict) -> dict:
    """Eingaben eines Tasks als Wörterbuch (Code → Wert)."""
    erg: dict = {}
    for e in task.get("input", []):
        codes = [c.get("code") for c in e.get("type", {}).get("coding", [])]
        if not codes:
            continue
        if "valueDecimal" in e:  # ganze Zahl über 2^31 − 1 (siehe eingabe)
            d = e["valueDecimal"]
            wert = int(d) if float(d).is_integer() else d
        else:
            wert = e.get("valueString", e.get("valueInteger", e.get("valueReference", {}).get("reference")))
        erg[codes[0]] = wert
    return erg
