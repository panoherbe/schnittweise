"""Synthetische Pathologie-Fälle als FHIR R4, angelehnt an das MII-Kerndatensatz-Modul Pathologie-Befund 2026.0.2.

Alles ist erfunden (Startwert fest, keine echten Personen). Aufbau je Fall wie im Modul: Probe → Block (FFPE, Kassette)
→ Schnitt (Objektträger, Färbung in `processing.procedure`), Befund (`DiagnosticReport` mit ICD-10-GM-Diagnose,
`specimen`, `media`, `imagingStudy`), Auftrag (`ServiceRequest`). Je Objektträger ein Bild-Verweis: `Media` mit dem
Ablageort (Herstellerformat) oder `ImagingStudy` mit DICOMweb-Endpunkt (DICOM WSI). Synthetische Objektträger ohne
Bilddatei tragen einen `urn:`-Verweis; nur die Demo-Fälle zeigen auf echte offene Testdateien.

Die Profile werden nicht gesetzt, weil die Ressourcen nicht gegen sie validiert sind. Die Wahrheitsdatei hält je
Objektträger Diagnose, Färbung und Befunddatum fest; daran prüft die Messung die Treffer der Kohortensuche.

    python werkzeuge/fhir_testdaten.py --patienten 10000 --aus arbeit/fhir   # erzeugen
    python werkzeuge/fhir_testdaten.py --laden arbeit/fhir --fhir http://fhir:8080/fhir --token-url … # laden
"""

from __future__ import annotations

import argparse
import json
import os
import random
import time
import uuid
from datetime import date, timedelta
from pathlib import Path

import httpx

SCT = "http://snomed.info/sct"
ICD = "http://fhir.de/CodeSystem/bfarm/icd-10-gm"
LOINC = "http://loinc.org"
KENNUNG_PATIENT = "https://github.com/panoherbe/schnittweise/sid/patient"
KENNUNG_PROBE = "https://github.com/panoherbe/schnittweise/sid/probe"
KENNUNG_SEKTION = "https://github.com/panoherbe/schnittweise/sid/sektionsnummer"
DCM = "http://dicom.nema.org/resources/ontology/DCM"
OBDUKTIONSBEFUND = ("18743-5", "Obduktionsbefund")  # LOINC „Autopsy report“

# Obduktionen (NATON): Todesursache als ICD-10-GM, Organe der Proben (SNOMED Körperstelle), synthetisch
TODESURSACHEN = [
    ("U07.1", "COVID-19, Virus nachgewiesen", 20),
    ("I21.9", "Akuter Myokardinfarkt, nicht näher bezeichnet", 30),
    ("J18.9", "Pneumonie, nicht näher bezeichnet", 20),
    ("I26.9", "Lungenembolie ohne Angabe eines akuten Cor pulmonale", 15),
    ("C34.1", "Bösartige Neubildung der Lunge, Oberlappen", 15),
]
ORGANE = [("Lunge", "39607008"), ("Herz", "80891009"), ("Leber", "10200004"), ("Niere", "64033007"), ("Gehirn", "12738006")]

# (ICD-10-GM, Text, Organ, SNOMED Körperstelle, Gewicht)
DIAGNOSEN = [
    ("C50.4", "Bösartige Neubildung der Brustdrüse, oberer äußerer Quadrant", "Mamma", "76752008", 14),
    ("C50.8", "Bösartige Neubildung der Brustdrüse, mehrere Teilbereiche", "Mamma", "76752008", 6),
    ("D24", "Gutartige Neubildung der Brustdrüse", "Mamma", "76752008", 6),
    ("C61", "Bösartige Neubildung der Prostata", "Prostata", "41216001", 14),
    ("N40", "Prostatahyperplasie", "Prostata", "41216001", 8),
    ("C34.1", "Bösartige Neubildung der Lunge, Oberlappen", "Lunge", "39607008", 10),
    ("C18.7", "Bösartige Neubildung des Kolons, Colon sigmoideum", "Kolon", "71854001", 10),
    ("K50.9", "Crohn-Krankheit, nicht näher bezeichnet", "Darm", "113276009", 6),
    ("C43.5", "Bösartiges Melanom des Rumpfes", "Haut", "39937001", 8),
    ("C16.0", "Bösartige Neubildung des Magens, Kardia", "Magen", "69695003", 6),
]
# (Kurzname, SNOMED Verfahren, Text, Gewicht)
FAERBUNGEN = [
    ("HE", "104210008", "Hämatoxylin-Eosin-Färbung", 70),
    ("Ki-67", "13269000", "Immunhistochemie Ki-67", 8),
    ("HER2", "13269000", "Immunhistochemie HER2", 8),
    ("ER", "13269000", "Immunhistochemie Östrogenrezeptor", 7),
    ("PD-L1", "13269000", "Immunhistochemie PD-L1", 7),
]
ZEITRAUM = (date(2022, 1, 1), date(2026, 10, 31))  # synthetische Befunde
DEMO_TAG = date(2026, 11, 16)  # Demo-Fälle liegen nach dem Zeitraum und sind so gezielt auswählbar


