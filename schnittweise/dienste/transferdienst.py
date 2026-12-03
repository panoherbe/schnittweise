"""Transfer einer freigegebenen Kohorte am sendenden Standort: planen, Gegenprobe 1, senden im DSF-Muster.

Je Objektträger mit Bild: Herstellerformate aus der nur lesbaren Ablage über WSI-Anon (aufzeichnende Dateischicht),
DICOM WSI aus dem Spiegel im Datenverzeichnis (`dicom/<SeriesInstanceUID>/`) über den DICOM-Planer. Das Pseudonym des
Objektträgers entsteht aus seiner Kennung im FHIR-Service, so passen Kohorte, Dateien und Linkage zusammen. Besteht
ein Präparat die Gegenprobe 1 nicht, bleibt es gesperrt und wird gemeldet; die anderen gehen in den Transfer.
"""

from __future__ import annotations

import threading
import time
from collections import Counter
from pathlib import Path

import httpx

from .. import gegenprobe
from ..dsf import DsfKlient, Standort
from ..formate import dicom as fdicom
from ..formate import wsianon
from ..pseudonymdienst import Pseudonymdienst
from ..transfer import QuellDatei, Sender


class Transferdienst:
    def __init__(
        self,
        ablage: Path,
        zustand: Path,
        ich: Standort,
        gegenueber: Standort,
        empfaenger_schluessel: Path,
        dienst: Pseudonymdienst,
        teilgroesse_mib: int = 200,
    ) -> None:
        self.ablage = ablage
        self.zustand = zustand
        self.ich = ich
        self.gegenueber = gegenueber
        self.empfaenger_schluessel = empfaenger_schluessel
        self.dienst = dienst
        self.teilgroesse = teilgroesse_mib * 1024 * 1024
        self.laeufe: dict[str, dict] = {}
        self._sperre = threading.Lock()

    def status(self, kohorte: str) -> dict | None:
        return self.laeufe.get(kohorte)

    def starten(self, kohorte: str, objekttraeger: list[dict], radiologie: list[dict] | None = None) -> dict:
        with self._sperre:
            if kohorte in self.laeufe and self.laeufe[kohorte]["phase"] not in ("fehler",):
                return self.laeufe[kohorte]
            status = {"kohorte": kohorte, "phase": "planen", "praeparate": [], "gesperrt": [], "transfer": None, "fehler": None, "start": time.time()}
            self.laeufe[kohorte] = status
        threading.Thread(target=self._lauf, args=(objekttraeger, status, radiologie or []), daemon=True).start()
        return status

    def _planen(self, o: dict) -> tuple[list[tuple[Path, object, str]], dict, list[dict]]:
        bild = o["bild"]
        if bild["art"] == "datei":
            pfad = (self.ablage / bild["pfad"]).resolve()
            if self.ablage.resolve() not in pfad.parents:
                raise ValueError("Pfad außerhalb der Ablage")
            geplant, psn = wsianon.WsiAnonPlaner().planen(pfad, self.dienst, klar=o["kennung"])
            if pfad.suffix.lower() == ".mrxs":
                spuren = gegenprobe.spuren_mirax(pfad.with_suffix("") / "Slidedat.ini")
                proben = [gegenprobe.vorab_mirax([(g.quelle, g.plan) for g in geplant], spuren)]
            else:
                spuren = gegenprobe.spuren_tiff(pfad)
                proben = [gegenprobe.vorab_tiff(g.quelle, g.plan, spuren) for g in geplant]
            return [(g.quelle, g.plan, "wsi") for g in geplant], psn, proben
        ordner = self.ablage / "dicom" / bild["serie"]
        dateien = sorted(ordner.glob("*.dcm"))
        if o.get("modalitaet"):  # Radiologie desselben Falls (etwa postmortale CT): Einheit „Studie“ statt Objektträger
            erg = fdicom.planen_serie(dateien, self.dienst, klar_objekttraeger=bild["serie"], einheit="studie")
            psn = {"objekttraeger": erg.pseudonyme["studie"], **erg.pseudonyme}
            spuren = gegenprobe.spuren_dicom(dateien)
            proben = [gegenprobe.vorab_dicom(q, p, spuren) for q, p in erg.plaene]
            return [(q, p, "dicom") for q, p in erg.plaene], psn, proben
        erg = fdicom.planen_serie(dateien, self.dienst, klar_objekttraeger=o["kennung"])
        spuren = gegenprobe.spuren_dicom(dateien)
        proben = [gegenprobe.vorab_dicom(q, p, spuren) for q, p in erg.plaene]
        return [(q, p, "dicom") for q, p in erg.plaene], erg.pseudonyme, proben

    def _lauf(self, objekttraeger: list[dict], status: dict, radiologie: list[dict]) -> None:
        try:
            dateien: list[QuellDatei] = []
            for o in objekttraeger + radiologie:
                if not o.get("bild"):
                    continue
                t0 = time.perf_counter()
                eintraege, psn, proben = self._planen(o)
                ok = all(p["bestanden"] for p in proben)
                bericht = {
                    "objekttraeger": o["id"],
                    "pseudonym": psn["objekttraeger"],
                    "patient": psn.get("patient"),
                    "modalitaet": o.get("modalitaet") or "SM",
                    "format": eintraege[0][1].format if eintraege else "",
                    "dateien": len(eintraege),
                    "gegenprobe1": ok,
                    "befunde": [b for p in proben for b in p["befunde"]],
                    "sekunden_planen_und_pruefen": round(time.perf_counter() - t0, 3),
                }
                (status["praeparate"] if ok else status["gesperrt"]).append(bericht)
                if ok:
                    dateien += [QuellDatei(q, p, psn["objekttraeger"], rolle) for q, p, rolle in eintraege]
            if not dateien:
                status["phase"] = "fertig"
                return
            status["phase"] = "senden"
            sender = Sender(
                self.zustand, DsfKlient(self.ich, self.ich), DsfKlient(self.gegenueber, self.ich),
                self.gegenueber.organisation, teilgroesse=self.teilgroesse,
            )
            transfer = sender.starten(dateien, self.empfaenger_schluessel.read_bytes())
            status["transfer"] = transfer
            while True:
                try:
                    if sender.schritt(transfer):
                        break
                except httpx.HTTPError as e:  # Server oder Netz kurz weg: der Teil bleibt offen, nächster Durchlauf
                    status["netzfehler"] = status.get("netzfehler", 0) + 1
                    status["letzter_netzfehler"] = type(e).__name__
                    time.sleep(2.0)
                    sender.fortsetzen(sender.laden(transfer))
                z = sender.laden(transfer)
                status["fortschritt"] = {"teile": len(z["teile"]), **Counter(t["status"] for t in z["teile"])}
                time.sleep(0.1)
            z = sender.laden(transfer)
            status["fortschritt"] = {"teile": len(z["teile"]), **Counter(t["status"] for t in z["teile"])}
            status["ergebnis"] = z.get("ergebnis")
            status["phase"] = "fertig"
            status["sekunden"] = round(time.time() - status["start"], 1)
        except Exception as fehler:  # im Status sichtbar, der Dienst läuft weiter
            status["phase"] = "fehler"
            status["fehler"] = f"{type(fehler).__name__}: {fehler}"
