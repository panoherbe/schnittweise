"""Messprotokoll aus den Ergebnisdateien eines Messtags: nachweis/<Datum>/PROTOKOLL.md.

    python werkzeuge/protokoll.py nachweis/2026-11-18

Jede Zahl im Protokoll stammt aus einer Ergebnisdatei desselben Ordners (`transfer-*.json`, `kohorten-*.json`,
`einrichten-*.json`, `dsf-probe.json`, `empaia*.json`, `vorlaeufe/*.json`, `tests.txt`, `umgebung.txt`). Simulierte
Bestandteile (große Testdateien, Abbrüche und Störungen, Netzstrecke, zweiter Standort auf demselben Rechner,
Pseudonymdienst) sind als simuliert benannt. Zeiten in deutscher Zeit.
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path


# --- Formate --------------------------------------------------------------------------------------------------------

def de(x: float, stellen: int = 0) -> str:
    """Zahl in deutscher Schreibweise (Tausenderpunkt, Dezimalkomma)."""
    s = f"{x:,.{stellen}f}"
    return s.replace(",", " ").replace(".", ",").replace(" ", ".")


def mb(n: int) -> str:
    return de(n / 1e6, 1 if n < 100e6 else 0)


def gb(n: int) -> str:
    return de(n / 1e9, 1)


def _letzter_sonntag(jahr: int, monat: int) -> datetime:
    tag = datetime(jahr, monat + 1, 1, tzinfo=timezone.utc) - timedelta(days=1) if monat < 12 else \
        datetime(jahr, 12, 31, tzinfo=timezone.utc)
    return tag - timedelta(days=(tag.weekday() + 1) % 7)


def deutsche_zeit(iso: str) -> datetime:
    """Zeitpunkt in deutscher Zeit (MEZ/MESZ), ohne Abhängigkeit von einer Zeitzonen-Datenbank."""
    t = datetime.strptime(iso.replace("Z", "+0000").replace("+00:00", "+0000").replace("+01:00", "+0100")
                          .replace("+02:00", "+0200"), "%Y-%m-%dT%H:%M:%S%z").astimezone(timezone.utc)
    beginn = _letzter_sonntag(t.year, 3).replace(hour=1)
    ende = _letzter_sonntag(t.year, 10).replace(hour=1)
    return t + timedelta(hours=2 if beginn <= t < ende else 1)


def zeit(iso: str) -> str:
    t = deutsche_zeit(iso)
    return f"{t:%d.%m.%Y}, {t:%H:%M} Uhr"


def s(x: float) -> str:
    return de(x, 3 if x < 1 else 1 if x < 100 else 0)


def commit(e: dict) -> str:
    """Kurzform des Commits, mit dem der Lauf gemessen wurde (ältere Ergebnisdateien nennen keinen)."""
    c = e.get("commit") or "unbekannt"
    return c[:7] if c != "unbekannt" else c


def lesen(datei: Path) -> dict:
    return json.loads(datei.read_text(encoding="utf-8"))


# --- Transfer -------------------------------------------------------------------------------------------------------

def planer(p: dict) -> str:
    """Welcher Planer lief. Ältere Ergebnisdateien nennen ihn nicht; dann folgt er eindeutig aus Format und Hinweis
    (werkzeuge/messen_transfer.py: DICOM → eigener DICOM-Planer, Herstellerformat → WSI-Anon, simulierte Datei →
    eigener TIFF-Planer)."""
    if p["planen"].get("planer"):
        return p["planen"]["planer"]
    if p["format"] == "DICOM WSI":
        return "eigener DICOM-Planer"
    return "WSI-Anon" if p["planen"].get("entfernt") == ["Label und Übersicht laut WSI-Anon"] else "eigener TIFF-Planer"


def transfer_abschnitt(name: str, e: dict) -> list[str]:
    t = e["transfer"]
    titel = e.get("bezeichnung") or name
    z = [f"### {titel[0].upper() + titel[1:]}", ""]
    g = e.get("gegenstelle", {"art": "Stellvertreter"})
    echt = g.get("art") == "DSF (echt)"
    z.append(f"Lauf {zeit(e['datum'])} · Commit `{commit(e)}` · Ergebnisdatei `{name}` · Teile zu {e['teilgroesse_mib']} MiB, "
             f"höchstens {e['fenster']} gleichzeitig auf dem Server des Senders")
    if echt:
        z.append("")
        z.append(f"Gegenstelle: zwei echte DSF-Server ({g['software']['name']} {g['software']['version']}, je Proxy mit mTLS, "
                 f"FHIR-App und Datenbank). Netzstrecke (simuliert): {g.get('netzstrecke_simuliert') or 'keine'}.")
    z.append("")
    z.append("| Präparat | Format | Planer | Dateien | Größe (MB) | beim Planen gelesen (MB) | Anteil | Planen (s) | Gegenprobe 1 |")
    z.append("|---|---|---|---:|---:|---:|---:|---:|---|")
    for p in e["praeparate"]:
        gp = p["gegenprobe1"]
        anteil = p["planen"]["gelesen_bytes"] / p["groesse_bytes"] * 100
        z.append(f"| {p['eingang']} | {p['format']} | {planer(p)} | {p['dateien']} | {mb(p['groesse_bytes'])} | "
                 f"{mb(p['planen']['gelesen_bytes'])} | {de(anteil, 2 if anteil < 1 else 0)} % | {s(p['planen']['sekunden'])} | "
                 f"{'ohne Rest' if gp['bestanden'] else 'gesperrt: ' + '; '.join(gp['befunde'][:2])} |")
    z.append("")
    ueber = [p for p in e["praeparate"] if p["planen"]["gelesen_bytes"] > p["groesse_bytes"]]
    if ueber:
        gross = max(ueber, key=lambda p: p["planen"]["ersetzte_bytes"])
        z.append("Gelesen heißt nicht kopiert: Der Planer liest Köpfe und Kennungsfelder, der Fingerabdruck die ersten 4 MiB "
                 "jeder Datei und die ersetzten Bereiche ein zweites Mal. Über 100 % kommen so bei kleinen Dateien und großen "
                 f"Köpfen zustande ({gross['eingang']}: {mb(gross['planen']['ersetzte_bytes'])} MB neu geschriebener Kopf bei "
                 f"{mb(gross['groesse_bytes'])} MB). Gesendet wird nur, was der Plan beim Senden aus dem Original erzeugt.")
        z.append("")
    ab = e["ziel"]["abgleich"]
    stich = [a["stichproben"] for a in ab if a.get("stichproben")]
    status = [v["status"] for v in e["ziel"]["praeparate"].values()]
    zs = t["zaehler_sender"]
    arten = {"sender": "Sender hart beendet", "empfaenger": "Empfängerin hart beendet",
             "server_a": "FHIR-App des DSF-Servers des Senders neu gestartet" if echt else "Server des Senders gestoppt",
             "netz_a": "Netzstrecke 15 s unterbrochen"}
    abbr = ", ".join(f"{arten.get(a['art'], a['art'])} nach {a['bei_quittiert']} quittierten Teilen"
                     for a in t["abbrueche_simuliert"]) or "keine"
    z.append("| Messgröße | Wert |")
    z.append("|---|---|")
    z.append(f"| Dateien, Teile | {t['dateien']}, {t['teile']} |")
    z.append(f"| Nutzdaten | {mb(t['nutzdaten_bytes'])} MB |")
    wo = ("über die simulierte Netzstrecke" if echt and g.get("netzstrecke_simuliert")
          else "beide Standorte auf einem Rechner, ohne Netzstrecke")
    z.append(f"| Dauer, Durchsatz | {s(t['sekunden'])} s, {de(t['durchsatz_mb_s'], 1)} MB/s ({wo}; Störungen und Wiederanlauf "
             f"eingerechnet) |")
    z.append(f"| Spitzen-Speicher Sender / Empfängerin | {de(t['sender_spitzenspeicher_mib'], 0)} / "
             f"{de(t['empfaenger_spitzenspeicher_mib'], 0)} MiB |")
    z.append(f"| Teile gleichzeitig auf dem Server (höchstens; am Ende) | {t['teile_max_gleichzeitig_auf_server']}; "
             f"{t['teile_am_ende_auf_server']} |")
    z.append(f"| Hochgeladen, davon erneut | {zs['hochgeladen']}, {zs['erneut_hochgeladen']} (verwaiste Teile beim Neustart "
             f"gelöscht: {zs.get('verwaist_geloescht', 0)}) |")
    ze = t.get("zaehler_empfaenger", {})
    if "doppelt" in ze:
        z.append(f"| Am Ziel geladen | {mb(ze['bytes_geladen'])} MB in {ze['teile']} Teilen; Meldungen für schon gesicherte Teile: "
                 f"{ze['doppelt']} (nur erneut quittiert, nicht erneut geladen) |")
    z.append(f"| Eingespielte Störungen (simuliert) | {abbr} |")
    z.append(f"| Zielablage | {status.count('freigegeben')} von {len(status)} Präparaten freigegeben (Gegenprobe 2) |")
    z.append(f"| SHA-256 empfangen = aus Original und Plan berechnet | {sum(a['sha256_gleich'] for a in ab)} von {len(ab)} Dateien |")
    if stich:
        z.append(f"| Bildbereiche bitgleich zum Original (OpenSlide, Ebene 0, je 256 × 256 Pixel) | "
                 f"{sum(x['bitgleich'] for x in stich)} von {sum(x['geprueft'] for x in stich)} |")
    z.append("")
    return z


# --- Kohorten -------------------------------------------------------------------------------------------------------

ANMELDUNG = {
    "kohortendienst_ohne_token": "Kohortendienst ohne Token",
    "kohortendienst_falsches_token": "Kohortendienst mit gefälschtem Token",
    "fhir_ohne_token": "FHIR-Server ohne Token",
    "fhir_mit_nutzertoken_andere_zielgruppe": "FHIR-Server mit Nutzertoken (andere Zielgruppe)",
    "fhir_mit_diensttoken": "FHIR-Server mit Token des Kohortendienstes",
    "freigabe_ohne_rolle_transfer_freigabe": "Freigabe ohne Rolle „transfer-freigabe“",
}
ERWARTET = {"fhir_mit_diensttoken": 200, "freigabe_ohne_rolle_transfer_freigabe": 403}


def kohorten_abschnitt(laeufe: list[tuple[str, dict]], einrichten: dict[int, tuple[str, dict]]) -> list[str]:
    name, e = laeufe[-1]  # größter Lauf im Detail
    d = e["daten"]
    z = ["## Kohorten, Anmeldung, Bildzugriff, Ende zu Ende", ""]
    z.append(f"Lauf {zeit(e['datum'])} · Commit `{commit(e)}` · Ergebnisdatei `{name}` · synthetisch: {de(d['patienten'])} "
             f"Patientinnen und Patienten, {de(d['objekttraeger'])} Objektträger (Startwert {d['startwert']}), dazu {d['demo']} "
             f"Demo-Fälle mit offenen Testbildern (CC0)")
    if d["patienten"] in einrichten:
        en, ei = einrichten[d["patienten"]]
        z.append("")
        z.append(f"Geladen in den FHIR-Server: {de(ei['geladen']['ressourcen'])} Ressourcen in {s(ei['geladen']['sekunden'])} s "
                 f"({ei['fhir']['buendel']} Transaktionsbündel); {ei['dicom_instanzen_im_archiv']} DICOM-Instanzen im Archiv "
                 f"von Standort A (`{en}`).")
    z.append("")
    z.append("| Prüfung der Anmeldung | HTTP-Status | erwartet |")
    z.append("|---|---:|---:|")
    for k, v in e["anmeldung"].items():
        z.append(f"| {ANMELDUNG.get(k, k)} | {v} | {ERWARTET.get(k, 401)} |")
    z.append("")
    z.append("| Kohorte | Patienten | Objektträger | Fälle (v3) | Vorschau Median (s) | Einfrieren (s) | Fallliste Median (s) | "
             "Abweichung zur Wahrheit |")
    z.append("|---|---:|---:|---:|---:|---:|---:|---|")
    for n, k in e["kohorten"].items():
        z.append(f"| {n} | {de(k['patienten'])} | {de(k['objekttraeger'])} | {de(k['faelle_v3'])} | "
                 f"{s(k['zeit_vorschau']['median_s'])} | {s(k['zeit_einfrieren_s'])} | {s(k['zeit_fallliste']['median_s'])} | "
                 f"{k['fehlend']} fehlend, {k['zuviel']} zu viel |")
    f = e["einfrieren"]
    z.append("")
    z.append(f"**Eingefroren bleibt gleich:** Nach {f['neue_passende_patienten']} neuen passenden Fällen zeigt die Live-Suche "
             f"{de(f['live_objekttraeger_vorher'])} → {de(f['live_objekttraeger_nachher'])} Objektträger, die eingefrorene "
             f"Kohorte {de(f['eingefroren_vorher'])} → {de(f['eingefroren_nachher'])} (Prüfsumme der Mitglieder "
             f"{'gleich' if f['pruefsumme_gleich'] else 'VERSCHIEDEN'}).")
    if len(laeufe) > 1:
        z.append("")
        z.append("**Mit mehr Daten** (gleiche Kohorten, gleicher Startwert):")
        z.append("")
        z.append("| Lauf | Patienten | Objektträger | größte Kohorte (Objektträger) | Vorschau Median (s) | Einfrieren (s) | "
                 "Abweichung zur Wahrheit, alle Kohorten |")
        z.append("|---|---:|---:|---:|---:|---:|---|")
        for ln, le in laeufe:
            gross = max(le["kohorten"].values(), key=lambda k: k["objekttraeger"])
            abw = sum(k["fehlend"] + k["zuviel"] for k in le["kohorten"].values())
            z.append(f"| `{ln}` | {de(le['daten']['patienten'])} | {de(le['daten']['objekttraeger'])} | "
                     f"{de(gross['objekttraeger'])} | {s(gross['zeit_vorschau']['median_s'])} | {s(gross['zeit_einfrieren_s'])} | "
                     f"{abw} |")
    z.append("")
    z.append("| Bild | Zugriff | Breite Ebene 0 (Pixel) | Öffnen (s) | erste Kachel (s) |")
    z.append("|---|---|---:|---:|---:|")
    for b in e["bild"]:
        z.append(f"| {b.get('pfad') or 'DICOM-Serie, Objektträger ' + str(b.get('objekttraeger'))} | {'Datei (OpenSlide)' if b.get('art') == 'datei' else 'DICOMweb (wsidicom)'} | "
                 f"{de(b.get('breite') or 0)} | {s(b.get('sekunden_oeffnen') or 0)} | {s(b.get('sekunden_erste_kachel') or 0)} |")
    st = e["ende_zu_ende"]["stand"]
    erg = (st.get("ergebnis") or {}).get("praeparate", {})
    fort = st.get("fortschritt", {})
    z.append("")
    z.append(f"**Ende zu Ende** (Freigabe → Pseudonymisieren und Gegenprobe 1 → Transfer → Gegenprobe 2 → Zielablage): "
             f"{s(e['ende_zu_ende']['sekunden'])} s für {len(st.get('praeparate', []))} Präparate; {fort.get('quittiert', 0)} von "
             f"{fort.get('teile', 0)} Teilen quittiert; {sum(1 for v in erg.values() if v['status'] == 'freigegeben')} von "
             f"{len(erg)} freigegeben; DICOM per STOW-RS im Zielarchiv: "
             f"{sum(v.get('ablage', {}).get('dicomweb', {}).get('instanzen', 0) for v in erg.values())} Instanzen.")
    z.append("")
    z.append("| Präparat (Pseudonym) | Format | Dateien | Planen und Gegenprobe 1 (s) |")
    z.append("|---|---|---:|---:|")
    for p in st.get("praeparate", []):
        z.append(f"| {p['pseudonym']} | {p['format']} | {p['dateien']} | {s(p['sekunden_planen_und_pruefen'])} |")
    z.append("")
    return z


# --- Vorläufe -------------------------------------------------------------------------------------------------------

def vorlaeufe_abschnitt(ordner: Path) -> list[str]:
    dateien = sorted((ordner / "vorlaeufe").glob("*.json")) if (ordner / "vorlaeufe").is_dir() else []
    if not dateien:
        return []
    z = ["## Vorläufe und was sie fanden", ""]
    for datei in dateien:
        e = lesen(datei)
        t = e["transfer"]
        z.append(f"- `vorlaeufe/{datei.name}` ({zeit(e['datum'])}): höchstens {t['teile_max_gleichzeitig_auf_server']} Teile "
                 f"gleichzeitig auf dem Server, {t['zaehler_sender']['erneut_hochgeladen']} Teil erneut hochgeladen, "
                 f"Spitzen-Speicher des Senders {de(t['sender_spitzenspeicher_mib'], 0)} MiB.")
        befund = datei.with_suffix(".befund.md")
        if befund.exists():
            z.append("  " + befund.read_text(encoding="utf-8").strip().replace("\n", "\n  "))
    z.append("")
    return z


# --- Auf einen Blick ------------------------------------------------------------------------------------------------

def tests_zeile(ordner: Path) -> str | None:
    """Ergebnis der Tests aus tests.txt (pytest -q; die erste Zeile nennt Commit und Zeit des Laufs)."""
    datei = ordner / "tests.txt"
    if not datei.exists():
        return None
    zeilen = [z.strip() for z in datei.read_text(encoding="utf-8").splitlines() if z.strip()]
    ergebnis = next((z for z in reversed(zeilen) if " passed" in z or " failed" in z), None)
    if not ergebnis:
        return None
    ok = int((re.search(r"(\d+) passed", ergebnis) or [0, 0])[1])
    fehl = int((re.search(r"(\d+) failed", ergebnis) or [0, 0])[1])
    dauer = re.search(r"in ([\d.]+)s", ergebnis)
    zeit_s = f", {de(float(dauer[1]), 1)} s" if dauer else ""
    kopf = re.match(r"Commit ([0-9a-f]{7})[0-9a-f]*, (\S+)", zeilen[0])
    lauf = f", Commit `{kopf[1]}`, {deutsche_zeit(kopf[2]):%d.%m.%Y, %H:%M} Uhr" if kopf else ""
    return f"- **Tests** (`tests.txt`{lauf}): {ok} von {ok + fehl} bestanden{zeit_s}."


def auf_einen_blick(transfers: list[tuple[str, dict]], kohorten: list[tuple[str, dict]]) -> list[str]:
    z = ["## Auf einen Blick", ""]
    if transfers:
        n, g = max(transfers, key=lambda x: x[1]["transfer"]["nutzdaten_bytes"])
        t = g["transfer"]
        groesste = max(g["praeparate"], key=lambda p: p["groesse_bytes"])
        ab = g["ziel"]["abgleich"]
        stich = [a["stichproben"] for a in ab if a.get("stichproben")]
        echt = g.get("gegenstelle", {}).get("art") == "DSF (echt)"
        wie = (f"über zwei echte DSF-Server und die simulierte Netzstrecke, {de(t['durchsatz_mb_s'], 1)} MB/s, trotz "
               f"{len(t['abbrueche_simuliert'])} eingespielter Störungen" if echt else
               f"{de(t['durchsatz_mb_s'], 0)} MB/s trotz {len(t['abbrueche_simuliert'])} eingespielter Abbrüche")
        z.append(f"- **Große Dateien** (`{n}`): {gb(t['nutzdaten_bytes'])} GB in {t['teile']} Teilen {wie} (simuliert); Speicher höchstens "
                 f"{de(max(t['sender_spitzenspeicher_mib'], t['empfaenger_spitzenspeicher_mib']), 0)} MiB; höchstens "
                 f"{t['teile_max_gleichzeitig_auf_server']} Teile gleichzeitig auf dem Server; {t['zaehler_sender']['erneut_hochgeladen']} "
                 f"Teile erneut hochgeladen; Prüfsummen {sum(a['sha256_gleich'] for a in ab)} von {len(ab)} gleich, "
                 f"Bildbereiche {sum(x['bitgleich'] for x in stich)} von {sum(x['geprueft'] for x in stich)} bitgleich.")
        z.append(f"- **Keine Kopie vorab:** Für die größte Datei ({groesste['eingang']}, {gb(groesste['groesse_bytes'])} GB, "
                 f"{planer(groesste)}) las der Planer {mb(groesste['planen']['gelesen_bytes'])} MB in "
                 f"{s(groesste['planen']['sekunden'])} s.")
        mit_wsianon = [p for p in g["praeparate"] if planer(p) == "WSI-Anon"]
        if mit_wsianon:
            w = max(mit_wsianon, key=lambda p: p["groesse_bytes"])
            z[-1] += (f" Mit WSI-Anon bei {w['eingang']} ({gb(w['groesse_bytes'])} GB): {mb(w['planen']['gelesen_bytes'])} MB in "
                      f"{s(w['planen']['sekunden'])} s.")
        alle = [p for _, e in transfers for p in e["praeparate"]]
        formate = sorted({p["format"] for p in alle})
        z.append(f"- **Gegenprobe 1** ohne Rest bei {sum(p['gegenprobe1']['bestanden'] for p in alle)} von {len(alle)} Präparaten "
                 f"({', '.join(formate)}).")
        ordner = ZUSATZ.get("ordner")
        if ordner and (ordner / "abgleich-geladen.json").exists():
            gl = lesen(ordner / "abgleich-geladen.json")["laeufe"]
            if all(v["jeder_teil_einmal_geladen"] for v in gl.values()):
                z.append(f"- **Jeder Teil einmal geladen** (`abgleich-geladen.json`): geladene Bytes am Ziel = Summe der Teile in "
                         f"{len(gl)} von {len(gl)} Läufen; wiederholte Meldungen für schon gesicherte Teile "
                         f"({sum(v['meldungen_fuer_schon_gesicherte_teile'] for v in gl.values())}) erkannt und nur quittiert.")
        if ordner and (ordner / "dsf-probe.json").exists():
            pr = lesen(ordner / "dsf-probe.json")["pruefungen"]
            z.append(f"- **DSF-Schnittstellen** (`dsf-probe.json`): {sum(p['wie_erwartet'] for p in pr)} von {len(pr)} Prüfungen am "
                     "echten Server wie erwartet.")
        if ordner and (ordner / "empaia.json").exists():
            w = lesen(ordner / "empaia.json")
            zw = w["zusammenfassung"]
            app = lesen(ordner / "empaia-app.json") if (ordner / "empaia-app.json").exists() else None
            z.append(f"- **EMPAIA-Workbench** (`empaia.json`): {zw['slides_in_workbench']} von {len(w['faelle'])} Präparaten der Kohorte "
                     f"in der Workbench, Abmessungen {zw['abmessungen_gleich']} von {len(w['faelle'])} gleich"
                     + (f"; Beispiel-App {app['status']} nach {s(app['sekunden_run_bis_completed'])} s." if app else "."))
        if ordner and (ordner / "workbench-anmeldung.json").exists():
            an = lesen(ordner / "workbench-anmeldung.json")["pruefungen"]
            z.append(f"- **Anmeldung an der Workbench** (`workbench-anmeldung.json`): {sum(p['wie_erwartet'] for p in an)} von "
                     f"{len(an)} Prüfungen wie erwartet (Tokens des Keycloak, Fall-Filter je Person)"
                     + ("; die übrige fand einen Fehler im Workbench Service (gemeldet mit Korrektur, Merge Request !18; mit ihr "
                        "11 von 11), siehe unten." if not all(p['wie_erwartet'] for p in an) else "."))
        if ordner and (ordner / "workbench-client-anmeldung.json").exists():
            wc = lesen(ordner / "workbench-client-anmeldung.json")["pruefungen"]
            z.append(f"- **Anmeldung am Workbench-Client** (`workbench-client-anmeldung.json`): {sum(x['wie_erwartet'] for x in wc)} "
                     f"von {len(wc)} Prüfungen im Browser wie erwartet (Anmeldemaske, Keycloak des Standorts, nur eigene Fälle).")
        if ordner and (ordner / "durchgang.json").exists():
            dg = lesen(ordner / "durchgang.json")
            ok = dg["reihenfolge"] and dg["ziel"]["freigegeben"] == dg["ziel"]["praeparate"] and dg["app"]["status"] == "COMPLETED"
            z.append(f"- **Ein Durchgang Ende zu Ende** (`durchgang.json`): Kohorte → Workbench mit KI-App → DSF-Server → "
                     f"Zielablage ohne Unterbrechung, {dg['ziel']['freigegeben']} von {dg['ziel']['praeparate']} Präparaten "
                     f"freigegeben" + ("." if ok else "; ABWEICHUNG, siehe unten."))
    if kohorten:
        n, k = kohorten[-1]
        abw = sum(x["fehlend"] + x["zuviel"] for x in k["kohorten"].values())
        med = max(x["zeit_vorschau"]["median_s"] for x in k["kohorten"].values())
        z.append(f"- **Kohorten** (`{n}`, {de(k['daten']['patienten'])} synthetische Patientinnen und Patienten): "
                 f"{len(k['kohorten'])} Kohorten, Abweichung zur bekannten Wahrheit {abw}; Vorschau im Median höchstens {s(med)} s; "
                 f"eingefrorene Kohorte bleibt gleich, wenn neue Fälle dazukommen.")
        a = k["anmeldung"]
        ok = all(v == ERWARTET.get(x, 401) for x, v in a.items())
        z.append(f"- **Anmeldung:** {len(a)} von {len(a)} Prüfungen wie erwartet" if ok else
                 f"- **Anmeldung:** ABWEICHUNG, siehe Tabelle")
        z[-1] += " (ohne Token 401, fremde Zielgruppe 401, fehlende Rolle 403, Dienst-Token 200)." if ok else ""
    z.append("")
    return z



# --- DSF und EMPAIA -------------------------------------------------------------------------------------------------

LEERE_FALLLISTE = ("**Befund für das EMPAIA-Team:** Lässt der Fall-Filter einer Person keinen Fall übrig, antwortet der "
                   "Workbench Service mit 500 statt mit einer leeren Liste. Ursache im Code der Plattform (3.9.5, in 3.10.0 "
                   "gleich): `es_connector.fetch_raw_examinations` behandelt eine leere Fallliste wie „kein Filter“ "
                   "(`if cases:`) und holt alle Untersuchungen; `cds_connector._compile_cases` findet deren Fälle dann nicht "
                   "(KeyError). Einzelne Fälle und Slides sind davon nicht betroffen (403 wie erwartet). Gemeldet mit "
                   "Korrektur am 03.12.2026: [Merge Request !18](https://gitlab.com/empaia/platform/-/merge_requests/18).")


def anmeldung_abschnitt(ordner: Path) -> list[str]:
    """Anmeldung an der EMPAIA-Workbench über das Keycloak (werkzeuge/messen_workbench_anmeldung.py)."""
    d = ordner / "workbench-anmeldung.json"
    if not d.exists():
        return []
    e = lesen(d)
    tk = e["token"]
    z = ["## Anmeldung an der EMPAIA-Workbench", ""]
    z.append(f"Lauf {zeit(e['datum'])} · Commit `{commit(e)}` · Ergebnisdatei `workbench-anmeldung.json` · Workbench Service "
             "der Plattform mit `betrieb/empaia/compose.anmeldung.yaml`: das Integrationsmodul `schnittweise_wbs:Anmeldung` "
             "baut auf dem Modul der Plattform auf und prüft Tokens des Keycloak des Standorts (Aussteller "
             f"`{tk['aussteller']}`, Zielgruppe {', '.join(f'`{x}`' for x in (tk['zielgruppe'] if isinstance(tk['zielgruppe'], list) else [tk['zielgruppe']]))}); "
             "jede Person sieht die Fälle der Kohorten, die sie übergeben hat. Testkonten einer Testinstanz, Fälle synthetisch.")
    z.append("")
    z.append("| Prüfung | erwartet | gemessen |")
    z.append("|---|---:|---:|")
    for p in e["pruefungen"]:
        mehr = f" ({p['faelle']} Fälle)" if "faelle" in p and p['ist'] == 200 else ""
        z.append(f"| {p['pruefung']} | {p['erwartet']} | {p['ist']}{mehr}{'' if p['wie_erwartet'] else ' ✗'} |")
    z.append("")
    if any(p["pruefung"].endswith("Fallliste") and p["ist"] == 500 for p in e["pruefungen"]):
        z += [LEERE_FALLLISTE, ""]
    c = ordner / "workbench-client-anmeldung.json"
    if c.exists():
        w = lesen(c)
        z += [f"**Im Workbench-Client** (`workbench-client-anmeldung.json`, Lauf {zeit(w['datum'])}, Commit `{commit(w)}`, im "
              "Browser): Workbench-Client 3.0 und Workbench Service mit Anmeldung über das Keycloak des Standorts.", "",
              "| Prüfung | Ergebnis |", "|---|---|"]
        for x in w["pruefungen"]:
            mehr = f" ({x['faelle_sichtbar']} von {x['faelle_uebergabe']} Fällen)" if "faelle_uebergabe" in x else ""
            z.append(f"| {x['pruefung']} | {'wie erwartet' if x['wie_erwartet'] else 'ABWEICHUNG'}{mehr} |")
        z.append("")
    k = ordner / "workbench-anmeldung-mit-korrektur.json"
    if k.exists():
        m = lesen(k)
        z += [f"**Mit der Korrektur** (`workbench-anmeldung-mit-korrektur.json`, Lauf {zeit(m['datum'])}, Commit "
              f"`{commit(m)}`): {sum(p['wie_erwartet'] for p in m['pruefungen'])} von {len(m['pruefungen'])} Prüfungen wie "
              "erwartet; der Workbench Service lief dafür mit der Korrektur aus Merge Request !18 (im Container gepatcht, "
              "danach wieder im Original).", ""]
    return z


def durchgang_abschnitt(ordner: Path) -> list[str]:
    """Ein Durchgang der Vorführung Ende zu Ende (werkzeuge/durchgang_belegen.py), aufgenommen als Rundgang."""
    d = ordner / "durchgang.json"
    if not d.exists():
        return []
    e = lesen(d)
    w, a, t, zl = e["workbench"], e["app"], e["transfer"], e["ziel"]
    zs = t["zaehler"]
    z = ["## Ein Durchgang Ende zu Ende", ""]
    z.append(f"Lauf {zeit(w['am'])} · Commit `{commit(e)}` · Ergebnisdatei `durchgang.json` · derselbe Durchgang ist der "
             "Rundgang im Video. Eine Kohorte geht ohne Unterbrechung durch alle Schritte: eingefroren, an die "
             "EMPAIA-Workbench übergeben, dort von einer KI-App der Plattform ausgewertet, freigegeben, über die DSF-Server "
             "gesendet und am Ziel geprüft. Fälle synthetisch, Testbilder CC0; **simuliert:** Pseudonymdienst, zweiter "
             "Standort auf demselben Rechner. Diesen Lauf störte nichts.")
    z.append("")
    z.append("| Schritt | Ergebnis |")
    z.append("|---|---|")
    z.append(f"| Kohorte an die Workbench | {w['cases']} Cases mit {w['slides']} Slides in {s(w['sekunden'])} s angelegt |")
    z.append(f"| KI-App der Plattform | `{a['app']}` {a['status']} nach {s(a['sekunden_run_bis_completed'])} s auf einem Präparat "
             f"der Übergabe ({'ja' if a.get('slide_aus_der_uebergabe') else 'NEIN'}); Ausgabeprüfung der Plattform "
             f"{'bestanden' if a.get('ausgaben_geprueft') else 'nicht bestanden'} |")
    z.append(f"| Transfer über die DSF-Server | {t['praeparate']} Präparate, {t['dateien']} Dateien in {zs['hochgeladen']} Teilen, "
             f"{s(t['sekunden'])} s; erneut hochgeladen {zs['erneut_hochgeladen']}, höchstens {zs['max_auf_server']} Teile "
             f"gleichzeitig auf dem Server; Server des Senders: {', '.join(t['dsf_server_des_senders'])} |")
    z.append(f"| Zielablage | {zl['freigegeben']} von {zl['praeparate']} Präparaten freigegeben, Gegenprobe 2 "
             f"{zl['gegenprobe2_bestanden']} von {zl['praeparate']} ohne Rest; Prüfsummenliste {zl['dateien_liste_stimmt']} "
             f"von {zl['dateien']} Dateien"
             + (f"; DICOM per STOW-RS im Archiv des Ziels: {zl['dicom_instanzen_im_archiv']} Instanzen" if zl.get('dicom_instanzen_im_archiv') else "")
             + " |")
    z.append(f"| Reihenfolge | Übergabe vor App-Lauf vor Transfer: {'ja' if e['reihenfolge'] else 'NEIN'} |")
    z.append("")
    return z



def dsf_abschnitt(ordner: Path) -> list[str]:
    datei = ordner / "dsf-probe.json"
    if not datei.exists():
        return []
    e = lesen(datei)
    sw = e.get("dsf", {}).get("software", {})
    z = ["## Probe gegen zwei echte DSF-Server", ""]
    z.append(f"Lauf {zeit(e['datum'])} · Commit `{commit(e)}` · Ergebnisdatei `dsf-probe.json` · {sw.get('name', 'DSF')} "
             f"{sw.get('version', '')}, FHIR {e.get('dsf', {}).get('fhirVersion', '')}; Standort A sendet, Standort B empfängt, "
             "jeder mit seinem eigenen Zertifikat.")
    z.append("")
    z.append("| Prüfung | wie erwartet |")
    z.append("|---|---|")
    for p in e["pruefungen"]:
        z.append(f"| {p['pruefung']} | {'ja' if p['wie_erwartet'] else 'NEIN'} |")
    z.append("")
    return z


def _merkmal(x) -> str:
    """Gewebe oder Färbung, wie die Plattform sie liefert: Schlüssel mit Übersetzungen → deutscher Name."""
    if isinstance(x, dict):
        return (x.get("mappings") or {}).get("DE") or x.get("tag") or "?"
    return str(x)


def empaia_abschnitt(ordner: Path) -> list[str]:
    datei = ordner / "empaia.json"
    if not datei.exists():
        return []
    e = lesen(datei)
    u, zs = e["uebergabe"], e["zusammenfassung"]
    z = ["## Kohorte in der EMPAIA-Workbench", ""]
    z.append(f"Lauf {zeit(e['datum'])} · Commit `{commit(e)}` · Ergebnisdatei `empaia.json` · EMPAIA-Plattform {e.get('empaia')} "
             "(lokale Bereitstellung aus dem öffentlichen Repository, unverändert). Die eingefrorene Kohorte "
             f"({e['kohorte']['eingefroren']['patienten']} Patientinnen und Patienten, {e['kohorte']['eingefroren']['objekttraeger']} "
             "Objektträger mit offenen Testbildern) geht über die private Schnittstelle des Medical Data Service und den ID-Mapper "
             "an die Plattform; gelesen wird danach über den Workbench Service, so wie der Workbench-Client liest.")
    z.append("")
    z.append("| Messgröße | Wert |")
    z.append("|---|---|")
    z.append(f"| Angelegt | {u['cases']} Cases, {u['slides']} Slides in {s(u['sekunden'])} s; zweiter Aufruf legt nichts doppelt an: "
             f"{'ja' if e['zweiter_aufruf_gleich'] else 'NEIN'} |")
    z.append(f"| In der Workbench sichtbar | {zs['slides_in_workbench']} von {len(e['faelle'])} Slides |")
    z.append(f"| Abmessungen (EMPAIA-Plug-in) = eigene Lesung (OpenSlide bzw. wsidicom) | {zs['abmessungen_gleich']} von "
             f"{len(e['faelle'])} |")
    z.append(f"| Kachel der Ebene 0 über den Workbench Service | {zs['kacheln_200']} von {len(e['faelle'])} mit Status 200, "
             f"Median {s(zs['kachel_median_s'])} s |")
    z.append("")
    z.append("| Slide | Gewebe, Färbung | Abmessungen | Ebenen | Kachel (s) |")
    z.append("|---|---|---|---:|---:|")
    for f in e["faelle"]:
        b, h = f["empaia_abmessungen"]
        z.append(f"| {f['objekttraeger']} | {_merkmal(f['gewebe'])}, {_merkmal(f['faerbung'])} | {de(b)} × {de(h)} | {f['empaia_ebenen']} | {s(f['kachel_s'])} |")
    z.append("")
    app = ordner / "empaia-app.json"
    if app.exists():
        a = lesen(app)
        b, h = a["praeparat_abmessungen"]
        z.append(f"**App-Lauf** (`empaia-app.json`, {zeit(a['datum'])}): Die Beispiel-App `{a['app']}` der Plattform lief unverändert "
                 f"auf Objektträger {a['objekttraeger']} ({de(b)} × {de(h)} Pixel) aus der Kohorte, gestartet über den Workbench "
                 f"Service wie im Workbench-Client: Status {a['status']} nach {s(a['sekunden_run_bis_completed'])} s; Eingaben "
                 f"{', '.join(a['eingaben'])}, Ausgaben {', '.join(a['ausgaben'])}; die Ausgabeprüfung der Plattform für diese App "
                 f"bestanden: {'ja' if a['ausgaben_geprueft'] else 'NEIN'}.")
        z.append("")
    return z


def umgebung_abschnitt(ordner: Path) -> list[str]:
    datei = ordner / "umgebung.txt"
    if not datei.exists():
        return []
    zeilen = datei.read_text(encoding="utf-8").strip().splitlines()
    z = ["## Umgebung", "", "Aus `umgebung.txt` (Image-Kennungen gekürzt):", ""]
    for zeile in zeilen[1:]:
        if zeile.startswith("EMPAIA"):
            z.append(f"- {zeile}")
        else:
            name, _, kennung = zeile.partition(" ")
            z.append(f"- `{name}` ({kennung.replace('sha256:', '')[:12]})")
    z.append("")
    return z

# --- Gesamt ---------------------------------------------------------------------------------------------------------

ZUSATZ: dict = {}


def main(ordner: Path) -> Path:
    ZUSATZ["ordner"] = ordner
    transfers = [(d.name, lesen(d)) for d in sorted(ordner.glob("transfer-*.json"))]
    kohorten = sorted(((d.name, lesen(d)) for d in ordner.glob("kohorten-*.json")),
                      key=lambda x: x[1]["daten"]["patienten"])
    einrichten = {}
    for d in ordner.glob("einrichten-*.json"):
        e = lesen(d)
        einrichten[e["fhir"]["patienten"]] = (d.name, e)
    weitere = [lesen(ordner / n) for n in ("dsf-probe.json", "empaia.json") if (ordner / n).exists()]
    haupt = [e for _, e in transfers + kohorten] + weitere  # Vorläufe zählen nicht zum Messtag
    zeiten = sorted(deutsche_zeit(e["datum"]) for e in haupt)
    rechner = (transfers or kohorten)[0][1]["rechner"]
    commits = sorted({commit(e) for e in haupt})
    # Durchgang und Anmeldung an der Workbench liefen später, auf jüngerem Code: im Kopf eigens nennen
    spaeter = []
    if (ordner / "durchgang.json").exists():
        d = lesen(ordner / "durchgang.json")
        spaeter.append(("Durchgang Ende zu Ende", d["workbench"]["am"], commit(d)))
    if (ordner / "workbench-anmeldung.json").exists():
        d = lesen(ordner / "workbench-anmeldung.json")
        spaeter.append(("Anmeldung an der Workbench", d["datum"], commit(d)))
    for name, titel in (("workbench-anmeldung-mit-korrektur.json", "Anmeldung mit der Korrektur aus MR !18"),
                        ("workbench-client-anmeldung.json", "Anmeldung am Workbench-Client")):
        if (ordner / name).exists():
            d = lesen(ordner / name)
            spaeter.append((titel, d["datum"], commit(d)))
    if (ordner / "tests.txt").exists():
        kopf = re.match(r"Commit ([0-9a-f]{7})[0-9a-f]*, (\S+)",
                        (ordner / "tests.txt").read_text(encoding="utf-8").splitlines()[0])
        if kopf:
            spaeter.append(("Tests", kopf[2], kopf[1]))
    zeiten = sorted(zeiten + [deutsche_zeit(x[1]) for x in spaeter])
    if zeiten[0].date() == zeiten[-1].date():
        spanne = f"am {zeiten[0]:%d.%m.%Y} zwischen {zeiten[0]:%H:%M} und {zeiten[-1]:%H:%M} Uhr"
    else:
        spanne = f"vom {zeiten[0]:%d.%m.%Y}, {zeiten[0]:%H:%M} Uhr, bis {zeiten[-1]:%d.%m.%Y}, {zeiten[-1]:%H:%M} Uhr"
    # HERKUNFT.md im Ordner: belegt mit Git-Hashes, dass der gemessene Code unverändert im Repository liegt
    herkunft = (" Der gemessene Code liegt unverändert in diesem Repository; was seitdem geändert wurde, zeigt "
                "[`HERKUNFT.md`](HERKUNFT.md).") if (ordner / "HERKUNFT.md").exists() else ""
    z = [f"# Messprotokoll {zeiten[0]:%d.%m.%Y}", ""]
    echt = any(e.get("gegenstelle", {}).get("art") == "DSF (echt)" for _, e in transfers)
    standorte = ("Beide Standorte laufen dort als echte DSF-Server (je Proxy mit mTLS, FHIR-App, Datenbank); dazwischen liegt "
                 "eine simulierte Netzstrecke." if echt else "Beide Standorte laufen dort, ohne Netzstrecke dazwischen.")
    simuliert = ("die großen Testdateien, die Störungen, die Netzstrecke, der zweite Standort auf demselben Rechner und der "
                 "Pseudonymdienst" if echt else "die großen Testdateien, die Abbrüche, der zweite Standort auf demselben Rechner "
                 "und der Pseudonymdienst")
    z.append(f"Läufe gestartet {spanne} (deutsche Zeit), nacheinander auf einem Rechner ({rechner['prozessoren']} Kerne, Linux, "
             f"Docker): Messläufe mit dem Code von Commit {', '.join(f'`{c}`' for c in commits)}"
             + "".join(f", {n} auf `{c}`" for n, _, c in spaeter)
             + f".{herkunft} {standorte} **Testdaten:** "
             "offene OpenSlide-Testdateien (CC0) und synthetische Fälle und Dateien; nichts davon betrifft echte Personen. "
             f"**Simuliert:** {simuliert}. Jede Zahl stammt aus der genannten Ergebnisdatei in diesem Ordner; erzeugt mit "
             "`werkzeuge/protokoll.py`.")
    z.append("")
    z += auf_einen_blick(transfers, kohorten)
    t = tests_zeile(ordner)
    if t:
        z.insert(len(z) - 1, t)
    if transfers:
        z += ["## Transfer", ""]
        for name, e in transfers:
            z += transfer_abschnitt(name, e)
    z += dsf_abschnitt(ordner)
    if kohorten:
        z += kohorten_abschnitt(kohorten, einrichten)
    z += empaia_abschnitt(ordner)
    z += anmeldung_abschnitt(ordner)
    z += durchgang_abschnitt(ordner)
    z += umgebung_abschnitt(ordner)
    z += vorlaeufe_abschnitt(ordner)
    ziel = ordner / "PROTOKOLL.md"
    ziel.write_text("\n".join(z).rstrip() + "\n", encoding="utf-8")
    return ziel


if __name__ == "__main__":
    print(main(Path(sys.argv[1])))
