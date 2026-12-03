"""Messlauf FHIR-Kohorte → EMPAIA-Workbench: die Fälle einer eingefrorenen Kohorte erscheinen in der echten Plattform.

    python werkzeuge/messen_empaia.py --ergebnis nachweis/<datum>/empaia.json

Läuft im Container von schnittweise mit Zugang zu beiden Netzen (Stapel „schnittweise“ und „empaia_default“). Schritte:
1. Anmelden als forschung.test (Keycloak des Knotens), Kohorte der Demo-Fälle anlegen, Vorschau, einfrieren;
2. „An die Workbench geben“ (Kohortendienst → private API des Medical Data Service und ID-Mapper von EMPAIA);
3. über die Workbench-Schnittstelle von EMPAIA (Workbench Service v3, wie der Workbench-Client): jeden Fall mit
   Slides lesen, je Slide Bildinfo und eine Kachel; Abmessungen gegen das, was der Kohortendienst mit OpenSlide bzw.
   wsidicom aus derselben Datei liest;
4. ein zweiter Aufruf legt nichts doppelt an.
Die Fälle sind synthetisch, die Bilder offene Testdateien (OpenSlide, CC0). Den App-Lauf misst betrieb/empaia/app_lauf.py.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from schnittweise import __version__  # noqa: E402

KC = "http://keycloak:8080/realms/knoten-a/protocol/openid-connect/token"
KOHORTEN = "http://kohorten:8090"
WBS = "http://workbench-service:8000"
KRITERIEN = {"diagnosen": ["C50"], "faerbungen": ["HE"], "von": "2026-11-16", "bis": "2026-11-16"}  # die Demo-Fälle


def token(name: str, passwort: str) -> str:
    r = httpx.post(KC, data={"grant_type": "password", "client_id": "workbench", "username": name, "password": passwort, "scope": "openid"}, timeout=30)
    r.raise_for_status()
    return r.json()["access_token"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ergebnis", type=Path, required=True)
    ap.add_argument("--nutzer", default="pathologist", help="Nutzerkennung der Workbench (EMPAIA, lokale Bereitstellung)")
    a = ap.parse_args()
    h = {"Authorization": f"Bearer {token('forschung.test', os.environ['PASSWORT_FORSCHUNG'])}"}
    k = httpx.Client(base_url=KOHORTEN, headers=h, timeout=300)
    wbs = httpx.Client(base_url=WBS, headers={"user-id": a.nutzer}, timeout=120)

    kohorte = k.post("/v1/cohorts", json={"name": "Demo-Fälle für die Workbench", "kriterien": KRITERIEN}).json()
    vorschau = k.get(f"/v1/cohorts/{kohorte['id']}/preview").json()
    eis = k.post(f"/v1/cohorts/{kohorte['id']}/freeze").json()
    t0 = time.perf_counter()
    r = k.post(f"/v1/cohorts/{eis['kohorte']}/workbench")
    r.raise_for_status()
    uebergabe = r.json()
    dauer = time.perf_counter() - t0
    zweiter = k.post(f"/v1/cohorts/{eis['kohorte']}/workbench").json()

    faelle, kacheln = [], []
    for f in uebergabe["faelle"]:
        c = wbs.get(f"/v3/cases/{f['case']}")
        c.raise_for_status()
        fall = c.json()
        sl = wbs.get(f"/v3/cases/{f['case']}/slides")
        sl.raise_for_status()
        in_wbs = {s["id"]: s for s in sl.json().get("items", [])}
        for s in f["slides"]:
            t = time.perf_counter()
            info = wbs.get(f"/v3/slides/{s['slide']}/info")
            t_info = time.perf_counter() - t
            info.raise_for_status()
            i = info.json()
            t = time.perf_counter()
            kachel = wbs.get(f"/v3/slides/{s['slide']}/tile/level/0/tile/0/0", params={"image_format": "jpeg"})
            t_kachel = time.perf_counter() - t
            eigen = k.get(f"/v1/slides/{s['objekttraeger']}/info").json()
            breite, hoehe = i.get("extent", {}).get("x"), i.get("extent", {}).get("y")
            gleich = bool(eigen.get("ebenen")) and [breite, hoehe] == list(eigen["ebenen"][0])
            kacheln.append(t_kachel)
            faelle.append({
                "case": f["case"], "slide": s["slide"], "objekttraeger": s["objekttraeger"],
                "in_workbench": s["slide"] in in_wbs,
                "gewebe": in_wbs.get(s["slide"], {}).get("tissue"), "faerbung": in_wbs.get(s["slide"], {}).get("stain"),
                "indikation": fall.get("indication"),
                "empaia_abmessungen": [breite, hoehe], "empaia_ebenen": len(i.get("levels", [])),
                "schnittweise_ebene0": (eigen.get("ebenen") or [None])[0], "schnittweise_leser": eigen.get("art"),
                "abmessungen_gleich": gleich,
                "info_s": round(t_info, 3), "kachel_s": round(t_kachel, 3), "kachel_status": kachel.status_code,
                "kachel_bytes": len(kachel.content),
            })
    erg = {
        "datum": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "rechner": {"system": platform.platform(), "prozessoren": os.cpu_count(), "python": platform.python_version()},
        "version": __version__,
        "commit": os.environ.get("SCHNITTWEISE_COMMIT", "unbekannt"),
        "empaia": os.environ.get("EMPAIA_VERSION", "3.9.5"),
        "kohorte": {"kriterien": KRITERIEN, "vorschau": {x: vorschau.get(x) for x in ("patienten", "objekttraeger")},
                    "eingefroren": {x: eis.get(x) for x in ("kohorte", "patienten", "objekttraeger")}},
        "uebergabe": {x: uebergabe.get(x) for x in ("cases", "slides", "ohne_bild", "sekunden")},
        "uebergabe_gesamt_s": round(dauer, 3),
        "zweiter_aufruf_gleich": zweiter.get("faelle") == uebergabe.get("faelle"),
        "faelle": faelle,
        "zusammenfassung": {
            "slides_in_workbench": sum(x["in_workbench"] for x in faelle),
            "abmessungen_gleich": sum(bool(x["abmessungen_gleich"]) for x in faelle),
            "kacheln_200": sum(x["kachel_status"] == 200 for x in faelle),
            "kachel_median_s": round(statistics.median(kacheln), 3) if kacheln else None,
        },
    }
    a.ergebnis.parent.mkdir(parents=True, exist_ok=True)
    a.ergebnis.write_text(json.dumps(erg, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({x: erg[x] for x in ("kohorte", "uebergabe", "zweiter_aufruf_gleich", "zusammenfassung")}, ensure_ascii=False, indent=1))
    return 0 if erg["zusammenfassung"]["slides_in_workbench"] == len(faelle) and faelle else 1


if __name__ == "__main__":
    sys.exit(main())
