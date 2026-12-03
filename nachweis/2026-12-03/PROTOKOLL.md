# Messprotokoll 03.12.2026

Läufe gestartet am 03.12.2026 zwischen 17:11 und 22:45 Uhr (deutsche Zeit), nacheinander auf einem Rechner (16 Kerne, Linux, Docker): Messläufe mit dem Code von Commit `e0f3936`, Durchgang Ende zu Ende auf `8a406f3`, Anmeldung an der Workbench auf `9b51f17`, Anmeldung mit der Korrektur aus MR !18 auf `a96b4b7`, Anmeldung am Workbench-Client auf `dd9db4e`, Tests auf `07d44d8`. Beide Standorte laufen dort als echte DSF-Server (je Proxy mit mTLS, FHIR-App, Datenbank); dazwischen liegt eine simulierte Netzstrecke. **Testdaten:** offene OpenSlide-Testdateien (CC0) und synthetische Fälle und Dateien; nichts davon betrifft echte Personen. **Simuliert:** die großen Testdateien, die Störungen, die Netzstrecke, der zweite Standort auf demselben Rechner und der Pseudonymdienst. Jede Zahl stammt aus der genannten Ergebnisdatei in diesem Ordner; erzeugt mit `werkzeuge/protokoll.py`.

## Auf einen Blick

- **Große Dateien** (`transfer-dsf-gross.json`): 62,4 GB in 299 Teilen über zwei echte DSF-Server und die simulierte Netzstrecke, 10,6 MB/s, trotz 5 eingespielter Störungen (simuliert); Speicher höchstens 102 MiB; höchstens 2 Teile gleichzeitig auf dem Server; 0 Teile erneut hochgeladen; Prüfsummen 4 von 4 gleich, Bildbereiche 48 von 48 bitgleich.
- **Keine Kopie vorab:** Für die größte Datei (sim-40gb.svs, 42,7 GB, eigener TIFF-Planer) las der Planer 11,0 MB in 0,025 s. Mit WSI-Anon bei Hamamatsu-1.ndpi (6,9 GB): 14,7 MB in 0,303 s.
- **Gegenprobe 1** ohne Rest bei 10 von 10 Präparaten (Aperio SVS, DICOM WSI, Hamamatsu NDPI, MIRAX).
- **Jeder Teil einmal geladen** (`abgleich-geladen.json`): geladene Bytes am Ziel = Summe der Teile in 2 von 2 Läufen; wiederholte Meldungen für schon gesicherte Teile (337) erkannt und nur quittiert.
- **DSF-Schnittstellen** (`dsf-probe.json`): 11 von 11 Prüfungen am echten Server wie erwartet.
- **EMPAIA-Workbench** (`empaia.json`): 6 von 6 Präparaten der Kohorte in der Workbench, Abmessungen 6 von 6 gleich; Beispiel-App COMPLETED nach 2,1 s.
- **Anmeldung an der Workbench** (`workbench-anmeldung.json`): 10 von 11 Prüfungen wie erwartet (Tokens des Keycloak, Fall-Filter je Person); die übrige fand einen Fehler im Workbench Service (gemeldet mit Korrektur, Merge Request !18; mit ihr 11 von 11), siehe unten.
- **Anmeldung am Workbench-Client** (`workbench-client-anmeldung.json`): 5 von 5 Prüfungen im Browser wie erwartet (Anmeldemaske, Keycloak des Standorts, nur eigene Fälle).
- **Ein Durchgang Ende zu Ende** (`durchgang.json`): Kohorte → Workbench mit KI-App → DSF-Server → Zielablage ohne Unterbrechung, 6 von 6 Präparaten freigegeben.
- **Kohorten** (`kohorten-10000.json`, 10.000 synthetische Patientinnen und Patienten): 4 Kohorten, Abweichung zur bekannten Wahrheit 0; Vorschau im Median höchstens 0,384 s; eingefrorene Kohorte bleibt gleich, wenn neue Fälle dazukommen.
- **Anmeldung:** 6 von 6 Prüfungen wie erwartet (ohne Token 401, fremde Zielgruppe 401, fehlende Rolle 403, Dienst-Token 200).
- **Tests** (`tests.txt`, Commit `07d44d8`, 03.12.2026, 22:45 Uhr): 67 von 67 bestanden, 12,2 s.

