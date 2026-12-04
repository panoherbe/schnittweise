"""Zugriffsschicht vor dem Bildarchiv des Knotens: DICOMweb nur mit Token des Keycloak und Projektrecht.

Wie die Zugriffsschicht von Kaapana (`dicom-web-filter` vor dcm4chee, seit Kaapana 0.4) steht dieser Dienst zwischen
den Lesern und dem Archiv: Er prüft das Bearer-Token (Aussteller, Zielgruppe „bildarchiv“, Signatur über die
Schlüssel des Keycloak), verlangt für Lesen (QIDO-RS, WADO-RS) die Rolle `bildarchiv-lesen` und für Schreiben
(STOW-RS) `bildarchiv-schreiben`, und reicht die Anfrage unverändert an die DICOMweb-Basis des Archivs weiter. Jede
Anfrage bekommt eine Kennung, die im Protokoll mit Ergebnis und Pfad steht (ohne Inhalte). Bei Kaapana entscheidet
statt der Rolle die Projektzugehörigkeit; die Prüfung sitzt an derselben Stelle.

Start: `uvicorn --factory schnittweise.dienste.bildarchiv_zugang:aus_umgebung` mit ZUGANG_ZIEL, KC_INTERN, KC_REALM,
KC_AUSSTELLER (optional ZUGANG_ZIELGRUPPE, ZUGANG_ROLLE_LESEN, ZUGANG_ROLLE_SCHREIBEN).
"""

from __future__ import annotations

import logging
import os
import uuid

import httpx
import jwt
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

log = logging.getLogger("schnittweise.zugang")
# accept-encoding geht mit: Das Archiv packt Antworten (dcm4chee: gzip), die Bytes gehen unverändert samt
# content-encoding zurück. Ohne Wunsch des Lesers ungepackt.
WEITERGEREICHT = ("accept", "accept-encoding", "content-type", "range")
ZURUECK = ("content-type", "content-length", "content-range", "content-encoding")


def app_erzeugen(ziel: str, jwks_url: str, aussteller: str, zielgruppe: str = "bildarchiv",
                 rolle_lesen: str = "bildarchiv-lesen", rolle_schreiben: str = "bildarchiv-schreiben") -> FastAPI:
    app = FastAPI(title="Zugriffsschicht Bildarchiv", version="0.2.0")
    jwks = jwt.PyJWKClient(jwks_url, cache_keys=True, lifespan=300)
    archiv = httpx.AsyncClient(base_url=ziel.rstrip("/") + "/", timeout=300, headers={"accept-encoding": "identity"})

    @app.get("/gesund")
    async def gesund() -> dict:
        return {"ok": True}

    @app.api_route("/{pfad:path}", methods=["GET", "HEAD", "POST"])
    async def weiter(pfad: str, request: Request) -> Response:
        kennung = uuid.uuid4().hex[:12]
        kopf = request.headers.get("authorization", "")
        if not kopf.lower().startswith("bearer "):
            log.warning("anfrage=%s 401 ohne Token %s %s", kennung, request.method, pfad[:80])
            return JSONResponse({"fehler": "Anmeldung nötig", "kennung": kennung}, 401, {"WWW-Authenticate": "Bearer"})
        roh = kopf.split(" ", 1)[1]
        try:
            claims = jwt.decode(roh, jwks.get_signing_key_from_jwt(roh).key, algorithms=["RS256"],
                                audience=zielgruppe, issuer=aussteller)
        except jwt.PyJWTError as fehler:
            log.warning("anfrage=%s 401 %s", kennung, type(fehler).__name__)
            return JSONResponse({"fehler": f"Token ungültig: {type(fehler).__name__}", "kennung": kennung}, 401)
        noetig = rolle_schreiben if request.method == "POST" else rolle_lesen
        if noetig not in claims.get("realm_access", {}).get("roles", []):
            log.warning("anfrage=%s 403 %s fehlt (%s)", kennung, noetig, claims.get("azp"))
            return JSONResponse({"fehler": f"Recht „{noetig}“ fehlt", "kennung": kennung}, 403)
        kopfzeilen = {k: v for k, v in request.headers.items() if k.lower() in WEITERGEREICHT}
        anfrage = archiv.build_request(request.method, pfad, params=request.query_params, headers=kopfzeilen,
                                       content=request.stream() if request.method == "POST" else None)
        antwort = await archiv.send(anfrage, stream=True)
        log.info("anfrage=%s %s %s %s von %s", kennung, antwort.status_code, request.method, pfad[:80], claims.get("azp"))
        raus = {k: v for k, v in antwort.headers.items() if k.lower() in ZURUECK}
        return StreamingResponse(antwort.aiter_raw(), status_code=antwort.status_code, headers=raus,
                                 background=None)

    return app


def aus_umgebung() -> FastAPI:
    intern, realm = os.environ["KC_INTERN"].rstrip("/"), os.environ.get("KC_REALM", "knoten-a")
    return app_erzeugen(
        ziel=os.environ["ZUGANG_ZIEL"],
        jwks_url=f"{intern}/realms/{realm}/protocol/openid-connect/certs",
        aussteller=os.environ["KC_AUSSTELLER"],
        zielgruppe=os.environ.get("ZUGANG_ZIELGRUPPE", "bildarchiv"),
        rolle_lesen=os.environ.get("ZUGANG_ROLLE_LESEN", "bildarchiv-lesen"),
        rolle_schreiben=os.environ.get("ZUGANG_ROLLE_SCHREIBEN", "bildarchiv-schreiben"),
    )
