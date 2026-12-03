"""Messlauf Transfer: planen, Gegenprobe 1, senden mit eingespielten Abbrüchen, Gegenprobe 2, Abgleich.

    python werkzeuge/messen_transfer.py --eingang daten/eingang --arbeit arbeit/lauf1 --ergebnis nachweis/…/transfer.json \
        [--abbrueche] [--teilgroesse-mib 200]

Eingang: je Präparat eine TIFF/SVS-Datei oder ein Ordner mit den DICOM-Instanzen eines Objektträgers.

Gemessen je Lauf (Ergebnisdatei mit Datum, Rechner und Versionen):
- Planen: Dauer, gelesene Bytes gegen Dateigröße;
- Gegenprobe 1: Befunde, gelesene Bytes;
- Transfer: Dauer, Durchsatz, Spitzen-Speicher von Sender und Empfängerin, höchstens gleichzeitig liegende Teile auf
  dem Server des Senders, erneut hochgeladene Teile, Wiederholungen beim Laden;
- Abbrüche (mit --abbrueche, simuliert): Sender zweimal hart beendet (SIGKILL) und fortgesetzt, Empfängerin einmal,
  der Server des Senders einmal für einige Sekunden gestoppt; mit --dsf-echt statt dessen die FHIR-App des echten
  DSF-Servers A neu gestartet (Datei für `betrieb/dsf-echt/stoerer.sh`) und dazu die Netzstrecke 15 s unterbrochen;
- Gegenstelle: mit --dsf-echt <arbeit> zwei echte DSF-Server 2.1.x (compose.dsf.yaml, mTLS, Zertifikate aus
  betrieb/dsf-echt/einrichten.py), sonst der Stellvertreter-Server;
- Ziel: Gegenprobe 2, SHA-256 der empfangenen Dateien gegen die aus Original und Plan berechnete Ausgabe, Stichproben
  von Bildbereichen bitgleich zum Original (OpenSlide), vom Messwerkzeug geprüft, das beide Seiten sieht.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import random
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from schnittweise import __version__, gegenprobe, krypto  # noqa: E402
from schnittweise.dsf import DsfKlient, Standort  # noqa: E402
from schnittweise.formate import dicom as fdicom  # noqa: E402
from schnittweise.formate import tiff as ftiff  # noqa: E402
from schnittweise.formate import wsianon  # noqa: E402
from schnittweise.plan import Plan, PlanSicht  # noqa: E402
from schnittweise.pseudonymdienst import Pseudonymdienst  # noqa: E402

PY = sys.executable


def frei() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def warten_bis_bereit(url: str, sekunden: float = 30) -> None:
    ende = time.time() + sekunden
    while time.time() < ende:
        try:
            if httpx.get(url, timeout=1).status_code < 500:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    raise TimeoutError(url)


class Stellvertreter:
    def __init__(self, arbeit: Path, name: str, org: str, port: int, orgs: str, log: Path) -> None:
        self.args = [
            PY, "-m", "uvicorn", "--factory", "schnittweise.dienste.dsf_stellvertreter:aus_umgebung",
            "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning",
        ]
        self.env = dict(
            os.environ,
            DSF_ABLAGE=str(arbeit / f"dsf-{name}"),
            DSF_BASIS_URL=f"http://127.0.0.1:{port}/fhir",
            DSF_ORGANISATION=org,
            DSF_ORGANISATIONEN=orgs,
        )
        self.basis = f"http://127.0.0.1:{port}"
        self.log = open(log, "a")
        self.proc: subprocess.Popen | None = None

    def start(self) -> None:
        self.proc = subprocess.Popen(self.args, env=self.env, stdout=self.log, stderr=self.log)
        warten_bis_bereit(self.basis + "/fhir/metadata")

    def stopp(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(10)


HERSTELLER = {".svs", ".ndpi", ".mrxs", ".bif"}


def simuliert(pfad: Path) -> bool:
    beg = pfad.with_suffix(".json")
    return beg.exists() and json.loads(beg.read_text()).get("simuliert", False)


def planen(eingang: Path, dienst: Pseudonymdienst, plaene: Path) -> list[dict]:
    praeparate = []
    for quelle in sorted(eingang.iterdir()):
        if quelle.name.startswith(".") or quelle.suffix == ".json":
            continue
        if quelle.is_dir() and (eingang / (quelle.name + ".mrxs")).exists():
            continue  # Datenordner einer MIRAX-Datei: gehört zur .mrxs
        t0 = time.perf_counter()
        if quelle.is_dir():
            dateien = sorted(quelle.glob("*.dcm"))
            erg = fdicom.planen_serie(dateien, dienst)
            psn = erg.pseudonyme["objekttraeger"]
            eintraege = [(q, p, "dicom") for q, p in erg.plaene]
            spuren = gegenprobe.spuren_dicom(dateien)
            entfernt = [g for _, g in erg.entfernt]
            groesse = sum(d.stat().st_size for d in dateien)
            planer = "eigener DICOM-Planer"
        elif quelle.suffix.lower() in HERSTELLER and not simuliert(quelle) and wsianon.verfuegbar():
            geplant, psn_d = wsianon.WsiAnonPlaner().planen(quelle, dienst)
            psn = psn_d["objekttraeger"]
            eintraege = [(g.quelle, g.plan, "mirax" if quelle.suffix.lower() == ".mrxs" else "wsi") for g in geplant]
            if quelle.suffix.lower() == ".mrxs":
                spuren = gegenprobe.spuren_mirax(quelle.with_suffix("") / "Slidedat.ini")
            else:
                spuren = gegenprobe.spuren_tiff(quelle)
            entfernt = ["Label und Übersicht laut WSI-Anon"]
            groesse = sum(g.quelle.stat().st_size for g in geplant)
            planer = "WSI-Anon"
        else:
            plan, psn_d = ftiff.planen(quelle, dienst)
            psn = psn_d["objekttraeger"]
            eintraege = [(quelle, plan, "wsi")]
            spuren = gegenprobe.spuren_tiff(quelle)
            entfernt = [h for h in plan.hinweise if "entfernt" in h]
            groesse = quelle.stat().st_size
            planer = "eigener TIFF-Planer"
        dauer_plan = time.perf_counter() - t0
        t1 = time.perf_counter()
        proben = []
        if quelle.suffix.lower() == ".mrxs":
            proben.append(gegenprobe.vorab_mirax([(q, p) for q, p, _ in eintraege], spuren))
        else:
            for q, p, _ in eintraege:
                fn = gegenprobe.vorab_dicom if p.format.startswith("DICOM") else gegenprobe.vorab_tiff
                proben.append(fn(q, p, spuren))
        dauer_probe = time.perf_counter() - t1
        dateien_cfg = []
        for q, p, rolle in eintraege:
            ziel = plaene / psn / (p.datei + ".plan.json")
            ziel.parent.mkdir(parents=True, exist_ok=True)
            ziel.write_text(p.als_json(), encoding="utf-8")
            dateien_cfg.append({"quelle": str(q), "plan": str(ziel), "praeparat": psn, "rolle": rolle})
        praeparate.append(
            {
                "eingang": quelle.name,
                "pseudonym": psn,
                "format": eintraege[0][1].format,
                "dateien": len(eintraege),
                "groesse_bytes": groesse,
                "planen": {
                    "sekunden": round(dauer_plan, 3),
                    "gelesen_bytes": sum(p.gelesen_bytes for _, p, _ in eintraege),
                    "ersetzte_bytes": sum(p.bytes_ersetzt for _, p, _ in eintraege),
                    "ersetzungen": sum(len(p.ersetzungen) for _, p, _ in eintraege),
                    "entfernt": entfernt,
                    "planer": planer,
                },
                "gegenprobe1": {
                    "bestanden": all(x["bestanden"] for x in proben),
                    "befunde": [b for x in proben for b in x["befunde"]],
                    "gelesen_bytes": sum(x["gelesen_bytes"] for x in proben),
                    "sekunden": round(dauer_probe, 3),
                    "spuren_gesucht": len(spuren),
                },
                "_cfg": dateien_cfg,
            }
        )
    return praeparate


def erwartet_sha(quelle: str, plan_json: str) -> str:
    plan = Plan.aus_dict(json.loads(Path(plan_json).read_text(encoding="utf-8")))
    h = hashlib.sha256()
    with open(quelle, "rb") as f:
        for stueck in plan.segmente.strom(f):
            h.update(stueck)
    return h.hexdigest()


def stichproben(original: Path, empfangen: Path, n: int = 12) -> dict:
    try:
        import openslide
    except ImportError:
        return {"geprueft": 0, "hinweis": "OpenSlide fehlt"}
    rng = random.Random(7)
    gleich = 0
    with openslide.OpenSlide(str(original)) as a, openslide.OpenSlide(str(empfangen)) as b:
        w, h = a.level_dimensions[0]
        for _ in range(n):
            x, y = rng.randrange(0, max(1, w - 256)), rng.randrange(0, max(1, h - 256))
            ra = np.asarray(a.read_region((x, y), 0, (256, 256)))
            rb = np.asarray(b.read_region((x, y), 0, (256, 256)))
            gleich += int(np.array_equal(ra, rb))
    return {"geprueft": n, "bitgleich": gleich}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--eingang", type=Path, required=True)
    ap.add_argument("--arbeit", type=Path, required=True)
    ap.add_argument("--ergebnis", type=Path, required=True)
    ap.add_argument("--abbrueche", action="store_true")
    ap.add_argument("--teilgroesse-mib", type=int, default=200)
    ap.add_argument("--bezeichnung", default="")
    ap.add_argument("--zeitlimit", type=float, default=3600, help="Sekunden bis zum Abbruch des Messlaufs")
    ap.add_argument("--dsf-echt", type=Path, help="Arbeitsordner von betrieb/dsf-echt/einrichten.py: echte DSF-Server statt Stellvertreter")
    ap.add_argument("--netzstrecke", default="", help="Beschreibung der simulierten Netzstrecke (für die Ergebnisdatei)")
    a = ap.parse_args()

    arbeit = a.arbeit.resolve()
    if arbeit.exists():
        shutil.rmtree(arbeit)
    arbeit.mkdir(parents=True)
    log = arbeit / "protokoll.log"
    beginn = time.strftime("%Y-%m-%dT%H:%M:%S%z")

    # Schlüssel: Pseudonymdienst (Standort A), Schlüsselpaar der Empfängerin (Standort B), Zugriffsschlüssel
    dienst = Pseudonymdienst(secrets.token_bytes(32), arbeit / "dienst-a")
    privat, oeffentlich = krypto.schluesselpaar_erzeugen("ec")
    (arbeit / "b-privat.pem").write_bytes(privat)
    os.chmod(arbeit / "b-privat.pem", 0o600)
    (arbeit / "b-oeffentlich.pem").write_bytes(oeffentlich)
    os.environ["SW_SCHLUESSEL_A"] = secrets.token_hex(16)
    os.environ["SW_SCHLUESSEL_B"] = secrets.token_hex(16)
    orgs = f"standort-a.test={os.environ['SW_SCHLUESSEL_A']},standort-b.test={os.environ['SW_SCHLUESSEL_B']}"

    praeparate = planen(a.eingang, dienst, arbeit / "plaene")
    zu_senden = [p for p in praeparate if p["gegenprobe1"]["bestanden"]]

    dsf_software = None
    if a.dsf_echt:
        d = a.dsf_echt.resolve()

        def echt(org: str, kurz: str) -> dict:
            return {
                "organisation": org, "basis": f"https://dsf.{org}/fhir", "pruefen": str(d / "ca.pem"),
                "zertifikat": [str(d / kurz / "zertifikat.pem"), str(d / kurz / "schluessel.pem")],
            }

        st_a, st_b = echt("standort-a.test", "a"), echt("standort-b.test", "b")
        srv_a = srv_b = None
        sa = Standort(st_a["organisation"], st_a["basis"], zertifikat=tuple(st_a["zertifikat"]), pruefen=st_a["pruefen"])
        zaehler_a = DsfKlient(sa, sa)
        meta = zaehler_a._http.get(st_a["basis"] + "/metadata").json()
        dsf_software = {"name": meta.get("software", {}).get("name"), "version": meta.get("software", {}).get("version")}
    else:
        pa, pb = frei(), frei()
        srv_a = Stellvertreter(arbeit, "a", "standort-a.test", pa, orgs, log)
        srv_b = Stellvertreter(arbeit, "b", "standort-b.test", pb, orgs, log)
        srv_a.start()
        srv_b.start()
        st_a = {"organisation": "standort-a.test", "basis": f"http://127.0.0.1:{pa}/fhir", "schluessel_umgebung": "SW_SCHLUESSEL_A"}
        st_b = {"organisation": "standort-b.test", "basis": f"http://127.0.0.1:{pb}/fhir", "schluessel_umgebung": "SW_SCHLUESSEL_B"}
    cfg_s = {
        "ich": st_a, "gegenueber": st_b, "zustand": str(arbeit / "zustand-a"),
        "teilgroesse_mib": a.teilgroesse_mib, "fenster": 2, "erneut_melden_s": 20,
        "empfaenger_oeffentlich": str(arbeit / "b-oeffentlich.pem"),
        "dateien": [d for p in zu_senden for d in p["_cfg"]],
    }
    cfg_e = {
        "ich": st_b, "absender": [st_a], "zustand": str(arbeit / "zustand-b"), "eingang": str(arbeit / "eingang-b"),
        "ziel": str(arbeit / "ziel-b"), "privat": str(arbeit / "b-privat.pem"),
    }
    (arbeit / "sender.json").write_text(json.dumps(cfg_s, indent=1))
    (arbeit / "empfaenger.json").write_text(json.dumps(cfg_e, indent=1))
    zustand_a = arbeit / "zustand-a"
    zustand_b = arbeit / "zustand-b"
    zustand_a.mkdir()
    zustand_b.mkdir()

    hoechst = {"sender_kib": 0, "empfaenger_kib": 0, "binaries_auf_a": 0}
    gezaehlt = {"zeit": 0.0}

    def server_zaehlen() -> None:
        """Echter DSF: wie viele Binary liegen gerade auf dem Server des Senders (höchstens einmal je Sekunde)."""
        if not a.dsf_echt or time.time() - gezaehlt["zeit"] < 1.0:
            return
        gezaehlt["zeit"] = time.time()
        try:
            hoechst["binaries_auf_a"] = max(hoechst["binaries_auf_a"], zaehler_a.binaries_zaehlen())
        except httpx.HTTPError:
            pass  # Server startet gerade neu

    def puls_lesen() -> None:
        for rolle, ordner in (("sender", zustand_a), ("empfaenger", zustand_b)):
            p = ordner / f"{rolle}-speicher.json"
            try:
                hoechst[f"{rolle}_kib"] = max(hoechst[f"{rolle}_kib"], json.loads(p.read_text())["vmhwm_kib"])
            except (OSError, ValueError, KeyError):
                pass

    def starte(rolle: str, *extra: str) -> subprocess.Popen:
        datei = arbeit / ("sender.json" if rolle == "sender" else "empfaenger.json")
        return subprocess.Popen([PY, "-m", "schnittweise.lauf", rolle, str(datei), *extra], stdout=open(log, "a"), stderr=subprocess.STDOUT)

    abbrueche: list[dict] = []
    t0 = time.perf_counter()
    empf = starte("empfaenger")
    send = starte("sender")
    while not (zustand_a / "transfer.txt").exists():
        time.sleep(0.05)
        if send.poll() is not None:
            raise RuntimeError("Sender endete vor dem Start; siehe protokoll.log")
    transfer = (zustand_a / "transfer.txt").read_text().strip()

    def quittiert() -> int:
        try:
            return json.loads((zustand_a / f"sender-{transfer}.json").read_text())["zaehler"]["quittiert"]
        except (OSError, ValueError):
            return 0

    gesamt_teile = len(json.loads((zustand_a / f"sender-{transfer}.json").read_text())["teile"])
    plan_abbruch = []
    if a.abbrueche and a.dsf_echt and gesamt_teile >= 8:
        plan_abbruch = [
            ("sender", max(1, gesamt_teile // 6)),
            ("empfaenger", max(2, (2 * gesamt_teile) // 6)),
            ("netz_a", max(3, (3 * gesamt_teile) // 6)),
            ("server_a", max(4, (4 * gesamt_teile) // 6)),
            ("sender", max(5, (5 * gesamt_teile) // 6)),
        ]
    elif a.abbrueche and gesamt_teile >= 6:
        plan_abbruch = [
            ("sender", max(1, gesamt_teile // 5)),
            ("empfaenger", max(2, (2 * gesamt_teile) // 5)),
            ("server_a", max(3, gesamt_teile // 2)),
            ("sender", max(4, (3 * gesamt_teile) // 4)),
        ]
    while True:
        puls_lesen()
        server_zaehlen()
        if time.perf_counter() - t0 > a.zeitlimit:
            send.kill()
            empf.kill()
            if srv_a:
                srv_a.stopp()
                srv_b.stopp()
            raise TimeoutError(f"Messlauf nach {a.zeitlimit:.0f} s abgebrochen; Zustand in {arbeit}")
        if plan_abbruch and quittiert() >= plan_abbruch[0][1]:
            art, bei = plan_abbruch.pop(0)
            if art == "sender":
                send.send_signal(signal.SIGKILL)
                send.wait()
                send = starte("sender", "--fortsetzen", transfer)
            elif art == "empfaenger":
                empf.send_signal(signal.SIGKILL)
                empf.wait()
                empf = starte("empfaenger")
            elif art == "netz_a":
                (a.dsf_echt / "stoerung" / "netz-a").write_text("15")  # netem-a: Netzstrecke 15 s weg
            elif a.dsf_echt:
                marke = a.dsf_echt / "stoerung" / "neustart-a"  # stoerer.sh startet die FHIR-App von A neu
                marke.write_text("1")
                ende = time.time() + 180
                while marke.exists() and time.time() < ende:
                    time.sleep(0.5)
                if marke.exists():
                    raise RuntimeError("Neustart von Server A nicht ausgeführt: läuft betrieb/dsf-echt/stoerer.sh?")
            else:
                srv_a.stopp()
                time.sleep(5)
                srv_a.start()
            abbrueche.append({"art": art, "bei_quittiert": bei, "zeit_s": round(time.perf_counter() - t0, 2)})
        if send.poll() is not None:
            if send.returncode != 0:
                raise RuntimeError(f"Sender endete mit {send.returncode}; siehe protokoll.log")
            break
        time.sleep(0.1)
    dauer = time.perf_counter() - t0
    puls_lesen()
    empf.terminate()
    empf.wait(10)
    if a.dsf_echt:
        stand_a = {"binary_max_gleichzeitig": hoechst["binaries_auf_a"], "binaries_jetzt": zaehler_a.binaries_zaehlen()}
    else:
        stand_a = httpx.get(srv_a.basis + "/stand").json()
        srv_a.stopp()
        srv_b.stopp()

    zs = json.loads((zustand_a / f"sender-{transfer}.json").read_text())
    ze = json.loads((zustand_b / f"empfaenger-{transfer}.json").read_text())
    nutz = sum(e["groesse"] for e in zs["manifest"]["dateien"])
    abgleich = []
    for d in cfg_s["dateien"]:
        plan = json.loads(Path(d["plan"]).read_text(encoding="utf-8"))
        soll = erwartet_sha(d["quelle"], d["plan"])
        ist = ze["ergebnis"]["dateien"][f"{d['praeparat']}/{plan['datei']}"]["sha256"]
        eintrag = {"datei": plan["datei"], "praeparat": d["praeparat"], "sha256_gleich": soll == ist}
        status = ze["ergebnis"]["praeparate"].get(d["praeparat"], {}).get("status")
        eintrag["status_ziel"] = status
        if status == "freigegeben" and not plan["format"].startswith("DICOM") and "/" not in plan["datei"]:
            empfangen = arbeit / "ziel-b" / d["praeparat"] / plan["datei"]
            eintrag["stichproben"] = stichproben(Path(d["quelle"]), empfangen)
        abgleich.append(eintrag)

    for p in praeparate:
        p.pop("_cfg", None)
    ergebnis = {
        "bezeichnung": a.bezeichnung,
        "datum": beginn,
        "rechner": {"system": platform.platform(), "prozessoren": os.cpu_count(), "python": platform.python_version()},
        "version": __version__,
        "commit": os.environ.get("SCHNITTWEISE_COMMIT", "unbekannt"),
        "teilgroesse_mib": a.teilgroesse_mib,
        "fenster": 2,
        "gegenstelle": {"art": "DSF (echt)", "software": dsf_software, "netzstrecke_simuliert": a.netzstrecke} if a.dsf_echt else {"art": "Stellvertreter"},
        "praeparate": praeparate,
        "transfer": {
            "dateien": len(zs["manifest"]["dateien"]),
            "teile": gesamt_teile,
            "nutzdaten_bytes": nutz,
            "sekunden": round(dauer, 2),
            "durchsatz_mb_s": round(nutz / dauer / 1e6, 1),
            "sender_spitzenspeicher_mib": round(hoechst["sender_kib"] / 1024, 1),
            "empfaenger_spitzenspeicher_mib": round(hoechst["empfaenger_kib"] / 1024, 1),
            "teile_max_gleichzeitig_auf_server": stand_a["binary_max_gleichzeitig"],
            "teile_am_ende_auf_server": stand_a["binaries_jetzt"],
            "zaehler_sender": zs["zaehler"],
            "zaehler_empfaenger": ze["zaehler"],
            "abbrueche_simuliert": abbrueche,
            "status_sender": zs["status"],
        },
        "ziel": {
            "praeparate": ze["ergebnis"]["praeparate"],
            "abgleich": abgleich,
        },
    }
    a.ergebnis.parent.mkdir(parents=True, exist_ok=True)
    a.ergebnis.write_text(json.dumps(ergebnis, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(ergebnis["transfer"], ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
