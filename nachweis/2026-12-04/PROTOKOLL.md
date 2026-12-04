# Messprotokoll 04.12.2026

**Kurz:** Am 04.12.2026 (00:31–03:56 und 13:04–13:44 Uhr deutscher Zeit; die meisten Ergebnisdateien nennen UTC, eine Stunde
früher, also teils noch den 03.12.) liefen auf einem Rechner: das Bildarchiv dcm4chee in der Version von Kaapana 0.7.1
an beiden Standorten statt Orthanc, davor eine Zugriffsschicht mit Token wie in Kaapana, die DICOMweb-Quelle für die
EMPAIA-Workbench, ein Obduktionsfall (NATON) mit zwei Gewebeschnitten und postmortaler CT Ende zu Ende, Kohorten mit 300 synthetischen Obduktionen, WSI-Anon 3.10.0 unverändert aus dem EMPAIA-Repository, ein
FHIR-Ausfall und die Release-Prüfung des Images. Simuliert sind: Fälle, Sektionsnummer, Label und CT des
Obduktionsfalls, große Testdateien, Pseudonymdienst, zweiter Standort, Netzstrecke und Störungen. Echt sind die
offenen Testbilder (OpenSlide, CC0), Keycloak, Blaze, dcm4chee, die EMPAIA-Plattform 3.9.5 und die DSF-Server 2.1.3.

Jede Ergebnisdatei nennt ihren Commit; die Läufe a bis f liefen auf Commits der Entwicklungsversion 0.1.1.dev0, g bis i auf 0.2.0; veröffentlicht als Release v0.2.0 (danach nur Doku).

## Läufe