## Transfer

### Große Dateien: 2,1, 10,7 und 42,7 GB simuliert, Hamamatsu-1.ndpi 6,9 GB (CC0); echte DSF-Server 2.1.3; Netzstrecke und fünf Störungen simuliert

Lauf 03.12.2026, 17:13 Uhr · Commit `e0f3936` · Ergebnisdatei `transfer-dsf-gross.json` · Teile zu 200 MiB, höchstens 2 gleichzeitig auf dem Server des Senders

Gegenstelle: zwei echte DSF-Server (Data Sharing Framework 2.1.3 (v2.1.3/e1bedf2), je Proxy mit mTLS, FHIR-App und Datenbank). Netzstrecke (simuliert): tc netem am WAN-Ausgang beider DSF-Proxys: delay 20ms rate 250mbit loss 0.05%.

| Präparat | Format | Planer | Dateien | Größe (MB) | beim Planen gelesen (MB) | Anteil | Planen (s) | Gegenprobe 1 |
|---|---|---|---:|---:|---:|---:|---:|---|
| Hamamatsu-1.ndpi | Hamamatsu NDPI | WSI-Anon | 1 | 6.901 | 14,7 | 0,21 % | 0,303 | ohne Rest |
| sim-10gb.svs | Aperio SVS | eigener TIFF-Planer | 1 | 10.663 | 9,0 | 0,08 % | 0,015 | ohne Rest |
| sim-2gb.svs | Aperio SVS | eigener TIFF-Planer | 1 | 2.132 | 8,5 | 0,40 % | 0,022 | ohne Rest |
| sim-40gb.svs | Aperio SVS | eigener TIFF-Planer | 1 | 42.685 | 11,0 | 0,03 % | 0,025 | ohne Rest |

| Messgröße | Wert |
|---|---|
| Dateien, Teile | 4, 299 |
| Nutzdaten | 62.381 MB |
| Dauer, Durchsatz | 5.878 s, 10,6 MB/s (über die simulierte Netzstrecke; Störungen und Wiederanlauf eingerechnet) |
| Spitzen-Speicher Sender / Empfängerin | 102 / 101 MiB |
| Teile gleichzeitig auf dem Server (höchstens; am Ende) | 2; 0 |
| Hochgeladen, davon erneut | 299, 0 (verwaiste Teile beim Neustart gelöscht: 0) |
| Am Ziel geladen | 62.381 MB in 299 Teilen; Meldungen für schon gesicherte Teile: 336 (nur erneut quittiert, nicht erneut geladen) |
| Eingespielte Störungen (simuliert) | Sender hart beendet nach 49 quittierten Teilen, Empfängerin hart beendet nach 99 quittierten Teilen, Netzstrecke 15 s unterbrochen nach 149 quittierten Teilen, FHIR-App des DSF-Servers des Senders neu gestartet nach 199 quittierten Teilen, Sender hart beendet nach 249 quittierten Teilen |
| Zielablage | 4 von 4 Präparaten freigegeben (Gegenprobe 2) |
| SHA-256 empfangen = aus Original und Plan berechnet | 4 von 4 Dateien |
| Bildbereiche bitgleich zum Original (OpenSlide, Ebene 0, je 256 × 256 Pixel) | 48 von 48 |

### Offene Testdaten (CC0), sechs Präparate; echte DSF-Server 2.1.3; Netzstrecke und fünf Störungen simuliert

Lauf 03.12.2026, 17:11 Uhr · Commit `e0f3936` · Ergebnisdatei `transfer-dsf-offen.json` · Teile zu 200 MiB, höchstens 2 gleichzeitig auf dem Server des Senders

Gegenstelle: zwei echte DSF-Server (Data Sharing Framework 2.1.3 (v2.1.3/e1bedf2), je Proxy mit mTLS, FHIR-App und Datenbank). Netzstrecke (simuliert): tc netem am WAN-Ausgang beider DSF-Proxys: delay 20ms rate 250mbit loss 0.05%.

