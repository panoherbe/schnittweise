"""Echtes Data Sharing Framework (DSF 2.1.3) für zwei Standorte auf einem Rechner: Test-CA, Zertifikate, Init-Bundles.

    python betrieb/dsf-echt/einrichten.py [--arbeit arbeit/dsf-echt]

Legt unter `arbeit/dsf-echt/` (nie im Repository) an:
- eine Test-CA „schnittweise Test CA“ und je Standort ein Zertifikat für Server und Client (C=DE, wie der DSF-Proxy es
  verlangt; SAN = Hostname des Standorts), dazu den SHA-512-Fingerabdruck, über den DSF Organisationen erkennt;
- je Standort das Init-Bundle mit beiden Organisationen und ihren Endpunkten (`a/bundle.xml`, `b/bundle.xml`);
- Datenbank-Passwörter und `dsf.env` für `docker compose -f compose.dsf.yaml`.

Danach: `docker compose -f compose.dsf.yaml --env-file arbeit/dsf-echt/dsf.env up -d` und
`python werkzeuge/dsf_echt_laden.py` (Prozessbeschreibung, Task-Profil und Codesystem auf beide Server).
Braucht Python 3.12+ mit dem Paket `cryptography`. Nur für Tests: Schlüssel liegen unverschlüsselt im Arbeitsordner.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import os
import secrets
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

CA_NAME = "schnittweise Test CA"
STANDORTE = {
    "a": {"org": "standort-a.test", "host": "dsf.standort-a.test", "name": "Standort A (Test)"},
    "b": {"org": "standort-b.test", "host": "dsf.standort-b.test", "name": "Standort B (Test)"},
}
HIER = Path(__file__).resolve().parent


def _pem_schluessel(k) -> bytes:
    return k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def _pem(z: x509.Certificate) -> bytes:
    return z.public_bytes(serialization.Encoding.PEM)


def fingerabdruck(z: x509.Certificate) -> str:
    """SHA-512 über das DER-Zertifikat, klein geschrieben (so vergleicht DSF)."""
    return hashlib.sha512(z.public_bytes(serialization.Encoding.DER)).hexdigest()


def ca_erzeugen() -> tuple:
    k = ec.generate_private_key(ec.SECP384R1())
    name = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "DE"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "schnittweise Test"),
        x509.NameAttribute(NameOID.COMMON_NAME, CA_NAME),
    ])
    jetzt = dt.datetime.now(dt.timezone.utc)
    z = (
        x509.CertificateBuilder()
        .subject_name(name).issuer_name(name).public_key(k.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(jetzt - dt.timedelta(hours=1)).not_valid_after(jetzt + dt.timedelta(days=730))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(k.public_key()), critical=False)
        .sign(k, hashes.SHA384())
    )
    return k, z


def standort_zertifikat(ca_k, ca_z, host: str, name: str) -> tuple:
    k = ec.generate_private_key(ec.SECP384R1())
    jetzt = dt.datetime.now(dt.timezone.utc)
    z = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([
            x509.NameAttribute(NameOID.COUNTRY_NAME, "DE"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, name),
            x509.NameAttribute(NameOID.COMMON_NAME, host),
        ]))
        .issuer_name(ca_z.subject).public_key(k.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(jetzt - dt.timedelta(hours=1)).not_valid_after(jetzt + dt.timedelta(days=365))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.KeyUsage(True, False, True, False, True, False, False, False, False), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH, ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_k.public_key()), critical=False)
        .sign(ca_k, hashes.SHA384())
    )
    return k, z


def schreiben(pfad: Path, daten: bytes | str, modus: int = 0o644) -> None:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_bytes(daten if isinstance(daten, bytes) else daten.encode("utf-8"))
    os.chmod(pfad, modus)  # lesbar für die Benutzer in den Containern (Proxy 4101, App), nur Testschlüssel


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--arbeit", type=Path, default=Path("arbeit/dsf-echt"))
    a = ap.parse_args()
    ziel = a.arbeit.resolve()
    if (ziel / "ca.pem").exists():
        raise SystemExit(f"{ziel} ist schon eingerichtet; zum Neuanlegen den Ordner (und die Volumes) entfernen")

    ca_k, ca_z = ca_erzeugen()
    schreiben(ziel / "ca.pem", _pem(ca_z))
    abdruck: dict[str, str] = {}
    for kurz, s in STANDORTE.items():
        k, z = standort_zertifikat(ca_k, ca_z, s["host"], s["name"])
        schreiben(ziel / kurz / "zertifikat.pem", _pem(z))
        schreiben(ziel / kurz / "schluessel.pem", _pem_schluessel(k))
        abdruck[kurz] = fingerabdruck(z)
        for datei in ("db_liquibase", "db_user", "db_user_permanent_delete"):
            schreiben(ziel / kurz / f"{datei}.password", secrets.token_urlsafe(24))
    vorlage = (HIER / "bundle.vorlage.xml").read_text(encoding="utf-8")
    for kurz in STANDORTE:
        werte = {
            "ORG_A": STANDORTE["a"]["org"], "ORG_B": STANDORTE["b"]["org"],
            "HOST_A": STANDORTE["a"]["host"], "HOST_B": STANDORTE["b"]["host"],
            "ABDRUCK_A": abdruck["a"], "ABDRUCK_B": abdruck["b"],
        }
        text = vorlage
        for n, w in werte.items():
            text = text.replace("{{" + n + "}}", w)
        schreiben(ziel / kurz / "bundle.xml", text)
    schreiben(ziel / "dsf.env", f"DSF_ARBEIT={ziel}\n")
    (ziel / "stoerung").mkdir(exist_ok=True)
    os.chmod(ziel / "stoerung", 0o777)
    print(f"eingerichtet: {ziel}")
    for kurz, s in STANDORTE.items():
        print(f"  {s['org']}: https://{s['host']}/fhir, Fingerabdruck {abdruck[kurz][:16]}…")


if __name__ == "__main__":
    main()
