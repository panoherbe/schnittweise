"""Eine KI-App der EMPAIA-Plattform läuft unverändert auf einem Präparat, das aus einer FHIR-Kohorte kam.

    docker run --rm --network host -v <empaia-platform>:/w -v <schnittweise>:/s -w /w --env-file .env \
        --entrypoint python localhost/empaia-platform:dev /s/betrieb/empaia/app_lauf.py \
        --empaia-ergebnis /s/nachweis/<datum>/empaia.json --ergebnis /s/nachweis/<datum>/empaia-app.json

Läuft im Image der EMPAIA-Plattform mit ihrem Repository als Arbeitsordner und nutzt deren Testbibliothek
(`tests/platform/platform_testlib`, MIT), genau den Weg der Workbench: Untersuchung am Fall, Scope, Job der
Beispiel-App TA03 („annotation results“, aus `sample-apps/tutorial/`), Eingaben (das Präparat und drei Rechtecke),
`PUT …/jobs/{id}/run` über den Workbench Service, dann Warten auf COMPLETED und die Prüfung der Ausgaben, die die
Plattform selbst für diese App vorsieht. Nichts an EMPAIA wird geändert.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path[:0] = ["tests", "tests/platform"]

from platform_testlib.marketplace import get_app_id_by_ead  # noqa: E402
from platform_testlib.medical_data_service import utils as mds_utils  # noqa: E402
from platform_testlib.medical_data_service import utils_job  # noqa: E402
from platform_testlib.sample_apps import sample_app  # noqa: E402
from platform_testlib.shared import wait_js_job_status  # noqa: E402
from platform_testlib.singletons import login_manager  # noqa: E402
from platform_testlib.utils import create_scope  # noqa: E402
from platform_testlib.workbench_service import gen_data_TA03_v3  # noqa: E402
from platform_testlib.workbench_service import utils as wbs_utils  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    quelle = ap.add_mutually_exclusive_group(required=True)
    quelle.add_argument("--empaia-ergebnis", type=Path, help="Ergebnis von werkzeuge/messen_empaia.py")
    quelle.add_argument("--uebergabe", type=Path, help="Übergabe des Kohortendienstes (workbench-<Kohorte>.json)")
    ap.add_argument("--pfad-endet", default="aperio/CMU-1.svs", help="mit --uebergabe: Präparat nach dem Ende seines Pfads")
    ap.add_argument("--ergebnis", type=Path, required=True)
    a = ap.parse_args()
    if a.uebergabe:
        u = json.loads(a.uebergabe.read_text(encoding="utf-8"))
        treffer = [(f["case"], s) for f in u["faelle"] for s in f["slides"] if (s.get("main_path") or "").endswith(a.pfad_endet)]
        if not treffer:
            raise SystemExit(f"kein Präparat mit Pfad …{a.pfad_endet} in {a.uebergabe}")
        case_id, sl = treffer[0]
        groesstes = {"case": case_id, "slide": sl["slide"], "objekttraeger": sl["objekttraeger"], "empaia_abmessungen": [None, None]}
    else:
        vorher = json.loads(a.empaia_ergebnis.read_text(encoding="utf-8"))
        # das größte Präparat der Kohorte: die Eingabe-Rechtecke der App liegen bis 10.900 × 9.900 Pixel
        groesstes = max(vorher["faelle"], key=lambda f: (f["empaia_abmessungen"][0] or 0) * (f["empaia_abmessungen"][1] or 0))
    case_id, slide_id = groesstes["case"], groesstes["slide"]

    app = sample_app("tutorial/_TA03_annotation_results")
    patho = login_manager.patho_user()["user-id"]
    app_id = get_app_id_by_ead(login_manager.wbs_client(), app.ead)
    ex_id = mds_utils.add_or_get_examination_to_case(patho, case_id, app_id)
    scope_id, scope_header = create_scope(ex_id)
    inputs_by_key, _ = gen_data_TA03_v3._gen_inputs(app.ead, scope_id, scope_header, slide_id)
    _, job_id, _ = mds_utils.create_job(app.ead, app_id, scope_id, ex_id, creator_type="SCOPE")
    wbs_utils.add_inputs_to_job(job_id, inputs_by_key, scope_id, scope_header)
    t0 = time.perf_counter()
    r = wbs_utils.run_job(job_id, scope_id, scope_header)
    if r.status_code != 200:
        raise SystemExit(f"run: {r.status_code} {r.text[:400]}")
    wait_js_job_status(job_id, "COMPLETED", timeout=900)
    dauer = time.perf_counter() - t0
    gen_data_TA03_v3.check_containerized_app_output(job_id, scope_id, scope_header)  # Prüfung der Plattform (assert)
    job = utils_job.get_job(login_manager.wbs_client(), job_id).json()
    erg = {
        "datum": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "app": app.ead["namespace"],
        "case": case_id, "slide": slide_id, "objekttraeger": groesstes["objekttraeger"],
        "praeparat_abmessungen": groesstes["empaia_abmessungen"],
        "examination": ex_id, "scope": scope_id, "job": job_id,
        "status": job.get("status"),
        "eingaben": sorted(job.get("inputs", {})), "ausgaben": sorted(job.get("outputs", {})),
        "sekunden_run_bis_completed": round(dauer, 1),
        "ausgaben_geprueft": True,
    }
    a.ergebnis.parent.mkdir(parents=True, exist_ok=True)
    a.ergebnis.write_text(json.dumps(erg, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(erg, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
