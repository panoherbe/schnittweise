"""Änderungsplan: Strom, Datei-Sicht, Grenzen, Fingerabdruck."""

from __future__ import annotations

import hashlib
import io

import pytest

from schnittweise.plan import (
    Ersetzung,
    Plan,
    PlanFehler,
    PlanSicht,
    QuelleVeraendert,
    fingerabdruck,
    pruefe_quelle,
)


def _anwenden(original: bytes, ersetzungen: list[Ersetzung]) -> bytes:
    """Referenz: die Ausgabe ganz im Speicher bauen (nur für kleine Tests)."""
    aus, pos = b"", 0
    for e in sorted(ersetzungen, key=lambda e: (e.start, e.ende)):
        aus += original[pos : e.start] + e.bytes_neu()
        pos = e.ende
    return aus + original[pos:]


@pytest.fixture
def original(tmp_path):
    daten = bytes(range(256)) * 400  # 102.400 Bytes
    p = tmp_path / "original.bin"
    p.write_bytes(daten)
    return p, daten


def _plan(pfad, daten, ersetzungen):
    plan = Plan("aus.bin", len(daten), tuple(ersetzungen))
    plan.fingerabdruck = fingerabdruck(pfad, plan.ersetzungen)
    return plan


def test_strom_gleich_referenz_bei_jeder_blockgroesse(original):
    pfad, daten = original
    ers = [
        Ersetzung(0, 10, neu=b"KOPF-LAENGER-ALS-ZUVOR"),  # länger
        Ersetzung(500, 1500, fuell=0, grund="Label"),  # Füllung
        Ersetzung(2000, 2000, neu=b"EINGEFUEGT"),  # Einfügung
        Ersetzung(3000, 3100, neu=b"kurz"),  # kürzer
        Ersetzung(len(daten), len(daten), neu=b"ANHANG"),  # am Ende
    ]
    plan = _plan(pfad, daten, ers)
    erwartet = _anwenden(daten, ers)
    assert plan.groesse_ziel == len(erwartet)
    for block in (1, 7, 4096, 1 << 20):
        with open(pfad, "rb") as f:
            assert b"".join(plan.segmente.strom(f, block=block)) == erwartet


def test_beliebige_bereiche_und_sicht(original):
    pfad, daten = original
    ers = [Ersetzung(100, 200, neu=b"x" * 7), Ersetzung(90000, 90010, fuell=255)]
    plan = _plan(pfad, daten, ers)
    erwartet = _anwenden(daten, ers)
    with open(pfad, "rb") as f:
        for ab, n in [(0, 1), (95, 20), (99, 9), (106, 3), (89990, 40), (len(erwartet) - 5, 50)]:
            assert plan.segmente.lesen(f, ab, n) == erwartet[ab : ab + n]
    sicht = PlanSicht(pfad, plan)
    gepuffert = io.BufferedReader(sicht)
    assert gepuffert.read() == erwartet
    sicht.seek(-3, io.SEEK_END)
    assert sicht.read(10) == erwartet[-3:]
    sicht.close()


def test_teile_ergeben_ganzes(original):
    pfad, daten = original
    plan = _plan(pfad, daten, [Ersetzung(10, 20, neu=b"neu")])
    groesse = plan.groesse_ziel
    gesamt = hashlib.sha256()
    with open(pfad, "rb") as f:
        for ab in range(0, groesse, 9999):
            gesamt.update(b"".join(plan.segmente.strom(f, ab, ab + 9999)))
    assert gesamt.hexdigest() == hashlib.sha256(_anwenden(daten, plan.ersetzungen)).hexdigest()


def test_ueberlappung_wird_abgelehnt():
    with pytest.raises(PlanFehler):
        Plan("x", 100, (Ersetzung(0, 10, neu=b"a"), Ersetzung(5, 15, neu=b"b")))
    with pytest.raises(PlanFehler):
        Plan("x", 100, (Ersetzung(5, 5, neu=b"a"), Ersetzung(5, 5, neu=b"b")))
    with pytest.raises(PlanFehler):
        Plan("x", 10, (Ersetzung(5, 20, neu=b"a"),))


def test_plan_als_json_und_zurueck(original):
    pfad, daten = original
    plan = _plan(pfad, daten, [Ersetzung(1, 3, neu=b"\x00\xff"), Ersetzung(10, 20, fuell=0, grund="g")])
    zurueck = Plan.aus_dict(plan.als_dict())
    assert zurueck.kennung() == plan.kennung()
    assert zurueck.groesse_ziel == plan.groesse_ziel


def test_veraenderte_quelle_wird_erkannt(original):
    pfad, daten = original
    plan = _plan(pfad, daten, [Ersetzung(10, 20, fuell=0)])
    pruefe_quelle(pfad, plan)  # unverändert: kein Fehler
    veraendert = bytearray(daten)
    veraendert[15] ^= 0xFF  # im ersetzten Bereich
    pfad.write_bytes(bytes(veraendert))
    with pytest.raises(QuelleVeraendert):
        pruefe_quelle(pfad, plan)
