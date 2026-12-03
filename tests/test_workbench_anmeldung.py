"""Integrationsmodul für den Workbench Service: Fall-Filter je Person aus den Übergaben des Kohortendienstes."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
import types
from pathlib import Path

import pytest
from fastapi import HTTPException

MODUL = Path(__file__).resolve().parents[1] / "betrieb" / "empaia" / "schnittweise_wbs.py"


@pytest.fixture()
def wbs(monkeypatch):
    """Lädt das Modul mit einem Platzhalter für die Basisklasse der Plattform (die Plattform ist hier nicht installiert)."""
    basis = types.ModuleType("workbench_service.api.v3.integrations.empaia")

    class EmpaiaApiIntegration:  # Platzhalter: Token-Prüfung macht die Plattform
        pass

    basis.EmpaiaApiIntegration = EmpaiaApiIntegration
    for name in ("workbench_service", "workbench_service.api", "workbench_service.api.v3", "workbench_service.api.v3.integrations"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    monkeypatch.setitem(sys.modules, "workbench_service.api.v3.integrations.empaia", basis)
    spec = importlib.util.spec_from_file_location("schnittweise_wbs", MODUL)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def _uebergabe(ordner: Path, kohorte: str, durch: str, faelle: dict[str, list[str]]) -> None:
    (ordner / f"workbench-{kohorte}.json").write_text(json.dumps({
        "kohorte": kohorte, "durch": durch,
        "faelle": [{"befund": f"B-{c}", "case": c, "slides": [{"slide": s} for s in slides]} for c, slides in faelle.items()],
    }), encoding="utf-8")


def _token(name: str, rollen: list[str]) -> dict:
    return {"preferred_username": name, "realm_access": {"roles": rollen}, "sub": f"id-{name}"}


def test_nur_eigene_kohorten(wbs, tmp_path):
    _uebergabe(tmp_path, "K1", "forschung.test", {"c1": ["s1", "s2"], "c2": ["s3"]})
    _uebergabe(tmp_path, "K2", "andere.person", {"c9": ["s9"]})
    faelle, slides = wbs.sichtbar(_token("forschung.test", ["forschung"]), tmp_path)
    assert faelle == {"c1", "c2"} and slides == {"s1", "s2", "s3"}


def test_ohne_rolle_forschung_nichts(wbs, tmp_path):
    _uebergabe(tmp_path, "K1", "forschung.test", {"c1": ["s1"]})
    assert wbs.sichtbar(_token("forschung.test", ["transfer-freigabe"]), tmp_path) == (set(), set())


def test_kaputte_uebergabe_wird_uebersprungen(wbs, tmp_path):
    (tmp_path / "workbench-kaputt.json").write_text("{nicht json", encoding="utf-8")
    _uebergabe(tmp_path, "K1", "forschung.test", {"c1": ["s1"]})
    assert wbs.sichtbar(_token("forschung.test", ["forschung"]), tmp_path)[0] == {"c1"}


def test_hooks_der_plattform(wbs, tmp_path, monkeypatch):
    _uebergabe(tmp_path, "K1", "forschung.test", {"c2": ["s2"], "c1": ["s1"]})
    monkeypatch.setattr(wbs, "ORDNER", tmp_path)
    modul = wbs.Anmeldung.__new__(wbs.Anmeldung)
    nutzlast = types.SimpleNamespace(decoded_token=_token("forschung.test", ["forschung"]))
    assert asyncio.run(modul.user_cases_filter_hook("u", nutzlast)) == ["c1", "c2"]
    asyncio.run(modul.user_case_hook("u", "c1", nutzlast))
    asyncio.run(modul.user_slide_hook("u", "s2", nutzlast))
    with pytest.raises(HTTPException) as fehler:
        asyncio.run(modul.user_case_hook("u", "fremd", nutzlast))
    assert fehler.value.status_code == 403
    with pytest.raises(HTTPException):
        asyncio.run(modul.user_slide_hook("u", "fremd", nutzlast))
