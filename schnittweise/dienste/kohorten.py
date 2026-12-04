"""Kohortendienst: Kohorten aus dem FHIR-Service des Knotens, mit Anmeldung über dessen Keycloak.

- Anmeldung: Bearer-Token des Keycloak (OpenID Connect), geprüft gegen dessen Schlüssel (JWKS), Aussteller und
  Zielgruppe. Rollen aus `realm_access.roles`: „forschung“ (anlegen, Vorschau, einfrieren, Fallliste) und
  „transfer-freigabe“ (für den Transfer freigeben). Eine eigene Benutzerverwaltung gibt es nicht.
- FHIR: der Dienst holt sein eigenes Token per Client Credentials und fragt den FHIR-Server (Blaze) ab.
- Kohorte: gespeicherte Suche (`Group`, `actual = false`, Merkmale = Kriterien); eingefroren als `Group`
  (`actual = true`, Mitglieder = Patienten) plus `List` (Modus `snapshot`, `subject` = Group, Einträge = Objektträger).
  R4-`Group` kennt keine Specimen-Mitglieder, deshalb die Liste.
- Fallliste in der Form der Medical Data API v3 von EMPAIA (Case mit ClinicalSlide: tissue, stain, block, main_path).
- An die Workbench geben (wenn `EMPAIA_MDS` gesetzt ist): die eingefrorene Kohorte als Cases und Slides in eine
  laufende EMPAIA-Plattform (`schnittweise/empaia.py`), ohne Änderung an EMPAIA.
- Bild: Ort aus FHIR (`Media` → Datei in der nur lesbaren Ablage, `ImagingStudy` → DICOMweb), Kachel über OpenSlide
  bzw. wsidicom.

Start: `uvicorn --factory schnittweise.dienste.kohorten:aus_umgebung`.
"""

from __future__ import annotations

from schnittweise import __version__
import hashlib
import io
import logging
import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import httpx
import jwt
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field

SCT = "http://snomed.info/sct"
ICD = "http://fhir.de/CodeSystem/bfarm/icd-10-gm"
OBJEKTTRAEGER = "430856003"
LOINC = "http://loinc.org"
OBDUKTIONSBEFUND = "18743-5"  # LOINC „Autopsy report“: Befunde des Obduktionsnetzwerks (NATON)
BLOCK = "1201985008"
TAG_SYSTEM = "https://github.com/panoherbe/schnittweise/fhir/CodeSystem/kohorte"

# Diagnosegruppen (ICD-10-GM 2026, dreistellige Gruppe → vierstellige Codes)
GRUPPEN: dict[str, list[str]] = {
    "C50": [f"C50.{i}" for i in (0, 1, 2, 3, 4, 5, 6, 8, 9)],
    "C61": ["C61"],
    "C34": [f"C34.{i}" for i in (0, 1, 2, 3, 8, 9)],
    "C18": [f"C18.{i}" for i in range(10)],
    "C43": [f"C43.{i}" for i in range(10)],
    "C16": [f"C16.{i}" for i in range(10)],
}


@dataclass
class Einstellungen:
    keycloak_intern: str
    realm: str
    aussteller: str
    zielgruppe: str
    client: str
    geheimnis: str
    fhir: str
    ablage: Path
    seitengroesse: int = 200
    transfer: dict | None = None  # Einstellungen für den Transfer (Standort A → B), sonst kein Transfer
    empaia: dict | None = None  # laufende EMPAIA-Plattform für „An die Workbench geben“, sonst aus

    @classmethod
    def aus_umgebung(cls) -> Einstellungen:
        return cls(
            keycloak_intern=os.environ["KC_INTERN"].rstrip("/"),
            realm=os.environ.get("KC_REALM", "knoten-a"),
            aussteller=os.environ["KC_AUSSTELLER"],
            zielgruppe=os.environ.get("KC_ZIELGRUPPE", "kohortendienst"),
            client=os.environ.get("KC_CLIENT", "kohortendienst"),
            geheimnis=os.environ["KOHORTENDIENST_GEHEIMNIS"],
            fhir=os.environ["FHIR_BASIS"].rstrip("/"),
            ablage=Path(os.environ.get("WSI_ABLAGE", "/wsi")),
            transfer={
                "zustand": os.environ.get("TRANSFER_ZUSTAND", "/zustand"),
                "ich": os.environ["DSF_ICH_BASIS"], "ich_org": os.environ.get("DSF_ICH_ORG", "standort-a.test"),
                "ich_schluessel": os.environ["DSF_ICH_SCHLUESSEL"],
                "ziel": os.environ["DSF_ZIEL_BASIS"], "ziel_org": os.environ.get("DSF_ZIEL_ORG", "standort-b.test"),
                "empfaenger_schluessel": os.environ.get("EMPFAENGER_SCHLUESSEL", "/schluessel/b-oeffentlich.pem"),
                "pseudonym_schluessel": os.environ["PSEUDONYM_SCHLUESSEL"],
                # echter DSF (compose.dsf.yaml): Zertifikat des Standorts statt Zugriffsschlüssel
                "zertifikat": (os.environ["DSF_ZERTIFIKAT"], os.environ["DSF_ZERTIFIKAT_SCHLUESSEL"]) if os.environ.get("DSF_ZERTIFIKAT") else None,
                "ca": os.environ.get("DSF_CA", True),
            } if os.environ.get("DSF_ICH_BASIS") else None,
            empaia={
                "mds": os.environ["EMPAIA_MDS"],
                "idm": os.environ.get("EMPAIA_IDM", "http://id-mapper-service:8000"),
                "mds_intern": os.environ.get("EMPAIA_MDS_INTERN", "http://medical-data-service:8000"),
                "organisation": os.environ.get("EMPAIA_ORGANISATION", "dummy_org"),
                "nutzer": os.environ.get("EMPAIA_NUTZER", "pathologist"),
                "workbench": os.environ.get("EMPAIA_WORKBENCH", ""),
                # DICOM WSI in der Workbench: „dicomweb“ = Verweisdatei, das Plug-in liest aus dem Archiv; „spiegel“ = Ordner
                "dicom_quelle": os.environ.get("EMPAIA_DICOM_QUELLE", "spiegel"),
            } if os.environ.get("EMPAIA_MDS") else None,
        )

    @property
    def token_url(self) -> str:
        return f"{self.keycloak_intern}/realms/{self.realm}/protocol/openid-connect/token"

    @property
    def jwks_url(self) -> str:
        return f"{self.keycloak_intern}/realms/{self.realm}/protocol/openid-connect/certs"


