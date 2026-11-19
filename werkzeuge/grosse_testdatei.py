"""Erzeugt eine große, synthetische WSI im Aperio-Aufbau (BigTIFF) für Messläufe. Simuliert, keine echten Daten.

Ebene 0 hat so viele unkomprimierte RGB-Kacheln (256 × 256), dass die Datei die gewünschte Größe erreicht; dazu eine
Vorschau, eine zweite Ebene, ein Label- und ein Übersichtsbild mit erfundenen Kennungen (Dateiname, Datum, Benutzer,
Gerät, Barcode). Die Kacheln stammen aus einem kleinen Vorrat zufälliger Muster; welche Kachel wo liegt, folgt aus dem
Startwert, so lassen sich Stichproben später bitgenau vergleichen.

Aufruf: python werkzeuge/grosse_testdatei.py --gb 10 --ziel daten/gross-10gb.svs
"""

from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path

import numpy as np
import tifffile

KACHEL = 256
VORRAT = 64


def kacheln(zeilen: int, spalten: int, vorrat: np.ndarray, startwert: int):
    rng = np.random.default_rng(startwert)
    for _ in range(zeilen):
        auswahl = rng.integers(0, len(vorrat), spalten)
        for i in auswahl:
            yield vorrat[i]


def erzeugen(ziel: Path, gb: float, startwert: int = 2026) -> dict:
    rng = np.random.default_rng(startwert)
    vorrat = rng.integers(0, 255, (VORRAT, KACHEL, KACHEL, 3), dtype=np.uint8)
    je_kachel = KACHEL * KACHEL * 3
    anzahl = math.ceil(gb * 1e9 / je_kachel)
    seite = math.ceil(math.sqrt(anzahl))  # quadratische Ebene 0
    breite = seite * KACHEL
    kopf = "Aperio Image Library v12.0.15"
    beschreibung = (
        f"{kopf}\r\n{breite}x{breite} [0,0 {breite}x{breite}] ({KACHEL}x{KACHEL}) RAW|AppMag = 40|MPP = 0.25"
        f"|Filename = SIM-2026-{gb:04.0f}GB-B2-HE|Date = 11/18/26|Time = 08:30:00|User = sim-benutzer-0042"
        f"|ScanScope ID = SIM-SCANNER-7|Barcode = SIM2026{gb:04.0f}GBB2|Left = 12.5|Top = 18.0"
    )
    klein = vorrat[0][::4, ::4]
    vorschau = np.tile(klein, (4, 4, 1))
    label = rng.integers(0, 255, (300, 600, 3), dtype=np.uint8)
    uebersicht = rng.integers(0, 255, (600, 1600, 3), dtype=np.uint8)
    anfang = time.time()
    g = dict(photometric="rgb", metadata=None, software=False)
    with tifffile.TiffWriter(ziel, bigtiff=True) as tw:
        tw.write(
            kacheln(seite, seite, vorrat, startwert),
            shape=(breite, breite, 3),
            dtype=np.uint8,
            tile=(KACHEL, KACHEL),
            description=beschreibung,
            datetime="2026:11:18 08:30:00",
            **g,
        )
        tw.write(vorschau, description=f"{kopf}\r\n{breite}x{breite} -> 256x256 - ", **g)
        zweite = max(1, seite // 4)
        tw.write(
            kacheln(zweite, zweite, vorrat, startwert + 1),
            shape=(zweite * KACHEL, zweite * KACHEL, 3),
            dtype=np.uint8,
            tile=(KACHEL, KACHEL),
            description=f"{kopf}\r\n{breite}x{breite} -> {zweite * KACHEL}x{zweite * KACHEL}",
            **g,
        )
        tw.write(label, description=f"{kopf}\nlabel 600x300", subfiletype=1, **g)
        tw.write(uebersicht, description=f"{kopf}\nmacro 1600x600", subfiletype=9, **g)
    info = {
        "datei": ziel.name,
        "simuliert": True,
        "groesse_bytes": ziel.stat().st_size,
        "ebene0": [breite, breite],
        "kacheln_ebene0": seite * seite,
        "startwert": startwert,
        "sekunden_erzeugen": round(time.time() - anfang, 1),
    }
    ziel.with_suffix(".json").write_text(json.dumps(info, indent=1))
    return info


def kachel_soll(info: dict, zeile: int, spalte: int) -> np.ndarray:
    """Erwarteter Inhalt einer Kachel der Ebene 0 (für den bitgenauen Vergleich in der Zielablage)."""
    rng = np.random.default_rng(info["startwert"])
    vorrat = rng.integers(0, 255, (VORRAT, KACHEL, KACHEL, 3), dtype=np.uint8)
    seite = int(math.isqrt(info["kacheln_ebene0"]))
    auswahl = np.random.default_rng(info["startwert"])
    for z in range(zeile + 1):
        reihe = auswahl.integers(0, VORRAT, seite)
        if z == zeile:
            return vorrat[reihe[spalte]]
    raise IndexError


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--gb", type=float, required=True)
    ap.add_argument("--ziel", type=Path, required=True)
    ap.add_argument("--startwert", type=int, default=2026)
    a = ap.parse_args()
    a.ziel.parent.mkdir(parents=True, exist_ok=True)
    print(json.dumps(erzeugen(a.ziel, a.gb, a.startwert), indent=1))
