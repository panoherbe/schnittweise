# Messprotokoll 19.11.2026

Läufe gestartet am 19.11.2026 zwischen 01:46 und 01:55 Uhr (deutsche Zeit), nacheinander auf einem Rechner (16 Kerne, Linux, Docker), mit dem Code von Commit `29efbc1`. Der gemessene Code liegt unverändert in diesem Repository; was seitdem geändert wurde, zeigt [`HERKUNFT.md`](HERKUNFT.md). Beide Standorte laufen dort, ohne Netzstrecke dazwischen. **Testdaten:** offene OpenSlide-Testdateien (CC0) und synthetische Fälle und Dateien; nichts davon betrifft echte Personen. **Simuliert:** die großen Testdateien, die Abbrüche, der zweite Standort auf demselben Rechner und der Pseudonymdienst. Jede Zahl stammt aus der genannten Ergebnisdatei in diesem Ordner; erzeugt mit `werkzeuge/protokoll.py`.

## Auf einen Blick

- **Große Dateien** (`transfer-gross.json`): 62,4 GB in 299 Teilen, 214 MB/s trotz 4 eingespielter Abbrüche (simuliert); Speicher höchstens 119 MiB; höchstens 2 Teile gleichzeitig auf dem Server; 0 quittierte Teile erneut gesendet; Prüfsummen 4 von 4 gleich, Bildbereiche 48 von 48 bitgleich.
- **Keine Kopie vorab:** Für die größte Datei (sim-40gb.svs, 42,7 GB, eigener TIFF-Planer) las der Planer 11,0 MB in 0,025 s. Mit WSI-Anon bei Hamamatsu-1.ndpi (6,9 GB): 14,7 MB in 0,191 s.
- **Gegenprobe 1** ohne Rest bei 10 von 10 Präparaten (Aperio SVS, DICOM WSI, Hamamatsu NDPI, MIRAX).
- **Kohorten** (`kohorten-10000.json`, 10.000 synthetische Patientinnen und Patienten): 4 Kohorten, Abweichung zur bekannten Wahrheit 0; Vorschau im Median höchstens 0,358 s; eingefrorene Kohorte bleibt gleich, wenn neue Fälle dazukommen.
- **Anmeldung:** 6 von 6 Prüfungen wie erwartet (ohne Token 401, fremde Zielgruppe 401, fehlende Rolle 403, Dienst-Token 200).
- **Tests** (`tests.txt`): 35 von 35 bestanden, 9,6 s.

## Transfer

### Offene Testdaten (CC0), sechs Präparate, vier Abbrüche (simuliert)

Lauf 19.11.2026, 01:46 Uhr · Commit `29efbc1` · Ergebnisdatei `transfer-echt.json` · Teile zu 200 MiB, höchstens 2 gleichzeitig auf dem Server des Senders

| Präparat | Format | Planer | Dateien | Größe (MB) | beim Planen gelesen (MB) | Anteil | Planen (s) | Gegenprobe 1 |
|---|---|---|---:|---:|---:|---:|---:|---|
| CMU-1-Saved-1_16.mrxs | MIRAX | WSI-Anon | 22 | 5,7 | 6,3 | 110 % | 0,085 | ohne Rest |
| CMU-1-Small-Region.svs | Aperio SVS | WSI-Anon | 1 | 1,9 | 2,7 | 138 % | 0,005 | ohne Rest |
| CMU-1.svs | Aperio SVS | WSI-Anon | 1 | 178 | 5,3 | 3 % | 0,008 | ohne Rest |
| Hamamatsu-2-7767.323 | DICOM WSI | eigener DICOM-Planer | 8 | 207 | 16,3 | 8 % | 0,061 | ohne Rest |
| Hamamatsu-2.ndpi | Hamamatsu NDPI | WSI-Anon | 1 | 203 | 7,7 | 4 % | 0,017 | ohne Rest |
| Leica-4-84157105 | DICOM WSI | eigener DICOM-Planer | 4 | 113 | 127 | 112 % | 4,6 | ohne Rest |

Gelesen heißt nicht kopiert: Der Planer liest Köpfe und Kennungsfelder, der Fingerabdruck die ersten 4 MiB jeder Datei und die ersetzten Bereiche ein zweites Mal. Über 100 % kommen so bei kleinen Dateien und großen Köpfen zustande (Leica-4-84157105: 54,8 MB neu geschriebener Kopf bei 113 MB). Gesendet wird nur, was der Plan beim Senden aus dem Original erzeugt.