| Präparat | Format | Planer | Dateien | Größe (MB) | beim Planen gelesen (MB) | Anteil | Planen (s) | Gegenprobe 1 |
|---|---|---|---:|---:|---:|---:|---:|---|
| CMU-1-Saved-1_16.mrxs | MIRAX | WSI-Anon | 22 | 5,7 | 6,3 | 110 % | 0,082 | ohne Rest |
| CMU-1-Small-Region.svs | Aperio SVS | WSI-Anon | 1 | 1,9 | 2,7 | 138 % | 0,008 | ohne Rest |
| CMU-1.svs | Aperio SVS | WSI-Anon | 1 | 178 | 5,3 | 3 % | 0,016 | ohne Rest |
| Hamamatsu-2-7767.323 | DICOM WSI | eigener DICOM-Planer | 8 | 207 | 16,3 | 8 % | 0,068 | ohne Rest |
| Hamamatsu-2.ndpi | Hamamatsu NDPI | WSI-Anon | 1 | 203 | 7,7 | 4 % | 0,023 | ohne Rest |
| Leica-4-84157105 | DICOM WSI | eigener DICOM-Planer | 4 | 113 | 127 | 112 % | 4,5 | ohne Rest |

Gelesen heißt nicht kopiert: Der Planer liest Köpfe und Kennungsfelder, der Fingerabdruck die ersten 4 MiB jeder Datei und die ersetzten Bereiche ein zweites Mal. Über 100 % kommen so bei kleinen Dateien und großen Köpfen zustande (Leica-4-84157105: 54,8 MB neu geschriebener Kopf bei 113 MB). Gesendet wird nur, was der Plan beim Senden aus dem Original erzeugt.

| Messgröße | Wert |
|---|---|
| Dateien, Teile | 37, 37 |
| Nutzdaten | 707 MB |
| Dauer, Durchsatz | 97,5 s, 7,3 MB/s (über die simulierte Netzstrecke; Störungen und Wiederanlauf eingerechnet) |
| Spitzen-Speicher Sender / Empfängerin | 236 / 180 MiB |
| Teile gleichzeitig auf dem Server (höchstens; am Ende) | 2; 0 |
| Hochgeladen, davon erneut | 37, 0 (verwaiste Teile beim Neustart gelöscht: 0) |
| Am Ziel geladen | 707 MB in 37 Teilen; Meldungen für schon gesicherte Teile: 1 (nur erneut quittiert, nicht erneut geladen) |
| Eingespielte Störungen (simuliert) | Sender hart beendet nach 6 quittierten Teilen, Empfängerin hart beendet nach 12 quittierten Teilen, Netzstrecke 15 s unterbrochen nach 18 quittierten Teilen, FHIR-App des DSF-Servers des Senders neu gestartet nach 24 quittierten Teilen, Sender hart beendet nach 30 quittierten Teilen |
| Zielablage | 6 von 6 Präparaten freigegeben (Gegenprobe 2) |
| SHA-256 empfangen = aus Original und Plan berechnet | 37 von 37 Dateien |
| Bildbereiche bitgleich zum Original (OpenSlide, Ebene 0, je 256 × 256 Pixel) | 48 von 48 |

## Probe gegen zwei echte DSF-Server

Lauf 03.12.2026, 17:11 Uhr · Commit `e0f3936` · Ergebnisdatei `dsf-probe.json` · Data Sharing Framework 2.1.3 (v2.1.3/e1bedf2), FHIR 4.0.1; Standort A sendet, Standort B empfängt, jeder mit seinem eigenen Zertifikat.

| Prüfung | wie erwartet |
|---|---|
| A legt Binary mit Sicherheitskontext für B an | ja |
| B liest den Teil ganz | ja |
| B liest bereichsweise (Range 1000000-1999999, 206) | ja |
| Größe über Content-Range | ja |
| ohne Client-Zertifikat abgewiesen | ja |
| B quittiert per Task bei A, A sieht ihn | ja |
| A setzt den Task auf in-progress und completed | ja |
| Task mit unbekanntem Nachrichtennamen abgewiesen | ja |
| B darf den Teil bei A nicht endgültig löschen | ja |
| A löscht endgültig, danach ist der Teil weg | ja |
| verwaiste Teile auffindbar (DocumentReference je Teil) | ja |

## Kohorten, Anmeldung, Bildzugriff, Ende zu Ende

Lauf 03.12.2026, 18:57 Uhr · Commit `e0f3936` · Ergebnisdatei `kohorten-10000.json` · synthetisch: 10.000 Patientinnen und Patienten, 47.908 Objektträger (Startwert 2026), dazu 6 Demo-Fälle mit offenen Testbildern (CC0)

