"""Messlauf Obduktionsfall (NATON) Ende zu Ende, mit der Radiologie desselben Falls im RACOON-Archiv.

Kette: Kohorte aus FHIR nach Befundart (Obduktion), Todesursache (U07.1) und Organ (Lunge) → einfrieren, gegen die
Wahrheit des Generators → an die EMPAIA-Workbench (der Gewebeschnitt als DICOMweb-Verweis, Pixel aus dem Archiv
dcm4chee über das Plug-in der Plattform) → [KI-App der Plattform: betrieb/empaia/app_lauf.py, zwischen beiden Phasen]
→ freigeben → Transfer über die DSF-Server, Gewebeschnitt und postmortale CT im selben Lauf → Zielablage und Archiv
von Standort B: Suche nach dem Patienten-Pseudonym findet beide Studien (SM und CT); Sektionsnummer, Klarname und
Einrichtung in keinem Byte der Zielablage und in keinem Attribut des Zielarchivs.

    python werkzeuge/messen_naton.py --phase workbench --zustand /arbeit/naton.json --fhir-daten /arbeit/fhir
    python werkzeuge/messen_naton.py --phase transfer --zustand /arbeit/naton.json --app /arbeit/naton-app.json \
        --ergebnis /nachweis/<Datum>/durchgang-naton.json

Alles synthetisch oder offen (Fälle, Sektionsnummer, CT simuliert; Gewebebild ein offenes Testbild, CC0); zweiter
Standort und Pseudonymdienst auf demselben Rechner simuliert.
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
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import obduktion_testdaten  # noqa: E402
from messen_kohorten import dienst_token, kennungen, nutzer_token, wahrheit  # noqa: E402

from schnittweise import __version__  # noqa: E402
from schnittweise.dicomweb import metadaten, studien, wert  # noqa: E402

DIENST = "http://kohorten:8090"
WBS = "http://workbench-service:8000"
ARCHIV_B = os.environ.get("ARCHIV_B", "http://archiv-b:8080/dcm4chee-arc/aets/KAAPANA/rs")
KRITERIEN = {"diagnosen": ["U07.1"], "faerbungen": [], "von": None, "bis": None, "befundart": "obduktion", "organe": ["Lunge"]}
KLAR = [obduktion_testdaten.FALL[k] for k in ("sektionsnummer", "patient_kennung", "einrichtung")] + [
    obduktion_testdaten.FALL["sektionsnummer"].replace("-", ""), "OBDUKTION^SIMULIERT", "Rechtsmedizin", "rechtsmedizin.a",
    "2026:11:16 10:15:00"]


def workbench(a) -> int:
    h = {"Authorization": f"Bearer {nutzer_token('forschung.test', os.environ['PASSWORT_FORSCHUNG'])}"}
    k = httpx.Client(base_url=DIENST, headers=h, timeout=300)
    t0 = time.perf_counter()
    kohorte = k.post("/v1/cohorts", json={"name": "NATON: Obduktionen, COVID-19, Lunge", "kriterien": KRITERIEN}).json()
    vorschau = k.get(f"/v1/cohorts/{kohorte['id']}/preview").json()
    eis = k.post(f"/v1/cohorts/{kohorte['id']}/freeze").json()
    t_kohorte = time.perf_counter() - t0
    liste = k.get(f"/v1/cohorts/{eis['kohorte']}/cases").json()
    ids = sorted(s["id"] for f in liste["items"] for s in f["slides"])
    gefunden = kennungen(ids, dienst_token())
    soll = wahrheit(a.fhir_daten / "wahrheit.json", KRITERIEN)
    t0 = time.perf_counter()
    r = k.post(f"/v1/cohorts/{eis['kohorte']}/workbench")
    r.raise_for_status()
    u = r.json()
    t_uebergabe = time.perf_counter() - t0
    wbs = httpx.Client(base_url=WBS, headers={"user-id": a.nutzer}, timeout=120)
    slides = []
    for f in u["faelle"]:
        for s in f["slides"]:
            t = time.perf_counter()
            info = wbs.get(f"/v3/slides/{s['slide']}/info")
            t_info = time.perf_counter() - t
            kacheln = []
            if info.status_code == 200:
                for kx, ky in ((0, 0), (1, 0), (0, 1), (2, 2)):
                    t = time.perf_counter()
                    kr = wbs.get(f"/v3/slides/{s['slide']}/tile/level/0/tile/{kx}/{ky}", params={"image_format": "jpeg"})
                    kacheln.append((kr.status_code, round(time.perf_counter() - t, 3)))
            i = info.json() if info.status_code == 200 else {}
            eigen = k.get(f"/v1/slides/{s['objekttraeger']}/info").json()
            slides.append({
                "slide": s["slide"], "objekttraeger": s["objekttraeger"], "main_path": s["main_path"],
                "ueber_dicomweb": s["main_path"].endswith(".dcmweb"),
                "info_status": info.status_code, "info_s": round(t_info, 3),
                "abmessungen": [i.get("extent", {}).get("x"), i.get("extent", {}).get("y")],
                "abmessungen_gleich_archiv": [i.get("extent", {}).get("x"), i.get("extent", {}).get("y")] == list((eigen.get("ebenen") or [[None, None]])[0]),
                "kacheln": kacheln,
            })
    zustand = {
        "datum": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "commit": os.environ.get("SCHNITTWEISE_COMMIT", "unbekannt"),
        "version": __version__, "kriterien": KRITERIEN, "kohorte": eis["kohorte"],
        "vorschau": {x: vorschau.get(x) for x in ("patienten", "objekttraeger")},
        "eingefroren": {x: eis.get(x) for x in ("patienten", "objekttraeger", "pruefsumme_mitglieder")},
        "gegen_wahrheit": {"soll": len(soll), "gefunden": len(gefunden), "fehlend": len(soll - gefunden), "zu_viel": len(gefunden - soll)},
        "sekunden_anlegen_vorschau_einfrieren": round(t_kohorte, 3),
        "workbench": {"cases": u["cases"], "slides": u["slides"], "ohne_bild": u["ohne_bild"], "sekunden": round(t_uebergabe, 3), "slides_geprueft": slides},
        "uebergabe_datei": f"standort-a/zustand/workbench-{eis['kohorte']}.json",
    }
    a.zustand.write_text(json.dumps(zustand, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({x: zustand[x] for x in ("vorschau", "eingefroren", "gegen_wahrheit", "workbench")}, ensure_ascii=False, indent=1)[:3000])
    return 0


def _ziel_bytes_sauber(ordner: Path) -> dict:
    dateien = [p for p in ordner.rglob("*") if p.is_file()]
    treffer = []
    for p in dateien:
        roh = p.read_bytes()
        treffer += [f"{p.name}: {k}" for k in KLAR if k.encode() in roh]
    return {"dateien": len(dateien), "bytes": sum(p.stat().st_size for p in dateien), "treffer": treffer}


def transfer(a) -> int:
    z = json.loads(a.zustand.read_text(encoding="utf-8"))
    h = {"Authorization": f"Bearer {nutzer_token('freigabe.test', os.environ['PASSWORT_FREIGABE'])}"}
    hf = {"Authorization": f"Bearer {nutzer_token('forschung.test', os.environ['PASSWORT_FORSCHUNG'])}"}
    k = httpx.Client(base_url=DIENST, timeout=300)
    t0 = time.perf_counter()
    r = k.post(f"/v1/cohorts/{z['kohorte']}/release", headers=h)
    r.raise_for_status()
    stand = {}
    while time.perf_counter() - t0 < a.zeitlimit:
        stand = k.get(f"/v1/cohorts/{z['kohorte']}/transfer", headers=hf).json()
        if stand.get("phase") in ("fertig", "fehler"):
            break
        time.sleep(2)
    t_transfer = time.perf_counter() - t0
    # Standort B: Freigabe der Empfängerin abwarten (Gegenprobe 2, STOW-RS ins Archiv)
    zb = a.arbeit / "standort-b" / "zustand"
    e = {}
    for _ in range(int(a.zeitlimit / 2)):
        p = zb / f"empfaenger-{(stand.get('transfer') or '')}.json"
        if p.exists():
            e = json.loads(p.read_text(encoding="utf-8"))
            if (e.get("status") in ("fertig", "abgebrochen")) and (e.get("ergebnis") or {}).get("praeparate"):
                break
        time.sleep(2)
    praep = (e.get("ergebnis") or {}).get("praeparate") or {}
    einheiten = stand.get("praeparate", [])
    patienten_psn = sorted({x.get("patient") for x in einheiten if x.get("patient")})
    archiv = {}
    for psn in patienten_psn:
        gefunden = studien(ARCHIV_B, PatientID=psn)
        archiv[psn] = [{"modalitaeten": (s.get("00080061") or {}).get("Value") or [],
                        "instanzen": wert(s, "00201208"), "accession": wert(s, "00080050") or "", "beschreibung": wert(s, "00081030") or ""}
                       for s in gefunden]
    modalitaeten: set[str] = set()
    for liste in archiv.values():
        for s in liste:
            m = s["modalitaeten"]
            modalitaeten |= set(m if isinstance(m, list) else [m] if m else [])
    meta_treffer, instanzen_geprueft = [], 0
    for psn, liste in archiv.items():
        for s in liste:
            meta_treffer += [f"{psn}: {kl}" for kl in KLAR if kl in json.dumps(s, ensure_ascii=False)]
        for st in studien(ARCHIV_B, PatientID=psn):
            alle = metadaten(ARCHIV_B, wert(st, "0020000D"))  # WADO-RS: alle Attribute aller Instanzen
            instanzen_geprueft += len(alle)
            text = json.dumps(alle, ensure_ascii=False)
            meta_treffer += [f"{psn} (WADO-RS): {kl}" for kl in KLAR if kl in text]
    ziel = a.arbeit / "standort-b" / "ziel"
    sauber = {p: _ziel_bytes_sauber(ziel / p) for p in (x["pseudonym"] for x in einheiten) if (ziel / p).exists()}
    app = json.loads(a.app.read_text(encoding="utf-8")) if a.app and a.app.exists() else {}
    erg = dict(z)
    erg.update({
        "bezeichnung": "ein Obduktionsfall (NATON) Ende zu Ende: Kohorte nach Todesursache und Organ, Workbench mit dem "
                       "Gewebeschnitt direkt aus dem Archiv (DICOMweb), KI-App, Transfer über die DSF-Server mit der "
                       "postmortalen CT desselben Falls, Zielarchiv; Fälle, Sektionsnummer und CT simuliert, Gewebebild "
                       "ein offenes Testbild (CC0), Pseudonymdienst und zweiter Standort simuliert",
        "app": {x: app.get(x) for x in ("datum", "app", "status", "slide", "sekunden_run_bis_completed", "ausgaben_geprueft")},
        "transfer": {"phase": stand.get("phase"), "fehler": stand.get("fehler"), "sekunden": round(t_transfer, 1),
                     "einheiten": [{x: u.get(x) for x in ("pseudonym", "patient", "modalitaet", "format", "dateien", "gegenprobe1")} for u in einheiten],
                     "gesperrt": len(stand.get("gesperrt", [])), "fortschritt": stand.get("fortschritt"),
                     "dsf": "echte DSF-Server 2.1.3 (compose.dsf.yaml)" if os.environ.get("DSF_ECHT") else "siehe Umgebung"},
        "ziel": {
            "freigegeben": sum(1 for p in praep.values() if p.get("status") == "freigegeben"),
            "gegenprobe2_bestanden": sum(1 for p in praep.values() if (p.get("gegenprobe") or {}).get("bestanden")),
            "einheiten": len(praep),
            "archiv_b": archiv,
            "modalitaeten_unter_dem_pseudonym": sorted(modalitaeten),
            "linkage_ein_pseudonym_fuer_sm_und_ct": len(patienten_psn) == 1 and {"SM", "CT"} <= modalitaeten,
            "klardaten_im_archiv_b": meta_treffer,
            "archiv_b_instanzen_alle_attribute_geprueft": instanzen_geprueft,
            "zielablage_bytes": sauber,
        },
        "ende": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    })
    a.ergebnis.parent.mkdir(parents=True, exist_ok=True)
    a.ergebnis.write_text(json.dumps(erg, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({x: erg[x] for x in ("transfer", "ziel")}, ensure_ascii=False, indent=1)[:4000])
    ok = stand.get("phase") == "fertig" and not meta_treffer and all(not v["treffer"] for v in sauber.values())
    return 0 if ok else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", choices=["workbench", "transfer"], required=True)
    ap.add_argument("--zustand", type=Path, required=True)
    ap.add_argument("--fhir-daten", type=Path, default=Path("/arbeit/fhir"))
    ap.add_argument("--arbeit", type=Path, default=Path("/arbeit"))
    ap.add_argument("--app", type=Path)
    ap.add_argument("--ergebnis", type=Path)
    ap.add_argument("--nutzer", default="pathologist")
    ap.add_argument("--zeitlimit", type=float, default=900)
    a = ap.parse_args()
    sys.exit(workbench(a) if a.phase == "workbench" else transfer(a))
