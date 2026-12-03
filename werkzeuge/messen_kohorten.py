"""Messlauf Kohorten und Ende zu Ende: Anmeldung, FHIR-Suche, Einfrieren, Fallliste, Bild, Transfer.

    docker compose --profile werkzeug run --rm werkzeug python werkzeuge/messen_kohorten.py \
        --fhir-daten /arbeit/fhir --ergebnis /nachweis/<Datum>/kohorten.json

Läuft im Netz des Stapels (Keycloak, Blaze, Kohortendienst). Die Anmeldung nimmt die Testkonten aus `.env`
(Passwort-Grant des Workbench-Clients, nur in dieser Testumgebung eingeschaltet).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import statistics
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fhir_testdaten  # noqa: E402

KC = "http://keycloak:8080/realms/knoten-a/protocol/openid-connect/token"
DIENST = "http://kohorten:8090"
FHIR = "http://fhir:8080/fhir"


def nutzer_token(name: str, passwort: str) -> str:
    r = httpx.post(KC, data={"grant_type": "password", "client_id": "workbench", "username": name, "password": passwort, "scope": "openid"}, timeout=30)
    r.raise_for_status()
    return r.json()["access_token"]


def dienst_token() -> str:
    return fhir_testdaten.token(KC, "kohortendienst", os.environ["KOHORTENDIENST_GEHEIMNIS"])


def zeit(fn, n: int = 5) -> tuple[object, dict]:
    werte, erg = [], None
    for _ in range(n):
        t0 = time.perf_counter()
        erg = fn()
        werte.append(time.perf_counter() - t0)
    werte.sort()
    return erg, {"n": n, "median_s": round(statistics.median(werte), 3), "max_s": round(werte[-1], 3), "p95_s": round(werte[min(n - 1, int(0.95 * n))], 3)}


def _passt(code: str, diagnosen: list[str]) -> bool:
    """Dreistellige Gruppe (C50) umfasst C50 und C50.x; sonst genau der Code."""
    return any(code == d or (len(d) == 3 and code.startswith(d + ".")) for d in diagnosen)


def wahrheit(datei: Path, k: dict) -> set[str]:
    erg = set()
    for w in json.loads(datei.read_text()):
        if k["diagnosen"] and not _passt(w["diagnose"], k["diagnosen"]):
            continue
        if k["faerbungen"] and w["faerbung"] not in k["faerbungen"]:
            continue
        if k.get("von") and w["befund"] < k["von"]:
            continue
        if k.get("bis") and w["befund"] > k["bis"]:
            continue
        if (k.get("befundart") or "").lower() == "obduktion" and not w.get("obduktion"):
            continue
        if k.get("organe") and str(w.get("organ", "")).lower() not in {o.lower() for o in k["organe"]}:
            continue
        erg.add(w["objekttraeger"])
    return erg


def kennungen(ids: list[str], tok: str) -> set[str]:
    erg = set()
    with httpx.Client(timeout=120, headers={"Authorization": f"Bearer {tok}"}) as http:
        for i in range(0, len(ids), 100):
            r = http.get(f"{FHIR}/Specimen", params={"_id": ",".join(ids[i : i + 100]), "_count": "100"})
            r.raise_for_status()
            for e in r.json().get("entry", []):
                erg.add(e["resource"]["identifier"][0]["value"])
    return erg


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fhir-daten", type=Path, required=True)
    ap.add_argument("--ergebnis", type=Path, required=True)
    ap.add_argument("--transfer-zeitlimit", type=float, default=1800)
    a = ap.parse_args()
    beginn = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    forschung = nutzer_token("forschung.test", os.environ["PASSWORT_FORSCHUNG"])
    freigabe = nutzer_token("freigabe.test", os.environ["PASSWORT_FREIGABE"])
    svc = dienst_token()
    h_f = {"Authorization": f"Bearer {forschung}"}
    h_g = {"Authorization": f"Bearer {freigabe}"}
    http = httpx.Client(base_url=DIENST, timeout=600)
    ergebnis: dict = {"datum": beginn, "commit": os.environ.get("SCHNITTWEISE_COMMIT", "unbekannt"),
                      "rechner": {"system": platform.platform(), "prozessoren": os.cpu_count()},
                      "daten": json.loads((a.fhir_daten / "info.json").read_text())}

    # 1. Anmeldung und Rollen
    probe = {"name": "Probe", "kriterien": {"diagnosen": ["C61"], "faerbungen": [], "von": None, "bis": None}}
    anmeldung = {
        "kohortendienst_ohne_token": http.post("/v1/cohorts", json=probe).status_code,
        "kohortendienst_falsches_token": http.post("/v1/cohorts", json=probe, headers={"Authorization": "Bearer abc.def.ghi"}).status_code,
        "fhir_ohne_token": httpx.get(f"{FHIR}/Patient", params={"_count": "1"}).status_code,
        "fhir_mit_nutzertoken_andere_zielgruppe": httpx.get(f"{FHIR}/Patient", params={"_count": "1"}, headers=h_f).status_code,
        "fhir_mit_diensttoken": httpx.get(f"{FHIR}/Patient", params={"_count": "1"}, headers={"Authorization": f"Bearer {svc}"}).status_code,
    }
    kid = http.post("/v1/cohorts", json=probe, headers=h_f).json()["id"]
    frost = http.post(f"/v1/cohorts/{kid}/freeze", headers=h_f).json()
    anmeldung["freigabe_ohne_rolle_transfer_freigabe"] = http.post(f"/v1/cohorts/{frost['kohorte']}/release", headers=h_f).status_code
    ergebnis["anmeldung"] = anmeldung

    # 2. Kohorten: Zeiten und Treffer gegen die Wahrheit
    wahr_datei = a.fhir_daten / "wahrheit.json"
    kohorten = {
        "brustkrebs_he_2024_2026": {"diagnosen": ["C50"], "faerbungen": ["HE"], "von": "2024-01-01", "bis": "2026-10-31"},
        "prostata_alle_2025": {"diagnosen": ["C61"], "faerbungen": [], "von": "2025-01-01", "bis": "2025-12-31"},
        "lunge_pdl1": {"diagnosen": ["C34"], "faerbungen": ["PD-L1"], "von": None, "bis": None},
        # NATON: Obduktionen nach Todesursache und Organ (über Block und Probe nach oben gesucht)
        "obduktion_covid19_lunge": {"diagnosen": ["U07.1"], "faerbungen": [], "von": None, "bis": None, "befundart": "obduktion", "organe": ["Lunge"]},
        "demo": {"diagnosen": ["C50"], "faerbungen": ["HE"], "von": "2026-11-01", "bis": None},
    }
    ergebnis["kohorten"] = {}
    eingefroren_ids: dict[str, str] = {}
    for name, k in kohorten.items():
        t0 = time.perf_counter()
        kid = http.post("/v1/cohorts", json={"name": name, "kriterien": k}, headers=h_f).json()["id"]
        anlegen_s = time.perf_counter() - t0
        vorschau, z_vorschau = zeit(lambda: http.get(f"/v1/cohorts/{kid}/preview", headers=h_f).json())
        t0 = time.perf_counter()
        frost = http.post(f"/v1/cohorts/{kid}/freeze", headers=h_f).json()
        einfrieren_s = time.perf_counter() - t0
        eingefroren_ids[name] = frost["kohorte"]
        faelle, z_faelle = zeit(lambda: http.get(f"/v1/cohorts/{frost['kohorte']}/cases", headers=h_f).json(), n=3)
        ids = sorted(s["id"] for c in faelle["items"] for s in c["slides"])
        ist = kennungen(ids, svc)
        soll = wahrheit(wahr_datei, k)
        ergebnis["kohorten"][name] = {
            "kriterien": k,
            "patienten": frost["patienten"],
            "objekttraeger": frost["objekttraeger"],
            "faelle_v3": faelle["item_count"],
            "zeit_anlegen_s": round(anlegen_s, 3),
            "zeit_vorschau": z_vorschau,
            "zeit_einfrieren_s": round(einfrieren_s, 3),
            "zeit_fallliste": z_faelle,
            "wahrheit_objekttraeger": len(soll),
            "fehlend": len(soll - ist),
            "zuviel": len(ist - soll),
            "pruefsumme_mitglieder": frost["pruefsumme_mitglieder"],
            "verteilung_faerbung": vorschau["faerbung"],
        }

    # 3. Eingefroren bleibt gleich, wenn neue Fälle dazukommen
    name = "brustkrebs_he_2024_2026"
    vorher = http.get(f"/v1/cohorts/{eingefroren_ids[name]}", headers=h_f).json()
    neu = a.fhir_daten.parent / "fhir-nachtrag"
    fhir_testdaten.erzeugen(0, neu, [{"diagnose": "C50.4", "faerbung": "HE", "datum": "2025-06-15"} for _ in range(50)], startwert=777)
    fhir_testdaten.laden(neu, FHIR, KC, "kohortendienst", os.environ["KOHORTENDIENST_GEHEIMNIS"])
    entwurf = http.post("/v1/cohorts", json={"name": "nachtrag", "kriterien": kohorten[name]}, headers=h_f).json()["id"]
    live = http.get(f"/v1/cohorts/{entwurf}/preview", headers=h_f).json()
    nachher = http.get(f"/v1/cohorts/{eingefroren_ids[name]}", headers=h_f).json()
    ergebnis["einfrieren"] = {
        "neue_passende_patienten": 50,
        "live_objekttraeger_vorher": ergebnis["kohorten"][name]["objekttraeger"],
        "live_objekttraeger_nachher": live["objekttraeger"],
        "eingefroren_vorher": vorher["objekttraeger"],
        "eingefroren_nachher": nachher["objekttraeger"],
        "pruefsumme_gleich": vorher["pruefsumme_mitglieder"] == nachher["pruefsumme_mitglieder"],
    }

    # 4. Bild: Öffnen und erste Kachel aus der Datei bzw. über DICOMweb
    demo = http.get(f"/v1/cohorts/{eingefroren_ids['demo']}/cases", headers=h_f).json()
    bilder = []
    for c in demo["items"]:
        for s in c["slides"]:
            info = http.get(f"/v1/slides/{s['id']}/info", headers=h_f)
            if info.status_code != 200:
                bilder.append({"objekttraeger": s["id"], "fehler": info.status_code})
                continue
            i = info.json()
            t0 = time.perf_counter()
            kachel = http.get(f"/v1/slides/{s['id']}/region", params={"x": i["ebenen"][0][0] // 2, "y": i["ebenen"][0][1] // 2}, headers=h_f)
            bilder.append({
                "objekttraeger": s["id"], "art": i["art"], "pfad": s.get("main_path"), "ebenen": len(i["ebenen"]),
                "breite": i["ebenen"][0][0], "sekunden_oeffnen": i["sekunden_oeffnen"],
                "sekunden_erste_kachel": round(time.perf_counter() - t0, 3), "kachel_bytes": len(kachel.content), "status": kachel.status_code,
            })
    ergebnis["bild"] = bilder

    # 5. Ende zu Ende: Freigabe der Demo-Kohorte, Transfer, Gegenproben, Zielablage
    t0 = time.perf_counter()
    frei = http.post(f"/v1/cohorts/{eingefroren_ids['demo']}/release", headers=h_g)
    stand = {}
    while time.perf_counter() - t0 < a.transfer_zeitlimit:
        stand = http.get(f"/v1/cohorts/{eingefroren_ids['demo']}/transfer", headers=h_f).json()
        if stand.get("phase") in ("fertig", "fehler"):
            break
        time.sleep(1)
    ergebnis["ende_zu_ende"] = {"freigabe_status": frei.status_code, "sekunden": round(time.perf_counter() - t0, 1), "stand": stand}
    a.ergebnis.parent.mkdir(parents=True, exist_ok=True)
    a.ergebnis.write_text(json.dumps(ergebnis, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in ergebnis.items() if k in ("anmeldung", "einfrieren")}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
