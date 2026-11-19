"""TIFF/SVS: Label und Übersicht gelöst und gelöscht, Beschreibung pseudonymisiert, Kacheln unverändert."""

from __future__ import annotations

import io

import numpy as np
import pytest
import tifffile

from schnittweise.formate.tiff import planen
from schnittweise.plan import PlanSicht
from schnittweise.pseudonymdienst import Pseudonymdienst
from tests.hilfen import SVS_KLAR, svs_objekttraeger


@pytest.fixture(params=[False, True], ids=["tiff", "bigtiff"])
def svs(tmp_path, request):
    pfad = tmp_path / "E26-004711-A1-HE.svs"
    ebenen = svs_objekttraeger(pfad, bigtiff=request.param)
    plan, psn = planen(pfad, Pseudonymdienst(b"testschluessel-nur-fuer-tests"))
    return pfad, ebenen, plan, psn


def _ausgabe(pfad, plan) -> bytes:
    s = PlanSicht(pfad, plan)
    roh = io.BufferedReader(s).read()
    s.close()
    return roh


def test_seiten_und_kacheln(svs):
    pfad, ebenen, plan, psn = svs
    roh = _ausgabe(pfad, plan)
    with tifffile.TiffFile(io.BytesIO(roh)) as tif:
        assert len(tif.pages) == 3  # Ebene 0, Vorschau, Ebene 1; Label und Übersicht gelöst
        assert np.array_equal(tif.pages[0].asarray(), ebenen["ebene0"])
        assert np.array_equal(tif.pages[2].asarray(), ebenen["ebene1"])
        beschreibung = tif.pages[0].description
        assert f"Filename = {psn['objekttraeger']}" in beschreibung
        assert "MPP = 0.5" in beschreibung and "AppMag = 20" in beschreibung
        assert 306 not in tif.pages[0].tags or not str(tif.pages[0].tags[306].value).strip("\0 ")
    assert plan.datei == f"{psn['objekttraeger']}.svs"


def test_keine_kennung_im_ausgabestrom(svs):
    pfad, _, plan, _ = svs
    roh = _ausgabe(pfad, plan)
    for wert in SVS_KLAR.values():
        assert wert.encode() not in roh, wert
    assert b"label 200x100" not in roh and b"macro 400x200" not in roh


def test_label_und_uebersicht_genullt(svs):
    pfad, ebenen, plan, _ = svs
    roh = _ausgabe(pfad, plan)
    with tifffile.TiffFile(pfad) as orig:
        for seite in orig.pages[3:]:
            for ab, n in zip(seite.dataoffsets, seite.databytecounts):
                assert roh[ab : ab + n] == b"\0" * n
    assert any("Labelbild entfernt" in h for h in plan.hinweise)
    assert any("Übersichtsbild entfernt" in h for h in plan.hinweise)


def test_openslide_oeffnet_ausgabe(svs, tmp_path):
    openslide = pytest.importorskip("openslide")
    pfad, ebenen, plan, psn = svs
    ziel = tmp_path / "ausgabe.svs"
    ziel.write_bytes(_ausgabe(pfad, plan))
    with openslide.OpenSlide(str(ziel)) as s:
        assert s.properties.get("openslide.vendor") == "aperio"
        assert "label" not in s.associated_images and "macro" not in s.associated_images
        assert s.properties.get("aperio.Filename") == psn["objekttraeger"]
        for k in ("aperio.Date", "aperio.Time", "aperio.User", "aperio.ScanScope ID", "aperio.Barcode"):
            assert k not in s.properties
        kachel = np.asarray(s.read_region((256, 256), 0, (64, 64)).convert("RGB"))
        assert np.array_equal(kachel, ebenen["ebene0"][256:320, 256:320])