class Kriterien(BaseModel):
    diagnosen: list[str] = Field(default_factory=list, description="ICD-10-GM-Codes oder Gruppen (C50, C61, …)")
    faerbungen: list[str] = Field(default_factory=list, description="Färbungen (HE, Ki-67, HER2, …); leer = alle")
    von: str | None = Field(None, description="Befunddatum ab (JJJJ-MM-TT)")
    bis: str | None = Field(None, description="Befunddatum bis (JJJJ-MM-TT)")
    befundart: str | None = Field(None, description="„obduktion“: nur Obduktionsbefunde (NATON, LOINC 18743-5); leer = alle")
    organe: list[str] = Field(default_factory=list, description="Organ der Probe (Name wie Lunge oder SNOMED-Code); leer = alle")


class KohorteNeu(BaseModel):
    name: str
    kriterien: Kriterien


WIEDERHOLUNGEN = (0.5, 1.0, 2.0)  # Sekunden zwischen den Versuchen, wachsend
log = logging.getLogger("schnittweise.kohorten")


def _vorgang(fehler: Exception | None, anfrage: str, versuche: int, was: str) -> HTTPException:
    """Eindeutige Meldung mit Kennung der Anfrage; die Kennung steht auch im Protokoll (ohne Klardaten)."""
    log.warning("anfrage=%s %s nicht erreichbar nach %d Versuchen: %s", anfrage, was, versuche, type(fehler).__name__)
    return HTTPException(503, {"fehler": f"{was} nicht erreichbar", "kennung": anfrage, "versuche": versuche})


def mit_wiederholung(fn, was: str = "FHIR-Service"):
    """Netzfehler und 502/503/504 bis zu dreimal wiederholen (0,5 s, 1 s, 2 s), dann 503 mit Kennung."""
    anfrage = uuid.uuid4().hex[:12]
    letzter: Exception | None = None
    for i, pause in enumerate((0.0, *WIEDERHOLUNGEN)):
        if pause:
            time.sleep(pause)
        try:
            return fn()
        except httpx.TransportError as f:
            letzter = f
        except httpx.HTTPStatusError as f:
            if f.response.status_code not in (502, 503, 504):
                raise
            letzter = f
    raise _vorgang(letzter, anfrage, len(WIEDERHOLUNGEN) + 1, was)


@dataclass
class Fhir:
    e: Einstellungen
    _token: str = ""
    _ablauf: float = 0.0
    _sperre: threading.Lock = field(default_factory=threading.Lock)

    def token(self) -> str:
        with self._sperre:
            if time.time() > self._ablauf - 30:
                def holen():
                    r = httpx.post(
                        self.e.token_url,
                        data={"grant_type": "client_credentials", "client_id": self.e.client, "client_secret": self.e.geheimnis},
                        timeout=30,
                    )
                    r.raise_for_status()
                    return r
                d = mit_wiederholung(holen, "Anmeldedienst (Keycloak)").json()
                self._token, self._ablauf = d["access_token"], time.time() + d.get("expires_in", 60)
            return self._token

    def _http(self) -> httpx.Client:
        return httpx.Client(timeout=120, headers={"Authorization": f"Bearer {self.token()}", "Accept": "application/fhir+json"})

    def suche(self, typ: str, params: list[tuple[str, str]]) -> list[dict]:
        """Alle Treffer (mit _include) über alle Seiten; Netzfehler werden je Seite wiederholt."""
        erg = []
        with self._http() as http:
            url, p = f"{self.e.fhir}/{typ}", params
            while url:
                def seite(url=url, p=p):
                    r = http.get(url, params=p)
                    r.raise_for_status()
                    return r
                b = mit_wiederholung(seite).json()
                erg += [x["resource"] for x in b.get("entry", [])]
                url = next((l["url"] for l in b.get("link", []) if l["relation"] == "next"), None)
                p = None
        return erg

    def lesen(self, typ: str, kennung: str) -> dict:
        with self._http() as http:
            def holen():
                r = http.get(f"{self.e.fhir}/{typ}/{kennung}")
                if r.status_code != 404:
                    r.raise_for_status()
                return r
            r = mit_wiederholung(holen)
            if r.status_code == 404:
                raise HTTPException(404, f"{typ}/{kennung} nicht gefunden")
            return r.json()

    def transaktion(self, eintraege: list[dict]) -> list[str]:
        with self._http() as http:
            r = http.post(self.e.fhir, json={"resourceType": "Bundle", "type": "transaction", "entry": eintraege}, headers={"Content-Type": "application/fhir+json"})
            r.raise_for_status()
            return [x["response"]["location"].split("/_history")[0] for x in r.json()["entry"]]

    def ersetzen(self, res: dict) -> dict:
        with self._http() as http:
            r = http.put(f"{self.e.fhir}/{res['resourceType']}/{res['id']}", json=res, headers={"Content-Type": "application/fhir+json"})
            r.raise_for_status()
            return r.json()


