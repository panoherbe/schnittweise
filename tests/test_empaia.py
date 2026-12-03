"""Brücke zur EMPAIA-Plattform: Abbildung Befund → Case, Objektträger → Slide mit Tags, Ort und ID-Mapper."""

from __future__ import annotations

import json

import httpx

from schnittweise.empaia import Bruecke, dateipfad


def _objekttraeger():
    return [
        {"id": "o1", "kennung": "SIM-S-1", "befund": "r1", "befunddatum": "2026-11-16", "diagnose": "C50.4", "faerbung": "HE",
         "block": "b1", "bild": {"art": "datei", "pfad": "aperio/CMU-1.svs"}},
        {"id": "o2", "kennung": "SIM-S-2", "befund": "r1", "befunddatum": "2026-11-16", "diagnose": "C50.4", "faerbung": "Ki-67",
         "block": "b1", "bild": {"art": "dicomweb", "serie": "1.2.3", "studie": "1.2"}},
        {"id": "o3", "kennung": "SIM-S-3", "befund": "r2", "befunddatum": "2024-01-02", "diagnose": "C61", "faerbung": "HE",
         "block": "b2", "bild": None},
    ]


def test_uebergabe_ohne_aenderung_an_empaia(tmp_path):
    (tmp_path / "dicom" / "1.2.3").mkdir(parents=True)
    anfragen: list[tuple[str, dict]] = []

    def antwort(req: httpx.Request) -> httpx.Response:
        daten = json.loads(req.content)
        anfragen.append((req.url.path, daten))
        if req.url.path.endswith("/private/v3/cases"):
            return httpx.Response(200, json={"id": f"case-{len(anfragen)}"})
        if req.url.path.endswith("/private/v3/slides"):
            return httpx.Response(200, json={"id": f"slide-{len(anfragen)}", "main_path": daten["main_path"]})
        return httpx.Response(200, json={})

    b = Bruecke("http://mds", "http://idm", "http://medical-data-service:8000", "org", "pathologist")
    b.http = httpx.Client(transport=httpx.MockTransport(antwort), headers={"organization-id": "org"})
    erg = b.uebergeben(_objekttraeger(), tmp_path, "K1")
    assert (erg["cases"], erg["slides"], erg["ohne_bild"]) == (1, 2, 1)  # o3 ohne Bild: kein leerer Slide
    wege = [p for p, _ in anfragen]
    assert wege == ["/private/v3/cases", "/v1/cases", "/private/v3/slides", "/v1/slides", "/private/v3/slides", "/v1/slides"]
    case = anfragen[0][1]
    assert case["indication"] == "ICCR_CARCINOMA_OF_BREAST" and case["procedure"] == "RESECTION"
    s1, s2 = anfragen[2][1], anfragen[4][1]
    assert (s1["tissue"], s1["stain"], s1["main_path"]) == ("BREAST", "H_AND_E", "/data/aperio/CMU-1.svs")
    assert (s2["stain"], s2["main_path"]) == ("KI67", "/data/dicom/1.2.3")
    assert anfragen[3][1] == {"mds_url": "http://medical-data-service:8000", "empaia_id": "slide-3", "local_id": "SIM-S-1"}


def test_dateipfad(tmp_path):
    (tmp_path / "dicom" / "9.9").mkdir(parents=True)
    assert dateipfad({"art": "datei", "pfad": "mirax/x.mrxs"}, tmp_path) == "mirax/x.mrxs"
    assert dateipfad({"art": "dicomweb", "serie": "1.1", "studie": "9.9"}, tmp_path) == "dicom/9.9"
    assert dateipfad({"art": "dicomweb", "serie": "1.1", "studie": "2.2"}, tmp_path) is None
    assert dateipfad(None, tmp_path) is None


def test_dicomweb_verweis_statt_kopie(tmp_path):
    """DICOM WSI ohne Kopie: eine Verweisdatei mit Archiv und UIDs, die das Plug-in der Plattform liest."""
    bild = {"art": "dicomweb", "serie": "1.2.3", "studie_uid": "1.2", "dicomweb": "http://archiv-a:8080/dcm4chee-arc/aets/KAAPANA/rs/"}
    pfad = dateipfad(bild, tmp_path, "dicomweb")
    assert pfad == "dicomweb/1.2.3.dcmweb"
    verweis = json.loads((tmp_path / pfad).read_text())
    assert verweis == {"basis": "http://archiv-a:8080/dcm4chee-arc/aets/KAAPANA/rs", "studie": "1.2", "serie": "1.2.3"}
    assert (tmp_path / pfad).stat().st_size < 400  # keine Bilddaten
    assert dateipfad(bild, tmp_path, "spiegel") is None  # ohne Spiegelordner kein Pfad

