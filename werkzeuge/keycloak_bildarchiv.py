"""Rechte für das Bildarchiv im laufenden Realm nachtragen (wie in betrieb/keycloak/realm-knoten-a.vorlage.json).

Rollen bildarchiv-lesen und bildarchiv-schreiben, Client cds-bildarchiv (Dienstkonto für das DICOMweb-Plug-in der
Plattform) mit Zielgruppe „bildarchiv“, und für den Kohortendienst dieselbe Zielgruppe und das Leserecht. Wiederholbar.

    python werkzeuge/keycloak_bildarchiv.py   # braucht KC_ADMIN_PASSWORT und BILDARCHIV_GEHEIMNIS aus .env
"""

from __future__ import annotations

import os

import httpx

KC = os.environ.get("KC_INTERN", "http://keycloak:8080")
REALM = os.environ.get("KC_REALM", "knoten-a")
ZIELGRUPPE = {"name": "zielgruppe-bildarchiv", "protocol": "openid-connect", "protocolMapper": "oidc-audience-mapper",
              "config": {"included.custom.audience": "bildarchiv", "access.token.claim": "true", "id.token.claim": "false"}}


def main() -> None:
    t = httpx.post(f"{KC}/realms/master/protocol/openid-connect/token", data={
        "grant_type": "password", "client_id": "admin-cli", "username": "admin", "password": os.environ["KC_ADMIN_PASSWORT"]}).json()
    h = httpx.Client(base_url=f"{KC}/admin/realms/{REALM}", headers={"Authorization": f"Bearer {t['access_token']}"}, timeout=30)
    for rolle in ("bildarchiv-lesen", "bildarchiv-schreiben"):
        if h.get(f"/roles/{rolle}").status_code == 404:
            h.post("/roles", json={"name": rolle}).raise_for_status()
    lesen = h.get("/roles/bildarchiv-lesen").json()
    if not h.get("/clients", params={"clientId": "cds-bildarchiv"}).json():
        h.post("/clients", json={"clientId": "cds-bildarchiv", "enabled": True, "publicClient": False,
                                 "secret": os.environ["BILDARCHIV_GEHEIMNIS"], "serviceAccountsEnabled": True,
                                 "standardFlowEnabled": False, "directAccessGrantsEnabled": False,
                                 "fullScopeAllowed": False}).raise_for_status()
    for client_id in ("cds-bildarchiv", "kohortendienst"):
        c = h.get("/clients", params={"clientId": client_id}).json()[0]
        if not any(m["name"] == ZIELGRUPPE["name"] for m in h.get(f"/clients/{c['id']}/protocol-mappers/models").json()):
            h.post(f"/clients/{c['id']}/protocol-mappers/models", json=ZIELGRUPPE).raise_for_status()
        h.post(f"/clients/{c['id']}/scope-mappings/realm", json=[lesen]).raise_for_status()
        konto = h.get(f"/clients/{c['id']}/service-account-user").json()
        h.post(f"/users/{konto['id']}/role-mappings/realm", json=[lesen]).raise_for_status()
    print("Bildarchiv-Rechte eingetragen: Rollen, Client cds-bildarchiv, Zielgruppe und Leserecht für den Kohortendienst")


if __name__ == "__main__":
    main()
