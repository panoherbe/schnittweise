"""Zugriffsschicht vor dem Bildarchiv: ohne Token 401, falsche Zielgruppe 401, fehlendes Recht 403 (T-AUTH)."""

from __future__ import annotations

import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from schnittweise.dienste import bildarchiv_zugang


@pytest.fixture
def zugang(monkeypatch):
    schluessel = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    class Jwks:
        def __init__(self, *a, **k):
            pass

        def get_signing_key_from_jwt(self, _):
            return type("K", (), {"key": schluessel.public_key()})()

    monkeypatch.setattr(bildarchiv_zugang.jwt, "PyJWKClient", Jwks)
    app = bildarchiv_zugang.app_erzeugen("http://archiv.invalid/rs", "http://kc/certs", "http://kc/realms/a")

    def token(aud: str, rollen: list[str]) -> str:
        return jwt.encode({"iss": "http://kc/realms/a", "aud": aud, "exp": time.time() + 60, "azp": "t",
                           "realm_access": {"roles": rollen}}, schluessel, algorithm="RS256")

    return TestClient(app), token


def test_zugang_nur_mit_token_zielgruppe_und_recht(zugang):
    c, token = zugang
    assert c.get("/studies").status_code == 401
    assert c.get("/studies", headers={"Authorization": f"Bearer {token('fhir', ['bildarchiv-lesen'])}"}).status_code == 401
    assert c.get("/studies", headers={"Authorization": f"Bearer {token('bildarchiv', [])}"}).status_code == 403
    nur_lesen = token("bildarchiv", ["bildarchiv-lesen"])
    r = c.post("/studies", content=b"x", headers={"Authorization": f"Bearer {nur_lesen}"})
    assert r.status_code == 403 and "bildarchiv-schreiben" in r.json()["fehler"] and len(r.json()["kennung"]) == 12


def test_token_fuer_dicomweb_klient():
    """Der DICOMweb-Klient schickt das Token in jeder Anfrage (wsidicom nutzt requests)."""
    import requests

    from schnittweise.dicomweb import TokenAuth

    a = TokenAuth(lambda: "abc")
    assert isinstance(a, requests.auth.AuthBase)
    anfrage = a(requests.Request("GET", "http://archiv/studies").prepare())
    assert anfrage.headers["Authorization"] == "Bearer abc"