# --- Auswertung ---------------------------------------------------------------------------------------------------


def _codes(kriterien: Kriterien) -> list[str]:
    erg = []
    for d in kriterien.diagnosen:
        erg += GRUPPEN.get(d.upper(), [d.upper()])
    return erg


def _faerbung(specimen: dict) -> str:
    for p in specimen.get("processing", []):
        if p.get("description"):
            return p["description"]
        t = p.get("procedure", {}).get("text")
        if t:
            return t
    return ""


def _ist(specimen: dict, sct: str) -> bool:
    return any(c.get("code") == sct for c in specimen.get("type", {}).get("coding", []))


def auswerten(fhir: Fhir, kriterien: Kriterien) -> dict:
    """FHIR-Suche: Befunde nach Diagnose und Datum, dazu Objektträger und Bild-Verweise; Feinfilter nach Färbung."""
    params: list[tuple[str, str]] = [("_count", str(fhir.e.seitengroesse))]
    codes = _codes(kriterien)
    if codes:
        params.append(("conclusion", ",".join(f"{ICD}|{c}" for c in codes)))
    if kriterien.von:
        params.append(("date", f"ge{kriterien.von}"))
    if kriterien.bis:
        params.append(("date", f"le{kriterien.bis}"))
    if (kriterien.befundart or "").lower() == "obduktion":
        params.append(("code", f"{LOINC}|{OBDUKTIONSBEFUND}"))
    params += [("_include", "DiagnosticReport:specimen"), ("_include", "DiagnosticReport:media")]
    if kriterien.organe:
        params.append(("_include:iterate", "Specimen:parent"))  # Objektträger → Block → Probe mit dem Organ
    treffer = fhir.suche("DiagnosticReport", params)
    berichte = [x for x in treffer if x["resourceType"] == "DiagnosticReport"]
    specimens = {x["id"]: x for x in treffer if x["resourceType"] == "Specimen"}
    organe = {o.lower() for o in kriterien.organe}

    def stelle(s: dict) -> dict:
        """Organ einer Probe (collection.bodySite), über Block und Probe nach oben gesucht."""
        for _ in range(4):
            st = (s.get("collection") or {}).get("bodySite") or {}
            if st:
                return st
            eltern = s.get("parent") or []
            s = specimens.get(eltern[0]["reference"].split("/")[-1], {}) if eltern else {}
        return {}

    def organ(s: dict) -> set[str]:
        st = stelle(s)
        return {str(st.get("text", "")).lower()} | {str(c.get("code", "")).lower() for c in st.get("coding", [])} if st else set()
    medien = {x["subject"]["reference"].split("/")[-1]: x for x in treffer if x["resourceType"] == "Media"}
    studien_ids = {r["reference"].split("/")[-1] for b in berichte for r in b.get("imagingStudy", [])}
    studien: dict[str, dict] = {}
    endpunkte: dict[str, dict] = {}
    for gruppe in [sorted(studien_ids)[i : i + 100] for i in range(0, len(studien_ids), 100)]:
        for x in fhir.suche("ImagingStudy", [("_id", ",".join(gruppe)), ("_include", "ImagingStudy:endpoint")]):
            (studien if x["resourceType"] == "ImagingStudy" else endpunkte)[x["id"]] = x
    nach_objekttraeger = {}
    for st in studien.values():
        for s in st.get("series", []):
            for sp in s.get("specimen", []):
                ep = endpunkte.get(st.get("endpoint", [{}])[0].get("reference", "/").split("/")[-1], {})
                nach_objekttraeger[sp["reference"].split("/")[-1]] = {"dicomweb": ep.get("address"), "serie": s["uid"], "studie": st,
                                                                      "studie_uid": _studien_uid(st)}
    faerbungen = {f.lower() for f in kriterien.faerbungen}
    objekttraeger = []
    for b in berichte:
        for ref in b.get("specimen", []):
            s = specimens.get(ref["reference"].split("/")[-1])
            if not s or not _ist(s, OBJEKTTRAEGER):
                continue
            f = _faerbung(s)
            if faerbungen and f.lower() not in faerbungen:
                continue
            if organe and not (organ(s) & organe):
                continue
            m = medien.get(s["id"])
            bild = None
            if s["id"] in nach_objekttraeger:
                bild = {"art": "dicomweb", **{k: v for k, v in nach_objekttraeger[s["id"]].items() if k != "studie"}}
            elif m and m["content"]["url"].startswith("wsi:"):
                bild = {"art": "datei", "pfad": m["content"]["url"][4:]}
            objekttraeger.append(
                {
                    "id": s["id"],
                    "kennung": next((i["value"] for i in s.get("identifier", [])), s["id"]),
                    "patient": b["subject"]["reference"].split("/")[-1],
                    "befund": b["id"],
                    "befunddatum": b.get("effectiveDateTime"),
                    "diagnose": next((c["code"] for c in b.get("conclusionCode", [{}])[0].get("coding", [])), None),
                    "faerbung": f,
                    "block": (s.get("parent") or [{}])[0].get("reference", "").split("/")[-1],
                    "bild": bild,
                    "obduktion": _ist_obduktion(b),
                    "organ": stelle(s).get("text") if organe else None,
                }
            )
    # Radiologie zum selben Befund (etwa die postmortale CT eines Obduktionsfalls, RACOON-Archiv): Serien ohne Präparat
    mit_treffer = {o["befund"] for o in objekttraeger}
    radiologie = []
    for b in berichte:
        if b["id"] not in mit_treffer:
            continue
        for ref in b.get("imagingStudy", []):
            st = studien.get(ref["reference"].split("/")[-1])
            if not st:
                continue
            ep = endpunkte.get(st.get("endpoint", [{}])[0].get("reference", "/").split("/")[-1], {})
            for s in st.get("series", []):
                modalitaet = (s.get("modality") or {}).get("code")
                if s.get("specimen") or modalitaet == "SM":
                    continue
                radiologie.append({"id": f"{st['id']}-{s['uid'][-12:]}", "befund": b["id"], "modalitaet": modalitaet,
                                   "patient": b["subject"]["reference"].split("/")[-1],
                                   "bild": {"art": "dicomweb", "dicomweb": ep.get("address"), "serie": s["uid"],
                                            "studie_uid": _studien_uid(st)}})
    return {"objekttraeger": objekttraeger, "radiologie": radiologie, "befunde": len(berichte),
            "patienten": len({o["patient"] for o in objekttraeger})}


