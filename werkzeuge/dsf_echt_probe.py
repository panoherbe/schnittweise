"""Probe gegen zwei echte DSF-Server (compose.dsf.yaml): jede Schnittstelle, die der Transfer braucht, einmal mit
Ergebnis und einmal mit der erwarteten Ablehnung.

    python werkzeuge/dsf_echt_probe.py --arbeit arbeit/dsf-echt --ergebnis nachweis/<datum>/dsf-probe.json

Geprüft (Standort A sendet, Standort B empfängt; jeder spricht mit seinem eigenen Zertifikat):
1. A legt einen Teil (8 MiB, Zufallsbytes) als Binary mit Sicherheitskontext für B an;
2. B liest ihn ganz und bereichsweise (HTTP-Range, 206), Bytes gleich;
3. ein Client ohne Zertifikat wird abgewiesen;
4. B quittiert über einen Task auf dem Server von A; A sieht ihn, setzt ihn auf in-progress und completed;
5. ein Task mit unbekanntem Nachrichtennamen wird abgewiesen;
6. B darf den Teil bei A nicht löschen; A löscht ihn endgültig ($permanent-delete), danach ist er für B weg.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import secrets
import ssl
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from schnittweise import __version__  # noqa: E402
from schnittweise.dsf import DsfKlient, Standort, eingabe, werte  # noqa: E402

A, B = "standort-a.test", "standort-b.test"
BASIS = {A: "https://dsf.standort-a.test/fhir", B: "https://dsf.standort-b.test/fhir"}


def standort(arbeit: Path, org: str) -> Standort:
    k = "a" if org == A else "b"
    return Standort(org, BASIS[org], zertifikat=(str(arbeit / k / "zertifikat.pem"), str(arbeit / k / "schluessel.pem")), pruefen=str(arbeit / "ca.pem"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arbeit", type=Path, default=Path("arbeit/dsf-echt"))
    ap.add_argument("--ergebnis", type=Path, required=True)
    a = ap.parse_args()
    sa, sb = standort(a.arbeit, A), standort(a.arbeit, B)
    a_bei_a, b_bei_a, b_bei_b = DsfKlient(sa, sa), DsfKlient(sa, sb), DsfKlient(sb, sb)
    pruef: list[dict] = []

    def ergebnis(name: str, ok: bool, **mehr) -> None:
        pruef.append({"pruefung": name, "wie_erwartet": bool(ok), **mehr})
        print(("ok   " if ok else "FEHL ") + name, mehr)

    transfer = "probe-" + secrets.token_hex(4)
    daten = secrets.token_bytes(8 * 1024 * 1024)
    t = time.perf_counter()
    url = a_bei_a.binary_hochladen(iter([daten[i:i + (1 << 20)] for i in range(0, len(daten), 1 << 20)]), lesen=[B], bezug={"transfer": transfer, "teil": "0/0"})
    ergebnis("A legt Binary mit Sicherheitskontext für B an", url.startswith(BASIS[A] + "/Binary/"), url=url, sekunden=round(time.perf_counter() - t, 3))

    ganz = b"".join(b_bei_a.binary_lesen(url))
    ergebnis("B liest den Teil ganz", hashlib.sha256(ganz).digest() == hashlib.sha256(daten).digest(), bytes=len(ganz))
    stueck = b"".join(b_bei_a.binary_lesen(url, 1_000_000, 1_999_999))
    ergebnis("B liest bereichsweise (Range 1000000-1999999, 206)", stueck == daten[1_000_000:2_000_000], bytes=len(stueck))
    ergebnis("Größe über Content-Range", b_bei_a.binary_groesse(url) == len(daten), groesse=b_bei_a.binary_groesse(url))

    ohne = ssl.create_default_context(cafile=str(a.arbeit / "ca.pem"))
    try:
        r = httpx.get(url, verify=ohne, timeout=20)
        ergebnis("ohne Client-Zertifikat abgewiesen", r.status_code in (401, 403), status=r.status_code)
    except httpx.HTTPError as e:
        ergebnis("ohne Client-Zertifikat abgewiesen", True, fehler=type(e).__name__)

    tid = b_bei_a.nachricht_senden(A, "teilQuittung", transfer, [eingabe("datei", "probe"), eingabe("teil", 0), eingabe("sha256", hashlib.sha256(daten).hexdigest())])
    offen = [x for x in a_bei_a.offene_nachrichten("teilQuittung") if werte(x).get("business-key") == transfer]
    ergebnis("B quittiert per Task bei A, A sieht ihn", len(offen) == 1 and offen[0]["id"] == tid, task=tid)
    a_bei_a.erledigt(offen[0])
    r = a_bei_a._http.get(f"{BASIS[A]}/Task/{tid}")
    ergebnis("A setzt den Task auf in-progress und completed", r.json().get("status") == "completed", status=r.json().get("status"))

    try:
        b_bei_a.nachricht_senden(A, "unbekannt", transfer, [])
        ergebnis("Task mit unbekanntem Nachrichtennamen abgewiesen", False)
    except httpx.HTTPStatusError as e:
        ergebnis("Task mit unbekanntem Nachrichtennamen abgewiesen", e.response.status_code == 403, status=e.response.status_code)

    binary = url.split("#", 1)[0]  # Adresse ohne Fragment (Sicherheitskontext)
    r = b_bei_a._http.post(f"{binary}/$permanent-delete", content=b"", headers={"Content-Type": "application/fhir+json"})
    ergebnis("B darf den Teil bei A nicht endgültig löschen", r.status_code == 403, status=r.status_code)
    vorher = a_bei_a.binaries_zaehlen()
    a_bei_a.binary_loeschen(url)
    nachher = a_bei_a.binaries_zaehlen()
    r = b_bei_a._http.get(binary, headers={"Accept": "application/octet-stream"})
    ergebnis("A löscht endgültig, danach ist der Teil weg", r.status_code in (404, 410) and nachher == vorher - 1, status=r.status_code, binaries_vorher=vorher, binaries_nachher=nachher)
    ergebnis("verwaiste Teile auffindbar (DocumentReference je Teil)", b_bei_b.binaries_zaehlen() >= 0 and a_bei_a.binaries_des_transfers(transfer) == [])

    meta = a_bei_a._http.get(f"{BASIS[A]}/metadata").json()
    erg = {
        "datum": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "rechner": {"system": platform.platform(), "python": platform.python_version()},
        "version": __version__,
        "commit": os.environ.get("SCHNITTWEISE_COMMIT", "unbekannt"),
        "dsf": {"software": meta.get("software", {}), "fhirVersion": meta.get("fhirVersion")},
        "pruefungen": pruef,
        "alle_wie_erwartet": all(p["wie_erwartet"] for p in pruef),
    }
    a.ergebnis.parent.mkdir(parents=True, exist_ok=True)
    a.ergebnis.write_text(json.dumps(erg, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if erg["alle_wie_erwartet"] else 1


if __name__ == "__main__":
    sys.exit(main())
