"""Verschlüsselung je Teil: hybrides Verfahren mit AES-256-GCM, im Datenstrom.

- Je Transfer ein zufälliger Inhaltsschlüssel (32 Bytes). Er wird für die empfangende Organisation gekapselt: mit
  ihrem öffentlichen RSA-Schlüssel (RSA-OAEP mit SHA-256) oder EC-Schlüssel (ECDH mit HKDF-SHA256).
- Je Datei und Plan ein eigener Teilschlüssel (HKDF aus Inhaltsschlüssel, Transfer, Datei und Plankennung). Ändert sich
  der Plan, ändert sich der Schlüssel; eine Nonce wird so nie mit anderem Inhalt wiederverwendet.
- Je Teil AES-256-GCM mit Nonce aus der Teilnummer und einem Kopf als zusätzlich authentisierten Daten (Transfer,
  Datei, Teil, Bereich). Verschlüsselt und entschlüsselt wird blockweise; der Speicherbedarf hängt nicht von der
  Teilgröße ab.

Umschlag eines Teils: b"SWT1" | Länge des Kopfes (2 Bytes, big endian) | Kopf (JSON) | Chiffrat | GCM-Tag (16 Bytes).

Im Betrieb übernimmt der Verschlüsselungsdienst der DSF-Plugin-API diese Rolle; das Prinzip (Schlüsselkapselung für
die Empfängerin, AES-256-GCM) ist dasselbe.
"""

from __future__ import annotations

import json
import os
import struct
from typing import BinaryIO, Iterator

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

MAGIE = b"SWT1"
TAG = 16


class EntschluesselnFehler(ValueError):
    """Tag falsch, Kopf passt nicht oder Umschlag beschädigt: der Teil wird verworfen."""


# --- Schlüssel der Empfängerin ------------------------------------------------------------------------------------


def schluesselpaar_erzeugen(art: str = "rsa") -> tuple[bytes, bytes]:
    """Für Tests und die Demo: (privat_pem, oeffentlich_pem). Im Betrieb aus dem Zertifikat der Organisation."""
    if art == "rsa":
        privat = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    elif art == "ec":
        privat = ec.generate_private_key(ec.SECP384R1())
    else:
        raise ValueError(art)
    return (
        privat.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()),
        privat.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo),
    )


def _hkdf(geheimnis: bytes, info: bytes, laenge: int = 32) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=laenge, salt=None, info=info).derive(geheimnis)


def kapseln(oeffentlich_pem: bytes, inhaltsschluessel: bytes) -> dict:
    """Kapselt den Inhaltsschlüssel für die Empfängerin. Ergebnis geht in den ersten Task (ohne Geheimnis)."""
    schluessel = serialization.load_pem_public_key(oeffentlich_pem)
    if isinstance(schluessel, rsa.RSAPublicKey):
        kapsel = schluessel.encrypt(
            inhaltsschluessel,
            padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None),
        )
        return {"verfahren": "RSA-OAEP-256", "kapsel": kapsel.hex()}
    if isinstance(schluessel, ec.EllipticCurvePublicKey):
        einmal = ec.generate_private_key(schluessel.curve)
        geteilt = einmal.exchange(ec.ECDH(), schluessel)
        kek = _hkdf(geteilt, b"schnittweise kek")
        nonce = os.urandom(12)
        enc = Cipher(algorithms.AES(kek), modes.GCM(nonce)).encryptor()
        chiffrat = enc.update(inhaltsschluessel) + enc.finalize()
        oeffentlich_einmal = einmal.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
        return {
            "verfahren": "ECDH-ES+HKDF-SHA256+A256GCM",
            "kurve": schluessel.curve.name,
            "einmalschluessel": oeffentlich_einmal.hex(),
            "nonce": nonce.hex(),
            "kapsel": (chiffrat + enc.tag).hex(),
        }
    raise ValueError("nur RSA- oder EC-Schlüssel")


def entkapseln(privat_pem: bytes, kapsel: dict) -> bytes:
    privat = serialization.load_pem_private_key(privat_pem, password=None)
    if kapsel["verfahren"] == "RSA-OAEP-256":
        return privat.decrypt(  # type: ignore[union-attr]
            bytes.fromhex(kapsel["kapsel"]),
            padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None),
        )
    if kapsel["verfahren"].startswith("ECDH-ES"):
        einmal = ec.EllipticCurvePublicKey.from_encoded_point(
            privat.curve, bytes.fromhex(kapsel["einmalschluessel"])  # type: ignore[union-attr]
        )
        geteilt = privat.exchange(ec.ECDH(), einmal)  # type: ignore[union-attr]
        kek = _hkdf(geteilt, b"schnittweise kek")
        roh = bytes.fromhex(kapsel["kapsel"])
        dec = Cipher(algorithms.AES(kek), modes.GCM(bytes.fromhex(kapsel["nonce"]), roh[-TAG:])).decryptor()
        try:
            return dec.update(roh[:-TAG]) + dec.finalize()
        except Exception as e:
            raise EntschluesselnFehler("Kapsel passt nicht zum Schlüssel der Empfängerin") from e
    raise ValueError(kapsel["verfahren"])