def _ref(u: str) -> dict:
    return {"reference": u}


def _code(system: str, code: str, text: str) -> dict:
    return {"coding": [{"system": system, "code": code, "display": text}], "text": text}


class Erzeuger:
    def __init__(self, startwert: int) -> None:
        self.rng = random.Random(startwert)
        self.zaehler = 0

    def uid(self) -> str:
        self.zaehler += 1
        return str(uuid.UUID(int=self.rng.getrandbits(128)))

    def wahl(self, liste):
        return self.rng.choices(liste, weights=[x[-1] for x in liste])[0]

    def fall(self, patient_nr: int, demo: dict | None = None) -> tuple[list[dict], list[dict]]:
        """Ressourcen eines Patienten mit einem oder zwei Fällen; dazu die Wahrheit je Objektträger."""
        res: list[dict] = []
        wahr: list[dict] = []
        p_url = f"urn:uuid:{self.uid()}"
        geschlecht = self.rng.choice(["female", "male"])
        res.append(
            {
                "fullUrl": p_url,
                "resource": {
                    "resourceType": "Patient",
                    "identifier": [{"system": KENNUNG_PATIENT, "value": f"SIM-P-{patient_nr:07d}"}],
                    "gender": geschlecht,
                    "birthDate": str(1935 + self.rng.randrange(60)),
                },
            }
        )
        faelle = [demo] if demo else [None] * (1 if self.rng.random() < 0.8 else 2)
        for fn, d in enumerate(faelle):
            if d:
                diag = next(x for x in DIAGNOSEN if x[0] == d["diagnose"])
                tag = date.fromisoformat(d["datum"]) if d.get("datum") else DEMO_TAG
            else:
                diag = self.wahl(DIAGNOSEN)
                tag = ZEITRAUM[0] + timedelta(days=self.rng.randrange((ZEITRAUM[1] - ZEITRAUM[0]).days + 1))
            sr_url, probe_url, bericht_url = (f"urn:uuid:{self.uid()}" for _ in range(3))
            res.append(
                {
                    "fullUrl": sr_url,
                    "resource": {
                        "resourceType": "ServiceRequest",
                        "status": "completed",
                        "intent": "order",
                        "code": {"text": "Histologische Untersuchung"},
                        "subject": _ref(p_url),
                        "authoredOn": str(tag - timedelta(days=2)),
                    },
                }
            )
            res.append(
                {
                    "fullUrl": probe_url,
                    "resource": {
                        "resourceType": "Specimen",
                        "identifier": [{"system": KENNUNG_PROBE, "value": f"SIM-E-{patient_nr:07d}-{fn}"}],
                        "type": _code(SCT, "119376003", "Gewebeprobe"),
                        "subject": _ref(p_url),
                        "request": [_ref(sr_url)],
                        "collection": {
                            "collectedDateTime": str(tag - timedelta(days=2)),
                            "bodySite": _code(SCT, diag[3], diag[2]),
                        },
                    },
                }
            )
            objekttraeger_urls, medien_urls, studien_urls = [], [], []
            bloecke = 1 if d else 1 + self.rng.randrange(3)
            for b in range(bloecke):
                block_url = f"urn:uuid:{self.uid()}"
                res.append(
                    {
                        "fullUrl": block_url,
                        "resource": {
                            "resourceType": "Specimen",
                            "type": _code(SCT, "1201985008", "Gewebeblock"),
                            "subject": _ref(p_url),
                            "parent": [_ref(probe_url)],
                            "processing": [{"procedure": _code(SCT, "787376009", "Formalinfixierung, Paraffineinbettung")}],
                            "container": [{"type": _code(SCT, "434464009", "Gewebekassette")}],
                        },
                    }
                )
                schnitte = 1 if d else 1 + self.rng.randrange(3)
                for s in range(schnitte):
                    f = next(x for x in FAERBUNGEN if x[0] == d["faerbung"]) if d else self.wahl(FAERBUNGEN)
                    ot_url = f"urn:uuid:{self.uid()}"
                    objekttraeger_urls.append(ot_url)
                    kennung = f"SIM-S-{patient_nr:07d}-{fn}-{b}-{s}"
                    res.append(
                        {
                            "fullUrl": ot_url,
                            "resource": {
                                "resourceType": "Specimen",
                                "identifier": [{"system": KENNUNG_PROBE, "value": kennung}],
                                "type": _code(SCT, "430856003", "Gewebeschnitt"),
                                "subject": _ref(p_url),
                                "parent": [_ref(block_url)],
                                "processing": [{"procedure": _code(SCT, f[1], f[2]), "description": f[0]}],
                                "container": [{"type": _code(SCT, "433466003", "Objektträger")}],
                            },
                        }
                    )
                    ort = (d or {}).get("ort")
                    if d and d.get("dicom"):
                        st_url, ep_url = f"urn:uuid:{self.uid()}", f"urn:uuid:{self.uid()}"
                        res.append(
                            {
                                "fullUrl": ep_url,
                                "resource": {
                                    "resourceType": "Endpoint",
                                    "status": "active",
                                    "connectionType": {"system": "http://terminology.hl7.org/CodeSystem/endpoint-connection-type", "code": "dicom-wado-rs"},
                                    "payloadType": [{"text": "DICOM WSI"}],
                                    "address": d["dicomweb"],
                                },
                            }
                        )
                        res.append(
                            {
                                "fullUrl": st_url,
                                "resource": {
                                    "resourceType": "ImagingStudy",
                                    "status": "available",
                                    "subject": _ref(p_url),
                                    "modality": [{"system": "http://dicom.nema.org/resources/ontology/DCM", "code": "SM"}],
                                    "identifier": [{"system": "urn:dicom:uid", "value": f"urn:oid:{d['studie']}"}],
                                    "endpoint": [_ref(ep_url)],
                                    "series": [{"uid": d["serie"], "modality": {"system": "http://dicom.nema.org/resources/ontology/DCM", "code": "SM"}, "specimen": [_ref(ot_url)]}],
                                },
                            }
                        )
                        studien_urls.append(st_url)
                    else:
                        m_url = f"urn:uuid:{self.uid()}"
                        res.append(
                            {
                                "fullUrl": m_url,
                                "resource": {
                                    "resourceType": "Media",
                                    "status": "completed",
                                    "subject": _ref(ot_url),
                                    "content": {
                                        "contentType": "image/x-wsi",
                                        "url": f"wsi:{ort}" if ort else f"urn:schnittweise:synthetisch:{kennung}",
                                    },
                                },
                            }
                        )
                        medien_urls.append(m_url)
                    wahr.append(
                        {
                            "objekttraeger": kennung,
                            "patient": f"SIM-P-{patient_nr:07d}",
                            "diagnose": diag[0],
                            "faerbung": f[0],
                            "befund": str(tag),
                            "bild": bool(ort or (d or {}).get("dicom")),
                        }
                    )
            res.append(
                {
                    "fullUrl": bericht_url,
                    "resource": {
                        "resourceType": "DiagnosticReport",
                        "status": "final",
                        "category": [_code(LOINC, "11526-1", "Pathologie")],
                        "code": _code(LOINC, "60568-3", "Pathologiebefund"),
                        "subject": _ref(p_url),
                        "basedOn": [_ref(sr_url)],
                        "effectiveDateTime": str(tag),
                        "specimen": [_ref(u) for u in objekttraeger_urls],
                        "media": [{"link": _ref(u)} for u in medien_urls],
                        "imagingStudy": [_ref(u) for u in studien_urls],
                        "conclusionCode": [_code(ICD, diag[0], diag[1])],
                    },
                }
            )
        return res, wahr


