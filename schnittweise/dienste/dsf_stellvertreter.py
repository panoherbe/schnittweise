"""Stellvertreter für den DSF-FHIR-Server eines Standorts (nur für Tests und die Demo).

Er bildet genau die Teile der FHIR-REST-Schnittstelle nach, die der Transfer nutzt:

- `Binary`: anlegen als Datenstrom (application/octet-stream), lesen auch bereichsweise (HTTP-Range), löschen;
- `Task`: anlegen, lesen, suchen (nach Status und Nachricht), ändern.

Wie im DSF gilt: Ein Standort legt seine Teile als Binary auf dem eigenen Server ab; die Empfängerin liest sie dort.
Nachrichten gehen als Task an den Server der jeweils anderen Seite. Zugriff nur für bekannte Organisationen (im DSF:
Client-Zertifikat und Lesezugriffs-Kennzeichen; hier vereinfacht über einen Schlüssel im Kopf der Anfrage).

Gespeichert wird in einem Ordner: Binary-Inhalte als Dateien, Tasks als JSON. `/stand` zeigt, wie viele Teile gerade
und höchstens gleichzeitig auf dem Server lagen (Messgröße: höchstens zwei je Transfer).

Start: `uvicorn --factory schnittweise.dienste.dsf_stellvertreter:aus_umgebung` mit DSF_ABLAGE, DSF_BASIS_URL,
DSF_ORGANISATION und DSF_ORGANISATIONEN („kennung=schluessel,…“).
"""

from __future__ import annotations

from schnittweise import __version__
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.requests import ClientDisconnect

BLOCK = 4 * 1024 * 1024
KENNUNG = re.compile(r"[0-9a-f]{32}")


