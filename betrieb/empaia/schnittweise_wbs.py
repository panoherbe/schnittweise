"""Integrationsmodul für den Workbench Service der EMPAIA-Plattform: Anmeldung über das Keycloak des Standorts und
Fall-Filter je Person (`WBS_API_V3_INTEGRATION=schnittweise_wbs:Anmeldung`, eingebunden mit compose.anmeldung.yaml).

Baut auf dem Modul auf, das die Plattform mitbringt (`workbench_service.api.v3.integrations.empaia`): Der Workbench
Service nimmt nur Tokens des Keycloak an (Aussteller, Signatur, Zielgruppe `workbench-service`, Kopfzeile `user-id` =
`sub`). Dazu kommt der Fall-Filter: Eine Person mit der Rolle „forschung“ sieht die Cases und Slides der Kohorten, die
sie selbst an die Workbench übergeben hat (Übergaben des Kohortendienstes, nur lesend unter SCHNITTWEISE_UEBERGABEN);
alle anderen sehen keine. Die Schnittstelle der Hooks ist die der Plattform; an EMPAIA selbst ändert sich nichts.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import HTTPException

from workbench_service.api.v3.integrations.empaia import EmpaiaApiIntegration

ORDNER = Path(os.environ.get("SCHNITTWEISE_UEBERGABEN", "/uebergaben"))


def sichtbar(token: dict, ordner: Path | None = None) -> tuple[set[str], set[str]]:
    """Cases und Slides, die die Person im Token sehen darf (Ordner beim Aufruf gelesen, nicht beim Import)."""
    ordner = ordner or ORDNER
    if "forschung" not in (token.get("realm_access") or {}).get("roles", []):
        return set(), set()
    name = token.get("preferred_username")
    faelle: set[str] = set()
    slides: set[str] = set()
    for datei in ordner.glob("workbench-*.json"):
        try:
            u = json.loads(datei.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not name or u.get("durch") != name:
            continue
        for f in u.get("faelle", []):
            faelle.add(f["case"])
            slides.update(s["slide"] for s in f.get("slides", []))
    return faelle, slides


class Anmeldung(EmpaiaApiIntegration):
    async def user_cases_filter_hook(self, user_id, auth_payload):
        return sorted(sichtbar(auth_payload.decoded_token)[0])

    async def user_case_hook(self, user_id, case_id, auth_payload):
        if case_id not in sichtbar(auth_payload.decoded_token)[0]:
            raise HTTPException(status_code=403, detail="Der Fall gehört zu keiner Kohorte dieser Person.")

    async def user_slide_hook(self, user_id, slide_id, auth_payload):
        if slide_id not in sichtbar(auth_payload.decoded_token)[1]:
            raise HTTPException(status_code=403, detail="Der Slide gehört zu keiner Kohorte dieser Person.")
