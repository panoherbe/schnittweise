"""Messlauf FHIR-Ausfall: Was passiert, wenn der FHIR-Server des Knotens weg ist, und danach?

    python werkzeuge/messen_fhir_ausfall.py --phase vorher  --ergebnis /nachweis/<Datum>/fhir-ausfall.json
    (FHIR-Server stoppen: docker compose stop fhir)
    python werkzeuge/messen_fhir_ausfall.py --phase waehrend --ergebnis …
    (FHIR-Server starten und gesund abwarten)
    python werkzeuge/messen_fhir_ausfall.py --phase danach  --ergebnis …

Je Phase: Vorschau einer gespeicherten Kohorte (Antwort, Dauer, Meldung) und die Fallliste der EMPAIA-Workbench
(läuft der Rest weiter?). Erwartet: vorher 200; während 503 mit Kennung nach drei Wiederholungen mit wachsendem
Abstand, die Workbench antwortet weiter; danach wieder 200 mit derselben Zahl.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from messen_kohorten import nutzer_token  # noqa: E402

DIENST = "http://kohorten:8090"
WBS = "http://workbench-service:8000"
KRITERIEN = {"diagnosen": ["C61"], "faerbungen": [], "von": "2025-01-01", "bis": "2025-12-31"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", choices=["vorher", "waehrend", "danach"], required=True)
    ap.add_argument("--ergebnis", type=Path, required=True)
    a = ap.parse_args()
    erg = json.loads(a.ergebnis.read_text(encoding="utf-8")) if a.ergebnis.exists() else {
        "commit": os.environ.get("SCHNITTWEISE_COMMIT", "unbekannt"), "kriterien": KRITERIEN, "phasen": {}}
    h = {"Authorization": f"Bearer {nutzer_token('forschung.test', os.environ['PASSWORT_FORSCHUNG'])}"}
    k = httpx.Client(base_url=DIENST, headers=h, timeout=120)
    if "kohorte" not in erg:
        erg["kohorte"] = k.post("/v1/cohorts", json={"name": "FHIR-Ausfall", "kriterien": KRITERIEN}).json()["id"]
    t0 = time.perf_counter()
    r = k.get(f"/v1/cohorts/{erg['kohorte']}/preview")
    dauer = time.perf_counter() - t0
    antwort = r.json() if r.headers.get("content-type", "").startswith("application/json") else {"text": r.text[:200]}
    wbs = httpx.get(f"{WBS}/v3/cases", headers={"user-id": "pathologist"}, timeout=30)
    erg["phasen"][a.phase] = {
        "datum": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "vorschau_status": r.status_code, "vorschau_s": round(dauer, 2),
        "objekttraeger": antwort.get("objekttraeger"), "meldung": antwort.get("detail"),
        "workbench_faelle_status": wbs.status_code,
        "workbench_faelle": (wbs.json().get("item_count") if wbs.status_code == 200 else None),
    }
    a.ergebnis.parent.mkdir(parents=True, exist_ok=True)
    a.ergebnis.write_text(json.dumps(erg, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(erg["phasen"][a.phase], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
