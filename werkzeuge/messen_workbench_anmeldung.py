"""Anmeldung an der EMPAIA-Workbench über das Keycloak des Standorts messen.

Voraussetzung: der Workbench Service läuft mit betrieb/empaia/compose.anmeldung.yaml (Integrationsmodul
`schnittweise_wbs:Anmeldung`), und forschung.test hat eine Kohorte an die Workbench übergeben. Läuft in einem Container
an beiden Netzen (Keycloak im Netz von schnittweise, Workbench Service im Netz der Plattform):

    docker run --rm --network schnittweise_default --env-file .env -v "$PWD/arbeit:/arbeit:ro" \\
        -v "$PWD/nachweis:/nachweis" schnittweise:0.1.0 sleep 600        # dann: docker network connect empaia_default …
    python werkzeuge/messen_workbench_anmeldung.py --uebergaben /arbeit/standort-a/zustand --ergebnis /nachweis/<tag>/workbench-anmeldung.json

Prüft: ohne Token, gefälschtes Token, Token mit fremder Zielgruppe (401); Kopfzeile user-id ungleich sub (412); Fall-Filter
je Person (forschung.test sieht genau die Fälle ihrer Übergabe, freigabe.test keinen) und Zugriff auf einzelne Fälle und
Slides (200 bzw. 403).
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx

KC = os.environ.get("KC_TOKEN_URL", "http://keycloak:8080/realms/knoten-a/protocol/openid-connect/token")
WBS = os.environ.get("WBS_URL", "http://workbench-service:8000")


def nutzer_token(name: str, passwort: str) -> str:
    r = httpx.post(KC, data={"grant_type": "password", "client_id": "workbench", "username": name, "password": passwort,
                             "scope": "openid"}, timeout=30)
    r.raise_for_status()
    return r.json()["access_token"]


def dienst_token() -> str:
    r = httpx.post(KC, data={"grant_type": "client_credentials", "client_id": "kohortendienst",
                             "client_secret": os.environ["KOHORTENDIENST_GEHEIMNIS"]}, timeout=30)
    r.raise_for_status()
    return r.json()["access_token"]


def inhalt(token: str) -> dict:
    teil = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(teil + "=" * (-len(teil) % 4)))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--uebergaben", type=Path, required=True)
    ap.add_argument("--ergebnis", type=Path, required=True)
    ap.add_argument("--zusatz", default="", help="ergänzt die Bezeichnung, z. B. eine Korrektur im Workbench Service")
    a = ap.parse_args()
    tf = nutzer_token("forschung.test", os.environ["PASSWORT_FORSCHUNG"])
    tg = nutzer_token("freigabe.test", os.environ["PASSWORT_FREIGABE"])
    ts = dienst_token()
    sf, sg, ss = inhalt(tf)["sub"], inhalt(tg)["sub"], inhalt(ts)["sub"]
    uebergaben = [json.loads(d.read_text(encoding="utf-8")) for d in sorted(a.uebergaben.glob("workbench-*.json"))]
    eigene = [u for u in uebergaben if u.get("durch") == "forschung.test"]
    if not eigene:
        raise SystemExit("keine Übergabe von forschung.test gefunden")
    faelle = {f["case"] for u in eigene for f in u["faelle"]}
    slides = {s["slide"] for u in eigene for f in u["faelle"] for s in f["slides"]}
    ein_fall, ein_slide = sorted(faelle)[0], sorted(slides)[0]

    http = httpx.Client(base_url=WBS, timeout=60)

    def holen(pfad, token=None, nutzer=None):
        h = {}
        if token:
            h["Authorization"] = f"Bearer {token}"
        if nutzer:
            h["user-id"] = nutzer
        return http.get(pfad, headers=h)

    pruefungen = []

    def pruefe(name, erwartet, r, extra=None):
        pruefungen.append({"pruefung": name, "erwartet": erwartet, "ist": r.status_code, "wie_erwartet": r.status_code == erwartet}
                          | (extra or {}))
        return r

    pruefe("ohne Token", 401, holen("/v3/cases", nutzer=sf))
    pruefe("gefälschtes Token", 401, holen("/v3/cases", "abc.def.ghi", sf))
    pruefe("Token mit fremder Zielgruppe (Dienst-Token des Kohortendienstes)", 401, holen("/v3/cases", ts, ss))
    pruefe("Kopfzeile user-id passt nicht zum Token", 412, holen("/v3/cases", tf, str(uuid.uuid4())))
    r = pruefe("forschung.test: Fallliste", 200, holen("/v3/cases", tf, sf))
    ids_f = {c["id"] for c in r.json().get("items", [])} if r.status_code == 200 else set()
    pruefungen[-1].update(faelle=len(ids_f), genau_die_eigenen=ids_f == faelle)
    pruefe("forschung.test: eigener Fall", 200, holen(f"/v3/cases/{ein_fall}", tf, sf))
    pruefe("forschung.test: eigener Slide", 200, holen(f"/v3/slides/{ein_slide}/info", tf, sf))
    pruefe("forschung.test: unbekannter Fall", 403, holen(f"/v3/cases/{uuid.uuid4()}", tf, sf))
    r = pruefe("freigabe.test: Fallliste", 200, holen("/v3/cases", tg, sg))
    ids_g = {c["id"] for c in r.json().get("items", [])} if r.status_code == 200 else set()
    pruefungen[-1].update(faelle=len(ids_g), genau_die_eigenen=len(ids_g) == 0)
    pruefe("freigabe.test: Fall einer fremden Kohorte", 403, holen(f"/v3/cases/{ein_fall}", tg, sg))
    pruefe("freigabe.test: Slide einer fremden Kohorte", 403, holen(f"/v3/slides/{ein_slide}/info", tg, sg))

    t = inhalt(tf)
    erg = {
        "datum": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "commit": os.environ.get("SCHNITTWEISE_COMMIT"),
        "bezeichnung": "Anmeldung an der EMPAIA-Workbench über das Keycloak des Standorts (Testinstanz, Testkonten), "
                       "Integrationsmodul schnittweise_wbs:Anmeldung auf dem Modul der Plattform; Fälle synthetisch"
                       + (f"; {a.zusatz}" if a.zusatz else ""),
        "token": {"aussteller": t.get("iss"), "zielgruppe": t.get("aud"), "rollen": (t.get("realm_access") or {}).get("roles")},
        "uebergabe_forschung": {"faelle": len(faelle), "slides": len(slides)},
        "pruefungen": pruefungen,
        "alle_wie_erwartet": all(p["wie_erwartet"] for p in pruefungen)
        and all(p.get("genau_die_eigenen", True) for p in pruefungen),
    }
    a.ergebnis.parent.mkdir(parents=True, exist_ok=True)
    a.ergebnis.write_text(json.dumps(erg, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(erg, ensure_ascii=False, indent=1))
    return 0 if erg["alle_wie_erwartet"] else 1


if __name__ == "__main__":
    sys.exit(main())
