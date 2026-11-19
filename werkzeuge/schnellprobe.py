"""In zwei Minuten selbst prüfen: kleine synthetische Präparate planen, prüfen und mit Abbrüchen senden.

    docker compose --profile werkzeug run --rm werkzeug python werkzeuge/schnellprobe.py

Ohne Download und ohne Netz: zwei erfundene SVS-Präparate (klassisches TIFF und BigTIFF, mit Label, Übersicht und
erfundenen Kennungen) durchlaufen Planen (WSI-Anon mit aufzeichnender Dateischicht), Gegenprobe 1, Transfer in Teilen zu
1 MiB mit vier eingespielten Abbrüchen (simuliert), Gegenprobe 2 und den Abgleich mit dem Original.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HIER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HIER))

from tests.hilfen import svs_objekttraeger  # noqa: E402

ART = {"sender": "Sender", "empfaenger": "Empfängerin", "server_a": "Server des Senders"}


def main() -> int:
    arbeit = Path(tempfile.mkdtemp(prefix="schnellprobe-"))
    eingang = arbeit / "eingang"
    eingang.mkdir()
    svs_objekttraeger(eingang / "BEISPIEL-1.svs", breite=2048)
    svs_objekttraeger(eingang / "BEISPIEL-2.svs", breite=2048, bigtiff=True)
    ergebnis = arbeit / "ergebnis.json"
    lauf = subprocess.run(
        [sys.executable, str(HIER / "werkzeuge/messen_transfer.py"), "--eingang", str(eingang), "--arbeit",
         str(arbeit / "lauf"), "--ergebnis", str(ergebnis), "--abbrueche", "--teilgroesse-mib", "1", "--zeitlimit", "300",
         "--bezeichnung", "Schnellprobe (synthetisch)"],
        cwd=HIER, capture_output=True, text=True,
    )
    if lauf.returncode != 0:
        print(lauf.stdout[-2000:], lauf.stderr[-2000:])
        return 1
    e = json.loads(ergebnis.read_text(encoding="utf-8"))
    t = e["transfer"]
    abgleich = e["ziel"]["abgleich"]
    stich = [a["stichproben"] for a in abgleich if a.get("stichproben")]
    zeilen = [
        "Schnellprobe (synthetische Präparate, zwei Standorte auf einem Rechner, Abbrüche simuliert)",
        f"  Präparate: {len(e['praeparate'])}, Gegenprobe 1 ohne Rest: "
        f"{sum(p['gegenprobe1']['bestanden'] for p in e['praeparate'])} von {len(e['praeparate'])}",
        f"  Transfer: {t['teile']} Teile, {str(round(t['sekunden'], 1)).replace('.', ',')} s, eingespielte Abbrüche: "
        f"{', '.join(ART.get(a['art'], a['art']) for a in t['abbrueche_simuliert']) or 'keine'}",
        f"  höchstens {t['teile_max_gleichzeitig_auf_server']} Teile gleichzeitig auf dem Server, erneut gesendet: "
        f"{t['zaehler_sender']['erneut_hochgeladen']}",
        f"  Zielablage: {sum(v['status'] == 'freigegeben' for v in e['ziel']['praeparate'].values())} von "
        f"{len(e['ziel']['praeparate'])} freigegeben (Gegenprobe 2)",
        f"  Prüfsummen gleich: {sum(a['sha256_gleich'] for a in abgleich)} von {len(abgleich)}; Bildbereiche bitgleich: "
        f"{sum(s['bitgleich'] for s in stich)} von {sum(s['geprueft'] for s in stich)}",
        f"  Ergebnisdatei: {ergebnis}",
    ]
    print("\n".join(zeilen))
    ok = all(a["sha256_gleich"] for a in abgleich) and all(v["status"] == "freigegeben" for v in e["ziel"]["praeparate"].values())
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
