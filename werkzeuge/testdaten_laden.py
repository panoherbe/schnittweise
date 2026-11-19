"""Lädt die offenen Testdateien aus werkzeuge/testdaten.json (OpenSlide-Testdaten, CC0), fortsetzbar und geprüft.

    python3 werkzeuge/testdaten_laden.py <zielordner> [--mit-gross]

Ohne --mit-gross etwa 0,7 GB (was die Vorführung braucht); mit --mit-gross dazu Hamamatsu-1.ndpi (6,9 GB) für den
Großdatei-Lauf.

Jede Datei wird per HTTP-Range fortgesetzt, wenn ein Teil schon da ist, und gegen die SHA-256 aus dem offiziellen
Index geprüft. Fortschritt steht in <zielordner>/laden.log.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path

LISTE = Path(__file__).with_name("testdaten.json")


def sha256(pfad: Path) -> str:
    h = hashlib.sha256()
    with open(pfad, "rb") as f:
        for b in iter(lambda: f.read(8 << 20), b""):
            h.update(b)
    return h.hexdigest()


def laden(ziel: Path, mit_gross: bool = False) -> None:
    liste = json.loads(LISTE.read_text(encoding="utf-8"))
    log = open(ziel / "laden.log", "a", buffering=1, encoding="utf-8")
    for e in liste["dateien"]:
        datei = ziel / Path(e["pfad"]).name
        if e["groesse"] > 1_000_000_000 and not mit_gross:
            log.write(f"{time.strftime('%H:%M:%S')} übersprungen (groß, --mit-gross) {datei.name}\n")
            continue
        if datei.exists() and datei.stat().st_size == e["groesse"] and sha256(datei) == e["sha256"]:
            log.write(f"{time.strftime('%H:%M:%S')} vorhanden {datei.name}\n")
            continue
        teil = datei.with_suffix(datei.suffix + ".teil")
        for versuch in range(50):
            schon = teil.stat().st_size if teil.exists() else 0
            if schon >= e["groesse"]:
                break
            anfrage = urllib.request.Request(liste["quelle"] + e["pfad"], headers={"Range": f"bytes={schon}-"})
            try:
                with urllib.request.urlopen(anfrage, timeout=60) as r, open(teil, "ab") as f:
                    t, n = time.time(), 0
                    while b := r.read(4 << 20):
                        f.write(b)
                        n += len(b)
                        if time.time() - t > 30:
                            log.write(f"{time.strftime('%H:%M:%S')} {datei.name} {schon + n}/{e['groesse']} ({n / (time.time() - t) / 1e6:.2f} MB/s)\n")
                            t, schon, n = time.time(), schon + n, 0
            except OSError as fehler:
                log.write(f"{time.strftime('%H:%M:%S')} {datei.name} Versuch {versuch + 1}: {fehler}\n")
                time.sleep(min(60, 5 * (versuch + 1)))
        ok = teil.exists() and teil.stat().st_size == e["groesse"] and sha256(teil) == e["sha256"]
        if ok:
            teil.rename(datei)
        log.write(f"{time.strftime('%H:%M:%S')} {'fertig' if ok else 'FEHLER Prüfsumme'} {datei.name}\n")
    log.write(f"{time.strftime('%H:%M:%S')} alle Dateien bearbeitet\n")


if __name__ == "__main__":
    ziel = Path(sys.argv[1])
    ziel.mkdir(parents=True, exist_ok=True)
    laden(ziel, mit_gross="--mit-gross" in sys.argv[2:])