def _obduktion(e: Erzeuger, nr: int, d: dict | None) -> tuple[list[dict], list[dict]]:
    """Ein Obduktionsfall (NATON): verstorben, Sektionsnummer, Todesursache, Proben je Organ, Befund LOINC 18743-5.

    Demo-Fall: ein Gewebeschnitt als DICOM WSI und die postmortale CT (PMCT) im Bildarchiv des Standorts, beide mit
    derselben Patientenkennung in den DICOM-Köpfen (Record Linkage nach der Pseudonymisierung)."""
    res, wahr = [], []
    kennung = (d or {}).get("patient_kennung") or f"SIM-P-{nr:07d}"
    sektion = (d or {}).get("sektionsnummer") or f"SN-SIM-{nr:07d}"
    p_url, sr_url, bericht_url = (f"urn:uuid:{e.uid()}" for _ in range(3))
    if d:
        ursache = next(x for x in TODESURSACHEN if x[0] == d["todesursache"])
        tag = date.fromisoformat(d.get("datum", str(DEMO_TAG)))
        organe = [next(o for o in ORGANE if o[0] == d["organ"])]
    else:
        ursache = e.wahl(TODESURSACHEN)
        tag = ZEITRAUM[0] + timedelta(days=e.rng.randrange((ZEITRAUM[1] - ZEITRAUM[0]).days + 1))
        organe = e.rng.sample(ORGANE, 2 + e.rng.randrange(2))
    res.append({"fullUrl": p_url, "resource": {
        "resourceType": "Patient", "identifier": [{"system": KENNUNG_PATIENT, "value": kennung}],
        "gender": e.rng.choice(["female", "male"]), "birthDate": str(1935 + e.rng.randrange(60)),
        "deceasedDateTime": str(tag - timedelta(days=3))}})
    res.append({"fullUrl": sr_url, "resource": {
        "resourceType": "ServiceRequest", "status": "completed", "intent": "order",
        "identifier": [{"system": KENNUNG_SEKTION, "value": sektion}],
        "code": _code(SCT, "29240004", "Obduktion"), "subject": _ref(p_url), "authoredOn": str(tag - timedelta(days=2))}})
    objekttraeger_urls, studien_urls, medien_urls = [], [], []
    for oi, (organ, organ_sct) in enumerate(organe):
        probe_url, block_url = f"urn:uuid:{e.uid()}", f"urn:uuid:{e.uid()}"
        res.append({"fullUrl": probe_url, "resource": {
            "resourceType": "Specimen", "identifier": [{"system": KENNUNG_PROBE, "value": f"{sektion}-{oi}"}],
            "type": _code(SCT, "119376003", "Gewebeprobe"), "subject": _ref(p_url), "request": [_ref(sr_url)],
            "collection": {"collectedDateTime": str(tag - timedelta(days=2)), "bodySite": _code(SCT, organ_sct, organ),
                           "method": _code(SCT, "29240004", "Obduktion")}}})
        res.append({"fullUrl": block_url, "resource": {
            "resourceType": "Specimen", "type": _code(SCT, "1201985008", "Gewebeblock"), "subject": _ref(p_url),
            "parent": [_ref(probe_url)],
            "processing": [{"procedure": _code(SCT, "787376009", "Formalinfixierung, Paraffineinbettung")}],
            "container": [{"type": _code(SCT, "434464009", "Gewebekassette")}]}})
        f = next(x for x in FAERBUNGEN if x[0] == (d or {}).get("faerbung", "HE")) if d else e.wahl(FAERBUNGEN[:1] * 3 + FAERBUNGEN[1:2])
        ot_url = f"urn:uuid:{e.uid()}"
        objekttraeger_urls.append(ot_url)
        ot_kennung = f"{sektion}-{oi}-0"
        res.append({"fullUrl": ot_url, "resource": {
            "resourceType": "Specimen", "identifier": [{"system": KENNUNG_PROBE, "value": ot_kennung}],
            "type": _code(SCT, "430856003", "Gewebeschnitt"), "subject": _ref(p_url), "parent": [_ref(block_url)],
            "processing": [{"procedure": _code(SCT, f[1], f[2]), "description": f[0]}],
            "container": [{"type": _code(SCT, "433466003", "Objektträger")}]}})
        if d and d.get("dicom"):
            for art, studie, serie, specimen in (("SM", d["studie"], d["serie"], ot_url), ("CT", d["ct_studie"], d["ct_serie"], None)):
                if art == "CT" and oi > 0:
                    continue
                st_url, ep_url = f"urn:uuid:{e.uid()}", f"urn:uuid:{e.uid()}"
                res.append({"fullUrl": ep_url, "resource": {
                    "resourceType": "Endpoint", "status": "active",
                    "connectionType": {"system": "http://terminology.hl7.org/CodeSystem/endpoint-connection-type", "code": "dicom-wado-rs"},
                    "payloadType": [{"text": "DICOM WSI" if art == "SM" else "DICOM CT"}], "address": d["dicomweb"]}})
                reihe = {"uid": serie, "modality": {"system": DCM, "code": art}}
                if specimen:
                    reihe["specimen"] = [_ref(specimen)]
                res.append({"fullUrl": st_url, "resource": {
                    "resourceType": "ImagingStudy", "status": "available", "subject": _ref(p_url),
                    "modality": [{"system": DCM, "code": art}],
                    "identifier": [{"system": "urn:dicom:uid", "value": f"urn:oid:{studie}"}],
                    "endpoint": [_ref(ep_url)], "series": [reihe]}})
                studien_urls.append(st_url)
        wahr.append({"objekttraeger": ot_kennung, "patient": kennung, "diagnose": ursache[0], "faerbung": f[0],
                     "befund": str(tag), "bild": bool(d and d.get("dicom")), "obduktion": True, "organ": organ})
        if d and d.get("svs_ort") and oi == 0:  # zweiter Schnitt desselben Blocks als Herstellerformat
            ot2_url, m_url, ot2_kennung = f"urn:uuid:{e.uid()}", f"urn:uuid:{e.uid()}", f"{sektion}-{oi}-1"
            objekttraeger_urls.append(ot2_url)
            res.append({"fullUrl": ot2_url, "resource": {
                "resourceType": "Specimen", "identifier": [{"system": KENNUNG_PROBE, "value": ot2_kennung}],
                "type": _code(SCT, "430856003", "Gewebeschnitt"), "subject": _ref(p_url), "parent": [_ref(block_url)],
                "processing": [{"procedure": _code(SCT, f[1], f[2]), "description": f[0]}],
                "container": [{"type": _code(SCT, "433466003", "Objektträger")}]}})
            res.append({"fullUrl": m_url, "resource": {"resourceType": "Media", "status": "completed", "subject": _ref(ot2_url),
                                                        "content": {"contentType": "image/x-wsi", "url": f"wsi:{d['svs_ort']}"}}})
            medien_urls.append(m_url)
            wahr.append({"objekttraeger": ot2_kennung, "patient": kennung, "diagnose": ursache[0], "faerbung": f[0],
                         "befund": str(tag), "bild": True, "obduktion": True, "organ": organ})
    res.append({"fullUrl": bericht_url, "resource": {
        "resourceType": "DiagnosticReport", "status": "final",
        "identifier": [{"system": KENNUNG_SEKTION, "value": sektion}],
        "category": [_code(LOINC, "11526-1", "Pathologie")], "code": _code(LOINC, *OBDUKTIONSBEFUND),
        "subject": _ref(p_url), "basedOn": [_ref(sr_url)], "effectiveDateTime": str(tag),
        "specimen": [_ref(u) for u in objekttraeger_urls], "imagingStudy": [_ref(u) for u in studien_urls],
        "media": [{"link": _ref(u)} for u in medien_urls],
        "conclusionCode": [_code(ICD, ursache[0], f"Todesursache: {ursache[1]}")]}})
    return res, wahr


