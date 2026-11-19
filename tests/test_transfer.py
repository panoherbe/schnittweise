"""Transfer Ende zu Ende mit zwei DSF-Stellvertretern: Teile, Quittung, Löschen, Wiederaufnahme, Aufräumen."""

from __future__ import annotations

import io
import socket
import threading
import time

import pytest
import uvicorn

from schnittweise import krypto
from schnittweise.dienste.dsf_stellvertreter import app_erzeugen
from schnittweise.dsf import DsfKlient, Standort
from schnittweise.formate.dicom import planen_serie
from schnittweise.plan import Ersetzung, Plan, PlanSicht, QuelleVeraendert, fingerabdruck
from schnittweise.pseudonymdienst import Pseudonymdienst
from schnittweise.transfer import Empfaenger, QuellDatei, Sender
from tests.hilfen import dicom_objekttraeger


def _frei() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server(threading.Thread):
    def __init__(self, app, port: int) -> None:
        super().__init__(daemon=True)
        self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))

    def run(self) -> None:
        self.server.run()

    def stoppen(self) -> None:
        self.server.should_exit = True
        self.join(5)


@pytest.fixture
def standorte(tmp_path):
    orgs = {"standort-a.test": "schluessel-a", "standort-b.test": "schluessel-b"}
    pa, pb = _frei(), _frei()
    a = Standort("standort-a.test", f"http://127.0.0.1:{pa}/fhir", "schluessel-a")
    b = Standort("standort-b.test", f"http://127.0.0.1:{pb}/fhir", "schluessel-b")
    sa = Server(app_erzeugen(tmp_path / "dsf-a", a.basis, a.organisation, orgs), pa)
    sb = Server(app_erzeugen(tmp_path / "dsf-b", b.basis, b.organisation, orgs), pb)
    sa.start()
    sb.start()
    for port in (pa, pb):
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), 0.1).close()
                break
            except OSError:
                time.sleep(0.05)
    yield a, b
    sa.stoppen()
    sb.stoppen()


def _dateien(tmp_path):
    """Eine DICOM-Serie und eine Datei mit Füllung, Einfügung und Anhang."""
    dienst = Pseudonymdienst(b"testschluessel-nur-fuer-tests")
    dicom_objekttraeger(tmp_path / "dicom")
    serie = planen_serie(sorted((tmp_path / "dicom").glob("*.dcm")), dienst)
    dateien = [QuellDatei(q, p, serie.pseudonyme["objekttraeger"], "dicom") for q, p in serie.plaene]
    roh = tmp_path / "beispiel.bin"
    roh.write_bytes(bytes(range(256)) * 300)
    ers = (Ersetzung(10, 2010, fuell=0, grund="Label"), Ersetzung(5000, 5000, neu=b"NEU" * 50))
    plan = Plan("beispiel.bin", roh.stat().st_size, ers, format="Test")
    plan.fingerabdruck = fingerabdruck(roh, plan.ersetzungen)
    dateien.append(QuellDatei(roh, plan, "PSN-S-TEST", "test"))
    return dateien


def _erwartet(d: QuellDatei) -> bytes:
    s = PlanSicht(d.quelle, d.plan)
    daten = io.BufferedReader(s).read()
    s.close()
    return daten


_SCHLUESSEL: dict = {}


def _aufbau(tmp_path, a, b, teilgroesse=1000):
    # Der Schlüssel der Empfängerin bleibt über Neustarts gleich (im Betrieb: Zertifikat der Organisation)
    privat, oeffentlich = _SCHLUESSEL.setdefault(str(tmp_path), krypto.schluesselpaar_erzeugen("ec"))
    sender = Sender(
        tmp_path / "zustand-a", DsfKlient(a, a), DsfKlient(b, a), b.organisation, teilgroesse=teilgroesse,
        erneut_melden_s=2.0,
    )
    gepruefte = []
    empf = Empfaenger(
        tmp_path / "zustand-b",
        tmp_path / "eingang-b",
        DsfKlient(b, b),
        {a.organisation: DsfKlient(a, b)},
        privat,
        pruefen=lambda ordner, eintraege: {"bestanden": True, "dateien": len(eintraege)},
        freigeben=lambda ordner, eintraege, probe: gepruefte.append(ordner) or {"ordner": str(ordner)},
    )
    return sender, empf, oeffentlich