| Messgröße | Wert |
|---|---|
| Dateien, Teile | 37, 37 |
| Nutzdaten | 707 MB |
| Dauer, Durchsatz | 18,4 s, 38,4 MB/s (beide Standorte auf einem Rechner, ohne Netzstrecke; Abbrüche und Wiederanlauf eingerechnet) |
| Spitzen-Speicher Sender / Empfängerin | 241 / 188 MiB |
| Teile gleichzeitig auf dem Server (höchstens; am Ende) | 2; 0 |
| Hochgeladen, davon erneut | 37, 0 (verwaiste Teile beim Neustart gelöscht: 0) |
| Eingespielte Abbrüche (simuliert) | Sender nach 7 quittierten Teilen, Empfängerin nach 14 quittierten Teilen, Server des Senders nach 18 quittierten Teilen, Sender nach 27 quittierten Teilen |
| Zielablage | 6 von 6 Präparaten freigegeben (Gegenprobe 2) |
| SHA-256 empfangen = aus Original und Plan berechnet | 37 von 37 Dateien |
| Bildbereiche bitgleich zum Original (OpenSlide, Ebene 0, je 256 × 256 Pixel) | 48 von 48 |

### Große Dateien: 2,1, 10,7 und 42,7 GB simuliert, Hamamatsu-1.ndpi 6,9 GB (CC0), vier Abbrüche (simuliert)

Lauf 19.11.2026, 01:47 Uhr · Commit `29efbc1` · Ergebnisdatei `transfer-gross.json` · Teile zu 200 MiB, höchstens 2 gleichzeitig auf dem Server des Senders

| Präparat | Format | Planer | Dateien | Größe (MB) | beim Planen gelesen (MB) | Anteil | Planen (s) | Gegenprobe 1 |
|---|---|---|---:|---:|---:|---:|---:|---|
| Hamamatsu-1.ndpi | Hamamatsu NDPI | WSI-Anon | 1 | 6.901 | 14,7 | 0,21 % | 0,191 | ohne Rest |
| sim-10gb.svs | Aperio SVS | eigener TIFF-Planer | 1 | 10.663 | 9,0 | 0,08 % | 0,023 | ohne Rest |
| sim-2gb.svs | Aperio SVS | eigener TIFF-Planer | 1 | 2.132 | 8,5 | 0,40 % | 0,014 | ohne Rest |
| sim-40gb.svs | Aperio SVS | eigener TIFF-Planer | 1 | 42.685 | 11,0 | 0,03 % | 0,025 | ohne Rest |

| Messgröße | Wert |
|---|---|
| Dateien, Teile | 4, 299 |
| Nutzdaten | 62.381 MB |
| Dauer, Durchsatz | 291 s, 214,5 MB/s (beide Standorte auf einem Rechner, ohne Netzstrecke; Abbrüche und Wiederanlauf eingerechnet) |
| Spitzen-Speicher Sender / Empfängerin | 108 / 119 MiB |
| Teile gleichzeitig auf dem Server (höchstens; am Ende) | 2; 0 |
| Hochgeladen, davon erneut | 299, 0 (verwaiste Teile beim Neustart gelöscht: 0) |
| Eingespielte Abbrüche (simuliert) | Sender nach 59 quittierten Teilen, Empfängerin nach 119 quittierten Teilen, Server des Senders nach 149 quittierten Teilen, Sender nach 224 quittierten Teilen |
| Zielablage | 4 von 4 Präparaten freigegeben (Gegenprobe 2) |
| SHA-256 empfangen = aus Original und Plan berechnet | 4 von 4 Dateien |
| Bildbereiche bitgleich zum Original (OpenSlide, Ebene 0, je 256 × 256 Pixel) | 48 von 48 |

## Kohorten, Anmeldung, Bildzugriff, Ende zu Ende

Lauf 19.11.2026, 01:55 Uhr · Commit `29efbc1` · Ergebnisdatei `kohorten-10000.json` · synthetisch: 10.000 Patientinnen und Patienten, 47.908 Objektträger (Startwert 2026), dazu 6 Demo-Fälle mit offenen Testbildern (CC0)