def erzeugen(patienten: int, aus: Path, demo: list[dict], startwert: int = 2026, je_buendel: int = 25,
             obduktionen: int = 0) -> dict:
    aus.mkdir(parents=True, exist_ok=True)
    e = Erzeuger(startwert)
    alle_wahr: list[dict] = []
    buendel, eintraege, n = 0, [], 0
    erster_demo = 900000 + (startwert % 1000) * 100  # eigene Nummern je Startwert, keine Überschneidung
    faelle = [(i + 1, None) for i in range(patienten)] + [(erster_demo + i, d) for i, d in enumerate(demo)]
    # Obduktionen (NATON) mit eigenem Zufallsstrom und eigenen Nummern: die übrigen Fälle bleiben bitgleich
    e_obd = Erzeuger(startwert + 1)
    faelle += [(800000 + i + 1, {"_obduktion": True}) for i in range(obduktionen)]
    for nr, d in faelle:
        if d and (d.get("_obduktion") or d.get("obduktion")):
            res, wahr = _obduktion(e_obd, nr, None if d.get("_obduktion") else d)
        else:
            res, wahr = e.fall(nr, d)
        alle_wahr += wahr
        for r in res:
            r["request"] = {"method": "POST", "url": r["resource"]["resourceType"]}
        eintraege += res
        n += 1
        if n % je_buendel == 0 or (nr, d) == faelle[-1]:
            (aus / f"buendel-{buendel:05d}.json").write_text(json.dumps({"resourceType": "Bundle", "type": "transaction", "entry": eintraege}))
            buendel, eintraege = buendel + 1, []
    (aus / "wahrheit.json").write_text(json.dumps(alle_wahr))
    info = {"patienten": patienten, "demo": len(demo), "obduktionen": obduktionen, "buendel": buendel,
            "objekttraeger": len(alle_wahr), "startwert": startwert}
    (aus / "info.json").write_text(json.dumps(info, indent=1))
    return info


