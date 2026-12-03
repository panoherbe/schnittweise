"""Prozessbeschreibung, Task-Profil und Codesystem des WSI-Transfers auf beide echten DSF-Server legen (compose.dsf.yaml).

    python werkzeuge/dsf_echt_laden.py [--arbeit arbeit/dsf-echt]

Jeder Standort legt die Ressourcen auf seinem eigenen Server an, mit seinem eigenen Zertifikat (nur die lokale
Organisation darf das; im Betrieb übernimmt es der BPE beim Laden eines Prozess-Plug-ins). Bedingtes Anlegen über
url und Version: ein zweiter Aufruf ändert nichts. Danach prüft das Werkzeug, dass jeder Server seine eigene und die
fremde Organisation kennt.
"""

from __future__ import annotations

import argparse
import json
import ssl
import sys
from pathlib import Path

import httpx

HIER = Path(__file__).resolve().parents[1]
RESSOURCEN = ["CodeSystem-wsi-transfer.json", "StructureDefinition-task-wsi-transfer.json", "ActivityDefinition-wsi-transfer.json"]
STANDORTE = {"a": "https://dsf.standort-a.test/fhir", "b": "https://dsf.standort-b.test/fhir"}
FHIR_JSON = "application/fhir+json"


def tls(arbeit: Path, kurz: str) -> ssl.SSLContext:
    """TLS mit Client-Zertifikat des Standorts (httpx 0.28 übergeht `cert=`, wenn `verify` ein Pfad ist)."""
    ctx = ssl.create_default_context(cafile=str(arbeit / "ca.pem"))
    ctx.load_cert_chain(str(arbeit / kurz / "zertifikat.pem"), str(arbeit / kurz / "schluessel.pem"))
    return ctx


def klient(arbeit: Path, kurz: str) -> httpx.Client:
    return httpx.Client(verify=tls(arbeit, kurz), headers={"Accept": FHIR_JSON}, timeout=60)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--arbeit", type=Path, default=Path("arbeit/dsf-echt"))
    a = ap.parse_args()
    fehler = 0
    for kurz, basis in STANDORTE.items():
        with klient(a.arbeit, kurz) as http:
            for name in RESSOURCEN:
                res = json.loads((HIER / "betrieb/dsf-echt/fhir" / name).read_text(encoding="utf-8"))
                typ = res["resourceType"]
                r = http.post(
                    f"{basis}/{typ}", json=res,
                    headers={"Content-Type": FHIR_JSON, "If-None-Exist": f"url={res['url']}&version={res['version']}"},
                )
                ok = r.status_code in (200, 201)
                fehler += not ok
                print(f"{kurz}: {typ} {res['url']}|{res['version']} → {r.status_code}" + ("" if ok else f" {r.text[:400]}"))
            orgs = http.get(f"{basis}/Organization").json()
            kennungen = sorted(i["value"] for e in orgs.get("entry", []) for i in e["resource"].get("identifier", []))
            print(f"{kurz}: Organisationen {kennungen}")
    return 1 if fehler else 0


if __name__ == "__main__":
    sys.exit(main())
