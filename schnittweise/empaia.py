"""Brücke zur EMPAIA-Plattform: die Fälle einer eingefrorenen Kohorte als Cases und Slides in den Clinical Data Service.

Ohne Änderung an EMPAIA: Der Kohortendienst legt Cases und Slides über die privaten Endpunkte des Medical Data Service
an (`private/v3/cases`, `private/v3/slides` mit dem Ort der WSI im nur lesbar eingebundenen Datenverzeichnis der
Plattform) und trägt die lokalen Kennungen im ID-Mapper ein (`v1/cases`, `v1/slides`), genau wie der Datenimport der
Plattform. Danach zeigt die Workbench die Fälle; KI-Apps laufen über die App API v3 unverändert darauf, und die Bilder
liefert der Clinical Data Service über seine eigenen Datei-Plug-ins.

DICOM WSI: entweder der Ordner der Serie im Datenverzeichnis („spiegel“) oder, ohne Kopie, eine Verweisdatei
`dicomweb/<Serie>.dcmweb` (DICOMweb-Basis, Study und Series UID aus FHIR); diese liest das Plug-in
`betrieb/empaia/cds_plugin_dicomweb` direkt aus dem Bildarchiv des Knotens („dicomweb“).

Abbildung: Befund (`DiagnosticReport`) → Case (Indikation aus der Diagnose, Eingriff „Resektat“, bei Obduktionen leer:
die Plattform kennt keinen Eingriff „Obduktion“);
Objektträger (`Specimen`) → Slide (Gewebe aus der Diagnosegruppe, Färbung, Block, Ort der Datei). Im ID-Mapper stehen
nur Pseudonyme: Case = Kennung des Befunds, Slide = Kennung des Objektträgers; keine Stammdaten.
"""

from __future__ import annotations

import time
from pathlib import Path

import httpx

# EMPAIA-Tags (src/empaia_definitions/tags/tags.csv der Plattform 3.9.5) je ICD-10-Gruppe bzw. Färbung
GEWEBE = {"C50": "BREAST", "C61": "PROSTATE", "C34": "LUNG_AND_LOWER_RESPIRATORY_TRACT", "C18": "COLON", "C43": "SKIN"}
GEWEBE_ORGAN = {"lunge": "LUNG_AND_LOWER_RESPIRATORY_TRACT", "herz": None, "leber": "LIVER"}  # Obduktion: nach Organ
INDIKATION = {"C50": "ICCR_CARCINOMA_OF_BREAST", "C61": "PROSTATE_CANCER", "C34": "LUNG_CANCER_AND_OTHER", "C18": "COLON_ADENOCARCINOMA"}
FAERBUNG = {"he": "H_AND_E", "ki-67": "KI67", "her2": "HER2"}


def _gruppe(icd: str | None) -> str:
    return (icd or "")[:3].upper()


def verweis_schreiben(bild: dict, ablage: Path) -> str:
    """Verweisdatei für die DICOMweb-Quelle der Plattform: nur Adresse und Kennungen, keine Bilddaten."""
    import json

    ordner = ablage / "dicomweb"
    ordner.mkdir(parents=True, exist_ok=True)
    name = f"{bild['serie']}.dcmweb"
    inhalt = {"basis": bild["dicomweb"].rstrip("/"), "studie": bild["studie_uid"], "serie": bild["serie"]}
    tmp = ordner / f".{name}.tmp"
    tmp.write_text(json.dumps(inhalt, indent=1) + "\n", encoding="utf-8")
    tmp.replace(ordner / name)
    return f"dicomweb/{name}"


def dateipfad(bild: dict | None, ablage: Path, dicom_quelle: str = "spiegel") -> str | None:
    """Ort der WSI relativ zum Datenverzeichnis (Herstellerdatei, Ordner einer DICOM-Serie oder Verweisdatei)."""
    if not bild:
        return None
    if bild.get("art") == "datei":
        return bild["pfad"]
    if bild.get("art") == "dicomweb" and dicom_quelle == "dicomweb" and bild.get("dicomweb") and bild.get("studie_uid"):
        return verweis_schreiben(bild, ablage)
    if bild.get("art") == "dicomweb":
        for kennung in (bild.get("serie"), bild.get("studie")):
            if kennung and (ablage / "dicom" / kennung).is_dir():
                return f"dicom/{kennung}"
    return None


class Bruecke:
    def __init__(self, mds: str, idm: str, mds_intern: str, organisation: str, nutzer: str, datenverzeichnis: str = "/data",
                 dicom_quelle: str = "spiegel") -> None:
        self.mds, self.idm, self.mds_intern = mds.rstrip("/"), idm.rstrip("/"), mds_intern.rstrip("/")
        self.dicom_quelle = dicom_quelle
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
        pfade: dict[str, str] = {}
        for o in objekttraeger:
            pfad = dateipfad(o.get("bild"), ablage, self.dicom_quelle)
            if pfad:
                pfade[o["id"]] = pfad
                nach_befund.setdefault(o["befund"], []).append(o)
        faelle = []
        for befund, liste in sorted(nach_befund.items()):
            erst = liste[0]
            case = self._post(f"{self.mds}/private/v3/cases", {
                "creator_id": self.nutzer,
                "creator_type": "USER",
                "description": f"Kohorte {kohorte}: Befund {befund} vom {erst.get('befunddatum') or '?'} (FHIR)",
                "indication": INDIKATION.get(_gruppe(erst.get("diagnose"))),
                "procedure": None if erst.get("obduktion") else "RESECTION",
            })
            self._post(f"{self.idm}/v1/cases", {"mds_url": self.mds_intern, "empaia_id": case["id"], "local_id": befund[-49:]})
            slides = []
            for o in liste:
                pfad = f"{self.daten}/{pfade[o['id']]}"
                gewebe = GEWEBE_ORGAN.get((o.get("organ") or "").lower()) if o.get("obduktion") else GEWEBE.get(_gruppe(o.get("diagnose")))
                slide = self._post(f"{self.mds}/private/v3/slides", {
                    "case_id": case["id"],
                    "tissue": gewebe,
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