def _ist_obduktion(bericht: dict) -> bool:
    return any(c.get("code") == OBDUKTIONSBEFUND for c in bericht.get("code", {}).get("coding", []))


def _studien_uid(st: dict) -> str:
    return next((i["value"].replace("urn:oid:", "") for i in st.get("identifier", []) if i.get("system") == "urn:dicom:uid"), "")


def verteilung(objekttraeger: list[dict], merkmal: str) -> dict[str, int]:
    zaehl: dict[str, int] = {}
    for o in objekttraeger:
        k = str(o.get(merkmal) or "unbekannt")
        zaehl[k] = zaehl.get(k, 0) + 1
    return dict(sorted(zaehl.items(), key=lambda x: -x[1]))


def _jetzt() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _status(group: dict) -> str:
    return next((t["code"] for t in group.get("meta", {}).get("tag", []) if t.get("system") == TAG_SYSTEM), "entwurf")


def _mit_status(group: dict, status: str) -> dict:
    tags = [t for t in group.get("meta", {}).get("tag", []) if t.get("system") != TAG_SYSTEM]
    group.setdefault("meta", {})["tag"] = tags + [{"system": TAG_SYSTEM, "code": status}]
    return group


def _kriterien_von(group: dict) -> Kriterien:
    k = Kriterien()
    for c in group.get("characteristic", []):
        art = c["code"]["text"]
        wert = c.get("valueCodeableConcept", {}).get("text") or c.get("valueString", "")
        if art == "diagnose":
            k.diagnosen.append(wert)
        elif art == "faerbung":
            k.faerbungen.append(wert)
        elif art == "von":
            k.von = wert
        elif art == "bis":
            k.bis = wert
        elif art == "befundart":
            k.befundart = wert
        elif art == "organ":
            k.organe.append(wert)
    return k


def _merkmale(k: Kriterien) -> list[dict]:
    m = [("diagnose", d) for d in k.diagnosen] + [("faerbung", f) for f in k.faerbungen]
    m += [(n, v) for n, v in (("von", k.von), ("bis", k.bis), ("befundart", k.befundart)) if v]
    m += [("organ", o) for o in k.organe]
    return [{"code": {"text": n}, "valueCodeableConcept": {"text": v}, "exclude": False} for n, v in m]


# --- Dienst -------------------------------------------------------------------------------------------------------


