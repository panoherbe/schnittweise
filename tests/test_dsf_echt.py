"""Anbindung an einen echten DSF 2.x (ohne Server): Anfragen, Köpfe und Statusfolgen gegen eine Attrappe geprüft.

Den Lauf gegen zwei echte DSF-Server misst werkzeuge/dsf_echt_probe.py (compose.dsf.yaml); hier wird festgehalten,
was dort gelernt wurde: Sicherheitskontext statt Lese-Tag am Binary, `Prefer: return=minimal` beim Hochladen, Range
mit b > a, Task-Status nur über in-progress, Löschen ohne vorheriges Lesen, Wiederholung bei 503.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
from pathlib import Path

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import serialization

from schnittweise.dsf import PROZESS, TASK_PROFIL, DsfKlient, Standort, eingabe, werte

WURZEL = Path(__file__).resolve().parents[1]
# Muster aus dem DSF-Quelltext (TaskAuthorizationRule, 2.1.3)
DSF_MUSTER = re.compile(r"^http[s]{0,1}://(?:(?:[a-zA-Z0-9][a-zA-Z0-9-]{0,61}[a-zA-Z0-9])\.)+(?:[a-zA-Z0-9]{1,63})/bpe/Process/[a-zA-Z0-9-]+\|\d+\.\d+$")


def _einrichten():
    spec = importlib.util.spec_from_file_location("dsf_einrichten", WURZEL / "betrieb/dsf-echt/einrichten.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def zertifikate(tmp_path_factory):
    e = _einrichten()
    ordner = tmp_path_factory.mktemp("dsf")
    ca_k, ca_z = e.ca_erzeugen()
    (ordner / "ca.pem").write_bytes(e._pem(ca_z))
    k, z = e.standort_zertifikat(ca_k, ca_z, "dsf.standort-a.test", "Standort A (Test)")
    (ordner / "z.pem").write_bytes(e._pem(z))
    (ordner / "k.pem").write_bytes(e._pem_schluessel(k))
    return ordner, e, z


class Attrappe:
    """Antwortet wie ein DSF-FHIR-Server und schreibt jede Anfrage mit."""

    def __init__(self, status_503: int = 0) -> None:
        self.anfragen: list[httpx.Request] = []
        self.status_503 = status_503

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.anfragen.append(req)
        if self.status_503:
            self.status_503 -= 1
            return httpx.Response(503)
        pfad = req.url.path
        if req.method == "POST" and pfad.endswith("/DocumentReference"):
            return httpx.Response(201, json=dict(json.loads(req.content), id="dr1"))
        if req.method == "POST" and pfad.endswith("/Binary"):
            return httpx.Response(201, headers={"Location": "https://dsf.standort-a.test/fhir/Binary/b1/_history/1"})
        if req.method == "PUT":
            return httpx.Response(200, json=json.loads(req.content))
        if req.method == "POST" and pfad.endswith("/Task"):
            return httpx.Response(201, json=dict(json.loads(req.content), id="t1"))
        if req.method == "GET" and "/Binary/" in pfad:
            return httpx.Response(206, headers={"Content-Range": "bytes 0-1/1234"}, content=b"ab")
        return httpx.Response(200, json={})


def _klient(zertifikate, attrappe) -> DsfKlient:
    ordner, _, _ = zertifikate
    st = Standort("standort-a.test", "https://dsf.standort-a.test/fhir", zertifikat=(str(ordner / "z.pem"), str(ordner / "k.pem")), pruefen=str(ordner / "ca.pem"))
    k = DsfKlient(st, st, versuche=3)
    assert k.echt
    k._http = httpx.Client(transport=httpx.MockTransport(attrappe), headers={"Accept": "application/fhir+json"})
    return k


def test_testzertifikat_wie_dsf_es_verlangt(zertifikate):
    _, e, z = zertifikate
    assert z.subject.get_attributes_for_oid(x509.NameOID.COUNTRY_NAME)[0].value == "DE"  # Proxy-Regel C=DE
    san = z.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert san.get_values_for_type(x509.DNSName) == ["dsf.standort-a.test"]
    eku = z.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    assert {x509.oid.ExtendedKeyUsageOID.CLIENT_AUTH, x509.oid.ExtendedKeyUsageOID.SERVER_AUTH} <= set(eku)
    assert e.fingerabdruck(z) == hashlib.sha512(z.public_bytes(serialization.Encoding.DER)).hexdigest()


def test_bundle_vorlage_ohne_offene_platzhalter(zertifikate):
    _, e, _ = zertifikate
    text = (WURZEL / "betrieb/dsf-echt/bundle.vorlage.xml").read_text(encoding="utf-8")
    for n in ("ORG_A", "ORG_B", "HOST_A", "HOST_B", "ABDRUCK_A", "ABDRUCK_B"):
        text = text.replace("{{" + n + "}}", "x")
    assert "{{" not in text.split("-->", 1)[1]


def test_hochladen_mit_sicherheitskontext_und_return_minimal(zertifikate):
    a = Attrappe()
    k = _klient(zertifikate, a)
    url = k.binary_hochladen(iter([b"teil-1", b"teil-2"]), lesen=["standort-b.test"], bezug={"transfer": "T", "teil": "0/0"})
    assert url == "https://dsf.standort-a.test/fhir/Binary/b1#DocumentReference/dr1"
    dr = json.loads(a.anfragen[0].content)
    tags = dr["meta"]["tag"]
    assert {"system": "http://dsf.dev/fhir/CodeSystem/read-access-tag", "code": "LOCAL"} in tags
    org = [t for t in tags if t["code"] == "ORGANIZATION"][0]
    assert org["extension"][0]["valueIdentifier"]["value"] == "standort-b.test"
    binary = a.anfragen[1]
    assert binary.headers["X-Security-Context"] == "DocumentReference/dr1"
    assert binary.headers["Prefer"] == "return=minimal"  # sonst schickt DSF das ganze Binary als Base64 zurück
    assert binary.headers["Content-Type"] == "application/octet-stream"
    assert binary.content == b"teil-1teil-2"
    assert json.loads(a.anfragen[2].content)["content"][0]["attachment"]["url"].endswith("/Binary/b1")


def test_loeschen_ohne_lesen_und_endgueltig(zertifikate):
    a = Attrappe()
    k = _klient(zertifikate, a)
    k.binary_loeschen("https://dsf.standort-a.test/fhir/Binary/b1#DocumentReference/dr1")
    wege = [(r.method, r.url.path) for r in a.anfragen]
    assert wege == [
        ("DELETE", "/fhir/Binary/b1"), ("POST", "/fhir/Binary/b1/$permanent-delete"),
        ("DELETE", "/fhir/DocumentReference/dr1"), ("POST", "/fhir/DocumentReference/dr1/$permanent-delete"),
    ]


def test_groesse_mit_range_b_groesser_a(zertifikate):
    a = Attrappe()
    k = _klient(zertifikate, a)
    assert k.binary_groesse("https://dsf.standort-a.test/fhir/Binary/b1#DocumentReference/dr1") == 1234
    assert a.anfragen[0].headers["Range"] == "bytes=0-1"


def test_task_nach_dsf_regeln(zertifikate):
    a = Attrappe()
    k = _klient(zertifikate, a)
    k.nachricht_senden("standort-b.test", "teilBereit", "T", [eingabe("binary", "https://dsf.standort-a.test/fhir/Binary/b1"), eingabe("teil", 3)])
    task = json.loads(a.anfragen[0].content)
    assert DSF_MUSTER.match(PROZESS) and task["instantiatesCanonical"] == PROZESS
    assert task["meta"]["profile"] == [TASK_PROFIL]
    assert task["requester"]["identifier"]["value"] == "standort-a.test"
    assert task["restriction"]["recipient"][0]["identifier"]["value"] == "standort-b.test"
    werte = {i["type"]["coding"][0]["code"]: i for i in task["input"]}
    assert werte["message-name"]["valueString"] == "teilBereit" and werte["business-key"]["valueString"] == "T"
    assert werte["binary"] == {"type": werte["binary"]["type"], "valueString": "https://dsf.standort-a.test/fhir/Binary/b1"}


def test_task_status_nur_ueber_in_progress(zertifikate):
    a = Attrappe()
    k = _klient(zertifikate, a)
    k.erledigt({"resourceType": "Task", "id": "t1", "status": "requested"})
    assert [json.loads(r.content)["status"] for r in a.anfragen] == ["in-progress", "completed"]
    a.anfragen.clear()
    k.erledigt({"resourceType": "Task", "id": "t2", "status": "requested"}, "cancelled")
    assert [json.loads(r.content)["status"] for r in a.anfragen] == ["failed"]


def test_wiederholung_bei_503(zertifikate):
    a = Attrappe(status_503=2)
    k = _klient(zertifikate, a)
    k._mit_wiederholung(k._http.get, "https://dsf.standort-a.test/fhir/Task")
    assert len(a.anfragen) == 3


def test_grosse_byte_positionen_als_decimal():
    # FHIR integer ist 32 Bit: Ein Teil einer 42,7-GB-Datei hat Positionen darüber (DSF lehnte die Task mit 403 ab)
    task = {"input": [eingabe("ab", 42_474_796_800), eingabe("bis", 42_684_512_015), eingabe("teil", 202)]}
    assert "valueDecimal" in task["input"][0] and "valueInteger" in task["input"][2]
    w = werte(json.loads(json.dumps(task)))
    assert (w["ab"], w["bis"], w["teil"]) == (42_474_796_800, 42_684_512_015, 202)
    assert werte({"input": [{"type": {"coding": [{"code": "ab"}]}, "valueDecimal": 4.2474796800e10}]})["ab"] == 42_474_796_800