def app_erzeugen(ablage: Path, basis: str, eigene: str, organisationen: dict[str, str]) -> FastAPI:
    basis = basis.rstrip("/")
    app = FastAPI(title=f"DSF-Stellvertreter {eigene}", version=__version__)
    sperre = threading.Lock()
    zaehler = {"binary_max_gleichzeitig": 0, "binary_angelegt": 0, "binary_geloescht": 0}
    binaries = ablage / "Binary"
    tasks = ablage / "Task"
    binaries.mkdir(parents=True, exist_ok=True)
    tasks.mkdir(parents=True, exist_ok=True)
    for rest in binaries.glob("*.teil"):
        rest.unlink()  # abgebrochene Uploads aus einem früheren Lauf

    def organisation(req: Request) -> str:
        schluessel = req.headers.get("x-organisation-schluessel", "")
        for kennung, s in organisationen.items():
            if s and s == schluessel:
                return kennung
        raise HTTPException(401, "unbekannte Organisation")

    def anzahl() -> int:
        return sum(1 for _ in binaries.glob("*.bin"))

    @app.get("/fhir/metadata")
    def metadata() -> dict:
        return {"resourceType": "CapabilityStatement", "status": "active", "kind": "instance", "fhirVersion": "4.0.1"}

    @app.post("/fhir/Binary")
    async def binary_anlegen(req: Request) -> Response:
        if organisation(req) != eigene:
            raise HTTPException(403, "Binary nur durch den eigenen Standort")
        leser = [o for o in req.headers.get("x-lesezugriff", "").split(",") if o]
        kennung = uuid.uuid4().hex
        teil = binaries / f"{kennung}.teil"
        groesse = 0
        try:
            with open(teil, "wb") as f:
                async for stueck in req.stream():
                    f.write(stueck)
                    groesse += len(stueck)
        except ClientDisconnect:
            teil.unlink(missing_ok=True)  # Sender während des Uploads weg: kein halber Teil bleibt liegen
            return Response(status_code=499)
        except Exception:
            teil.unlink(missing_ok=True)
            raise
        bezug = {"transfer": req.headers.get("x-transfer", ""), "teil": req.headers.get("x-teil", "")}
        (binaries / f"{kennung}.json").write_text(json.dumps({"lesen": leser, "groesse": groesse, "angelegt": time.time(), **bezug}))
        teil.rename(binaries / f"{kennung}.bin")
        with sperre:
            zaehler["binary_angelegt"] += 1
            zaehler["binary_max_gleichzeitig"] = max(zaehler["binary_max_gleichzeitig"], anzahl())
        return Response(status_code=201, headers={"Location": f"{basis}/Binary/{kennung}/_history/1"})

    def pruefen(kennung: str, req: Request) -> tuple[Path, dict]:
        if not KENNUNG.fullmatch(kennung):
            raise HTTPException(404)
        org = organisation(req)
        daten, meta = binaries / f"{kennung}.bin", binaries / f"{kennung}.json"
        if not daten.exists() or not meta.exists():
            raise HTTPException(404, "Binary nicht (mehr) vorhanden")
        info = json.loads(meta.read_text())
        if org != eigene and org not in info["lesen"]:
            raise HTTPException(403, "kein Lesezugriff")
        return daten, info

    @app.get("/fhir/Binary")
    def binary_suchen(req: Request, transfer: str) -> dict:
        """Binaries eines Transfers (im DSF: über den securityContext, etwa eine DocumentReference je Transfer)."""
        if organisation(req) != eigene:
            raise HTTPException(403)
        treffer = []
        for meta in binaries.glob("*.json"):
            info = json.loads(meta.read_text())
            if info.get("transfer") == transfer and (binaries / f"{meta.stem}.bin").exists():
                treffer.append({"resource": {"resourceType": "Binary", "id": meta.stem}, "teil": info.get("teil")})
        return {"resourceType": "Bundle", "type": "searchset", "total": len(treffer), "entry": treffer}

    @app.get("/fhir/Binary/{kennung}")
    def binary_lesen(kennung: str, req: Request):
        daten, info = pruefen(kennung, req)
        groesse = info["groesse"]
        ab, bis, status = 0, groesse - 1, 200
        bereich = req.headers.get("range")
        if bereich:
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", bereich.strip())
            if not m or (not m.group(1) and not m.group(2)):
                raise HTTPException(416)
            if m.group(1):
                ab = int(m.group(1))
                bis = int(m.group(2)) if m.group(2) else groesse - 1
            else:
                ab = max(0, groesse - int(m.group(2)))
            bis = min(bis, groesse - 1)
            if ab > bis:
                raise HTTPException(416)
            status = 206

        def strom():
            with open(daten, "rb") as f:
                f.seek(ab)
                rest = bis - ab + 1
                while rest > 0:
                    stueck = f.read(min(BLOCK, rest))
                    if not stueck:
                        break
                    rest -= len(stueck)
                    yield stueck

        kopf = {"Accept-Ranges": "bytes", "Content-Length": str(max(0, bis - ab + 1))}
        if status == 206:
            kopf["Content-Range"] = f"bytes {ab}-{bis}/{groesse}"
        return StreamingResponse(strom(), status_code=status, media_type="application/octet-stream", headers=kopf)

    @app.delete("/fhir/Binary/{kennung}")
    def binary_loeschen(kennung: str, req: Request) -> Response:
        if organisation(req) != eigene:
            raise HTTPException(403)
        if not KENNUNG.fullmatch(kennung):
            raise HTTPException(404)
        vorhanden = (binaries / f"{kennung}.bin").exists()
        for endung in (".bin", ".json"):
            (binaries / f"{kennung}{endung}").unlink(missing_ok=True)
        if vorhanden:
            with sperre:
                zaehler["binary_geloescht"] += 1
        return Response(status_code=204)

    @app.post("/fhir/Task")
    async def task_anlegen(req: Request) -> JSONResponse:
        org = organisation(req)
        task = await req.json()
        if task.get("resourceType") != "Task":
            raise HTTPException(400, "kein Task")
        if task.get("requester", {}).get("identifier", {}).get("value") != org:
            raise HTTPException(403, "requester muss die anfragende Organisation sein")
        kennung = uuid.uuid4().hex
        task["id"] = kennung
        task.setdefault("meta", {})["lastUpdated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        with sperre:
            task["meta"]["versionId"] = str(time.time_ns())  # Reihenfolge der Ankunft
            (tasks / f"{kennung}.json").write_text(json.dumps(task))
        return JSONResponse(task, status_code=201, headers={"Location": f"{basis}/Task/{kennung}/_history/1"})

    @app.get("/fhir/Task/{kennung}")
    def task_lesen(kennung: str, req: Request) -> dict:
        organisation(req)
        p = tasks / f"{kennung}.json"
        if not KENNUNG.fullmatch(kennung) or not p.exists():
            raise HTTPException(404)
        return json.loads(p.read_text())

    @app.put("/fhir/Task/{kennung}")
    async def task_aendern(kennung: str, req: Request) -> dict:
        if organisation(req) != eigene:
            raise HTTPException(403, "nur der empfangende Standort ändert seine Tasks")
        p = tasks / f"{kennung}.json"
        if not KENNUNG.fullmatch(kennung) or not p.exists():
            raise HTTPException(404)
        task = await req.json()
        task["id"] = kennung
        with sperre:
            p.write_text(json.dumps(task))
        return task

    @app.get("/fhir/Task")
    def task_suchen(req: Request, status: str | None = None, nachricht: str | None = None) -> dict:
        organisation(req)
        treffer = []
        with sperre:
            alle = [json.loads(p.read_text()) for p in tasks.glob("*.json")]
        alle.sort(key=lambda t: int(t.get("meta", {}).get("versionId", "0")))
        for t in alle:
            if status and t.get("status") != status:
                continue
            if nachricht and _nachricht(t) != nachricht:
                continue
            treffer.append({"resource": t})
        return {"resourceType": "Bundle", "type": "searchset", "total": len(treffer), "entry": treffer}

    @app.get("/stand")
    def stand() -> dict:
        return {"binaries_jetzt": anzahl(), **zaehler}

    return app


def _nachricht(task: dict) -> str | None:
    for e in task.get("input", []):
        for c in e.get("type", {}).get("coding", []):
            if c.get("code") == "message-name":
                return e.get("valueString")
    return None


def aus_umgebung() -> FastAPI:
    orgs = dict(p.split("=", 1) for p in os.environ.get("DSF_ORGANISATIONEN", "").split(",") if "=" in p)
    return app_erzeugen(
        Path(os.environ.get("DSF_ABLAGE", "/ablage")),
        os.environ.get("DSF_BASIS_URL", "http://localhost:8080/fhir"),
        os.environ["DSF_ORGANISATION"],
        orgs,
    )