def app_erzeugen(e: Einstellungen) -> FastAPI:
    app = FastAPI(
        title="Kohortendienst (schnittweise)",
        version=__version__,
        description="Kohorten aus dem FHIR-Service, eingefroren als Group und List, Fallliste in der Form der Medical Data API v3.",
    )
    fhir = Fhir(e)
    jwks = jwt.PyJWKClient(e.jwks_url, cache_keys=True, lifespan=300)
    transferdienst = None
    if e.transfer:
        from ..dsf import Standort
        from ..pseudonymdienst import Pseudonymdienst
        from .transferdienst import Transferdienst

        t = e.transfer
        transferdienst = Transferdienst(
            e.ablage,
            Path(t["zustand"]),
            Standort(t["ich_org"], t["ich"], t["ich_schluessel"], zertifikat=t.get("zertifikat"), pruefen=t.get("ca", True)),
            Standort(t["ziel_org"], t["ziel"]),
            Path(t["empfaenger_schluessel"]),
            Pseudonymdienst(bytes.fromhex(t["pseudonym_schluessel"]), Path(t["zustand"]) / "pseudonymdienst"),
        )

    def nutzer(request: Request) -> dict:
        kopf = request.headers.get("authorization", "")
        if not kopf.lower().startswith("bearer "):
            raise HTTPException(401, "Anmeldung nötig (Bearer-Token des Knoten-Keycloak)", headers={"WWW-Authenticate": "Bearer"})
        roh = kopf.split(" ", 1)[1]
        try:
            schluessel = jwks.get_signing_key_from_jwt(roh).key
            return jwt.decode(roh, schluessel, algorithms=["RS256"], audience=e.zielgruppe, issuer=e.aussteller)
        except jwt.PyJWTError as fehler:
            raise HTTPException(401, f"Token ungültig: {type(fehler).__name__}", headers={"WWW-Authenticate": "Bearer"})

    def rolle(name: str):
        def pruefen(claims: dict = Depends(nutzer)) -> dict:
            if name not in claims.get("realm_access", {}).get("roles", []):
                raise HTTPException(403, f"Rolle „{name}“ fehlt")
            return claims

        return pruefen

    forschung, freigabe = rolle("forschung"), rolle("transfer-freigabe")

    @app.post("/v1/cohorts", status_code=201)
    def anlegen(neu: KohorteNeu, claims: dict = Depends(forschung)) -> dict:
        group = _mit_status(
            {"resourceType": "Group", "type": "person", "actual": False, "name": neu.name, "characteristic": _merkmale(neu.kriterien)},
            "entwurf",
        )
        (ort,) = fhir.transaktion([{"resource": group, "request": {"method": "POST", "url": "Group"}}])
        return {"id": ort.split("/")[-1], "status": "entwurf", "kriterien": neu.kriterien.model_dump()}

    def _gruppe(kohorte: str) -> dict:
        return fhir.lesen("Group", kohorte)

    @app.get("/v1/cohorts/{kohorte}/preview")
    def vorschau(kohorte: str, claims: dict = Depends(forschung)) -> dict:
        g = _gruppe(kohorte)
        t0 = time.perf_counter()
        erg = auswerten(fhir, _kriterien_von(g))
        mit_bild = sum(1 for o in erg["objekttraeger"] if o["bild"])
        return {
            "patienten": erg["patienten"],
            "befunde": erg["befunde"],
            "objekttraeger": len(erg["objekttraeger"]),
            "mit_bild": mit_bild,
            "faerbung": verteilung(erg["objekttraeger"], "faerbung"),
            "diagnose": verteilung(erg["objekttraeger"], "diagnose"),
            "sekunden": round(time.perf_counter() - t0, 3),
        }

    @app.post("/v1/cohorts/{kohorte}/freeze")
    def einfrieren(kohorte: str, claims: dict = Depends(forschung)) -> dict:
        g = _gruppe(kohorte)
        if g.get("actual"):
            raise HTTPException(409, "schon eingefroren")
        erg = auswerten(fhir, _kriterien_von(g))
        patienten = sorted({o["patient"] for o in erg["objekttraeger"]})
        objekttraeger = sorted(o["id"] for o in erg["objekttraeger"])
        datum = _jetzt()
        eingefroren = _mit_status(
            {
                "resourceType": "Group",
                "type": "person",
                "actual": True,
                "name": f"{g.get('name', '')} (eingefroren {datum[:10]})",
                "characteristic": g.get("characteristic", []),
                "quantity": len(patienten),
                "member": [{"entity": {"reference": f"Patient/{p}"}, "period": {"start": datum}} for p in patienten],
            },
            "eingefroren",
        )
        liste = {
            "resourceType": "List",
            "status": "current",
            "mode": "snapshot",
            "title": f"Objektträger der Kohorte {g.get('name', '')}",
            "date": datum,
            "subject": {"reference": "urn:uuid:kohorte"},
            "entry": [{"item": {"reference": f"Specimen/{s}"}} for s in objekttraeger],
        }
        orte = fhir.transaktion(
            [
                {"fullUrl": "urn:uuid:kohorte", "resource": eingefroren, "request": {"method": "POST", "url": "Group"}},
                {"resource": liste, "request": {"method": "POST", "url": "List"}},
            ]
        )
        pruef = hashlib.sha256("\n".join(objekttraeger).encode()).hexdigest()
        return {
            "kohorte": orte[0].split("/")[-1],
            "liste": orte[1].split("/")[-1],
            "entwurf": kohorte,
            "datum": datum,
            "patienten": len(patienten),
            "objekttraeger": len(objekttraeger),
            "pruefsumme_mitglieder": pruef,
        }

    def _eingefroren(kohorte: str) -> tuple[dict, dict]:
        g = fhir.lesen("Group", kohorte)
        if not g.get("actual"):
            raise HTTPException(409, "Kohorte ist nicht eingefroren")
        listen = fhir.suche("List", [("subject", f"Group/{kohorte}")])
        if not listen:
            raise HTTPException(404, "Liste der Objektträger fehlt")
        return g, listen[0]

    @app.get("/v1/cohorts/{kohorte}")
    def lesen(kohorte: str, claims: dict = Depends(forschung)) -> dict:
        g = fhir.lesen("Group", kohorte)
        antwort = {"id": kohorte, "name": g.get("name"), "status": _status(g), "kriterien": _kriterien_von(g).model_dump()}
        if g.get("actual"):
            _, liste = _eingefroren(kohorte)
            ids = sorted(e["item"]["reference"].split("/")[-1] for e in liste.get("entry", []))
            antwort.update(
                patienten=g.get("quantity"),
                objekttraeger=len(ids),
                eingefroren_am=liste.get("date"),
                pruefsumme_mitglieder=hashlib.sha256("\n".join(ids).encode()).hexdigest(),
            )
        return antwort

    @app.get("/v1/cohorts/{kohorte}/cases")
    def faelle(kohorte: str, claims: dict = Depends(forschung)) -> dict:
        """Fallliste in der Form der Medical Data API v3 (CaseList mit ClinicalSlide)."""
        g, liste = _eingefroren(kohorte)
        ids = {e["item"]["reference"].split("/")[-1] for e in liste.get("entry", [])}
        erg = auswerten(fhir, _kriterien_von(g))
        jetzt = int(time.time())
        nach_fall: dict[str, dict] = {}
        for o in erg["objekttraeger"]:
            if o["id"] not in ids:
                continue  # nur eingefrorene Mitglieder, auch wenn inzwischen neue Fälle dazukamen
            fall = nach_fall.setdefault(
                o["befund"],
                {
                    "id": o["befund"],
                    "description": f"Befund vom {o['befunddatum']}",
                    "indication": o["diagnose"],
                    "procedure": "Histologie",
                    "deleted": False,
                    "creator_id": "fhir-adapter",
                    "creator_type": "SERVICE",
                    "created_at": jetzt,
                    "updated_at": jetzt,
                    "slides": [],
                },
            )
            fall["slides"].append(
                {
                    "id": o["id"],
                    "case_id": o["befund"],
                    "tissue": None,
                    "stain": o["faerbung"],
                    "block": o["block"],
                    "deleted": False,
                    "main_path": (o["bild"] or {}).get("pfad"),
                    "created_at": jetzt,
                    "updated_at": jetzt,
                }
            )
        items = list(nach_fall.values())
        return {"item_count": len(items), "items": items}

    @app.get("/v1/cohorts/{kohorte}/distribution")
    def verteilen(kohorte: str, merkmal: str = "faerbung", claims: dict = Depends(forschung)) -> dict:
        g = fhir.lesen("Group", kohorte)
        erg = auswerten(fhir, _kriterien_von(g))
        if g.get("actual"):
            _, liste = _eingefroren(kohorte)
            ids = {e["item"]["reference"].split("/")[-1] for e in liste.get("entry", [])}
            erg["objekttraeger"] = [o for o in erg["objekttraeger"] if o["id"] in ids]
        return {"merkmal": merkmal, "verteilung": verteilung(erg["objekttraeger"], merkmal)}

    @app.post("/v1/cohorts/{kohorte}/release")
    def freigeben(kohorte: str, claims: dict = Depends(freigabe)) -> dict:
        g, _ = _eingefroren(kohorte)
        if _status(g) == "freigegeben":
            return {"id": kohorte, "status": "freigegeben"}
        g = _mit_status(g, "freigegeben")
        g.setdefault("extension", []).append(
            {"url": f"{TAG_SYSTEM}/freigabe", "valueString": f"{claims.get('preferred_username', 'unbekannt')} {_jetzt()}"}
        )
        fhir.ersetzen(g)
        antwort = {"id": kohorte, "status": "freigegeben", "durch": claims.get("preferred_username"), "am": _jetzt()}
        if transferdienst:
            _, liste = _eingefroren(kohorte)
            ids = {x["item"]["reference"].split("/")[-1] for x in liste.get("entry", [])}
            erg = auswerten(fhir, _kriterien_von(g))
            mitglieder = [o for o in erg["objekttraeger"] if o["id"] in ids]
            befunde = {o["befund"] for o in mitglieder}
            transferdienst.starten(kohorte, mitglieder, [r for r in erg["radiologie"] if r["befund"] in befunde])
            antwort["transfer"] = f"/v1/cohorts/{kohorte}/transfer"
        return antwort

    @app.post("/v1/cohorts/{kohorte}/workbench")
    def an_workbench(kohorte: str, claims: dict = Depends(forschung)) -> dict:
        """Eingefrorene Kohorte als Cases und Slides an die EMPAIA-Workbench geben (einmal je Kohorte)."""
        if not e.empaia:
            raise HTTPException(501, "keine EMPAIA-Plattform eingerichtet (EMPAIA_MDS)")
        import json

        from ..empaia import Bruecke

        zustand = Path((e.transfer or {}).get("zustand", "/zustand")) / f"workbench-{kohorte}.json"
        if zustand.exists():
            return json.loads(zustand.read_text(encoding="utf-8"))
        g, liste = _eingefroren(kohorte)
        ids = {x["item"]["reference"].split("/")[-1] for x in liste.get("entry", [])}
        mitglieder = [o for o in auswerten(fhir, _kriterien_von(g))["objekttraeger"] if o["id"] in ids]
        x = e.empaia
        erg = Bruecke(x["mds"], x["idm"], x["mds_intern"], x["organisation"], x["nutzer"],
                      dicom_quelle=x.get("dicom_quelle", "spiegel")).uebergeben(mitglieder, e.ablage, kohorte)
        erg.update(durch=claims.get("preferred_username"), am=_jetzt(), workbench=x["workbench"])
        zustand.parent.mkdir(parents=True, exist_ok=True)
        zustand.write_text(json.dumps(erg, ensure_ascii=False, indent=1), encoding="utf-8")
        return erg

    @app.get("/v1/cohorts/{kohorte}/transfer")
    def transfer_stand(kohorte: str, claims: dict = Depends(forschung)) -> dict:
        stand = transferdienst.status(kohorte) if transferdienst else None
        if stand is None:
            raise HTTPException(404, "kein Transfer zu dieser Kohorte")
        return stand

    # --- Bild: Ort aus FHIR, Kachel über den Standardleser -------------------------------------------------------

    @lru_cache(maxsize=16)
    def _oeffnen(art: str, ort: str, serie: str):
        if art == "datei":
            import openslide

            pfad = (e.ablage / ort).resolve()
            if e.ablage.resolve() not in pfad.parents:
                raise HTTPException(400, "Pfad außerhalb der Ablage")
            return openslide.OpenSlide(str(pfad))
        from wsidicom import WsiDicom

        from ..dicomweb import klient

        studie = _studie_zu_serie(serie)
        return WsiDicom.open_web(klient(ort, token=fhir.token), studie, serie)  # Token gilt für FHIR und Bildarchiv

    def _studie_zu_serie(serie: str) -> str:
        for st in fhir.suche("ImagingStudy", [("series", serie)]):
            return st["identifier"][0]["value"].replace("urn:oid:", "")
        raise HTTPException(404, "Serie unbekannt")

    def _bild_von(objekttraeger: str) -> dict:
        """Ort des Bildes aus FHIR: Media (Datei) oder über den Befund dessen ImagingStudy (DICOMweb)."""
        medien = fhir.suche("Media", [("subject", f"Specimen/{objekttraeger}")])
        if medien and medien[0]["content"]["url"].startswith("wsi:"):
            return {"art": "datei", "ort": medien[0]["content"]["url"][4:], "serie": ""}
        for bericht in fhir.suche("DiagnosticReport", [("specimen", f"Specimen/{objekttraeger}")]):
            ids = [r["reference"].split("/")[-1] for r in bericht.get("imagingStudy", [])]
            if not ids:
                continue
            treffer = fhir.suche("ImagingStudy", [("_id", ",".join(ids)), ("_include", "ImagingStudy:endpoint")])
            endpunkte = {x["id"]: x for x in treffer if x["resourceType"] == "Endpoint"}
            for st in (x for x in treffer if x["resourceType"] == "ImagingStudy"):
                for serie in st.get("series", []):
                    if any(sp["reference"].endswith(f"Specimen/{objekttraeger}") for sp in serie.get("specimen", [])):
                        ep = endpunkte[st["endpoint"][0]["reference"].split("/")[-1]]
                        return {"art": "dicomweb", "ort": ep["address"], "serie": serie["uid"]}
        raise HTTPException(404, "kein Bild zu diesem Objektträger")

    @app.get("/v1/slides/{objekttraeger}/info")
    def bild_info(objekttraeger: str, claims: dict = Depends(forschung)) -> dict:
        b = _bild_von(objekttraeger)
        t0 = time.perf_counter()
        bild = _oeffnen(b["art"], b["ort"], b["serie"])
        if b["art"] == "datei":
            ebenen = [list(x) for x in bild.level_dimensions]
        else:
            ebenen = [[lvl.size.width, lvl.size.height] for lvl in bild.levels]
        return {"art": b["art"], "ebenen": ebenen, "sekunden_oeffnen": round(time.perf_counter() - t0, 3)}

    @app.get("/v1/slides/{objekttraeger}/region")
    def bild_region(objekttraeger: str, x: int = 0, y: int = 0, ebene: int = 0, breite: int = 256, hoehe: int = 256, claims: dict = Depends(forschung)) -> Response:
        b = _bild_von(objekttraeger)
        bild = _oeffnen(b["art"], b["ort"], b["serie"])
        breite, hoehe = min(breite, 2048), min(hoehe, 2048)
        if b["art"] == "datei":
            region = bild.read_region((x, y), ebene, (breite, hoehe)).convert("RGB")
        else:
            region = bild.read_region((x, y), ebene, (breite, hoehe)).convert("RGB")
        puffer = io.BytesIO()
        region.save(puffer, format="JPEG", quality=85)
        return Response(puffer.getvalue(), media_type="image/jpeg")

    def _jpeg(bild) -> Response:
        puffer = io.BytesIO()
        bild.convert("RGB").save(puffer, format="JPEG", quality=85)
        return Response(puffer.getvalue(), media_type="image/jpeg")

    @app.get("/v1/config")
    def konfiguration() -> dict:
        """Öffentliche Angaben für die Anmeldung in der Oberfläche (OpenID Connect, Autorisierungscode mit PKCE)."""
        return {
            "aussteller": e.aussteller,
            "client": os.environ.get("KC_OBERFLAECHE_CLIENT", "workbench"),
            "workbench": (e.empaia or {}).get("workbench") or None,  # Adresse der EMPAIA-Workbench, wenn eingerichtet
        }

    @app.get("/v1/me")
    def ich(claims: dict = Depends(nutzer)) -> dict:
        return {"name": claims.get("preferred_username"), "rollen": claims.get("realm_access", {}).get("roles", [])}

    @app.get("/v1/slides/{objekttraeger}/thumbnail")
    def vorschaubild(objekttraeger: str, groesse: int = 480, claims: dict = Depends(forschung)) -> Response:
        b = _bild_von(objekttraeger)
        bild = _oeffnen(b["art"], b["ort"], b["serie"])
        if b["art"] == "datei":
            return _jpeg(bild.get_thumbnail((groesse, groesse)))
        return _jpeg(bild.read_thumbnail((groesse, groesse)))

    @app.get("/v1/slides/{objekttraeger}/label")
    def label(objekttraeger: str, claims: dict = Depends(forschung)) -> Response:
        """Label am Standort A (Original). Genau dieses Bild darf den Standort nicht verlassen."""
        b = _bild_von(objekttraeger)
        bild = _oeffnen(b["art"], b["ort"], b["serie"])
        if b["art"] == "datei":
            for name in ("label", "macro"):
                if name in bild.associated_images:
                    return _jpeg(bild.associated_images[name])
        else:
            try:
                return _jpeg(bild.read_label())
            except Exception:
                pass
        raise HTTPException(404, "kein Label")

    ziel_b = Path(os.environ.get("ZIEL_B", "/ziel-b"))

    @app.get("/v1/ziel/{pseudonym}")
    def zielansicht(pseudonym: str, claims: dict = Depends(forschung)) -> dict:
        """Blick in die Zielablage von Standort B (nur in dieser Simulation vom Kohortendienst aus lesbar)."""
        ordner = (ziel_b / pseudonym).resolve()
        if ziel_b.resolve() not in ordner.parents or not ordner.is_dir():
            raise HTTPException(404, "Präparat nicht in der Zielablage")
        dateien = sorted(str(x.relative_to(ordner)) for x in ordner.rglob("*") if x.is_file())
        haupt = next((ordner / d for d in dateien if d.lower().endswith((".svs", ".ndpi", ".mrxs", ".tiff", ".bif"))), None)
        erg = {"pseudonym": pseudonym, "dateien": len(dateien), "beispiele": dateien[:6]}
        if haupt:
            import openslide

            with openslide.OpenSlide(str(haupt)) as o:
                erg.update(begleitbilder=sorted(o.associated_images), hersteller=o.properties.get("openslide.vendor"),
                           ebene0=list(o.level_dimensions[0]))
        return erg

    @app.get("/v1/ziel/{pseudonym}/thumbnail")
    def zielbild(pseudonym: str, groesse: int = 480, claims: dict = Depends(forschung)) -> Response:
        ordner = (ziel_b / pseudonym).resolve()
        if ziel_b.resolve() not in ordner.parents:
            raise HTTPException(404)
        haupt = next((x for x in sorted(ordner.rglob("*")) if x.suffix.lower() in (".svs", ".ndpi", ".mrxs", ".tiff", ".bif")), None)
        if not haupt:
            raise HTTPException(404, "kein Herstellerformat (DICOM liegt im Zielarchiv)")
        import openslide

        with openslide.OpenSlide(str(haupt)) as o:
            return _jpeg(o.get_thumbnail((groesse, groesse)))

    @app.get("/gesund")
    def gesund() -> dict:
        return {"status": "ok"}

    @app.get("/", response_class=HTMLResponse)
    def start() -> str:
        oberflaeche = Path(__file__).with_name("oberflaeche.html")
        return oberflaeche.read_text(encoding="utf-8") if oberflaeche.exists() else "<h1>Kohortendienst</h1><p>API: /docs</p>"

    schriften = {"AlbertSans-wght.ttf": "font/ttf"}  # mitgeliefert (SIL OFL 1.1, schrift/OFL.txt); nichts aus dem Netz

    @app.get("/schrift/{name}")
    def schrift(name: str) -> Response:
        if name not in schriften:
            raise HTTPException(404, "unbekannt")
        daten = (Path(__file__).with_name("schrift") / name).read_bytes()
        return Response(daten, media_type=schriften[name], headers={"Cache-Control": "public, max-age=86400"})

    return app


def aus_umgebung() -> FastAPI:
    """Start mit Selbsttest der Standortwerte (Schema, ohne Netz): ein Fehler hält den Start an und nennt das Feld."""
    from ..selbsttest import schema

    fehler = schema()
    if fehler:
        raise SystemExit("Standortdatei: " + "; ".join(f"{f['feld']} {f['meldung']}" for f in fehler))
    return app_erzeugen(Einstellungen.aus_umgebung())