Geladen in den FHIR-Server: 165.698 Ressourcen in 23,1 s (401 Transaktionsbündel); 16 DICOM-Instanzen im Archiv von Standort A (`einrichten-10000.json`).

| Prüfung der Anmeldung | HTTP-Status | erwartet |
|---|---:|---:|
| Kohortendienst ohne Token | 401 | 401 |
| Kohortendienst mit gefälschtem Token | 401 | 401 |
| FHIR-Server ohne Token | 401 | 401 |
| FHIR-Server mit Nutzertoken (andere Zielgruppe) | 401 | 401 |
| FHIR-Server mit Token des Kohortendienstes | 200 | 200 |
| Freigabe ohne Rolle „transfer-freigabe“ | 403 | 403 |

| Kohorte | Patienten | Objektträger | Fälle (v3) | Vorschau Median (s) | Einfrieren (s) | Fallliste Median (s) | Abweichung zur Wahrheit |
|---|---:|---:|---:|---:|---:|---:|---|
| brustkrebs_he_2024_2026 | 1.449 | 4.346 | 1.480 | 0,384 | 0,482 | 0,375 | 0 fehlend, 0 zu viel |
| prostata_alle_2025 | 397 | 1.588 | 401 | 0,098 | 0,155 | 0,112 | 0 fehlend, 0 zu viel |
| lunge_pdl1 | 315 | 354 | 316 | 0,292 | 0,329 | 0,276 | 0 fehlend, 0 zu viel |
| demo | 6 | 6 | 6 | 0,029 | 0,064 | 0,039 | 0 fehlend, 0 zu viel |

**Eingefroren bleibt gleich:** Nach 50 neuen passenden Fällen zeigt die Live-Suche 4.346 → 4.396 Objektträger, die eingefrorene Kohorte 4.346 → 4.346 (Prüfsumme der Mitglieder gleich).

**Mit mehr Daten** (gleiche Kohorten, gleicher Startwert):

| Lauf | Patienten | Objektträger | größte Kohorte (Objektträger) | Vorschau Median (s) | Einfrieren (s) | Abweichung zur Wahrheit, alle Kohorten |
|---|---:|---:|---:|---:|---:|---|
| `kohorten-2000.json` | 2.000 | 9.583 | 844 | 0,095 | 0,108 | 0 |
| `kohorten-10000.json` | 10.000 | 47.908 | 4.346 | 0,384 | 0,482 | 0 |

| Bild | Zugriff | Breite Ebene 0 (Pixel) | Öffnen (s) | erste Kachel (s) |
|---|---|---:|---:|---:|
| aperio/CMU-1.svs | Datei (OpenSlide) | 46.000 | 0,009 | 0,018 |
| aperio/CMU-1-Small-Region.svs | Datei (OpenSlide) | 2.220 | 0,005 | 0,010 |
| DICOM-Serie, Objektträger DIR5BXNNPXARDQNX | DICOMweb (wsidicom) | 30.720 | 0,518 | 0,025 |
| hamamatsu/Hamamatsu-2.ndpi | Datei (OpenSlide) | 30.720 | 0,001 | 0,012 |
| mirax/CMU-1-Saved-1_16.mrxs | Datei (OpenSlide) | 7.436 | 0,003 | 0,008 |
| DICOM-Serie, Objektträger DIR5BXNNPXARDQNP | DICOMweb (wsidicom) | 23.374 | 3,0 | 0,518 |

**Ende zu Ende** (Freigabe → Pseudonymisieren und Gegenprobe 1 → Transfer → Gegenprobe 2 → Zielablage): 110 s für 6 Präparate; 37 von 37 Teilen quittiert; 6 von 6 freigegeben; DICOM per STOW-RS im Zielarchiv: 12 Instanzen.

| Präparat (Pseudonym) | Format | Dateien | Planen und Gegenprobe 1 (s) |
|---|---|---:|---:|
| PSN-S-MG471TGR8E | Aperio SVS | 1 | 0,030 |
| PSN-S-A3Y9WQTG2C | Aperio SVS | 1 | 0,007 |
| PSN-S-7RM0QV7NEZ | DICOM WSI | 8 | 0,099 |
| PSN-S-SNMN0B4TQ6 | Hamamatsu NDPI | 1 | 0,036 |
| PSN-S-3K04JMS5HZ | MIRAX | 22 | 0,071 |
| PSN-S-2D1WNW9WH4 | DICOM WSI | 4 | 15,2 |

