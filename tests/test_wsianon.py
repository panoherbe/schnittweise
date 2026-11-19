"""Plan aus WSI-Anon (aufzeichnende Dateischicht): Original unverändert, Label und Übersicht weg."""

from __future__ import annotations

import hashlib
import io

import pytest

from schnittweise.formate import wsianon
from schnittweise.plan import PlanSicht
from schnittweise.pseudonymdienst import Pseudonymdienst
from tests.hilfen import SVS_KLAR, svs_objekttraeger

pytestmark = pytest.mark.skipif(not wsianon.verfuegbar(), reason="libwsianon-plan.so nicht gebaut")


def test_svs_plan_original_bleibt(tmp_path):
    quelle = tmp_path / "E26-004711-A1-HE.svs"
    svs_objekttraeger(quelle)
    vorher = hashlib.sha256(quelle.read_bytes()).hexdigest()
    geplant, psn = wsianon.WsiAnonPlaner().planen(quelle, Pseudonymdienst(b"testschluessel-nur-fuer-tests"))
    assert hashlib.sha256(quelle.read_bytes()).hexdigest() == vorher  # WSI-Anon hat nichts geschrieben
    (g,) = geplant
    assert g.plan.ersetzungen, "WSI-Anon hat nichts geändert"
    assert g.plan.datei == f"{psn['objekttraeger']}.svs"
    s = PlanSicht(quelle, g.plan)
    roh = io.BufferedReader(s).read()
    s.close()
    for schluessel in ("Filename", "User", "Barcode", "ScanScope ID"):
        assert SVS_KLAR[schluessel].encode() not in roh, schluessel
    openslide = pytest.importorskip("openslide")
    aus = tmp_path / "aus.svs"
    aus.write_bytes(roh)
    with openslide.OpenSlide(str(aus)) as o:
        assert "label" not in o.associated_images and "macro" not in o.associated_images


def test_gelesene_bytes_enthalten_wsianon(tmp_path):
    """Was WSI-Anon aus dem Original liest, zählt die Dateischicht mit; gelesen_bytes enthält es."""
    quelle = tmp_path / "E26-004711-A1-HE.svs"
    svs_objekttraeger(quelle)
    planer = wsianon.WsiAnonPlaner()
    aufzeichnung = planer._aufzeichnen(quelle.resolve())
    wsianon_gelesen = sum(v["gelesen"] for v in aufzeichnung.values())
    assert wsianon_gelesen > 0
    geplant, _ = planer.planen(quelle, Pseudonymdienst(b"testschluessel-nur-fuer-tests"))
    (g,) = geplant
    assert g.plan.gelesen_bytes >= wsianon_gelesen


def test_unbekanntes_format(tmp_path):
    p = tmp_path / "nichts.svs"
    p.write_bytes(b"kein Bild" * 100)
    with pytest.raises(wsianon.WsiAnonFehler):
        wsianon.WsiAnonPlaner().planen(p, Pseudonymdienst(b"testschluessel-nur-fuer-tests"))
