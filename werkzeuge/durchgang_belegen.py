"""Einen Durchgang der Vorführung Ende zu Ende belegen, aus den Zustandsdateien beider Standorte.

Kette: eingefrorene Kohorte → Übergabe an die EMPAIA-Workbench (Cases und Slides) → Lauf einer KI-App der Plattform auf
einem Präparat daraus → Freigabe und Transfer in Teilen über die DSF-Server → Gegenprobe 2 und Zielablage am Standort B.

    python werkzeuge/durchgang_belegen.py --arbeit arbeit --app arbeit/rundgang-app.json \\
        --ergebnis nachweis/<Datum>/durchgang.json

Nimmt die neueste Übergabe (`standort-a/zustand/workbench-<Kohorte>.json`) und den Transfer, dessen Quelldateien genau
die Präparate dieser Übergabe sind; liest nur. Schreibt keine Schlüssel und keine Kapsel ab.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


def _zeit(t: float | None) -> str | None:
    return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds") if t else None


def _iso(s: str) -> float:
    return datetime.strptime(s.replace("Z", "+0000").replace("+00:00", "+0000"), "%Y-%m-%dT%H:%M:%S%z").timestamp()


def _rel(pfad: str) -> str:
    """Pfad unterhalb der Bildablage, gleich ob EMPAIA (/data/…) oder der Kohortendienst (/wsi/…) ihn nennt."""
    teile = pfad.strip("/").split("/")
    return "/".join(teile[1:])


def _gehoert(quelle: str, praeparat: str) -> bool:
    stamm = praeparat.rsplit(".", 1)[0] if "." in praeparat.rsplit("/", 1)[-1] else praeparat
    return quelle == praeparat or quelle.startswith(praeparat + "/") or quelle.startswith(stamm + "/")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arbeit", type=Path, required=True)
    ap.add_argument("--app", type=Path, required=True, help="Ergebnis von betrieb/empaia/app_lauf.py --uebergabe")
    ap.add_argument("--ergebnis", type=Path, required=True)
    a = ap.parse_args()
    za, zb = a.arbeit / "standort-a" / "zustand", a.arbeit / "standort-b" / "zustand"
    uebergaben = sorted(za.glob("workbench-*.json"), key=lambda p: p.stat().st_mtime)
    if not uebergaben:
        raise SystemExit("keine Übergabe an die Workbench gefunden")
    u = json.loads(uebergaben[-1].read_text(encoding="utf-8"))
    pfade = {_rel(s["main_path"]) for f in u["faelle"] for s in f["slides"] if s.get("main_path")}
    app = json.loads(a.app.read_text(encoding="utf-8"))
    slides = {s["slide"] for f in u["faelle"] for s in f["slides"]}

    gefunden = None
    for p in sorted(za.glob("sender-*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        if p.stat().st_size > 5_000_000:
            continue  # Zustände der Messläufe mit Großdateien: nicht Teil der Vorführung
        s = json.loads(p.read_text(encoding="utf-8"))
        quellen = {_rel(x["quelle"]) for x in s.get("lokal", [])}
        # DICOM-Serien liegen als Ordner in der Übergabe und als Dateien im Transfer, MIRAX hat einen Datenordner daneben
        if quellen and all(any(_gehoert(q, pf) for pf in pfade) for q in quellen) \
                and all(any(_gehoert(q, pf) for q in quellen) for pf in pfade):
            gefunden = s
            break
    if gefunden is None:
        raise SystemExit("kein Transfer mit genau den Präparaten der Übergabe")
    s = gefunden
    e = json.loads((zb / f"empfaenger-{s['transfer']}.json").read_text(encoding="utf-8"))
    praep = (e.get("ergebnis") or {}).get("praeparate") or {}
    dateien = (e.get("ergebnis") or {}).get("dateien") or {}
    urls = {t["url"].split("/fhir/")[0] for t in s["teile"] if t.get("url")}

    t_ueb, t_app = _iso(u["am"]), _iso(app["datum"])
    erg = {
        "datum": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "commit": os.environ.get("SCHNITTWEISE_COMMIT"),
        "bezeichnung": "ein Durchgang der Vorführung (Rundgang): Kohorte, Workbench mit KI-App, Transfer über die DSF-Server, "
                       "Zielablage; Fälle synthetisch, Testbilder CC0, Pseudonymdienst und zweiter Standort auf demselben Rechner simuliert",
        "kohorte": u["kohorte"],
        "workbench": {"am": u["am"], "cases": u["cases"], "slides": u["slides"], "sekunden": u["sekunden"]},
        "app": {k: app.get(k) for k in ("datum", "app", "status", "eingaben", "ausgaben", "sekunden_run_bis_completed", "ausgaben_geprueft")}
        | {"slide_aus_der_uebergabe": app.get("slide") in slides},
        "transfer": {
            "start": _zeit(s.get("start")), "ende": _zeit(s.get("ende")),
            "sekunden": round((s.get("ende") or 0) - (s.get("start") or 0), 1),
            "status": s.get("status"), "zaehler": s.get("zaehler"),
            "praeparate": len(pfade), "dateien": len(s.get("lokal", [])),
            "dsf_server_des_senders": sorted(urls),
        },
        "ziel": {
            "teile_empfangen": (e.get("zaehler") or {}).get("teile"),
            "doppelt_gemeldet": (e.get("zaehler") or {}).get("doppelt"),
            "dateien_liste_stimmt": sum(1 for d in dateien.values() if d.get("liste_stimmt")),
            "dateien": len(dateien),
            "gegenprobe2_bestanden": sum(1 for p in praep.values() if (p.get("gegenprobe") or {}).get("bestanden")),
            "freigegeben": sum(1 for p in praep.values() if p.get("status") == "freigegeben"),
            "praeparate": len(praep),
            "dicom_instanzen_im_archiv": sum(((p.get("ablage") or {}).get("dicomweb") or {}).get("instanzen", 0) for p in praep.values()),
        },
        "reihenfolge": t_ueb <= t_app <= (s.get("start") or 0) <= (s.get("ende") or 0),
    }
    a.ergebnis.parent.mkdir(parents=True, exist_ok=True)
    a.ergebnis.write_text(json.dumps(erg, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(erg, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
