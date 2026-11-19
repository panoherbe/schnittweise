"""Richtet die Demo an Standort A ein: Bilddateien in der Ablage, DICOM ins Archiv, Fälle in den FHIR-Server.

    python werkzeuge/demo_einrichten.py --quellen /daten/quellen --wsi /daten/wsi --fhir-daten /arbeit/fhir \
        --patienten 2000 --orthanc http://dicomweb-a:8042 --fhir http://fhir:8080/fhir \
        --token-url http://keycloak:8080/realms/knoten-a/protocol/openid-connect/token

1. Ablage: Herstellerformate als harte Verweise (Original bleibt, wie es ist), MIRAX und DICOM ausgepackt; DICOM liegt
   zusätzlich als Spiegel `dicom/<SeriesInstanceUID>/` vor (Quelle des Transfers).
2. DICOM-Instanzen ins Archiv von Standort A (Orthanc, REST), damit sie per DICOMweb lesbar sind.
3. FHIR: synthetische Fälle und sechs Demo-Fälle (je ein offenes Testbild, Befunddatum nach dem synthetischen
   Zeitraum, so gezielt als Kohorte wählbar); erzeugen, laden, Wahrheitsdatei.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import httpx
import pydicom

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fhir_testdaten  # noqa: E402

DATEIEN = [("CMU-1-Small-Region.svs", "aperio"), ("CMU-1.svs", "aperio"), ("Hamamatsu-2.ndpi", "hamamatsu")]
ARCHIVE = [("CMU-1-Saved-1_16.zip", "mirax"), ("Leica-4.zip", "dicom"), ("Hamamatsu-2.zip", "dicom")]


def _verweis(quelle: Path, ziel: Path) -> None:
    ziel.parent.mkdir(parents=True, exist_ok=True)
    if not ziel.exists():
        try:
            os.link(quelle, ziel)
        except OSError:
            shutil.copy2(quelle, ziel)


def ablage(quellen: Path, wsi: Path) -> list[dict]:
    demo = []
    for name, ordner in DATEIEN:
        _verweis(quellen / name, wsi / ordner / name)
        demo.append({"diagnose": "C50.4", "faerbung": "HE", "ort": f"{ordner}/{name}"})
    for name, art in ARCHIVE:
        with tempfile.TemporaryDirectory(dir=wsi) as tmp, zipfile.ZipFile(quellen / name) as z:
            z.extractall(tmp)
            if art == "mirax":
                m = next(Path(tmp).rglob("*.mrxs"))
                ziel = wsi / "mirax" / m.name
                if not ziel.exists():
                    ziel.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(m.with_suffix("")), wsi / "mirax" / m.stem)
                    shutil.move(str(m), ziel)
                demo.append({"diagnose": "C50.4", "faerbung": "HE", "ort": f"mirax/{m.name}"})
                continue
            serien: dict[str, str] = {}
            for dcm in Path(tmp).rglob("*"):
                if not dcm.is_file() or dcm.name.upper() == "DICOMDIR":
                    continue
                try:
                    ds = pydicom.dcmread(dcm, stop_before_pixels=True)
                except Exception:
                    continue
                serien[str(ds.SeriesInstanceUID)] = str(ds.StudyInstanceUID)
                ziel = wsi / "dicom" / str(ds.SeriesInstanceUID) / f"{ds.SOPInstanceUID}.dcm"
                ziel.parent.mkdir(parents=True, exist_ok=True)
                if not ziel.exists():
                    shutil.move(str(dcm), ziel)
            for serie, studie in serien.items():
                demo.append({"diagnose": "C50.4", "faerbung": "HE", "dicom": True, "serie": serie, "studie": studie})
    return demo


def archiv(wsi: Path, orthanc: str) -> int:
    n = 0
    with httpx.Client(timeout=300) as http:
        for dcm in sorted((wsi / "dicom").rglob("*.dcm")):
            r = http.post(f"{orthanc}/instances", content=dcm.read_bytes(), headers={"Content-Type": "application/dicom"})
            r.raise_for_status()
            n += 1
    return n


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--quellen", type=Path, required=True)
    ap.add_argument("--wsi", type=Path, required=True)
    ap.add_argument("--fhir-daten", type=Path, required=True)
    ap.add_argument("--patienten", type=int, default=2000)
    ap.add_argument("--orthanc", default="http://dicomweb-a:8042")
    ap.add_argument("--fhir", default="http://fhir:8080/fhir")
    ap.add_argument("--token-url", default="http://keycloak:8080/realms/knoten-a/protocol/openid-connect/token")
    ap.add_argument("--ergebnis", type=Path, help="Zusammenfassung zusätzlich als JSON hierhin (für das Messprotokoll)")
    a = ap.parse_args()
    a.wsi.mkdir(parents=True, exist_ok=True)
    demo = ablage(a.quellen, a.wsi)
    for d in demo:
        if d.get("dicom"):
            d["dicomweb"] = f"{a.orthanc}/dicom-web"
    instanzen = archiv(a.wsi, a.orthanc)
    if a.fhir_daten.exists():
        shutil.rmtree(a.fhir_daten)
    info = fhir_testdaten.erzeugen(a.patienten, a.fhir_daten, demo)
    geladen = fhir_testdaten.laden(a.fhir_daten, a.fhir, a.token_url, "kohortendienst", os.environ["KOHORTENDIENST_GEHEIMNIS"])
    zusammenfassung = {"datum": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                       "commit": os.environ.get("SCHNITTWEISE_COMMIT", "unbekannt"), "demo_faelle": len(demo),
                       "dicom_instanzen_im_archiv": instanzen, "fhir": info, "geladen": geladen}
    if a.ergebnis:
        a.ergebnis.parent.mkdir(parents=True, exist_ok=True)
        a.ergebnis.write_text(json.dumps(zusammenfassung, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(zusammenfassung, indent=1))
