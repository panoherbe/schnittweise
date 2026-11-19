"""Bereitet Eingangsordner aus den geladenen Testdaten vor: SVS/NDPI als harte Verweise, ZIP-Archive ausgepackt.

    python werkzeuge/eingang_vorbereiten.py <quellen> <eingang> <datei> [<datei> …]

DICOM-Archive werden je Serie (SeriesInstanceUID) in einen Ordner gelegt, MIRAX-Archive als `<name>.mrxs` mit dem
Datenordner `<name>/` daneben. Die Originale bleiben, wie sie sind.
"""

from __future__ import annotations

import os
import shutil
import sys
import zipfile
from pathlib import Path

import pydicom


def vorbereiten(quellen: Path, eingang: Path, namen: list[str]) -> None:
    eingang.mkdir(parents=True, exist_ok=True)
    for name in namen:
        quelle = quellen / name
        if quelle.suffix.lower() != ".zip":
            ziel = eingang / quelle.name
            if not ziel.exists():
                os.link(quelle, ziel)
            continue
        roh = eingang / f".roh-{quelle.stem}"
        if roh.exists():
            shutil.rmtree(roh)
        with zipfile.ZipFile(quelle) as z:
            z.extractall(roh)
        mrxs = sorted(roh.rglob("*.mrxs"))
        if mrxs:
            m = mrxs[0]
            shutil.move(str(m), eingang / m.name)
            shutil.move(str(m.with_suffix("")), eingang / m.stem)
        else:
            for dcm in roh.rglob("*"):
                if not dcm.is_file() or dcm.name.upper() == "DICOMDIR":
                    continue
                try:
                    serie = pydicom.dcmread(dcm, stop_before_pixels=True).SeriesInstanceUID
                except Exception:
                    continue
                ordner = eingang / f"{quelle.stem}-{str(serie)[-8:]}"
                ordner.mkdir(exist_ok=True)
                shutil.move(str(dcm), ordner / (dcm.stem + ".dcm"))
        shutil.rmtree(roh)


if __name__ == "__main__":
    vorbereiten(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:])