## Kohorte in der EMPAIA-Workbench

Lauf 03.12.2026, 19:00 Uhr · Commit `e0f3936` · Ergebnisdatei `empaia.json` · EMPAIA-Plattform 3.9.5 (66cb228) (lokale Bereitstellung aus dem öffentlichen Repository, unverändert). Die eingefrorene Kohorte (6 Patientinnen und Patienten, 6 Objektträger mit offenen Testbildern) geht über die private Schnittstelle des Medical Data Service und den ID-Mapper an die Plattform; gelesen wird danach über den Workbench Service, so wie der Workbench-Client liest.

| Messgröße | Wert |
|---|---|
| Angelegt | 6 Cases, 6 Slides in 3,7 s; zweiter Aufruf legt nichts doppelt an: ja |
| In der Workbench sichtbar | 6 von 6 Slides |
| Abmessungen (EMPAIA-Plug-in) = eigene Lesung (OpenSlide bzw. wsidicom) | 6 von 6 |
| Kachel der Ebene 0 über den Workbench Service | 6 von 6 mit Status 200, Median 0,027 s |

| Slide | Gewebe, Färbung | Abmessungen | Ebenen | Kachel (s) |
|---|---|---|---:|---:|
| DIR5BXNNPXARDQM2 | Brust, H&E | 46.000 × 32.914 | 3 | 0,008 |
| DIR5BXNNPXARDQMT | Brust, H&E | 2.220 × 2.967 | 1 | 0,009 |
| DIR5BXNNPXARDQNX | Brust, H&E | 30.720 × 39.168 | 8 | 0,044 |
| DIR5BXNNPXARDQNB | Brust, H&E | 30.720 × 39.168 | 6 | 0,035 |
| DIR5BXNNPXARDQNI | Brust, H&E | 7.436 × 15.494 | 6 | 0,019 |
| DIR5BXNNPXARDQNP | Brust, H&E | 23.374 × 22.079 | 3 | 0,070 |

**App-Lauf** (`empaia-app.json`, 03.12.2026, 19:00 Uhr): Die Beispiel-App `org.empaia.vendor_name.tutorial_app_03.v3.0` der Plattform lief unverändert auf Objektträger DIR5BXNNPXARDQM2 (46.000 × 32.914 Pixel) aus der Kohorte, gestartet über den Workbench Service wie im Workbench-Client: Status COMPLETED nach 2,1 s; Eingaben my_rectangles, my_wsi, Ausgaben my_cells; die Ausgabeprüfung der Plattform für diese App bestanden: ja.

## Anmeldung an der EMPAIA-Workbench

Lauf 03.12.2026, 20:36 Uhr · Commit `9b51f17` · Ergebnisdatei `workbench-anmeldung.json` · Workbench Service der Plattform mit `betrieb/empaia/compose.anmeldung.yaml`: das Integrationsmodul `schnittweise_wbs:Anmeldung` baut auf dem Modul der Plattform auf und prüft Tokens des Keycloak des Standorts (Aussteller `http://localhost:18180/realms/knoten-a`, Zielgruppe `kohortendienst`, `workbench-service`); jede Person sieht die Fälle der Kohorten, die sie übergeben hat. Testkonten einer Testinstanz, Fälle synthetisch.

| Prüfung | erwartet | gemessen |
|---|---:|---:|
| ohne Token | 401 | 401 |
| gefälschtes Token | 401 | 401 |
| Token mit fremder Zielgruppe (Dienst-Token des Kohortendienstes) | 401 | 401 |
| Kopfzeile user-id passt nicht zum Token | 412 | 412 |
| forschung.test: Fallliste | 200 | 200 (6 Fälle) |
| forschung.test: eigener Fall | 200 | 200 |
| forschung.test: eigener Slide | 200 | 200 |
| forschung.test: unbekannter Fall | 403 | 403 |
| freigabe.test: Fallliste | 200 | 500 ✗ |
| freigabe.test: Fall einer fremden Kohorte | 403 | 403 |
| freigabe.test: Slide einer fremden Kohorte | 403 | 403 |