def token(url: str, client: str, geheimnis: str) -> str:
    r = httpx.post(url, data={"grant_type": "client_credentials", "client_id": client, "client_secret": geheimnis}, timeout=30)
    r.raise_for_status()
    return r.json()["access_token"]


def laden(ordner: Path, fhir: str, token_url: str, client: str, geheimnis: str) -> dict:
    anfang = time.time()
    tok, tok_zeit = token(token_url, client, geheimnis), time.time()
    ressourcen = 0
    with httpx.Client(timeout=300) as http:
        for datei in sorted(ordner.glob("buendel-*.json")):
            if time.time() - tok_zeit > 200:
                tok, tok_zeit = token(token_url, client, geheimnis), time.time()
            inhalt = datei.read_bytes()
            r = http.post(fhir, content=inhalt, headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/fhir+json"})
            r.raise_for_status()
            ressourcen += len(json.loads(inhalt)["entry"])
    return {"ressourcen": ressourcen, "sekunden": round(time.time() - anfang, 1)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--patienten", type=int, default=2000)
    ap.add_argument("--aus", type=Path)
    ap.add_argument("--demo", type=Path, help="JSON-Liste der Demo-Fälle (diagnose, faerbung, ort oder dicom/serie/studie/dicomweb)")
    ap.add_argument("--obduktionen", type=int, default=0, help="synthetische Obduktionsfälle (NATON) zusätzlich")
    ap.add_argument("--laden", type=Path)
    ap.add_argument("--fhir")
    ap.add_argument("--token-url")
    ap.add_argument("--client", default="kohortendienst")
    a = ap.parse_args()
    if a.aus:
        demo = json.loads(a.demo.read_text()) if a.demo else []
        print(json.dumps(erzeugen(a.patienten, a.aus, demo, obduktionen=a.obduktionen), indent=1))
    if a.laden:
        print(json.dumps(laden(a.laden, a.fhir, a.token_url, a.client, os.environ["KOHORTENDIENST_GEHEIMNIS"]), indent=1))
