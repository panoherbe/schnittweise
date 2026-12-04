"""Selbsttest des Kohortendiensts: Standortwerte gegen ein Schema, Verbindungen und ein Beispiel aus dem FHIR-Server.

Jeder Fehler nennt das Feld der Standortdatei (`betrieb/standort-a.beispiel.env`). Beim Start des Dienstes läuft der
Schema-Teil (ohne Netz) und hält den Start mit dem Feldnamen an; den ganzen Test ruft man so auf:

    python -m schnittweise.selbsttest            # Ausgabe JSON, Exit 0 = alles gut
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

# Feld → (Pflicht, Art). Art: url, name, geheim, ordner, datei oder eine Menge erlaubter Werte
SCHEMA: dict[str, tuple[bool, object]] = {
    "KC_INTERN": (True, "url"), "KC_REALM": (False, "name"), "KC_AUSSTELLER": (True, "url"),
    "KC_ZIELGRUPPE": (False, "name"), "KC_CLIENT": (False, "name"), "KOHORTENDIENST_GEHEIMNIS": (True, "geheim"),
    "FHIR_BASIS": (True, "url"), "WSI_ABLAGE": (False, "ordner"),
    "TRANSFER_ZUSTAND": (False, "ordner"), "DSF_ICH_BASIS": (False, "url"), "DSF_ICH_ORG": (False, "name"),
    "DSF_ZIEL_BASIS": (False, "url"), "DSF_ZIEL_ORG": (False, "name"), "EMPFAENGER_SCHLUESSEL": (False, "datei"),
    "PSEUDONYM_SCHLUESSEL": (False, "geheim"), "DSF_ICH_SCHLUESSEL": (False, "geheim"),
    "DSF_ZERTIFIKAT": (False, "datei"), "DSF_ZERTIFIKAT_SCHLUESSEL": (False, "datei"), "DSF_CA": (False, "datei"),
    "EMPAIA_MDS": (False, "url"), "EMPAIA_MDS_INTERN": (False, "url"), "EMPAIA_IDM": (False, "url"),
    "EMPAIA_ORGANISATION": (False, "name"), "EMPAIA_NUTZER": (False, "name"), "EMPAIA_WORKBENCH": (False, "url"),
    "EMPAIA_DICOM_QUELLE": (False, {"dicomweb", "spiegel"}),
}
# wer den Transfer einschaltet, braucht auch diese Felder
MIT_TRANSFER = ("DSF_ZIEL_BASIS", "PSEUDONYM_SCHLUESSEL", "DSF_ICH_SCHLUESSEL")


def schema(umgebung: dict[str, str] | None = None) -> list[dict]:
    """Ohne Netz: Pflichtfelder, Form der Adressen, erlaubte Werte, Ordner und Dateien. Liefert nur Fehler."""
    u = dict(os.environ if umgebung is None else umgebung)
    fehler = []
    pflicht = {f for f, (p, _) in SCHEMA.items() if p} | (set(MIT_TRANSFER) if u.get("DSF_ICH_BASIS") else set())
    for feld in sorted(pflicht):
        if not u.get(feld, "").strip():
            fehler.append({"feld": feld, "meldung": "fehlt (Pflicht)"})
    for feld, (_, art) in SCHEMA.items():
        wert = u.get(feld, "").strip()
        if not wert:
            continue
        if art == "url":
            t = urlsplit(wert)
            if t.scheme not in ("http", "https") or not t.netloc:
                fehler.append({"feld": feld, "meldung": "keine Adresse mit http(s)://"})
        elif art == "geheim" and wert.startswith("<"):
            fehler.append({"feld": feld, "meldung": "Platzhalter statt Geheimnis"})
        elif art == "ordner" and not Path(wert).is_dir():
            fehler.append({"feld": feld, "meldung": "Ordner fehlt"})
        elif art == "datei" and not Path(wert).is_file():
            fehler.append({"feld": feld, "meldung": "Datei fehlt"})
        elif isinstance(art, set) and wert not in art:
            fehler.append({"feld": feld, "meldung": f"erlaubt: {', '.join(sorted(art))}"})
    return fehler


def verbindungen() -> list[dict]:
    """Mit Netz: Anmeldung am Keycloak, FHIR-Server mit dem Token, ein Befund als Beispiel, EMPAIA (falls gesetzt)."""
    import httpx

    from .dienste.kohorten import Einstellungen, Fhir

    erg = []
    try:
        e = Einstellungen.aus_umgebung()
    except KeyError as f:
        return [{"feld": str(f).strip("'"), "ok": False, "meldung": "fehlt"}]
    fhir = Fhir(e)
    try:
        fhir.token()
        erg.append({"feld": "KC_INTERN, KC_REALM, KC_CLIENT, KOHORTENDIENST_GEHEIMNIS", "ok": True, "meldung": "Token erhalten"})
    except Exception as f:  # noqa: BLE001
        return erg + [{"feld": "KC_INTERN, KC_REALM, KC_CLIENT, KOHORTENDIENST_GEHEIMNIS", "ok": False, "meldung": _kurz(f)}]
    try:
        from .dienste.kohorten import mit_wiederholung

        def eine_seite():
            with fhir._http() as http:
                r = http.get(f"{e.fhir}/DiagnosticReport", params=[("_count", "1"), ("_include", "DiagnosticReport:specimen")])
                r.raise_for_status()
                return r
        beispiel = [x["resource"] for x in mit_wiederholung(eine_seite).json().get("entry", [])]
        erg.append({"feld": "FHIR_BASIS", "ok": True,
                    "meldung": f"erreichbar, Beispiel: {sum(1 for x in beispiel if x['resourceType'] == 'DiagnosticReport')} Befund, "
                               f"{sum(1 for x in beispiel if x['resourceType'] == 'Specimen')} Präparate"})
    except Exception as f:  # noqa: BLE001
        erg.append({"feld": "FHIR_BASIS", "ok": False, "meldung": _kurz(f)})
    if e.empaia:
        try:
            r = httpx.get(f"{e.empaia['mds'].rstrip('/')}/alive", timeout=10)
            erg.append({"feld": "EMPAIA_MDS", "ok": r.status_code == 200, "meldung": f"HTTP {r.status_code}"})
        except Exception as f:  # noqa: BLE001
            erg.append({"feld": "EMPAIA_MDS", "ok": False, "meldung": _kurz(f)})
    return erg


def _kurz(f: Exception) -> str:
    d = getattr(f, "detail", None)
    return (d.get("fehler") if isinstance(d, dict) else None) or type(f).__name__


def main() -> int:
    s = [{**x, "ok": False} for x in schema()]
    v = verbindungen() if not s else []
    erg = {"ok": not s and all(x["ok"] for x in v), "schema": s or "ok", "verbindungen": v}
    print(json.dumps(erg, ensure_ascii=False, indent=1))
    return 0 if erg["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