**Befund für das EMPAIA-Team:** Lässt der Fall-Filter einer Person keinen Fall übrig, antwortet der Workbench Service mit 500 statt mit einer leeren Liste. Ursache im Code der Plattform (3.9.5, in 3.10.0 gleich): `es_connector.fetch_raw_examinations` behandelt eine leere Fallliste wie „kein Filter“ (`if cases:`) und holt alle Untersuchungen; `cds_connector._compile_cases` findet deren Fälle dann nicht (KeyError). Einzelne Fälle und Slides sind davon nicht betroffen (403 wie erwartet). Gemeldet mit Korrektur am 03.12.2026: [Merge Request !18](https://gitlab.com/empaia/platform/-/merge_requests/18).

**Im Workbench-Client** (`workbench-client-anmeldung.json`, Lauf 03.12.2026, 22:08 Uhr, Commit `dd9db4e`, im Browser): Workbench-Client 3.0 und Workbench Service mit Anmeldung über das Keycloak des Standorts.

| Prüfung | Ergebnis |
|---|---|
| ohne Anmeldung nur die Anmeldemaske | wie erwartet |
| Login führt zum Keycloak des Standorts | wie erwartet |
| forschung.test sieht genau die Fälle ihrer Kohorte | wie erwartet (6 von 6 Fällen) |
| ein Fall öffnet mit seinen Slides | wie erwartet |
| nach dem Abmelden wieder nur die Anmeldemaske | wie erwartet |

**Mit der Korrektur** (`workbench-anmeldung-mit-korrektur.json`, Lauf 03.12.2026, 21:55 Uhr, Commit `a96b4b7`): 11 von 11 Prüfungen wie erwartet; der Workbench Service lief dafür mit der Korrektur aus Merge Request !18 (im Container gepatcht, danach wieder im Original).

## Ein Durchgang Ende zu Ende

Lauf 03.12.2026, 19:53 Uhr · Commit `8a406f3` · Ergebnisdatei `durchgang.json` · derselbe Durchgang ist der Rundgang im Video. Eine Kohorte geht ohne Unterbrechung durch alle Schritte: eingefroren, an die EMPAIA-Workbench übergeben, dort von einer KI-App der Plattform ausgewertet, freigegeben, über die DSF-Server gesendet und am Ziel geprüft. Fälle synthetisch, Testbilder CC0; **simuliert:** Pseudonymdienst, zweiter Standort auf demselben Rechner. Diesen Lauf störte nichts.

| Schritt | Ergebnis |
|---|---|
| Kohorte an die Workbench | 6 Cases mit 6 Slides in 2,9 s angelegt |
| KI-App der Plattform | `org.empaia.vendor_name.tutorial_app_03.v3.0` COMPLETED nach 1,1 s auf einem Präparat der Übergabe (ja); Ausgabeprüfung der Plattform bestanden |
| Transfer über die DSF-Server | 6 Präparate, 37 Dateien in 37 Teilen, 89,8 s; erneut hochgeladen 0, höchstens 2 Teile gleichzeitig auf dem Server; Server des Senders: https://dsf.standort-a.test |
| Zielablage | 6 von 6 Präparaten freigegeben, Gegenprobe 2 6 von 6 ohne Rest; Prüfsummenliste 37 von 37 Dateien; DICOM per STOW-RS im Archiv des Ziels: 12 Instanzen |
| Reihenfolge | Übergabe vor App-Lauf vor Transfer: ja |

## Umgebung

Aus `umgebung.txt` (Image-Kennungen gekürzt):

- EMPAIA-Plattform: 66cb228 2026-12-03 Merge branch 'mr-15-scope-job-mode' into 'main': EMPAIA platform 3.9.5 (MR !15)
- `ghcr.io/datasharingframework/fhir:2.1.3` (dd9efa7a1c61)
- `ghcr.io/datasharingframework/fhir_proxy:2.1.3` (d1b8706b58d8)
- `postgres:18` (71351f08f4be)
- `samply/blaze:1.13.0` (bdd3f6c2da27)
- `quay.io/keycloak/keycloak:26.8.2` (1ac63e04fe5d)
- `orthancteam/orthanc:26.11.1` (4b36a41c7604)
- `schnittweise-netem:0.1` (ea0df2cbfd58)
