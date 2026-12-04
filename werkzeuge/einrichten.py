"""Legt die lokale Testumgebung an: zufällige Geheimnisse in `.env`, Realm-Datei für Keycloak, Schlüssel.

    python3 werkzeuge/einrichten.py [--kc-port 18180] [--ui-port 18090]

Braucht Python 3.12 oder neuer mit dem Paket cryptography (für die Schlüssel der Empfängerin).

Nichts davon kommt ins Repo (`.env` und `arbeit/` stehen in `.gitignore`). Ein zweiter Aufruf behält vorhandene Werte.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
from pathlib import Path

HIER = Path(__file__).resolve().parents[1]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kc-port", default="18180")
    ap.add_argument("--ui-port", default="18090")
    a = ap.parse_args()
    env_datei = HIER / ".env"
    werte: dict[str, str] = {}
    if env_datei.exists():
        for zeile in env_datei.read_text().splitlines():
            if "=" in zeile and not zeile.startswith("#"):
                k, v = zeile.split("=", 1)
                werte[k] = v
    for k in ("KOHORTENDIENST_GEHEIMNIS", "PASSWORT_FORSCHUNG", "PASSWORT_FREIGABE", "KC_ADMIN_PASSWORT",
              "DSF_SCHLUESSEL_A", "DSF_SCHLUESSEL_B", "BILDARCHIV_GEHEIMNIS"):
        werte.setdefault(k, secrets.token_urlsafe(24))
    werte.setdefault("PSEUDONYM_SCHLUESSEL", secrets.token_hex(32))
    werte["KC_PORT"], werte["UI_PORT"] = a.kc_port, a.ui_port
    werte["OBERFLAECHE_URL"] = f"http://localhost:{a.ui_port}"
    werte["UID"], werte["GID"] = str(os.getuid()), str(os.getgid())  # Container laufen als dieser Benutzer
    env_datei.write_text("".join(f"{k}={v}\n" for k, v in sorted(werte.items())))
    os.chmod(env_datei, 0o600)
    vorlage = (HIER / "betrieb/keycloak/realm-knoten-a.vorlage.json").read_text()
    for k, v in werte.items():
        vorlage = vorlage.replace("${" + k + "}", v)
    ziel = HIER / "arbeit/keycloak/realm-knoten-a.json"
    ziel.parent.mkdir(parents=True, exist_ok=True)
    json.loads(vorlage)  # gültiges JSON?
    ziel.write_text(vorlage)
    os.chmod(ziel, 0o644)  # Keycloak liest die Datei im Container als anderer Benutzer
    # Bind-Mount-Ordner selbst anlegen; sonst legt Docker sie als root an und die Dienste dürfen nicht schreiben
    for ordner in ("daten/wsi", "arbeit/standort-a/dsf", "arbeit/standort-a/zustand", "arbeit/standort-b/dsf",
                   "arbeit/standort-b/zustand", "arbeit/standort-b/eingang", "arbeit/standort-b/ziel", "nachweis"):
        (HIER / ordner).mkdir(parents=True, exist_ok=True)
    schluessel = HIER / "arbeit/schluessel"
    schluessel.mkdir(parents=True, exist_ok=True)
    if not (schluessel / "b-privat.pem").exists():
        import sys

        sys.path.insert(0, str(HIER))
        from schnittweise import krypto

        privat, oeffentlich = krypto.schluesselpaar_erzeugen("ec")
        (schluessel / "b-privat.pem").write_bytes(privat)
        (schluessel / "b-oeffentlich.pem").write_bytes(oeffentlich)
    print(f"eingerichtet: {env_datei.name}, {ziel.relative_to(HIER)}, {schluessel.relative_to(HIER)}/")


if __name__ == "__main__":
    main()