def _empfangen_im_hintergrund(empf: Empfaenger, stopp: threading.Event) -> threading.Thread:
    t = threading.Thread(target=empf.laufen, kwargs={"takt": 0.02, "bis": stopp.is_set}, daemon=True)
    t.start()
    return t


def test_ende_zu_ende(tmp_path, standorte):
    a, b = standorte
    dateien = _dateien(tmp_path)
    sender, empf, oeffentlich = _aufbau(tmp_path, a, b)
    stopp = threading.Event()
    faden = _empfangen_im_hintergrund(empf, stopp)
    transfer = sender.starten(dateien, oeffentlich)
    z = sender.laufen(transfer, takt=0.02, zeitlimit=120)
    stopp.set()
    faden.join(5)
    assert z["status"] == "fertig"
    assert z["zaehler"]["max_auf_server"] <= 2
    stand = DsfKlient(a, a).stand()
    assert stand["binary_max_gleichzeitig"] <= 2 and stand["binaries_jetzt"] == 0
    assert stand["binary_angelegt"] == stand["binary_geloescht"] == len(z["teile"])
    ze = empf.laden(transfer)
    for d in dateien:
        ziel = tmp_path / "eingang-b" / transfer / d.praeparat / d.plan.datei
        assert ziel.read_bytes() == _erwartet(d), d.plan.datei
        assert ze["ergebnis"]["dateien"][f"{d.praeparat}/{d.plan.datei}"]["liste_stimmt"]
    assert all(p["status"] == "freigegeben" for p in z["ergebnis"]["praeparate"].values())
    assert "inhaltsschluessel" not in z


def test_wiederaufnahme_nach_absturz(tmp_path, standorte):
    a, b = standorte
    dateien = _dateien(tmp_path)
    sender, empf, oeffentlich = _aufbau(tmp_path, a, b)
    stopp = threading.Event()
    faden = _empfangen_im_hintergrund(empf, stopp)
    transfer = sender.starten(dateien, oeffentlich)
    # Sender „stürzt ab“, sobald einige Teile quittiert sind; Empfängerin ebenso
    for _ in range(2000):
        sender.schritt(transfer)
        if sender.laden(transfer)["zaehler"]["quittiert"] >= 7:
            break
        time.sleep(0.01)
    stopp.set()
    faden.join(5)
    vorher = sender.laden(transfer)
    quittiert_vorher = {(t["datei"], t["teil"]) for t in vorher["teile"] if t["status"] == "quittiert"}
    # Neustart beider Seiten mit frischen Objekten (nur der gesicherte Zustand zählt)
    sender2, empf2, _ = _aufbau(tmp_path, a, b)
    stopp2 = threading.Event()
    faden2 = _empfangen_im_hintergrund(empf2, stopp2)
    z = sender2.laufen(transfer, takt=0.02, zeitlimit=120)
    stopp2.set()
    faden2.join(5)
    assert z["status"] == "fertig"
    assert z["zaehler"]["erneut_hochgeladen"] <= 2  # höchstens das Fenster, nie ein quittierter Teil
    assert quittiert_vorher <= {(t["datei"], t["teil"]) for t in z["teile"] if t["status"] == "quittiert"}
    for d in dateien:
        ziel = tmp_path / "eingang-b" / transfer / d.praeparat / d.plan.datei
        assert ziel.read_bytes() == _erwartet(d)


def test_gleiche_dateinamen_in_zwei_praeparaten(tmp_path, standorte):
    """Zwei DICOM-Serien heißen beide volume-00.dcm usw.; jede muss in ihr eigenes Präparat (Fehler vom 18.11.2026)."""
    a, b = standorte
    dienst = Pseudonymdienst(b"testschluessel-nur-fuer-tests")
    dateien = []
    for n in ("eins", "zwei"):
        dicom_objekttraeger(tmp_path / n)
        serie = planen_serie(sorted((tmp_path / n).glob("*.dcm")), dienst)
        dateien += [QuellDatei(q, p, f"PSN-S-{n.upper()}", "dicom") for q, p in serie.plaene]
    assert len({d.plan.datei for d in dateien}) < len(dateien)  # Namen wiederholen sich wirklich
    sender, empf, oeffentlich = _aufbau(tmp_path, a, b)
    stopp = threading.Event()
    faden = _empfangen_im_hintergrund(empf, stopp)
    transfer = sender.starten(dateien, oeffentlich)
    z = sender.laufen(transfer, takt=0.02, zeitlimit=120)
    stopp.set()
    faden.join(5)
    assert z["status"] == "fertig" and z["zaehler"]["erneut_hochgeladen"] == 0
    for d in dateien:
        ziel = tmp_path / "eingang-b" / transfer / d.praeparat / d.plan.datei
        assert ziel.read_bytes() == _erwartet(d)


