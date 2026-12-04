"""Regressionsprüfung je Format ohne Transfer: Plan aus WSI-Anon, Gegenprobe 1, Ausgabe schreiben, Gegenprobe 2,
Bildbereiche gegen das Original (OpenSlide). Für Formate, die in den Transfer-Messläufen nicht vorkommen.

    python werkzeuge/pruefen_formate.py /daten/quellen-zusatz/Ventana-1.bif /daten/quellen-zusatz/Philips-1.tiff \\
        --arbeit /arbeit/formate --ergebnis /nachweis/<Datum>/formate.json
"""

from __future__ import annotations

import argparse
import io
import json
import os
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from schnittweise import __version__, gegenprobe  # noqa: E402
from schnittweise.formate.wsianon import WsiAnonPlaner  # noqa: E402
from schnittweise.plan import PlanSicht  # noqa: E402
from schnittweise.pseudonymdienst import Pseudonymdienst  # noqa: E402


def bildbereiche(original: Path, ausgabe: Path, n: int = 12) -> dict:
    import openslide

    gleich = 0
    with openslide.OpenSlide(str(original)) as a, openslide.OpenSlide(str(ausgabe)) as b:
        breite, hoehe = a.level_dimensions[0]
        zufall = random.Random(2026)
        for _ in range(n):
            x, y = zufall.randrange(0, max(1, breite - 256)), zufall.randrange(0, max(1, hoehe - 256))
            gleich += a.read_region((x, y), 0, (256, 256)).tobytes() == b.read_region((x, y), 0, (256, 256)).tobytes()
        return {"geprueft": n, "bitgleich": gleich, "abmessungen_gleich": a.level_dimensions == b.level_dimensions}


def pruefen(pfad: Path, arbeit: Path, dienst: Pseudonymdienst) -> dict:
    t0 = time.perf_counter()
    geplant, psn = WsiAnonPlaner().planen(pfad, dienst, klar=pfad.stem)
    spuren = gegenprobe.spuren_tiff(pfad)
    vorab = [gegenprobe.vorab_tiff(g.quelle, g.plan, spuren) for g in geplant]
    ziel = arbeit / psn["objekttraeger"]
    ziel.mkdir(parents=True, exist_ok=True)
    for g in geplant:
        sicht = PlanSicht(g.quelle, g.plan)
        with open(ziel / g.plan.datei, "wb") as f:
            while stueck := sicht.read(8 * 1024 * 1024):
                f.write(stueck)
        sicht.close()
    haupt = ziel / geplant[0].plan.datei
    nachher = gegenprobe.ziel_tiff(haupt)
    return {
        "datei": pfad.name, "groesse_bytes": pfad.stat().st_size, "format": geplant[0].plan.format,
        "pseudonym": psn["objekttraeger"], "spuren_gesucht": len(spuren),
        "plan_ersetzungen": sum(len(g.plan.ersetzungen) for g in geplant),
        "gelesen_beim_planen_bytes": sum(g.plan.gelesen_bytes for g in geplant),
        "gegenprobe1": {"bestanden": all(v["bestanden"] for v in vorab), "befunde": [b for v in vorab for b in v["befunde"]]},
        "gegenprobe2": {k: nachher.get(k) for k in ("bestanden", "befunde", "lesbar")},
        "bildbereiche": bildbereiche(pfad, haupt),
        "sekunden": round(time.perf_counter() - t0, 2),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dateien", nargs="+", type=Path)
    ap.add_argument("--arbeit", type=Path, required=True)
    ap.add_argument("--ergebnis", type=Path, required=True)
    a = ap.parse_args()
    dienst = Pseudonymdienst(os.urandom(32), a.arbeit / "dienst")
    erg = {"datum": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "commit": os.environ.get("SCHNITTWEISE_COMMIT", "unbekannt"),
           "version": __version__, "bezeichnung": "Plan aus WSI-Anon 3.10.0, Gegenprobe 1 und 2, Bildbereiche; offene Testdateien (OpenSlide, CC0)",
           "dateien": [pruefen(p, a.arbeit, dienst) for p in a.dateien]}
    a.ergebnis.parent.mkdir(parents=True, exist_ok=True)
    a.ergebnis.write_text(json.dumps(erg, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(erg, ensure_ascii=False, indent=1))
    return 0 if all(d["gegenprobe1"]["bestanden"] and d["gegenprobe2"]["bestanden"] for d in erg["dateien"]) else 1


if __name__ == "__main__":
    sys.exit(main())
