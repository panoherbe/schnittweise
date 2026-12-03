"""Brücke zur EMPAIA-Plattform: die Fälle einer eingefrorenen Kohorte als Cases und Slides in den Clinical Data Service.

Ohne Änderung an EMPAIA: Der Kohortendienst legt Cases und Slides über die privaten Endpunkte des Medical Data Service
an (`private/v3/cases`, `private/v3/slides` mit dem Ort der WSI im nur lesbar eingebundenen Datenverzeichnis der
Plattform) und trägt die lokalen Kennungen im ID-Mapper ein (`v1/cases`, `v1/slides`), genau wie der Datenimport der
Plattform. Danach zeigt die Workbench die Fälle; KI-Apps laufen über die App API v3 unverändert darauf, und die Bilder
liefert der Clinical Data Service über seine eigenen Datei-Plug-ins.

Abbildung: Befund (`DiagnosticReport`) → Case (Indikation aus der Diagnose, Eingriff „Resektat“);
Objektträger (`Specimen`) → Slide (Gewebe aus der Diagnosegruppe, Färbung, Block, Ort der Datei). Im ID-Mapper stehen
nur Pseudonyme: Case = Kennung des Befunds, Slide = Kennung des Objektträgers; keine Stammdaten.
"""

from __future__ import annotations

import time
from pathlib import Path

import httpx

# EMPAIA-Tags (src/empaia_definitions/tags/tags.csv der Plattform 3.9.5) je ICD-10-Gruppe bzw. Färbung
GEWEBE = {"C50": "BREAST", "C61": "PROSTATE", "C34": "LUNG_AND_LOWER_RESPIRATORY_TRACT", "C18": "COLON", "C43": "SKIN"}
INDIKATION = {"C50": "ICCR_CARCINOMA_OF_BREAST", "C61": "PROSTATE_CANCER", "C34": "LUNG_CANCER_AND_OTHER", "C18": "COLON_ADENOCARCINOMA"}
FAERBUNG = {"he": "H_AND_E", "ki-67": "KI67", "her2": "HER2"}


def _gruppe(icd: str | None) -> str:
    return (icd or "")[:3].upper()


def dateipfad(bild: dict | None, ablage: Path) -> str | None:
    """Ort der WSI relativ zum Datenverzeichnis (Herstellerdatei oder Ordner einer DICOM-Serie)."""
    if not bild:
        return None
    if bild.get("art") == "datei":
        return bild["pfad"]
    if bild.get("art") == "dicomweb":
        for kennung in (bild.get("serie"), bild.get("studie")):
            if kennung and (ablage / "dicom" / kennung).is_dir():
                return f"dicom/{kennung}"
    return None


class Bruecke:
    def __init__(self, mds: str, idm: str, mds_intern: str, organisation: str, nutzer: str, datenverzeichnis: str = "/data") -> None:
        self.mds, self.idm, self.mds_intern = mds.rstrip("/"), idm.rstrip("/"), mds_intern.rstrip("/")
        self.organisation, self.nutzer, self.daten = organisation, nutzer, datenverzeichnis.rstrip("/")
        self.http = httpx.Client(timeout=120, headers={"organization-id": organisation})

    def _post(self, url: str, daten: dict) -> dict:
        r = self.http.post(url, json=daten)
        if r.status_code >= 400:
            raise RuntimeError(f"{url}: {r.status_code} {r.text[:400]}")
        return r.json()

    def uebergeben(self, objekttraeger: list[dict], ablage: Path, kohorte: str) -> dict:
        """Je Befund ein Case, je Objektträger mit Bild ein Slide; Rückgabe: angelegte Kennungen und Dauer."""
        t0 = time.perf_counter()
        nach_befund: dict[str, list[dict]] = {}
        for o in objekttraeger:
            if dateipfad(o.get("bild"), ablage):
                nach_befund.setdefault(o["befund"], []).append(o)
        faelle = []
        for befund, liste in sorted(nach_befund.items()):
            erst = liste[0]
            case = self._post(f"{self.mds}/private/v3/cases", {
                "creator_id": self.nutzer,
                "creator_type": "USER",
                "description": f"Kohorte {kohorte}: Befund {befund} vom {erst.get('befunddatum') or '?'} (FHIR)",
                "indication": INDIKATION.get(_gruppe(erst.get("diagnose"))),
                "procedure": "RESECTION",
            })
            self._post(f"{self.idm}/v1/cases", {"mds_url": self.mds_intern, "empaia_id": case["id"], "local_id": befund[-49:]})
            slides = []
            for o in liste:
                pfad = f"{self.daten}/{dateipfad(o.get('bild'), ablage)}"
                slide = self._post(f"{self.mds}/private/v3/slides", {
                    "case_id": case["id"],
                    "tissue": GEWEBE.get(_gruppe(o.get("diagnose"))),
                    "stain": FAERBUNG.get((o.get("faerbung") or "").lower()),
                    "block": (o.get("block") or "")[-49:] or None,
                    "main_path": pfad,
                })
                self._post(f"{self.idm}/v1/slides", {"mds_url": self.mds_intern, "empaia_id": slide["id"], "local_id": o["kennung"][-49:]})
                # der Medical Data Service gibt main_path nicht zurück: die Übergabe nennt den angelegten Pfad selbst
                slides.append({"objekttraeger": o["id"], "slide": slide["id"], "main_path": pfad})
            faelle.append({"befund": befund, "case": case["id"], "slides": slides})
        return {
            "kohorte": kohorte,
            "faelle": faelle,
            "cases": len(faelle),
            "slides": sum(len(f["slides"]) for f in faelle),
            "ohne_bild": len(objekttraeger) - sum(len(v) for v in nach_befund.values()),
            "sekunden": round(time.perf_counter() - t0, 3),
        }