def test_aufraeumen_nach_abbruch(tmp_path, standorte):
    a, b = standorte
    dateien = _dateien(tmp_path)
    sender, empf, oeffentlich = _aufbau(tmp_path, a, b)
    transfer = sender.starten(dateien, oeffentlich)
    empf.schritt()  # Start verarbeitet, Zieldateien angelegt
    sender.schritt(transfer)  # zwei Teile liegen auf dem Server
    assert DsfKlient(a, a).stand()["binaries_jetzt"] == 2
    assert sender.aufraeumen(nach_s=0) == [transfer]
    assert DsfKlient(a, a).stand()["binaries_jetzt"] == 0
    empf.schritt()  # Abbruch-Nachricht: unvollständige Dateien weg
    assert empf.laden(transfer)["status"] == "abgebrochen"
    assert not any((tmp_path / "eingang-b" / transfer).rglob("*.dcm"))


def test_verwaister_teil_wird_beim_neustart_geloescht(tmp_path, standorte):
    """Absturz nach dem Upload, vor dem Sichern: der Teil liegt auf dem Server, der Zustand kennt ihn nicht."""
    a, b = standorte
    dateien = _dateien(tmp_path)
    sender, empf, oeffentlich = _aufbau(tmp_path, a, b)
    transfer = sender.starten(dateien, oeffentlich)
    sender.schritt(transfer)  # zwei Teile liegen auf dem Server
    eigen = DsfKlient(a, a)
    eigen.binary_hochladen(iter([b"verwaist"]), lesen=[b.organisation], bezug={"transfer": transfer, "teil": "0/9"})
    assert eigen.stand()["binaries_jetzt"] == 3
    sender2, _, _ = _aufbau(tmp_path, a, b)
    z = sender2.laden(transfer)
    sender2.fortsetzen(z)
    assert eigen.stand()["binaries_jetzt"] == 2
    assert sender2.laden(transfer)["zaehler"]["verwaist_geloescht"] == 1


def test_veraenderte_quelle_bricht_ab(tmp_path, standorte):
    a, b = standorte
    dateien = _dateien(tmp_path)
    sender, empf, oeffentlich = _aufbau(tmp_path, a, b)
    transfer = sender.starten(dateien[-1:], oeffentlich)
    empf.schritt()
    quelle = dateien[-1].quelle
    roh = bytearray(quelle.read_bytes())
    roh[20] ^= 0xFF  # im ersetzten Bereich (Label)
    quelle.write_bytes(bytes(roh))
    with pytest.raises(QuelleVeraendert):
        sender.schritt(transfer)


def test_verfaelschter_teil_wird_abgelehnt():
    schluessel = bytes(32)
    kopf = {"transfer": "t", "datei": "d", "teil": 3, "ab": 0, "bis": 5}
    umschlag = bytearray(b"".join(krypto.verschluesseln(schluessel, kopf, iter([b"hallo welt"]))))
    assert b"".join(krypto.entschluesseln(schluessel, iter([bytes(umschlag)]), kopf)) == b"hallo welt"
    umschlag[-20] ^= 1
    with pytest.raises(krypto.EntschluesselnFehler):
        b"".join(krypto.entschluesseln(schluessel, iter([bytes(umschlag)]), kopf))
    with pytest.raises(krypto.EntschluesselnFehler):  # vertauschter Teil
        b"".join(krypto.entschluesseln(schluessel, iter([bytes(umschlag)]), dict(kopf, teil=4)))


@pytest.mark.parametrize("art", ["rsa", "ec"])
def test_kapsel(art):
    privat, oeffentlich = krypto.schluesselpaar_erzeugen(art)
    inhalt = bytes(range(32))
    assert krypto.entkapseln(privat, krypto.kapseln(oeffentlich, inhalt)) == inhalt
