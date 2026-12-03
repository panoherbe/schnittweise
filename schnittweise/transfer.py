"""Transfer im DSF-Muster: Teile erst beim Senden erzeugt, verschlüsselt, quittiert, gelöscht; Wiederaufnahme.

Ablauf (Nachrichten als Task an die Gegenseite, Daten als Binary auf dem Server des Senders):

1. `transferStart`  Sender → Empfänger: Manifest (alle Dateien je Präparat mit Größe, Plankennung, Rolle, Teilen)
                     und der für die Empfängerin gekapselte Inhaltsschlüssel.
2. `teilBereit`     Sender → Empfänger: Verweis auf das Binary, Bereich, SHA-256 des Klartexts.
3. `teilQuittung`   Empfänger → Sender: Teil geprüft und gesichert. Der Sender löscht das Binary.
4. `transferFertig` Sender → Empfänger: Prüfsummenliste je Datei.
5. `transferErgebnis` Empfänger → Sender: je Datei freigegeben oder gesperrt, mit Gegenprobe.

Höchstens `fenster` Teile (Vorgabe 2) liegen gleichzeitig auf dem Server des Senders. Beide Seiten sichern ihren
Zustand nach jedem Schritt; nach einem Abbruch geht es beim ersten nicht quittierten Teil weiter. Weil der Plan
feststeht, entstehen beim zweiten Mal dieselben Bytes (geprüft über die SHA-256 des Teils).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

import httpx

from . import krypto
from .dsf import DsfKlient, eingabe, werte
from .plan import Plan, QuelleVeraendert, pruefe_quelle

TEIL_MAX = 200 * 1024 * 1024  # unter der Grenze von 250 MiB, die DSF 2.1.1 für das Entschlüsseln eines Stücks setzt
FENSTER = 2
AUFRAEUMEN_NACH_S = 24 * 3600
LADE_BLOCK = 32 * 1024 * 1024  # Bereichsgröße beim Laden eines Teils (HTTP-Range)

log = logging.getLogger("schnittweise.transfer")


def _sichern(pfad: Path, daten: dict) -> None:
    """Atomar schreiben (erst Hilfsdatei, dann umbenennen), Rechte nur für den Dienst."""
    tmp = pfad.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(daten, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, 0o600)
    os.replace(tmp, pfad)


def schluessel(eintrag: dict) -> str:
    """Eindeutiger Schlüssel einer Datei im Transfer: Präparat und Name (Namen wiederholen sich je Präparat)."""
    return f"{eintrag['praeparat']}/{eintrag['name']}"


def teile_von(groesse: int, teilgroesse: int) -> list[tuple[int, int]]:
    """Bereiche [ab, bis) der Teile; eine leere Datei hat einen leeren Teil."""
    if groesse == 0:
        return [(0, 0)]
    return [(ab, min(ab + teilgroesse, groesse)) for ab in range(0, groesse, teilgroesse)]


@dataclass
class QuellDatei:
    """Eine zu sendende Datei: Original (bleibt am Standort) und Plan."""

    quelle: Path
    plan: Plan
    praeparat: str  # Pseudonym des Objektträgers
    rolle: str = "datei"


# ======================================================================================================== Sender


class Sender:
    def __init__(
        self,
        zustand: Path,
        eigen: DsfKlient,
        gegenueber: DsfKlient,
        empfaenger: str,
        fenster: int = FENSTER,
        teilgroesse: int = TEIL_MAX,
        erneut_melden_s: float = 60.0,
    ) -> None:
        self.ordner = zustand
        self.ordner.mkdir(parents=True, exist_ok=True)
        self.eigen = eigen  # eigener Server: Binaries, eingehende Quittungen
        self.gegenueber = gegenueber  # Server der Empfängerin: ausgehende Nachrichten
        self.empfaenger = empfaenger
        self.fenster = fenster
        self.teilgroesse = teilgroesse
        self.erneut_melden_s = erneut_melden_s  # ohne Quittung so lange: erneut melden, nach 3 Meldungen neu erzeugen
        self._plaene: dict[tuple[str, int], Plan] = {}  # Pläne im Speicher (nicht je Teil neu aus JSON)
        self._geprueft: set[tuple[str, int]] = set()  # Quelle einmal voll geprüft, danach Größe und Änderungszeit

    # --- Zustand ------------------------------------------------------------------------------------------------

    def _pfad(self, transfer: str) -> Path:
        return self.ordner / f"sender-{transfer}.json"

    def laden(self, transfer: str) -> dict:
        return json.loads(self._pfad(transfer).read_text(encoding="utf-8"))

    def _sichern(self, z: dict) -> None:
        z["zuletzt"] = time.time()
        _sichern(self._pfad(z["transfer"]), z)

    # --- Start --------------------------------------------------------------------------------------------------

    def starten(
        self, dateien: list[QuellDatei], empfaenger_schluessel_pem: bytes, beziehungen: dict | None = None
    ) -> str:
        transfer = uuid.uuid4().hex
        inhaltsschluessel = os.urandom(32)
        kapsel = krypto.kapseln(empfaenger_schluessel_pem, inhaltsschluessel)
        eintraege = []
        for d in dateien:
            eintraege.append(
                {
                    "praeparat": d.praeparat,
                    "name": d.plan.datei,
                    "rolle": d.rolle,
                    "format": d.plan.format,
                    "groesse": d.plan.groesse_ziel,
                    "plan": d.plan.kennung(),
                    "teile": len(teile_von(d.plan.groesse_ziel, self.teilgroesse)),
                }
            )
        doppelt = {schluessel(e) for e in eintraege if sum(schluessel(x) == schluessel(e) for x in eintraege) > 1}
        if doppelt:
            raise ValueError(f"Dateien doppelt im Transfer: {sorted(doppelt)}")
        manifest = {
            "transfer": transfer,
            "teilgroesse": self.teilgroesse,
            "dateien": eintraege,
            "beziehungen": beziehungen or {},
        }
        z = {
            "transfer": transfer,
            "status": "laeuft",
            "manifest": manifest,
            "kapsel": kapsel,
            # Nur am sendenden Standort (Datei 0600), wird nach dem Ende gelöscht.
            "inhaltsschluessel": inhaltsschluessel.hex(),
            # Pläne als eigene Dateien: der Zustand bleibt klein, auch wenn ein DICOM-Kopf viele Megabytes hat
            "lokal": [{"quelle": str(d.quelle), "plan_datei": self._plan_sichern(transfer, i, d.plan)} for i, d in enumerate(dateien)],
            "teile": [
                {"datei": i, "teil": t, "ab": ab, "bis": bis, "status": "offen"}
                for i, d in enumerate(dateien)
                for t, (ab, bis) in enumerate(teile_von(d.plan.groesse_ziel, self.teilgroesse))
            ],
            "zaehler": {"hochgeladen": 0, "erneut_hochgeladen": 0, "quittiert": 0, "max_auf_server": 0},
            "start": time.time(),
        }
        self.gegenueber.nachricht_senden(
            self.empfaenger,
            "transferStart",
            transfer,
            [eingabe("manifest", json.dumps(manifest, ensure_ascii=False)), eingabe("kapsel", json.dumps(kapsel))],
        )
        self._sichern(z)
        log.info("Transfer %s gestartet: %d Dateien, %d Teile", transfer, len(dateien), len(z["teile"]))
        return transfer

    # --- Teile --------------------------------------------------------------------------------------------------

    def _plan_sichern(self, transfer: str, i: int, plan: Plan) -> str:
        ordner = self.ordner / f"plaene-{transfer}"
        ordner.mkdir(exist_ok=True)
        ziel = ordner / f"{i:05d}.json"
        ziel.write_text(plan.als_json(), encoding="utf-8")
        os.chmod(ziel, 0o600)
        return str(ziel)

    def _plan(self, z: dict, i: int) -> Plan:
        k = (z["transfer"], i)
        if k not in self._plaene:
            lokal = z["lokal"][i]
            daten = lokal["plan"] if "plan" in lokal else json.loads(Path(lokal["plan_datei"]).read_text(encoding="utf-8"))
            self._plaene[k] = Plan.aus_dict(daten)
        return self._plaene[k]

    def _klartext(self, z: dict, teil: dict, sha: hashlib._Hash) -> Iterator[bytes]:
        lokal = z["lokal"][teil["datei"]]
        k = (z["transfer"], teil["datei"])
        plan = self._plan(z, teil["datei"])
        if k not in self._geprueft:
            pruefe_quelle(lokal["quelle"], plan)  # Kopf und ersetzte Bereiche unverändert? Sonst Abbruch, neu planen
            self._geprueft.add(k)
        else:
            st = os.stat(lokal["quelle"])
            if st.st_size != plan.fingerabdruck["groesse"] or st.st_mtime_ns != plan.fingerabdruck["mtime_ns"]:
                raise QuelleVeraendert(f"{plan.datei}: Quelle verändert seit dem Planen")
        with open(lokal["quelle"], "rb") as f:
            for stueck in plan.segmente.strom(f, teil["ab"], teil["bis"]):
                sha.update(stueck)
                yield stueck

    def _teil_senden(self, z: dict, teil: dict) -> None:
        eintrag = z["manifest"]["dateien"][teil["datei"]]
        aes = krypto.teilschluessel(
            bytes.fromhex(z["inhaltsschluessel"]), z["transfer"], schluessel(eintrag), eintrag["plan"]
        )
        kopf = {"transfer": z["transfer"], "datei": schluessel(eintrag), "teil": teil["teil"], "ab": teil["ab"], "bis": teil["bis"]}
        sha = hashlib.sha256()
        groesse = {"n": 0}

        def umschlag() -> Iterator[bytes]:
            for stueck in krypto.verschluesseln(aes, kopf, self._klartext(z, teil, sha)):
                groesse["n"] += len(stueck)
                yield stueck

        url = self.eigen.binary_hochladen(umschlag(), lesen=[self.empfaenger], bezug={"transfer": z["transfer"], "teil": f"{teil['datei']}/{teil['teil']}"})
        wert = sha.hexdigest()
        if teil.get("sha256") and teil["sha256"] != wert:
            # Derselbe Plan muss dieselben Bytes liefern; sonst stimmt etwas mit der Quelle nicht.
            self.eigen.binary_loeschen(url)
            raise RuntimeError(f"Teil {teil['teil']} von {eintrag['name']}: andere Bytes als beim ersten Mal")
        if teil.get("sha256"):
            z["zaehler"]["erneut_hochgeladen"] += 1
        teil.update(status="bereit", url=url, sha256=wert, umschlag=groesse["n"], gemeldet=False)
        z["zaehler"]["hochgeladen"] += 1
        self._sichern(z)
        self._melden(z, teil)

    def _melden(self, z: dict, teil: dict) -> None:
        eintrag = z["manifest"]["dateien"][teil["datei"]]
        self.gegenueber.nachricht_senden(
            self.empfaenger,
            "teilBereit",
            z["transfer"],
            [
                eingabe("datei", schluessel(eintrag)),
                eingabe("teil", teil["teil"]),
                eingabe("ab", teil["ab"]),
                eingabe("bis", teil["bis"]),
                eingabe("sha256", teil["sha256"]),
                eingabe("umschlag", teil["umschlag"]),
                eingabe("binary", teil["url"]),
            ],
        )
        teil["gemeldet"] = True
        teil["gemeldet_um"] = time.time()
        teil["meldungen"] = teil.get("meldungen", 0) + 1
        self._sichern(z)

    # --- Schleife -----------------------------------------------------------------------------------------------

    def fortsetzen(self, z: dict) -> None:
        """Nach einem Neustart: verwaiste Teile löschen, verlorene neu erzeugen, ungemeldete melden."""
        bekannt = {t["url"] for t in z["teile"] if t["status"] == "bereit"}
        for url in self.eigen.binaries_des_transfers(z["transfer"]):
            if url not in bekannt:
                self.eigen.binary_loeschen(url)  # hochgeladen, aber vor dem Sichern abgestürzt
                z["zaehler"]["verwaist_geloescht"] = z["zaehler"].get("verwaist_geloescht", 0) + 1
        for teil in z["teile"]:
            if teil["status"] != "bereit":
                continue
            if self.eigen.binary_groesse(teil["url"]) != teil.get("umschlag"):
                teil["status"] = "offen"  # Binary fehlt oder unvollständig: Teil neu erzeugen (gleiche Bytes)
            elif not teil.get("gemeldet"):
                self._melden(z, teil)
        self._sichern(z)

    def _quittungen(self, transfer: str) -> list[dict]:
        erg = []
        for task in self.eigen.offene_nachrichten("teilQuittung"):
            w = werte(task)
            if w.get("business-key") == transfer:
                erg.append((task, w))
        return erg

    def schritt(self, transfer: str) -> bool:
        """Ein Durchlauf; True, wenn der Transfer abgeschlossen ist."""
        z = self.laden(transfer)
        if z["status"] in ("fertig", "abgebrochen"):
            return True
        namen = {schluessel(e): i for i, e in enumerate(z["manifest"]["dateien"])}
        for task, w in self._quittungen(transfer):
            i = namen.get(w.get("datei"))
            teil = next((t for t in z["teile"] if t["datei"] == i and t["teil"] == w.get("teil")), None)
            if teil and teil["status"] == "bereit" and teil["sha256"] == w.get("sha256"):
                self.eigen.binary_loeschen(teil["url"])
                teil["status"] = "quittiert"
                z["zaehler"]["quittiert"] += 1
                self._sichern(z)
            self.eigen.erledigt(task)
        for teil in z["teile"]:
            if teil["status"] == "bereit" and time.time() - teil.get("gemeldet_um", 0) > self.erneut_melden_s:
                if teil.get("meldungen", 0) >= 3:
                    self.eigen.binary_loeschen(teil["url"])  # Teil neu erzeugen (dieselben Bytes, neues Binary)
                    teil.update(status="offen", meldungen=0)
                else:
                    self._melden(z, teil)
        auf_server = [t for t in z["teile"] if t["status"] == "bereit"]
        z["zaehler"]["max_auf_server"] = max(z["zaehler"]["max_auf_server"], len(auf_server))
        for teil in z["teile"]:
            if len(auf_server) >= self.fenster:
                break
            if teil["status"] == "offen":
                self._teil_senden(z, teil)
                auf_server.append(teil)
                z["zaehler"]["max_auf_server"] = max(z["zaehler"]["max_auf_server"], len(auf_server))
        if all(t["status"] == "quittiert" for t in z["teile"]) and z["status"] == "laeuft":
            liste = {}
            for i, e in enumerate(z["manifest"]["dateien"]):
                h = hashlib.sha256()
                for t in sorted((t for t in z["teile"] if t["datei"] == i), key=lambda t: t["teil"]):
                    h.update(bytes.fromhex(t["sha256"]))
                liste[schluessel(e)] = h.hexdigest()
            self.gegenueber.nachricht_senden(
                self.empfaenger, "transferFertig", transfer, [eingabe("liste", json.dumps(liste))]
            )
            z["status"] = "gesendet"
            z["liste"] = liste
            self._sichern(z)
        if z["status"] == "gesendet":
            for task in self.eigen.offene_nachrichten("transferErgebnis"):
                w = werte(task)
                if w.get("business-key") != transfer:
                    continue
                z["ergebnis"] = json.loads(w["ergebnis"])
                z["status"] = "fertig"
                z["ende"] = time.time()
                z.pop("inhaltsschluessel", None)  # Schlüssel wird nicht mehr gebraucht
                self.eigen.erledigt(task)
                self._sichern(z)
                return True
        self._sichern(z)
        return False

    def laufen(self, transfer: str, takt: float = 0.2, zeitlimit: float | None = None) -> dict:
        self.fortsetzen(self.laden(transfer))
        anfang = time.time()
        while not self.schritt(transfer):
            if zeitlimit and time.time() - anfang > zeitlimit:
                raise TimeoutError(transfer)
            time.sleep(takt)
        return self.laden(transfer)

    def aufraeumen(self, jetzt: float | None = None, nach_s: float = AUFRAEUMEN_NACH_S) -> list[str]:
        """Transfers ohne Fortschritt seit `nach_s`: Teile löschen, Abbruch melden, protokollieren."""
        jetzt = jetzt or time.time()
        erg = []
        for pfad in self.ordner.glob("sender-*.json"):
            z = json.loads(pfad.read_text(encoding="utf-8"))
            if z["status"] in ("fertig", "abgebrochen") or jetzt - z.get("zuletzt", jetzt) < nach_s:
                continue
            for teil in z["teile"]:
                if teil["status"] == "bereit":
                    self.eigen.binary_loeschen(teil["url"])
                    teil["status"] = "geloescht"
            z["status"] = "abgebrochen"
            z.pop("inhaltsschluessel", None)
            try:
                self.gegenueber.nachricht_senden(self.empfaenger, "transferAbbruch", z["transfer"], [])
            except httpx.HTTPError:
                log.warning("Abbruch für %s nicht zugestellt; die Empfängerin räumt selbst auf", z["transfer"])
            self._sichern(z)
            log.warning("Transfer %s nach %.0f s ohne Fortschritt abgebrochen und aufgeräumt", z["transfer"], nach_s)
            erg.append(z["transfer"])
        return erg


# ===================================================================================================== Empfänger


Pruefer = Callable[[Path, list[dict]], dict]  # (Ordner des Präparats, Manifest-Einträge) → Ergebnis der Gegenprobe
Freigabe = Callable[[Path, list[dict], dict], dict]  # (Ordner, Einträge, Gegenprobe) → wohin freigegeben


class Empfaenger:
    def __init__(
        self,
        zustand: Path,
        eingang: Path,
        eigen: DsfKlient,
        absender: dict[str, DsfKlient],
        privat_pem: bytes,
        pruefen: Pruefer | None = None,
        freigeben: Freigabe | None = None,
    ) -> None:
        self.ordner = zustand
        self.eingang = eingang
        self.ordner.mkdir(parents=True, exist_ok=True)
        self.eingang.mkdir(parents=True, exist_ok=True)
        self.eigen = eigen  # eigener Server: eingehende Nachrichten
        self.absender = absender  # Organisation → Klient für deren Server (Binaries lesen, Quittungen senden)
        self.privat_pem = privat_pem
        self.pruefen = pruefen
        self.freigeben = freigeben
        self.zaehler = {"wiederholungen": 0, "teile_verworfen": 0}

    def _pfad(self, transfer: str) -> Path:
        return self.ordner / f"empfaenger-{transfer}.json"

    def laden(self, transfer: str) -> dict:
        return json.loads(self._pfad(transfer).read_text(encoding="utf-8"))

    def _sichern(self, z: dict) -> None:
        z["zuletzt"] = time.time()
        _sichern(self._pfad(z["transfer"]), z)

    def _ziel(self, z: dict, name: str) -> Path:
        eintrag = next(e for e in z["manifest"]["dateien"] if schluessel(e) == name)
        return self.eingang / z["transfer"] / eintrag["praeparat"] / eintrag["name"]

    # --- Nachrichten --------------------------------------------------------------------------------------------

    def schritt(self) -> int:
        """Verarbeitet alle offenen Nachrichten; Rückgabe: Anzahl."""
        n = 0
        for task in self.eigen.offene_nachrichten():
            w = werte(task)
            absender = task.get("requester", {}).get("identifier", {}).get("value", "")
            name = w.get("message-name")
            if name != "transferStart":
                if not self._pfad(w.get("business-key", "")).exists():
                    continue  # Start noch nicht verarbeitet: später erneut
                if name != "transferAbbruch" and self.laden(w["business-key"])["status"] == "abgebrochen":
                    self.eigen.erledigt(task, "cancelled")
                    continue
            try:
                if name == "transferStart":
                    self._start(absender, w)
                elif name == "teilBereit":
                    self._teil(absender, w)
                elif name == "transferFertig":
                    self._fertig(absender, w)
                elif name == "transferAbbruch":
                    self._abbruch(w["business-key"], "vom Sender gemeldet")
                self.eigen.erledigt(task)
            except krypto.EntschluesselnFehler as e:
                self.zaehler["teile_verworfen"] += 1
                log.warning("Teil verworfen (%s); der Sender meldet ihn erneut", e)
                self.eigen.erledigt(task, "failed")
            except httpx.HTTPStatusError as e:
                if e.response.status_code in (404, 410):
                    log.warning("Binary zu %s nicht mehr da; der Sender meldet den Teil neu", name)
                    self.eigen.erledigt(task, "failed")
                else:
                    log.warning("HTTP %s bei %s; nächster Durchlauf versucht es erneut", e.response.status_code, name)
                    continue
            except httpx.HTTPError as e:
                log.warning("Netzfehler bei %s (%s); nächster Durchlauf versucht es erneut", name, e)
                continue
            n += 1
        return n

    def _start(self, absender: str, w: dict) -> None:
        transfer = w["business-key"]
        if self._pfad(transfer).exists():
            return  # doppelt zugestellt
        manifest = json.loads(w["manifest"])
        z = {
            "transfer": transfer,
            "absender": absender,
            "status": "empfaengt",
            "manifest": manifest,
            "kapsel": json.loads(w["kapsel"]),
            "empfangen": {schluessel(e): {} for e in manifest["dateien"]},
            "zaehler": {"teile": 0, "doppelt": 0, "bytes_geladen": 0},
            "start": time.time(),
        }
        for e in manifest["dateien"]:
            ziel = self._ziel(z, schluessel(e))
            ziel.parent.mkdir(parents=True, exist_ok=True)
            with open(ziel, "wb") as f:
                f.truncate(e["groesse"])  # dünn belegt; Teile werden an ihre Stelle geschrieben
        self._sichern(z)

    def _umschlag(self, klient: DsfKlient, url: str, groesse: int) -> Iterator[bytes]:
        """Lädt einen Umschlag bereichsweise; bricht die Verbindung ab, geht es ab dem letzten Byte weiter."""
        pos = 0
        fehler = 0
        while pos < groesse:
            bis = min(pos + LADE_BLOCK, groesse) - 1
            try:
                for stueck in klient.binary_lesen(url, pos, bis):
                    pos += len(stueck)
                    yield stueck
                fehler = 0
            except (httpx.TransportError, httpx.RemoteProtocolError):
                fehler += 1
                self.zaehler["wiederholungen"] += 1
                if fehler > 8:
                    raise
                time.sleep(min(0.5 * 2**fehler, 15.0))

    def _teil(self, absender: str, w: dict) -> None:
        transfer = w["business-key"]
        z = self.laden(transfer)
        name, teil = w["datei"], int(w["teil"])
        klient = self.absender[absender]
        if str(teil) in z["empfangen"][name]:
            z["zaehler"]["doppelt"] += 1  # schon gesichert: nur erneut quittieren
            self._sichern(z)
        else:
            eintrag = next(e for e in z["manifest"]["dateien"] if schluessel(e) == name)
            inhalt = krypto.entkapseln(self.privat_pem, z["kapsel"])
            aes = krypto.teilschluessel(inhalt, transfer, name, eintrag["plan"])
            erwartet = {"transfer": transfer, "datei": name, "teil": teil, "ab": int(w["ab"]), "bis": int(w["bis"])}
            sha = hashlib.sha256()
            ziel = self._ziel(z, name)
            with open(ziel, "r+b") as f:
                f.seek(int(w["ab"]))
                for stueck in krypto.entschluesseln(
                    aes, self._umschlag(klient, w["binary"], int(w["umschlag"])), erwartet
                ):
                    sha.update(stueck)
                    f.write(stueck)
                f.flush()
                os.fsync(f.fileno())
            if sha.hexdigest() != w["sha256"]:
                self.zaehler["teile_verworfen"] += 1
                raise krypto.EntschluesselnFehler(f"Prüfsumme von Teil {teil} ({name}) falsch")
            z["empfangen"][name][str(teil)] = w["sha256"]
            z["zaehler"]["teile"] += 1
            z["zaehler"]["bytes_geladen"] += int(w["umschlag"])
            self._sichern(z)
        klient.nachricht_senden(
            absender,
            "teilQuittung",
            transfer,
            [eingabe("datei", name), eingabe("teil", teil), eingabe("sha256", w["sha256"])],
        )

    def _fertig(self, absender: str, w: dict) -> None:
        transfer = w["business-key"]
        z = self.laden(transfer)
        liste = json.loads(w["liste"])
        ergebnis = {"dateien": {}, "praeparate": {}}
        for e in z["manifest"]["dateien"]:
            empfangen = z["empfangen"][schluessel(e)]
            h = hashlib.sha256()
            for t in range(e["teile"]):
                h.update(bytes.fromhex(empfangen[str(t)]))
            voll = hashlib.sha256()
            with open(self._ziel(z, schluessel(e)), "rb") as f:
                for stueck in iter(lambda: f.read(8 * 1024 * 1024), b""):
                    voll.update(stueck)
            ergebnis["dateien"][schluessel(e)] = {
                "liste_stimmt": h.hexdigest() == liste[schluessel(e)],
                "sha256": voll.hexdigest(),
                "groesse": e["groesse"],
            }
        alles_da = all(d["liste_stimmt"] for d in ergebnis["dateien"].values())
        for praeparat in sorted({e["praeparat"] for e in z["manifest"]["dateien"]}):
            eintraege = [e for e in z["manifest"]["dateien"] if e["praeparat"] == praeparat]
            ordner = self.eingang / transfer / praeparat
            probe = self.pruefen(ordner, eintraege) if (self.pruefen and alles_da) else {"bestanden": alles_da}
            if alles_da and probe.get("bestanden") and self.freigeben:
                ort = self.freigeben(ordner, eintraege, probe)
                status = "freigegeben"
            else:
                ort, status = {}, "gesperrt"
            ergebnis["praeparate"][praeparat] = {"status": status, "gegenprobe": probe, "ablage": ort}
        z["status"] = "fertig"
        z["ergebnis"] = ergebnis
        z["ende"] = time.time()
        self._sichern(z)
        self.absender[absender].nachricht_senden(
            absender, "transferErgebnis", transfer, [eingabe("ergebnis", json.dumps(ergebnis, ensure_ascii=False))]
        )

    def _abbruch(self, transfer: str, grund: str) -> None:
        if not self._pfad(transfer).exists():
            return
        z = self.laden(transfer)
        if z["status"] == "fertig":
            return
        for e in z["manifest"]["dateien"]:
            self._ziel(z, schluessel(e)).unlink(missing_ok=True)
        z["status"] = "abgebrochen"
        z["grund"] = grund
        self._sichern(z)
        log.warning("Transfer %s abgebrochen (%s); unvollständige Dateien gelöscht", transfer, grund)

    def aufraeumen(self, jetzt: float | None = None, nach_s: float = AUFRAEUMEN_NACH_S) -> list[str]:
        jetzt = jetzt or time.time()
        erg = []
        for pfad in self.ordner.glob("empfaenger-*.json"):
            z = json.loads(pfad.read_text(encoding="utf-8"))
            if z["status"] == "empfaengt" and jetzt - z.get("zuletzt", jetzt) >= nach_s:
                self._abbruch(z["transfer"], f"{nach_s:.0f} s ohne Fortschritt")
                erg.append(z["transfer"])
        return erg

    def laufen(self, takt: float = 0.2, bis: Callable[[], bool] | None = None) -> None:
        while not (bis and bis()):
            try:
                if self.schritt() == 0:
                    time.sleep(takt)
            except httpx.HTTPError as e:
                # eigener Server oder Netz kurz weg: Nachrichten bleiben offen und kommen im nächsten Durchlauf
                log.warning("Netzfehler beim Abholen (%s); neuer Versuch in 2 s", type(e).__name__)
                time.sleep(2.0)
