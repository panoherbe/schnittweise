"""Messlauf Zugriffsschicht vor dem Bildarchiv (wie dicom-web-filter in Kaapana): wer darf was?

    python werkzeuge/messen_zugang.py --ergebnis /nachweis/<Datum>/zugang.json

Läuft im Netz des Stapels. Prüft: ohne Token 401; Token einer Person ohne Zielgruppe „bildarchiv“ 401; Dienstkonto des
Plug-ins (cds-bildarchiv) liest 200, darf aber nicht schreiben (403); Kohortendienst liest 200; eine DICOM-WSI über die
Zugriffsschicht mit wsidicom öffnen und Kacheln lesen, Zeiten gegen den direkten Weg zum Archiv.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from messen_kohorten import KC, nutzer_token  # noqa: E402

from schnittweise import dicomweb  # noqa: E402

ZUGANG = "http://zugang-a:8095"
ARCHIV = "http://archiv-a:8080/dcm4chee-arc/aets/KAAPANA/rs"


def dienst(client: str, geheimnis: str) -> str:
    r = httpx.post(KC, data={"grant_type": "client_credentials", "client_id": client, "client_secret": geheimnis}, timeout=30)
    r.raise_for_status()
    return r.json()["access_token"]


def kacheln(basis: str, token, studie: str, serie: str, n: int = 8) -> dict:
    from wsidicom import WsiDicom

    t0 = time.perf_counter()
    w = WsiDicom.open_web(dicomweb.klient(basis, token=token), studie, serie)
    oeffnen = time.perf_counter() - t0
    zeiten = []
    for i in range(n):
        t = time.perf_counter()
        w.read_tile(0, (i % 4, i // 4))
        zeiten.append(time.perf_counter() - t)
    return {"oeffnen_s": round(oeffnen, 3), "kacheln": n, "kachel_median_s": round(statistics.median(zeiten), 3), "abmessungen": [w.size.width, w.size.height]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ergebnis", type=Path, required=True)
    a = ap.parse_args()
    cds = dienst("cds-bildarchiv", os.environ["BILDARCHIV_GEHEIMNIS"])
    koh = dienst("kohortendienst", os.environ["KOHORTENDIENST_GEHEIMNIS"])
    person = nutzer_token("forschung.test", os.environ["PASSWORT_FORSCHUNG"])
    q = {"Accept": "application/dicom+json"}
    pruefungen = {
        "ohne_token": httpx.get(f"{ZUGANG}/studies", headers=q).status_code,
        "person_ohne_zielgruppe_bildarchiv": httpx.get(f"{ZUGANG}/studies", headers=q | {"Authorization": f"Bearer {person}"}).status_code,
        "plugin_lesen": httpx.get(f"{ZUGANG}/studies", headers=q | {"Authorization": f"Bearer {cds}"}).status_code,
        "plugin_schreiben_stow": httpx.post(f"{ZUGANG}/studies", content=b"--x--\r\n", headers={
            "Authorization": f"Bearer {cds}", "Content-Type": 'multipart/related; type="application/dicom"; boundary=x'}).status_code,
        "kohortendienst_lesen": httpx.get(f"{ZUGANG}/studies", headers=q | {"Authorization": f"Bearer {koh}"}).status_code,
    }
    erwartet = {"ohne_token": 401, "person_ohne_zielgruppe_bildarchiv": 401, "plugin_lesen": 200,
                "plugin_schreiben_stow": 403, "kohortendienst_lesen": 200}
    st = dicomweb.studien(ARCHIV, ModalitiesInStudy="SM")
    studie = dicomweb.wert(st[0], "0020000D")
    serie = dicomweb.wert(httpx.get(f"{ARCHIV}/studies/{studie}/series", headers=q).json()[0], "0020000E")
    erg = {
        "datum": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "commit": os.environ.get("SCHNITTWEISE_COMMIT", "unbekannt"),
        "bezeichnung": "Zugriffsschicht vor dcm4chee (Standort A): Token des Keycloak, Zielgruppe bildarchiv, Rollen bildarchiv-lesen und -schreiben",
        "pruefungen": pruefungen, "wie_erwartet": sum(pruefungen[k] == v for k, v in erwartet.items()), "von": len(erwartet),
        "ueber_zugang": kacheln(ZUGANG, lambda: cds, studie, serie),
        "direkt_im_archiv": kacheln(ARCHIV, None, studie, serie),
    }
    a.ergebnis.parent.mkdir(parents=True, exist_ok=True)
    a.ergebnis.write_text(json.dumps(erg, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(erg, ensure_ascii=False, indent=1))
    return 0 if erg["wie_erwartet"] == erg["von"] else 1


if __name__ == "__main__":
    sys.exit(main())
