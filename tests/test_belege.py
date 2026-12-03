"""Werkzeuge für Belege: ein Durchgang Ende zu Ende aus den Zustandsdateien, Hilfen des Messprotokolls."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

WERKZEUGE = Path(__file__).resolve().parents[1] / "werkzeuge"
sys.path.insert(0, str(WERKZEUGE))

import durchgang_belegen  # noqa: E402
import protokoll  # noqa: E402


def test_pfade_gehoeren_zum_praeparat():
    g = durchgang_belegen._gehoert
    assert g("aperio/CMU-1.svs", "aperio/CMU-1.svs")
    assert g("mirax/CMU-1-Saved-1_16/Data0000.dat", "mirax/CMU-1-Saved-1_16.mrxs")
    assert g("dicom/1.2.3/4.dcm", "dicom/1.2.3")
    assert not g("aperio/CMU-1-Small-Region.svs", "aperio/CMU-1.svs")


def _zustand(arbeit: Path) -> None:
    za, zb = arbeit / "standort-a" / "zustand", arbeit / "standort-b" / "zustand"
    za.mkdir(parents=True)
    zb.mkdir(parents=True)
    (za / "workbench-K1.json").write_text(json.dumps({
        "kohorte": "K1", "durch": "forschung.test", "am": "2026-12-03T18:53:50Z", "cases": 2, "slides": 2, "sekunden": 2.9,
        "faelle": [{"befund": "B1", "case": "c1", "slides": [{"slide": "s1", "main_path": "/data/aperio/CMU-1.svs"}]},
                   {"befund": "B2", "case": "c2", "slides": [{"slide": "s2", "main_path": "/data/dicom/1.2.3"}]}],
    }), encoding="utf-8")
    (za / "sender-t1.json").write_text(json.dumps({
        "transfer": "t1", "status": "fertig", "start": 1796324160.0, "ende": 1796324250.0,
        "zaehler": {"hochgeladen": 3, "erneut_hochgeladen": 0, "quittiert": 3, "max_auf_server": 2},
        "lokal": [{"quelle": "/wsi/aperio/CMU-1.svs"}, {"quelle": "/wsi/dicom/1.2.3/a.dcm"}, {"quelle": "/wsi/dicom/1.2.3/b.dcm"}],
        "teile": [{"url": "https://dsf.standort-a.test/fhir/Binary/x#DocumentReference/y"}],
    }), encoding="utf-8")
    (zb / "empfaenger-t1.json").write_text(json.dumps({
        "zaehler": {"teile": 3, "doppelt": 0},
        "ergebnis": {"dateien": {"a": {"liste_stimmt": True}, "b": {"liste_stimmt": True}, "c": {"liste_stimmt": True}},
                     "praeparate": {"P1": {"status": "freigegeben", "gegenprobe": {"bestanden": True}},
                                    "P2": {"status": "freigegeben", "gegenprobe": {"bestanden": True},
                                           "ablage": {"dicomweb": {"instanzen": 2}}}}},
    }), encoding="utf-8")
    (arbeit / "app.json").write_text(json.dumps({"datum": "2026-12-03T18:53:56+0000", "status": "COMPLETED", "slide": "s1",
                                                 "app": "a", "eingaben": [], "ausgaben": [],
                                                 "sekunden_run_bis_completed": 1.1, "ausgaben_geprueft": True}), encoding="utf-8")


def test_durchgang_aus_zustaenden(tmp_path):
    _zustand(tmp_path / "arbeit")
    ziel = tmp_path / "durchgang.json"
    subprocess.run([sys.executable, str(WERKZEUGE / "durchgang_belegen.py"), "--arbeit", str(tmp_path / "arbeit"),
                    "--app", str(tmp_path / "arbeit" / "app.json"), "--ergebnis", str(ziel)], check=True, capture_output=True)
    e = json.loads(ziel.read_text(encoding="utf-8"))
    assert e["reihenfolge"] and e["app"]["slide_aus_der_uebergabe"]
    assert e["transfer"]["praeparate"] == 2 and e["transfer"]["dateien"] == 3
    assert e["ziel"] == {"teile_empfangen": 3, "doppelt_gemeldet": 0, "dateien_liste_stimmt": 3, "dateien": 3,
                         "gegenprobe2_bestanden": 2, "freigegeben": 2, "praeparate": 2, "dicom_instanzen_im_archiv": 2}
    assert e["transfer"]["dsf_server_des_senders"] == ["https://dsf.standort-a.test"]


def test_protokoll_hilfen():
    assert protokoll._merkmal({"tag": "BREAST", "mappings": {"DE": "Brust", "EN": "Breast"}}) == "Brust"
    assert protokoll._merkmal("HE") == "HE"
    # Sommerzeit endet am letzten Sonntag im Oktober um 1:00 UTC
    assert protokoll.deutsche_zeit("2026-10-25T00:30:00Z").hour == 2
    assert protokoll.deutsche_zeit("2026-10-25T01:30:00Z").hour == 2
    assert protokoll.deutsche_zeit("2026-12-03T18:53:50Z").hour == 19
