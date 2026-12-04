# Testfälle nach Kennung

**Kurz:** Jede Kennung steht für eine Gruppe von Prüfungen mit festem Abnahmekriterium. 83 automatische Tests
laufen bei jedem Push (GitHub Actions, Stand Version 0.2.0); was nur mit Testdaten oder echten Diensten geht, steht als
Messlauf mit Ergebnisdatei in `nachweis/`.

| Kennung | Was geprüft wird | Tests (Anzahl) | Messlauf mit Ergebnisdatei | Abnahmekriterium |
|---|---|---|---|---|
| T-FHIR | Abbildung FHIR → Cases/Slides, Kohortensuche gegen einen echten FHIR-Server (Blaze), Ausfall des FHIR-Servers | `test_kohorten.py` (10), `test_empaia.py` (3) | `kohorten-10000.json`, `fhir-ausfall.json` | Treffer gleich der Wahrheit (0 fehlend, 0 zu viel); Ausfall: 503 mit Kennung, danach gleiche Zahl |
| T-KOH | Kohortenregeln, Einfrieren, Obduktionen nach Todesursache und Organ | in `test_kohorten.py` | `kohorten-10000.json`, `durchgang-naton.json` | eingefroren bleibt gleich; Wahrheit getroffen |
| T-AUTH | Anmeldung über Keycloak, Rollen, Fall-Filter je Person, Zugriffsschicht vor dem Archiv | `test_workbench_anmeldung.py` (4), `test_bildarchiv_zugang.py` (3) | `workbench-anmeldung.json` (03.12.), `zugang.json` | ohne Token 401, ohne Recht 403, nur eigene Fälle |
| T-WSI | Plan je Format, Gegenproben, Katalog-Ergänzungen, DICOM-Basisprofil, Pseudonyme | `test_wsianon.py` (3), `test_tiff.py` (8), `test_dicom.py` (5), `test_gegenprobe.py` (4), `test_gegenprobe_formate.py` (4), `test_pseudonym.py` (5), `test_plan.py` (6) | `formate.json`, `transfer-dsf-*-wsianon310.json` | je Datei fünf Prüfungen grün: beide Gegenproben ohne Rest, Label und Übersicht weg, Bildbereiche bitgleich, Abmessungen gleich, Pseudonym gleich |
| T-WSI-OBD | Obduktionsfall: Sektionsnummer auf Label und in Kennungsfeldern, Gewebeschnitt und CT unter einem Pseudonym | `test_obduktion.py` (1) | `durchgang-naton.json` | Sektionsnummer in keinem Byte; ein Patienten-Pseudonym für SM und CT |
| T-DSF | Transfer in Teilen, Quittung, Wiederaufnahme, Löschen, Regeln des echten DSF-Servers | `test_transfer.py` (9), `test_dsf_echt.py` (9) | `transfer-dsf-*.json`, `dsf-probe.json` (03.12.) | höchstens 2 Teile auf dem Server, 0 erneut gesendet, Prüfsummen gleich |
| T-DEP | Standortdateien und Selbsttest | `test_standortbeispiel.py` (3), `test_selbsttest.py` (3) | `selbsttest.json` | jede Einstellung im Schema; falscher Wert nennt das Feld |
| T-E2E | Belege eines Durchgangs Ende zu Ende | `test_belege.py` (3) | `durchgang.json` (03.12.), `durchgang-naton.json` | alle Schritte 1–8 grün |
| T-BAU | Bau durch Dritte nach der Anleitung, Schnellprobe, Release-Prüfung | CI-Job `bau-und-release-pruefung` | `release-pruefung.txt`, `sbom.cdx.json` | Bau ohne Rückfrage; 0 hohe oder kritische Schwachstellen mit verfügbarer Korrektur |

## Fehlerklassen

| Klasse | Beispiel | Umgang | Frist |
|---|---|---|---|
| 1 Schutz | eine Kennung im Ziel, eine Datei ohne Gegenprobe freigegeben | Freigabe gesperrt, Testfall zuerst, Korrektur, Lauf wiederholen | sofort, vor jeder weiteren Freigabe |
| 2 Integrität | Prüfsumme ungleich, Teil doppelt, Datei unvollständig | Transfer bricht ab, Testfall, Korrektur | vor dem nächsten Meilenstein |
| 3 Funktion | Schnittstelle antwortet falsch, Format nicht lesbar | Fehler mit Kennung, Testfall, Korrektur | vor dem nächsten Release |
| 4 Bedienung | Meldung unklar, Ansicht langsam | gesammelt | nächstes geplantes Release |

Regel des Prototyps für ein Release: keine offenen Fehler der Klassen 1 und 2; Klasse 3 nur mit Termin.
