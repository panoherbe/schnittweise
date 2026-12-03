"""Sender und Empfängerin als eigene Prozesse (für Betrieb, Demo und Messung).

    python -m schnittweise.lauf sender <einstellungen.json> [--fortsetzen <transfer>]
    python -m schnittweise.lauf empfaenger <einstellungen.json> [--bis <transfer>]

Die Einstellungen nennen die Server beider Standorte, die Schlüsseldateien und die Ordner. Zugriffsschlüssel der
Stellvertreter kommen aus Umgebungsvariablen (`schluessel_umgebung`), nie aus der Datei. Jeder Prozess schreibt
laufend seinen Speicher-Höchststand nach `<zustand>/<rolle>-speicher.json` (Messgröße, auch nach einem Absturz).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import resource
import shutil
import sys
import time
from pathlib import Path

import httpx

from . import gegenprobe
from .dsf import DsfKlient, Standort
from .plan import Plan
from .transfer import Empfaenger, QuellDatei, Sender


def _standort(d: dict) -> Standort:
    return Standort(
        organisation=d["organisation"],
        basis=d["basis"],
        schluessel=os.environ.get(d.get("schluessel_umgebung", ""), ""),
        zertifikat=tuple(d["zertifikat"]) if d.get("zertifikat") else None,
        pruefen=d.get("pruefen", True),
    )


def speicher_kb() -> int:
    """Höchststand des Arbeitsspeichers dieses Prozesses in KiB (Linux: VmHWM, sonst ru_maxrss)."""
    try:
        with open("/proc/self/status") as f:
            for zeile in f:
                if zeile.startswith("VmHWM:"):
                    return int(zeile.split()[1])
    except OSError:
        pass
    wert = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return wert // 1024 if sys.platform == "darwin" else wert


class Herzschlag:
    def __init__(self, pfad: Path) -> None:
        self.pfad = pfad
        self.letzter = 0.0

    def __call__(self, zwang: bool = False) -> None:
        if zwang or time.time() - self.letzter > 1.0:
            self.pfad.write_text(json.dumps({"vmhwm_kib": speicher_kb(), "zeit": time.time(), "pid": os.getpid()}))
            self.letzter = time.time()


def sender(cfg: dict, fortsetzen: str | None) -> str:
    ich, gegen = _standort(cfg["ich"]), _standort(cfg["gegenueber"])
    zustand = Path(cfg["zustand"])
    s = Sender(
        zustand,
        DsfKlient(ich, ich),
        DsfKlient(gegen, ich),
        gegen.organisation,
        fenster=cfg.get("fenster", 2),
        teilgroesse=int(cfg.get("teilgroesse_mib", 200)) * 1024 * 1024,
        erneut_melden_s=cfg.get("erneut_melden_s", 60.0),
    )
    puls = Herzschlag(zustand / "sender-speicher.json")
    if fortsetzen:
        transfer = fortsetzen
    else:
        dateien = []
        for d in cfg["dateien"]:
            plan = Plan.aus_dict(json.loads(Path(d["plan"]).read_text(encoding="utf-8")))
            dateien.append(QuellDatei(Path(d["quelle"]), plan, d["praeparat"], d.get("rolle", "datei")))
        schluessel = Path(cfg["empfaenger_oeffentlich"]).read_bytes()
        transfer = s.starten(dateien, schluessel, cfg.get("beziehungen"))
        (zustand / "transfer.txt").write_text(transfer)
    log = logging.getLogger("schnittweise.lauf")
    abgelehnt = 0
    while True:
        try:
            s.fortsetzen(s.laden(transfer))
            while not s.schritt(transfer):
                puls()
                abgelehnt = 0
                time.sleep(cfg.get("takt", 0.05))
            break
        except httpx.HTTPStatusError as e:
            code = e.response.status_code
            if 400 <= code < 500 and code not in (404, 408, 409, 429):
                # Der Server lehnt die Anfrage ab (Rechte, Profil): ein Wiederholen hilft nicht, nach 5 Mal abbrechen
                abgelehnt += 1
                log.error("abgelehnt (%s): %s", code, e)
                if abgelehnt >= 5:
                    raise
            else:
                log.warning("Serverfehler (%s); neuer Versuch in 2 s", code)
            puls()
            time.sleep(2.0)
        except httpx.HTTPError as e:
            # Server oder Netz kurz weg: der Teil bleibt offen und wird beim nächsten Durchlauf neu erzeugen
            log.warning("Netzfehler (%s); neuer Versuch in 2 s", type(e).__name__)
            puls()
            time.sleep(2.0)
    puls(zwang=True)
    return transfer


def _stow(dicomweb: str, dateien: list[Path]) -> int:
    """DICOM-Instanzen per STOW-RS ins Archiv (multipart/related, als Datenstrom)."""
    grenze = "schnittweise-" + os.urandom(8).hex()

    def strom():
        for d in dateien:
            yield f"--{grenze}\r\nContent-Type: application/dicom\r\n\r\n".encode()
            with open(d, "rb") as f:
                while stueck := f.read(8 * 1024 * 1024):
                    yield stueck
            yield b"\r\n"
        yield f"--{grenze}--\r\n".encode()

    r = httpx.post(
        f"{dicomweb}/studies",
        content=strom(),
        headers={"Content-Type": f'multipart/related; type="application/dicom"; boundary={grenze}', "Accept": "application/dicom+json"},
        timeout=600,
    )
    r.raise_for_status()
    return len(dateien)


def freigeben_ordner(ziel: Path, dicomweb: str | None = None):
    """Freigabe: DICOM WSI per STOW-RS ins Archiv (wenn eingerichtet), Herstellerformate in die Objektablage
    (Präparat-Ordner verschieben, gleiches Dateisystem, keine Kopie)."""

    def freigeben(ordner: Path, eintraege: list[dict], probe: dict) -> dict:
        dicom = [ordner / e["name"] for e in eintraege if e.get("format") == "DICOM WSI"]
        erg: dict = {}
        if dicom and dicomweb:
            erg["dicomweb"] = {"archiv": dicomweb, "instanzen": _stow(dicomweb, dicom)}
        ort = ziel / ordner.name
        ort.parent.mkdir(parents=True, exist_ok=True)
        if ort.exists():
            shutil.rmtree(ort)
        os.replace(ordner, ort)
        erg.update(art="objektablage", ort=str(ort))
        return erg

    return freigeben


def empfaenger(cfg: dict, bis: str | None) -> None:
    ich = _standort(cfg["ich"])
    absender = {}
    for d in cfg["absender"]:
        st = _standort(d)
        absender[st.organisation] = DsfKlient(st, ich)
    e = Empfaenger(
        Path(cfg["zustand"]),
        Path(cfg["eingang"]),
        DsfKlient(ich, ich),
        absender,
        Path(cfg["privat"]).read_bytes(),
        pruefen=gegenprobe.ziel,
        freigeben=freigeben_ordner(Path(cfg["ziel"]), cfg.get("dicomweb_ziel")),
    )
    puls = Herzschlag(Path(cfg["zustand"]) / "empfaenger-speicher.json")

    def fertig() -> bool:
        puls()
        if not bis:
            return False
        try:
            return e.laden(bis)["status"] in ("fertig", "abgebrochen")
        except FileNotFoundError:
            return False

    e.laufen(takt=cfg.get("takt", 0.05), bis=fertig)
    puls(zwang=True)


def main() -> None:
    ap = argparse.ArgumentParser(prog="schnittweise.lauf")
    ap.add_argument("rolle", choices=["sender", "empfaenger"])
    ap.add_argument("einstellungen", type=Path)
    ap.add_argument("--fortsetzen")
    ap.add_argument("--bis")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    cfg = json.loads(a.einstellungen.read_text(encoding="utf-8"))
    if a.rolle == "sender":
        print(sender(cfg, a.fortsetzen))
    else:
        empfaenger(cfg, a.bis)


if __name__ == "__main__":
    main()
