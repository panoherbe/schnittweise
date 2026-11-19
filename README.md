# schnittweise

**Fälle aus dem Forschungsdatenbestand eines Standorts auswählen und die Bilder der Gewebeschnitte pseudonymisiert,
doppelt geprüft und in verschlüsselten Teilen an einen zweiten Standort senden, ohne vorher eine Kopie anzulegen.
Der Prototyp läuft heute; die Messwerte unten stehen mit Datum und Ergebnisdatei im Messprotokoll.**

![Rundgang in fünf Szenen: Anmelden über Keycloak, eine Kohorte über 10.000 synthetische Patientinnen und Patienten, dann die sechs Fälle mit offenen Testbildern, einfrieren, die Fälle mit Label, Freigabe nur mit der Rolle dafür, Pseudonymisieren und Senden in Teilen, Gegenprobe am Ziel, vorher und nachher](medien/rundgang.gif)

<sub>Rundgang: 86 Sekunden, fünf Szenen, ohne Ton; aufgenommen am 19.11.2026 am laufenden Prototyp, beide Standorte auf einem Rechner. Im Video ist das Warten auf den Transfer gekürzt; die Zeiten im Bild stammen aus dieser Aufnahme, die Zahlen unten aus den Messläufen. Testbilder offen (OpenSlide, CC0), Fälle synthetisch: **keine echten Personen**. Bewegtes Bild oben: 4,5 MB. [Video herunterladen (MP4, 3,3 MB)](https://github.com/panoherbe/schnittweise/raw/main/medien/rundgang.mp4) · Text des Rundgangs weiter unten.</sub>

<p align="center">
  <img src="medien/2-vorschau.jpg" width="49%" alt="Kohorte zusammenstellen: Brustkrebs (C50), Färbung HE, Befunddatum 01.01.2024 bis 31.10.2026; die Vorschau zeigt 1.449 Patientinnen und Patienten und 4.346 Objektträger aus 10.000 synthetischen Patientinnen und Patienten, dazu die Verteilung der Färbungen und die Zeit der Suche im FHIR-Server">
  <img src="medien/3-faelle.jpg" width="49%" alt="Fälle in der Kohorte: sechs Karten mit Vorschaubild des Gewebeschnitts, Färbung HE, Befunddatum und Diagnose; rechts je das Label des Objektträgers mit dem Hinweis „bleibt am Standort“">
  <img src="medien/4-ziel.jpg" width="49%" alt="Freigabe und Transfer: freigegeben von freigabe.test; drei Stufen „Pseudonymisieren und prüfen“, „In Teilen senden“ mit 37 von 37 bestätigten Teilen und „Zielablage“ mit sechs Pseudonymen, jeweils „freigegeben, Gegenprobe 2 ohne Rest“">
  <img src="medien/5-vorher-nachher.jpg" width="49%" alt="Vorher und nachher: links das Original an Standort A mit seinem Label, rechts dasselbe Bild an Standort B unter einem Pseudonym, ohne Label; Bilanz „Alle 6 Präparate: Label entfernt, Bild unverändert“">
</p>

<sub>Bilder aus dem Rundgang: Testbilder aus den offenen OpenSlide-Testdaten (CC0), Fälle synthetisch.</sub>

## Worum es geht

**Kurz:** Die richtigen Fälle finden, die Kennungen entfernen, große Bilder sicher übertragen: drei Aufgaben in
einem Ablauf.

Ganze Objektträger-Scans (Whole Slide Images, WSI) sind oft mehrere Gigabyte groß, manche Formate bestehen aus Dutzenden
Dateien, und auf dem Glas klebt ein Label mit Namen und Barcode, das der Scanner mit abfotografiert. Wer solche Bilder für
ein Forschungsvorhaben an einen anderen Standort gibt, muss drei Dinge zugleich lösen:

1. **die richtigen Fälle finden**, mit der Anmeldung und den Rechten des Standorts, aus dessen FHIR-Server;
2. **Kennungen entfernen**, ohne die Bilddaten anzufassen, und das nachweisbar;
3. **große Dateien sicher übertragen**, auch wenn die Verbindung abreißt.

`schnittweise` zeigt den Weg Ende zu Ende: Anmelden → Kohorte auswählen und einfrieren → für den Transfer freigeben →
pseudonymisieren und prüfen → in Teilen senden → in der Zielablage erneut prüfen und freigeben.

## So funktioniert es (ohne Technik)

**Kurz:** Das Original bleibt unverändert. Das System schreibt einen Plan, prüft zweimal und sendet in Teilen; jeden Teil
bestätigt die Empfängerin einzeln.

- **Kohorte:** Eine Forscherin wählt nach Diagnose, Färbung und Zeitraum. Das Ergebnis wird eingefroren: Kommen später
  neue Fälle dazu, bleibt die Auswertung wiederholbar.
- **Änderungsplan statt Kopie:** Statt jede Bilddatei erst zu kopieren und die Kopie zu bereinigen, schreibt das System
  einen Plan: „an dieser Stelle diese neuen Bytes“. Beim Senden entsteht jeder Teil aus dem Original und dem Plan; das
  Original bleibt unverändert, und am sendenden Standort entsteht nie eine bereinigte Vollkopie.
- **Zwei Gegenproben:** Vor dem Versand prüft ein zweites Verfahren mit eigenen Listen und Regeln Kopf- und Metadaten
  genau der Bytes, die gesendet würden (die Bildkacheln ändert der Plan nicht).
  Am Ziel prüft die Empfängerin noch einmal, ohne die Klardaten zu kennen. Findet eine Probe etwas, bleibt das Präparat
  gesperrt.
- **Teile, Quittung, Wiederaufnahme:** Die Daten gehen verschlüsselt in Teilen (höchstens 200 MiB). Jeder Teil wird
  quittiert und danach gelöscht. Nach einem Abbruch geht es beim ersten nicht quittierten Teil weiter.

## Was Sie brauchen → läuft hier schon

**Kurz:** Zu jedem Bedarf ein Messwert aus den Läufen vom 19.11.2026.

Gemessen am 19.11.2026 auf einem Rechner, beide Standorte dort, mit dem Code, der hier liegt
([Herkunft](nachweis/2026-11-19/HERKUNFT.md)); Testdaten offen (CC0) oder synthetisch. Alle Zahlen mit Ergebnisdatei im
[Messprotokoll](nachweis/2026-11-19/PROTOKOLL.md).

| Was gebraucht wird | Was der Prototyp heute zeigt |
|---|---|
| **Fälle finden, nur mit Anmeldung und passender Rolle** | Anmeldung über Keycloak. Ohne gültige Anmeldung lehnen Kohortendienst und FHIR-Server ab (Fehler 401), ohne die Rolle „transfer-freigabe“ gibt es keine Freigabe (Fehler 403). Der FHIR-Server nimmt nur Anmeldungen an, die für ihn ausgestellt sind. |
| **Kohorten, die gleich bleiben** | 10.000 synthetische Patientinnen und Patienten mit 47.908 Objektträgern: vier Kohorten ohne jede Abweichung zur bekannten Wahrheit; die Vorschau dauert typischerweise höchstens 0,36 s (Median). Eine eingefrorene Kohorte bleibt gleich, auch wenn 50 neue passende Fälle dazukommen. |
| **Bilder ansehen, wo sie liegen** | Herstellerdatei direkt aus der Ablage (OpenSlide): öffnen höchstens 17 ms, erstes Bildstück höchstens 21 ms. DICOM aus dem Bildarchiv (DICOMweb): öffnen 0,3 bis 3,2 s, erstes Bildstück 0,03 bis 0,50 s. |
| **Große Dateien ohne Kopie vorab** | Für eine Datei mit 42,7 GB (simuliert) las das System 11 MB, um den Änderungsplan zu schreiben; für Hamamatsu-1.ndpi mit 6,9 GB (offen) lasen WSI-Anon, Katalog-Ergänzung und Fingerabdruck zusammen 14,7 MB. Gesendet wird direkt aus Original und Plan. |
| **Abbrüche überstehen** | 62,4 GB in 299 Teilen (davon 55,5 GB synthetische Großdateien) trotz vier eingespielter Abbrüche (simuliert): kein quittierter Teil ein zweites Mal gesendet, höchstens 2 Teile gleichzeitig auf dem Server, Speicher höchstens 119 MiB. |
| **Nichts verfälscht** | Prüfsummen: 41 von 41 Dateien gleich. Bildbereiche der Aperio-, Hamamatsu- und MIRAX-Präparate: 96 von 96 bitgleich zum Original (36 davon aus den synthetischen Großdateien). |
| **Keine Kennungen am Ziel** | Gegenprobe 1 ohne Rest an allen 10 Präparaten (Aperio, Hamamatsu, MIRAX, DICOM WSI); Gegenprobe 2 am Ziel: alle freigegeben. |
| **Ende zu Ende** | Von der Freigabe bis zur geprüften Zielablage: sechs Präparate in 27 s; DICOM landet im Bildarchiv des Ziels. |

## In zwei Minuten selbst prüfen

**Kurz:** Ein Befehl baut, ein zweiter schickt zwei erfundene Präparate durch den ganzen Ablauf, ohne Download.

Zwei erfundene Präparate (mit Label, Übersichtsbild und erfundenen Kennungen) durchlaufen Planen, Gegenprobe 1, den
Transfer in Teilen mit vier eingespielten Abbrüchen und Gegenprobe 2; am Ende werden Prüfsummen und Bildbereiche mit dem
Original verglichen. Ohne Testdaten aus dem Netz:

```bash
git clone https://github.com/panoherbe/schnittweise.git && cd schnittweise
docker build -t schnittweise .
docker run --rm schnittweise python werkzeuge/schnellprobe.py
```

Das erste Bauen lädt die Bibliotheken und dauert einige Minuten; danach läuft die Probe in Sekunden durch. Ihre
Ergebnisdatei liegt im Container und verschwindet mit ihm. Die ganze Vorführung mit Anmeldung, Kohorten und Zielablage startet `docker compose` (unten unter „Starten“).

## Was Sie heute schon prüfen können

**Kurz:** Tests, Messprotokoll und die Korrekturen an WSI-Anon liegen offen im Repository.

- **Die Tests** laufen ohne Daten und ohne Netz, bei jeder Änderung auch auf GitHub: `docker run --rm schnittweise python -m pytest -q`.
- **Das Messprotokoll** in `nachweis/` mit allen Ergebnisdateien.
- **Die Korrekturen an WSI-Anon** in `fremd/wsi-anon/korrekturen/`: fünf Korrekturen (vier Fehler und eine
  Katalog-Ergänzung), gefunden mit der Gegenprobe und mit einer Speicherprüfung (AddressSanitizer) an offenen Testdateien, jeweils mit Begründung
  (`fremd/wsi-anon/HERKUNFT.md`).

## Was der Prototyp noch nicht ist

**Kurz:** Ein Prototyp auf einem Rechner mit Testinstanzen; diese Punkte kommen für den Betrieb dazu.

- Der Transfer folgt dem Muster des Data Sharing Framework (DSF): Nachrichten als `Task`, Daten als `Binary`, Abruf auch
  bereichsweise. Im Prototyp steht dafür ein **Stellvertreter-Server**, der genau diese Schnittstellen nachbildet; das
  Prozess-Plug-in für einen echten DSF-Betrieb ist der nächste Schritt.
- Der **Pseudonymdienst ist simuliert** (HMAC mit einem Schlüssel des Standorts). Im Betrieb liefert ihn eine
  Treuhandstelle über dieselbe schmale Schnittstelle.
- Keycloak, FHIR-Server (Blaze) und DICOM-Archive (Orthanc) laufen als **lokale Testinstanzen**; die Fälle sind
  **synthetisch** und an den Aufbau des Kerndatensatz-Moduls Pathologie der Medizininformatik-Initiative angelehnt, aber
  nicht gegen dessen Profile validiert.
- Beide Standorte laufen auf **einem Rechner**; Durchsätze ohne Netzstrecke. Abbrüche und große Dateien von 2,1, 10,7 und
  42,7 GB sind **simuliert**; echt ist dabei Hamamatsu-1.ndpi mit 6,9 GB (CC0).
- DICOM WSI sendet der Prototyp aus einem Spiegel der Instanzen im Dateisystem, nicht direkt aus dem DICOMweb-Archiv
  des Standorts; gelesen und angezeigt wird über DICOMweb.
- Gegenprobe 1 prüft bei MIRAX bisher die Textdateien (Slidedat.ini, Index.dat); dass Label und Übersicht entfernt
  sind, sichern dort der Planer und Gegenprobe 2 am Ziel.
- Formate: geprüft sind Aperio SVS, Hamamatsu NDPI, MIRAX und DICOM WSI mit den genannten offenen Testdateien.

## Text des Rundgangs

<details><summary>Untertitel und Karten zum Nachlesen (86 Sekunden)</summary>

| Zeit | Text |
|---:|---|
| 0:00 | *Titelkarte:* schnittweise · Prototyp 0.1.0. „Gewebeschnitte für die Forschung weitergeben.“ Fälle aus FHIR wählen, Bilder pseudonymisieren, doppelt prüfen und verschlüsselt in Teilen senden, ohne Kopie vorab. Rundgang ohne Ton, aufgenommen am 19.11.2026; Panagiotis Herbe, panoherbe.com |
| 0:04 | Anmelden über Keycloak des Standorts. (Testkonto mit der Rolle „Forschung“, Testinstanz auf diesem Rechner.) |
| 0:14 | Kohorte wählen: Diagnose, Färbung, Zeitraum. (Die Vorschau fragt den FHIR-Server: 10.000 synthetische Patientinnen und Patienten.) |
| 0:21 | Für den Rundgang: die sechs Fälle mit Bild. (Die synthetischen Fälle haben keine Bilddateien; Bilder haben die sechs Fälle mit offenen Testdateien (CC0).) |
| 0:28 | Einfrieren: Die Kohorte bleibt, wie sie ist. (Gespeichert als FHIR Group und List; neue Fälle ändern sie nicht.) |
| 0:34 | Die Fälle mit ihren Bildern, direkt aus der Ablage. (Das Label auf dem Glas, oft mit Name oder Fallnummer, bleibt am Standort.) |
| 0:41 | Freigeben darf nur, wer die Rolle dafür hat. (Die Forscherin hat sie nicht: Der Dienst antwortet mit 403.) |
| 0:47 | Anmelden als freigabe.test. (Testkonto mit der Rolle „Freigabe für den Transfer“; die eingefrorene Kohorte bleibt.) |
| 0:53 | Pseudonymisieren, prüfen, in Teilen senden. (Ohne Kopie vorab; verschlüsselt; Standort B bestätigt jeden Teil.) |
| 0:58 | Am Ziel: Gegenprobe 2, dann freigegeben. (DICOM geht per STOW-RS ins Archiv des Ziels; die Zeit im Bild stammt aus dieser Aufnahme.) |
| 1:05 | Vorher und nachher: Label entfernt, Bild unverändert. (Links Standort A, rechts das Pseudonym an Standort B.) |
| 1:11 | *Messkarte:* Gemessen am 19.11.2026. 62,4 GB in 299 Teilen trotz 4 eingespielter Abbrüche (simuliert); 0 bestätigte Teile doppelt gesendet. 96 von 96 Bildbereiche bitgleich zum Original; Prüfsummen 41 von 41 Dateien gleich. 0 Fehler in 4 Kohorten über 10.000 synthetische Patientinnen und Patienten, gegen die bekannte Wahrheit. 5 Korrekturen an WSI-Anon, gefunden mit Gegenprobe und Speicherprüfung, offen im Repository. Ein Rechner, zwei Standorte simuliert; Testbilder CC0, Fälle synthetisch; Messprotokoll im Repository |
| 1:20 | *Schlusskarte:* Selbst ausprobieren: github.com/panoherbe/schnittweise. docker build, dann die Schnellprobe; die ganze Vorführung mit docker compose. Code MIT; WSI-Anon (EMPAIA, MIT) mit dokumentierten Korrekturen; Testbilder OpenSlide (CC0); Fälle und große Dateien synthetisch; Panagiotis Herbe |

</details>

## Kontakt

Panagiotis Herbe · [panoherbe.com](https://www.panoherbe.com) · kontakt@panoherbe.com

## Für Ihre IT: Technik im Detail

**Kurz:** Bausteine, Start mit Docker, Messwege und Lizenzen, damit Ihre IT alles nachbauen kann.

### Aufbau

| Baustein | Aufgabe | hier |
|---|---|---|
| Keycloak 26.8.2 | Anmeldung (OpenID Connect), Rollen „forschung“ und „transfer-freigabe“ | `betrieb/keycloak/` |
| Blaze 1.13.0 | FHIR-Server mit Token-Prüfung (Aussteller, Zielgruppe „fhir“) | `compose.yaml` |
| Kohortendienst | Kohorte anlegen, Vorschau, einfrieren (`Group` + `List`), Fallliste in der Form der Medical Data API v3 von EMPAIA, Bild über OpenSlide bzw. DICOMweb | `schnittweise/dienste/kohorten.py` |
| Planer | Änderungsplan je Datei: Herstellerformate über WSI-Anon mit aufzeichnender Dateischicht, DICOM WSI über eigenen Planer (PS3.15 Basisprofil, Auszug) | `schnittweise/formate/`, `wsianon_plan/` |
| Gegenproben | vor dem Versand gegen die Spuren des Originals, am Ziel nach Regeln | `schnittweise/gegenprobe.py` |
| Transfer | Teile ≤ 200 MiB, AES-256-GCM mit für die Empfängerin gekapseltem Schlüssel, Quittung, Löschen, Wiederaufnahme, Aufräumen nach 24 h | `schnittweise/transfer.py`, `schnittweise/krypto.py` |
| DSF-Stellvertreter | `Binary` (roh, Range, Löschen) und `Task` je Standort | `schnittweise/dienste/dsf_stellvertreter.py` |
| Zielablage | Gegenprobe 2, DICOM per STOW-RS ins Archiv, Herstellerformate in die Objektablage | `schnittweise/lauf.py` |

### Starten

```bash
python3 werkzeuge/einrichten.py           # Geheimnisse in .env, Realm, Schlüssel (nichts davon im Repo); braucht cryptography
docker compose build
docker compose up -d keycloak fhir dicomweb-a dicomweb-b dsf-a dsf-b kohorten empfaenger-b
docker compose --profile werkzeug run --rm werkzeug python werkzeuge/testdaten_laden.py /daten/quellen   # ≈ 0,7 GB
docker compose --profile werkzeug run --rm werkzeug python werkzeuge/demo_einrichten.py \
    --quellen /daten/quellen --wsi /daten/wsi --fhir-daten /arbeit/fhir --patienten 2000
```

Danach `http://localhost:18090` öffnen. Testkonten: `forschung.test` (Rolle Forschung) und `freigabe.test` (dazu die
Rolle Freigabe für den Transfer); ihre Passwörter stehen in `.env`. `einrichten.py` braucht Python 3.12 oder neuer
mit dem Paket `cryptography` (`pip install cryptography`). Für den Großdatei-Lauf lädt `testdaten_laden.py … --mit-gross`
zusätzlich Hamamatsu-1.ndpi (6,9 GB).

### Messen

- Transfer: `werkzeuge/messen_transfer.py --eingang … --abbrueche` (große Testdateien: `werkzeuge/grosse_testdatei.py`)
- Kohorten und Ende zu Ende: `werkzeuge/demo_einrichten.py … --patienten 10000`, dann `werkzeuge/messen_kohorten.py`
- Protokoll aus den Ergebnisdateien: `werkzeuge/protokoll.py nachweis/<Datum>`
- In zwei Minuten ohne Download: `werkzeuge/schnellprobe.py` (zwei synthetische Präparate, vier Abbrüche)

### Daten und Lizenzen

- **Code dieses Repositorys: MIT** ([`LICENSE`](LICENSE)), wie WSI-Anon und die EMPAIA-Plattform; die Korrekturen an
  WSI-Anon stehen damit unter derselben Lizenz wie ihr Ursprung.
- Testbilder: OpenSlide-Testdaten, alle **CC0** (Liste mit Prüfsummen: `werkzeuge/testdaten.json`).
- Fälle und große Testdateien: synthetisch, mit festem Startwert erzeugt.
- WSI-Anon (EMPAIA, MIT) liegt unverändert unter `fremd/wsi-anon/`; Korrekturen werden beim Bau angewandt.
- OpenSlide (LGPL 2.1) über `openslide-bin`, unverändert und dynamisch geladen; wsidicom (Apache 2.0), pydicom (MIT),
  tifffile (BSD).
- Schrift der Oberfläche: Albert Sans (SIL Open Font License 1.1, `schnittweise/dienste/schrift/OFL.txt`).
- Container-Images unverändert aus ihren Registries, nicht Teil dieses Repositorys: Keycloak und Blaze (Apache 2.0),
  Orthanc (GPL 3.0, DICOMweb-Plug-in AGPL 3.0).
