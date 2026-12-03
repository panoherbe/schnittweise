"""Anmeldung am EMPAIA-Workbench-Client über das Keycloak des Standorts messen (im Browser, mit Playwright).

Voraussetzung: Plattform mit betrieb/empaia/compose.anmeldung.yaml (Workbench Service und Workbench-Client mit
Anmeldung), Client „workbench-client“ im Realm, eine Übergabe von forschung.test an die Workbench. Läuft in einem
Container mit Playwright und dem Netz des Rechners, z. B. dem Aufnahme-Image des Rundgangs:

    docker run --rm --network host --env-file .env -v "$PWD:/repo" <image-mit-playwright> \\
        python3 /repo/werkzeuge/messen_workbench_client.py --uebergaben /repo/arbeit/standort-a/zustand \\
        --ergebnis /repo/nachweis/<tag>/workbench-client-anmeldung.json [--bilder /repo/arbeit/wbc-bilder]

Prüft: ohne Anmeldung zeigt der Client nur die Anmeldemaske; „Login“ führt zur Anmeldeseite des Keycloak des Standorts;
nach der Anmeldung als forschung.test stehen genau die Fälle ihrer Übergabe in der Fallliste; ein Fall öffnet mit
seinen Slides; nach dem Abmelden wieder nur die Anmeldemaske.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

WBC = os.environ.get("WBC_URL", "http://localhost:27057")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--uebergaben", type=Path, required=True)
    ap.add_argument("--ergebnis", type=Path, required=True)
    ap.add_argument("--bilder", type=Path, help="Bildschirmfotos der Schritte (nicht im Repository)")
    a = ap.parse_args()
    uebergaben = [json.loads(d.read_text(encoding="utf-8")) for d in sorted(a.uebergaben.glob("workbench-*.json"))]
    befunde = {f["befund"][-49:] for u in uebergaben if u.get("durch") == "forschung.test" for f in u["faelle"]}
    if not befunde:
        raise SystemExit("keine Übergabe von forschung.test gefunden")
    pruefungen = []

    def pruefe(name, ok, **mehr):
        pruefungen.append({"pruefung": name, "wie_erwartet": bool(ok)} | mehr)

    def foto(seite, name):
        if a.bilder:
            a.bilder.mkdir(parents=True, exist_ok=True)
            seite.screenshot(path=str(a.bilder / f"{name}.png"))

    with sync_playwright() as p:
        b = p.chromium.launch(channel="chromium")
        s = b.new_context(viewport={"width": 1280, "height": 800}, locale="de-DE").new_page()
        s.set_default_timeout(60_000)
        s.goto(WBC, wait_until="networkidle")
        s.wait_for_selector("button:has-text('Login')")
        zeilen = s.locator(".cases-row").count()
        pruefe("ohne Anmeldung nur die Anmeldemaske", zeilen == 0 and "not logged in" in s.inner_text("body"), faelle_sichtbar=zeilen)
        foto(s, "1-anmeldemaske")
        s.click("button:has-text('Login')")
        s.wait_for_selector("#username")
        ziel = urlparse(s.url)
        pruefe("Login führt zum Keycloak des Standorts", "/realms/knoten-a/" in ziel.path, anmeldeseite=f"{ziel.scheme}://{ziel.netloc}{ziel.path}")
        foto(s, "2-keycloak")
        s.fill("#username", "forschung.test")
        s.fill("#password", os.environ["PASSWORT_FORSCHUNG"])
        s.click("#kc-login")
        s.wait_for_selector(".cases-row")
        s.wait_for_timeout(1500)
        ids = {t.strip() for t in s.locator(".cases-row .case-item.text-align-left").all_inner_texts() if t.strip() in befunde or t.strip().startswith("DIR")}
        gezeigt = {t for t in ids if t.startswith("DIR")}
        pruefe("forschung.test sieht genau die Fälle ihrer Kohorte", gezeigt == befunde, faelle_sichtbar=len(gezeigt), faelle_uebergabe=len(befunde))
        foto(s, "3-faelle")
        s.locator(".cases-row").first.click()
        s.wait_for_selector(".slide-image")
        pruefe("ein Fall öffnet mit seinen Slides", s.locator(".slide-image").count() > 0)
        foto(s, "4-fall")
        s.goto(WBC + "/#/cases", wait_until="networkidle")
        knopf = s.locator("button.mat-mdc-menu-trigger").first
        abgemeldet = False
        try:
            knopf.click()
            s.locator("button:has-text('Logout'), button:has-text('Abmelden')").first.click(timeout=5000)
            s.wait_for_timeout(3000)
            s.goto(WBC, wait_until="networkidle")
            s.wait_for_selector("button:has-text('Login')", timeout=20_000)
            abgemeldet = s.locator(".cases-row").count() == 0
        except Exception as f:  # noqa: BLE001
            print("Abmelden nicht gefunden:", f)
        pruefe("nach dem Abmelden wieder nur die Anmeldemaske", abgemeldet)
        b.close()

    erg = {
        "datum": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "commit": os.environ.get("SCHNITTWEISE_COMMIT"),
        "bezeichnung": "Anmeldung am EMPAIA-Workbench-Client 3.0 über das Keycloak des Standorts (Testinstanz, Testkonto), "
                       "Workbench Service mit Integrationsmodul schnittweise_wbs:Anmeldung; Fälle synthetisch",
        "pruefungen": pruefungen,
        "alle_wie_erwartet": all(x["wie_erwartet"] for x in pruefungen),
    }
    a.ergebnis.parent.mkdir(parents=True, exist_ok=True)
    a.ergebnis.write_text(json.dumps(erg, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(erg, ensure_ascii=False, indent=1))
    return 0 if erg["alle_wie_erwartet"] else 1


if __name__ == "__main__":
    sys.exit(main())