# --- Teile --------------------------------------------------------------------------------------------------------


def teilschluessel(inhaltsschluessel: bytes, transfer: str, datei: str, plankennung: str) -> bytes:
    return _hkdf(inhaltsschluessel, f"schnittweise teil|{transfer}|{datei}|{plankennung}".encode())


def _nonce(teil: int) -> bytes:
    return struct.pack(">IQ", 0, teil)


def verschluesseln(schluessel: bytes, kopf: dict, klartext: Iterator[bytes]) -> Iterator[bytes]:
    """Umschlag eines Teils als Datenstrom. `kopf` muss die Teilnummer enthalten."""
    kopf_roh = json.dumps(kopf, sort_keys=True, separators=(",", ":")).encode()
    enc = Cipher(algorithms.AES(schluessel), modes.GCM(_nonce(int(kopf["teil"])))).encryptor()
    enc.authenticate_additional_data(kopf_roh)
    yield MAGIE + struct.pack(">H", len(kopf_roh)) + kopf_roh
    for stueck in klartext:
        if stueck:
            yield enc.update(stueck)
    yield enc.finalize() + enc.tag


def umschlag_kopf(roh: BinaryIO) -> tuple[dict, int]:
    """Liest den Kopf eines Umschlags; liefert (Kopf, Länge bis zum Chiffrat)."""
    anfang = roh.read(6)
    if len(anfang) != 6 or anfang[:4] != MAGIE:
        raise EntschluesselnFehler("kein Umschlag")
    (laenge,) = struct.unpack(">H", anfang[4:])
    kopf_roh = roh.read(laenge)
    return json.loads(kopf_roh), 6 + laenge


def entschluesseln(
    schluessel: bytes, umschlag: Iterator[bytes], erwartet: dict | None = None
) -> Iterator[bytes]:
    """Entschlüsselt einen Umschlag im Datenstrom. Der letzte Block kommt erst nach geprüftem Tag.

    Wer die Ausgabe schreibt, muss sie verwerfen, wenn am Ende `EntschluesselnFehler` fliegt (Tag falsch). `erwartet`
    vergleicht Felder des Kopfes (Transfer, Datei, Teil), damit kein vertauschter Teil angenommen wird.
    """
    puffer = bytearray()
    it = iter(umschlag)
    # Kopf sammeln
    while len(puffer) < 6:
        try:
            puffer += next(it)
        except StopIteration as e:
            raise EntschluesselnFehler("Umschlag zu kurz") from e
    if puffer[:4] != MAGIE:
        raise EntschluesselnFehler("kein Umschlag")
    (laenge,) = struct.unpack(">H", bytes(puffer[4:6]))
    while len(puffer) < 6 + laenge:
        try:
            puffer += next(it)
        except StopIteration as e:
            raise EntschluesselnFehler("Kopf unvollständig") from e
    kopf_roh = bytes(puffer[6 : 6 + laenge])
    kopf = json.loads(kopf_roh)
    if erwartet:
        for k, v in erwartet.items():
            if kopf.get(k) != v:
                raise EntschluesselnFehler(f"Kopf passt nicht: {k}={kopf.get(k)!r}, erwartet {v!r}")
    del puffer[: 6 + laenge]
    dec = Cipher(algorithms.AES(schluessel), modes.GCM(_nonce(int(kopf["teil"])))).decryptor()
    dec.authenticate_additional_data(kopf_roh)
    while True:
        if len(puffer) > TAG:  # alles bis auf die letzten 16 Bytes (möglicher Tag) entschlüsseln
            frei = len(puffer) - TAG
            yield dec.update(bytes(puffer[:frei]))
            del puffer[:frei]
        try:
            puffer += next(it)
        except StopIteration:
            break
    if len(puffer) != TAG:
        raise EntschluesselnFehler("Umschlag unvollständig: kein vollständiger Tag am Ende")
    try:
        rest = dec.finalize_with_tag(bytes(puffer))
    except Exception as e:  # cryptography.exceptions.InvalidTag
        raise EntschluesselnFehler("Tag falsch: Teil verfälscht oder falscher Schlüssel") from e
    if rest:
        yield rest