Geladen in den FHIR-Server: 165.698 Ressourcen in 14,8 s (401 Transaktionsbündel); 16 DICOM-Instanzen im Archiv von Standort A (`einrichten-10000.json`).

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
| brustkrebs_he_2024_2026 | 1.449 | 4.346 | 1.480 | 0,358 | 0,468 | 0,386 | 0 fehlend, 0 zu viel |
| prostata_alle_2025 | 397 | 1.588 | 401 | 0,098 | 0,136 | 0,109 | 0 fehlend, 0 zu viel |
| lunge_pdl1 | 315 | 354 | 316 | 0,286 | 0,276 | 0,264 | 0 fehlend, 0 zu viel |
| demo | 6 | 6 | 6 | 0,027 | 0,043 | 0,036 | 0 fehlend, 0 zu viel |

**Eingefroren bleibt gleich:** Nach 50 neuen passenden Fällen zeigt die Live-Suche 4.346 → 4.396 Objektträger, die eingefrorene Kohorte 4.346 → 4.346 (Prüfsumme der Mitglieder gleich).

**Mit mehr Daten** (gleiche Kohorten, gleicher Startwert):

| Lauf | Patienten | Objektträger | größte Kohorte (Objektträger) | Vorschau Median (s) | Einfrieren (s) | Abweichung zur Wahrheit, alle Kohorten |
|---|---:|---:|---:|---:|---:|---|
| `kohorten-2000.json` | 2.000 | 9.583 | 844 | 0,088 | 0,104 | 0 |
| `kohorten-10000.json` | 10.000 | 47.908 | 4.346 | 0,358 | 0,468 | 0 |

| Bild | Zugriff | Breite Ebene 0 (Pixel) | Öffnen (s) | erste Kachel (s) |
|---|---|---:|---:|---:|
| aperio/CMU-1-Small-Region.svs | Datei (OpenSlide) | 2.220 | 0,017 | 0,021 |
| aperio/CMU-1.svs | Datei (OpenSlide) | 46.000 | 0,011 | 0,012 |
| hamamatsu/Hamamatsu-2.ndpi | Datei (OpenSlide) | 30.720 | 0,002 | 0,019 |
| mirax/CMU-1-Saved-1_16.mrxs | Datei (OpenSlide) | 7.436 | 0,003 | 0,008 |
| DICOM-Serie | DICOMweb (wsidicom) | 23.374 | 3,2 | 0,502 |
| DICOM-Serie | DICOMweb (wsidicom) | 30.720 | 0,343 | 0,027 |

**Ende zu Ende** (Freigabe → Pseudonymisieren und Gegenprobe 1 → Transfer → Gegenprobe 2 → Zielablage): 27,3 s für 6 Präparate; 37 von 37 Teilen quittiert; 6 von 6 freigegeben; DICOM per STOW-RS im Zielarchiv: 12 Instanzen.

| Präparat (Pseudonym) | Format | Dateien | Planen und Gegenprobe 1 (s) |
|---|---|---:|---:|
| PSN-S-A3Y9WQTG2C | Aperio SVS | 1 | 0,010 |
| PSN-S-MG471TGR8E | Aperio SVS | 1 | 0,030 |
| PSN-S-SNMN0B4TQ6 | Hamamatsu NDPI | 1 | 0,036 |
| PSN-S-3K04JMS5HZ | MIRAX | 22 | 0,072 |
| PSN-S-2D1WNW9WH4 | DICOM WSI | 4 | 15,0 |
| PSN-S-7RM0QV7NEZ | DICOM WSI | 8 | 0,099 |

## Vorläufe und was sie fanden

- `vorlaeufe/transfer-echt-vorlauf.json` (18.11.2026, 23:17 Uhr): höchstens 3 Teile gleichzeitig auf dem Server, 1 Teil erneut hochgeladen, Spitzen-Speicher des Senders 393 MiB.
  Befund: Nach dem eingespielten Abbruch des Senders lag ein schon hochgeladener, noch nicht gemeldeter Teil verwaist auf
  dem Server; der neu gestartete Sender lud ihn ein zweites Mal hoch (daher drei Teile gleichzeitig). Außerdem hielt der
  Sender die Änderungspläne (mit großen DICOM-Köpfen) in seinem Zustand und schrieb diesen bei jedem Teil neu.
  Korrektur: Jeder Teil trägt Transfer und Teilnummer (`x-transfer`, `x-teil`), der Sender löscht beim Neustart verwaiste
  Teile (Regressionstest `test_verwaister_teil_wird_beim_neustart_geloescht`); die Pläne liegen als eigene Dateien. Die
  Wiederholung `transfer-echt.json` oben zeigt das Ergebnis.