| Teil | Commit | Was | Ergebnisdatei |
|---|---|---|---|
| a | `5a264ea` | Tests 72 von 72; Einrichten, Workbench über DICOMweb (Median 0,049 s) und Obduktionsfall mit einem Schnitt (30 von 30, 27 Teile): Ergebnisdateien dieser Fassung im Verlauf des Repositorys, ersetzt durch Teil h | (Verlauf) |
| a | `9fe2712` | Kohorten: 48.670 Objektträger von 10.307 Personen (davon 301 Obduktionen), fünf Kohorten ohne Abweichung zur Wahrheit (auch „Obduktion, COVID-19, Lunge“: 30 von 30), Vorschau im Median 0,045–0,912 s, Fallliste 0,062–0,840 s, eingefroren gleich nach 50 neuen Fällen, Anmeldung 6 von 6, Ende zu Ende 37 Teile über die DSF-Server | `kohorten-10000.json` |
| b | `9da97b2` | WSI-Anon aus EMPAIA 3.10.0 unverändert: Tests 66 von 66 (6 übersprungen ohne FHIR-Testserver) | `tests-wsianon310.txt` |
| b | `9da97b2` | Transfer über die echten DSF-Server mit Netzstrecke (250 Mbit/s, 20 ms, 0,05 %) und fünf Störungen: sechs offene Präparate, 37 Dateien, 0 erneut hochgeladen, höchstens 2 Teile auf dem Server, 6 von 6 freigegeben, Prüfsummen 37 von 37, Bildbereiche 48 von 48 | `transfer-dsf-offen-wsianon310.json` |
| b | `9da97b2` | dasselbe mit Hamamatsu-1.ndpi (6,9 GB, Ebene 0 über 4 GiB): 33 Teile in 689 s (10,0 MB/s), 0 erneut, freigegeben, Prüfsumme gleich, Bildbereiche 12 von 12 | `transfer-dsf-h1-wsianon310.json` |
| d | `2c00f6d` | FHIR-Ausfall: vorher 200 (1.588 Objektträger), FHIR-Server gestoppt → 503 mit Kennung nach 4 Versuchen in 4,1 s, Workbench antwortet weiter (7 Fälle), danach 200 mit 1.588; Protokollzeile mit derselben Kennung | `fhir-ausfall.json`, `fhir-ausfall-protokoll.txt` |
| d | `2c00f6d` | Release-Prüfung vorher: SBOM 151 Komponenten, Trivy 0.76.2: 7 hohe Lücken mit verfügbarer Korrektur (zlib, zstd; in pip mitgeliefertes msgpack, urllib3, pkg_resources) | `release-pruefung-vorher.txt`, `trivy-vorher.json` |
| f | `eb31dcb` | Selbsttest der Standortwerte am laufenden Stapel: grün in 0,7 s (Schema, Token, FHIR mit einem Beispielbefund, EMPAIA); FHIR_BASIS falsch → „FHIR_BASIS: nicht erreichbar“ nach 4,7 s; EMPAIA_DICOM_QUELLE falsch → Schemafehler mit Feldname | `selbsttest.json` |
| g | `56bef7b` | Alle sieben offenen Herstellerdateien ohne Transfer (Plan aus WSI-Anon 3.10.0 mit Katalog-Ergänzung, Gegenprobe 1, Ausgabe, Gegenprobe 2, 12 Bildbereiche je Datei): Aperio CMU-1-Small-Region und CMU-1, Hamamatsu-2 und Hamamatsu-1 (6,9 GB), MIRAX, dazu neu Ventana-1.bif und Philips-1.tiff; 7 von 7 bestehen beide Gegenproben, 84 von 84 Bildbereichen bitgleich. Zwei Funde vorher: Ventana-1.bif enthält verwaiste ältere Kopien der Verzeichniswerte mit der Aufnahmezeit (kein TIFF-Leser sieht sie, WSI-Anon bereinigt sie nicht; Gegenprobe 1 sperrte die Datei), Philips-1.tiff nennt in DICOM_DERIVATION_DESCRIPTION den Quelldateinamen mit Fallnummer, Strichcode und Scanzeit (WSI-Anon entfernt nur den Strichcode; Gegenprobe 2 sperrte die Datei). Beide jetzt in der Katalog-Ergänzung, Tests dazu. OpenSlide 4.0.1 öffnet Ventana-1.bif nicht (Bildrichtung LEFT): dort prüft Gegenprobe 2 mit tifffile, Kacheln als Rohbytes | `formate.json` |
| h | `dc66cc4` | Zugriffsschicht vor dcm4chee an Standort A (`zugang-a`, Token des Keycloak mit Zielgruppe „bildarchiv“, Rollen `bildarchiv-lesen` und `-schreiben`); DSF, EMPAIA und FHIR frisch. Einrichten: 10.000 synthetische Fälle, 300 synthetische Obduktionen und der Obduktionsfall mit zwei Schnitten (DICOM WSI im Archiv, Aperio SVS); 48.671 Objektträger, 156 DICOM-Instanzen per STOW-RS im Archiv A | `einrichten.json` |
| h | `dc66cc4` | Demo-Kohorte an die EMPAIA-Workbench, die zwei DICOM-Präparate über DICOMweb direkt aus dcm4chee, das Plug-in holt sein Token per Client Credentials und liest durch die Zugriffsschicht: 6 von 6 Slides, Abmessungen 6 von 6 gleich, Kacheln 6 von 6, Median 0,045 s; zweiter Aufruf gleich | `empaia-dicomweb.json` |
| h | `dc66cc4` | Obduktionsfall Ende zu Ende (siehe unten) | `durchgang-naton.json` |
| i | `813bdd0` | Tests auf dem Endstand: 83 von 83 gegen einen leeren Blaze (in Teil h fiel der neue Test der Schicht an seiner Attrappe durch, 82 von 83; Code der Dienste zwischen h und i gleich, nur Test und Messwerkzeug berichtigt) | `tests.txt` |
| i | `813bdd0` | Zugriffsschicht: ohne Token 401, Token einer Person ohne Zielgruppe „bildarchiv“ 401, Plug-in liest 200 und darf nicht schreiben (STOW 403), Kohortendienst liest 200: 5 von 5 wie erwartet. DICOM WSI (30.720 × 39.168) mit wsidicom durch die Schicht: öffnen 0,179 s, 8 Kacheln im Median 0,019 s; direkt im Archiv 0,117 s und 0,020 s | `zugang.json` |
| e | `3d73eed` | nach der Korrektur (Sicherheitsupdates beim Bau, pip entfernt): 73 von 73 Tests, Schnellprobe 2 von 2, SBOM 132 Komponenten, Trivy: 0 hohe oder kritische Lücken mit Korrektur | `tests-ende.txt`, `release-pruefung.txt`, `sbom.cdx.json`, `trivy.json` |

