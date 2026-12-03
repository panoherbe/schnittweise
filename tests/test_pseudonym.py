"""Pseudonymdienst (simuliert): gleich bleibend, je Standortschlüssel verschieden, Linkage über die Ebenen."""

from __future__ import annotations

import json
import re

from schnittweise.pseudonymdienst import Pseudonymdienst


def test_gleiche_eingabe_gleiches_pseudonym_auch_nach_neustart(tmp_path):
    a = Pseudonymdienst(b"0123456789abcdef0123", tmp_path)
    b = Pseudonymdienst(b"0123456789abcdef0123", tmp_path)  # neuer Prozess, derselbe Schlüssel
    assert a.pseudonym("patient", "SIM-P-0000001") == b.pseudonym("patient", "SIM-P-0000001")
    assert a.uid("1.2.3.4") == b.uid("1.2.3.4")


def test_anderer_standortschluessel_andere_pseudonyme(tmp_path):
    a = Pseudonymdienst(b"0123456789abcdef0123")
    b = Pseudonymdienst(b"fedcba98765432100123")
    assert a.pseudonym("objekttraeger", "S-1") != b.pseudonym("objekttraeger", "S-1")


def test_linkage_zwei_objekttraeger_einer_person(tmp_path):
    d = Pseudonymdienst(b"0123456789abcdef0123", tmp_path)
    p1 = d.pseudonym("patient", "SIM-P-0000007")  # Objektträger 1
    p2 = d.pseudonym("patient", "SIM-P-0000007")  # Objektträger 2 derselben Person
    s1, s2 = d.pseudonym("objekttraeger", "S-7-1"), d.pseudonym("objekttraeger", "S-7-2")
    assert p1 == p2 and s1 != s2
    assert re.fullmatch(r"PSN-P-[0-9A-HJKMNP-TV-Z]{10}", p1) and re.fullmatch(r"PSN-S-[0-9A-HJKMNP-TV-Z]{10}", s1)


def test_zuordnung_nur_beim_dienst(tmp_path):
    d = Pseudonymdienst(b"0123456789abcdef0123", tmp_path / "dienst")
    psn = d.pseudonym("probe", "B-1")
    zeilen = [json.loads(z) for z in (tmp_path / "dienst" / "zuordnung.jsonl").read_text().splitlines()]
    assert zeilen == [{"ebene": "probe", "klartext": "B-1", "pseudonym": psn}]


def test_neue_dicom_uid_gueltig():
    u = Pseudonymdienst(b"0123456789abcdef0123").uid("1.2.840.113619.2.55.3.1")
    assert u.startswith("2.25.") and len(u) <= 64 and re.fullmatch(r"[0-9.]+", u)