Versionen der Images: `umgebung.txt` (dcm4chee-arc-psql 5.33.1, slapd-dcm4chee 2.6.7-33.1, postgres-dcm4chee 17.1-33;
Archiv und LDAP in denselben Versionen wie Kaapana 0.7.1, `services/store/dcm4chee` im Kaapana-Repository; dessen PostgreSQL ist ein eigenes Basisimage, 17.7).

## Obduktionsfall (NATON) Ende zu Ende (`durchgang-naton.json`)

Teil h (`dc66cc4`, 13:33–13:34 Uhr deutscher Zeit):

1. **Kohorte** nach Befundart (Obduktionsbefund, LOINC 18743-5), Todesursache (ICD-10-GM U07.1) und Organ (Lunge, über
   Objektträger → Block → Probe gesucht): 32 Objektträger von 31 Personen, gegen die Wahrheit des Generators 0 fehlend,
   0 zu viel; eingefroren als `Group` und `List`.
2. **Workbench:** Der Fall mit Bild kommt als Case mit zwei Slides in die EMPAIA-Workbench: der Schnitt als DICOM WSI
   (23.374 × 22.079 Pixel), den die Plattform über das DICOMweb-Plug-in mit Token durch die Zugriffsschicht direkt aus
   dcm4chee liest (Verweisdatei `*.dcmweb`, keine Kopie), und ein zweiter Schnitt als Aperio SVS (2.220 × 2.967) aus der
   Ablage; Abmessungen gleich der Lesung im Archiv, je vier Kacheln mit 200. Die 30 übrigen Obduktionen haben kein Bild.
3. **KI-App:** Beispiel-App TA03 der Plattform auf dem DICOM-Slide, COMPLETED nach 2,1 s, Ausgaben geprüft.
4. **Freigabe und Transfer:** beide Schnitte (DICOM WSI mit 3 Instanzen, Aperio SVS) und die postmortale CT desselben
   Falls (24 Schichten) in 28 Teilen über die echten DSF-Server 2.1.3 (49 s), alle drei bestehen Gegenprobe 1, 28 von 28
   quittiert.
5. **Zielstandort B:** Gegenprobe 2 für alle drei bestanden, alle freigegeben; DICOM per STOW-RS im dcm4chee von
   Standort B, SVS in der Objektablage. Eine Suche nach dem Patienten-Pseudonym findet Schnitt (SM) und CT: Record
   Linkage zwischen Pathologie und Radiologie (das Archiv B enthält dazu dieselben Studien aus Teil a unter demselben
   Pseudonym). In keiner der 28 Dateien (103 MB) und in keinem Attribut der 54 Instanzen im Zielarchiv (WADO-RS
   Metadaten, alle Attribute) stehen Sektionsnummer, Patientenkennung, Name oder Einrichtung. Der SVS-Schnitt trägt nur
   sein Objektträger-Pseudonym; ein Patienten-Pseudonym je Herstellerdatei steht im Linkage-Datensatz des Auftrags.

Testdaten des Falls: `werkzeuge/obduktion_testdaten.py` (Pyramide eines offenen Testbilds mit simuliertem
Obduktionskopf und einem Label mit eingebrannter Sektionsnummer; CT als Phantom in Hounsfield-Werten). Messwerkzeug:
`werkzeuge/messen_naton.py`; nachbauen: README, Abschnitt „Messen“.
