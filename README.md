<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="medien/wortmarke-dunkel.svg">
    <img src="medien/wortmarke-hell.svg" width="440" alt="schnittweise">
  </picture>
</p>

<p align="center"><b>Gewebeschnitt-Bilder einer Forschungskohorte sicher an einen zweiten Standort geben: in der EMPAIA-Workbench auswerten, pseudonymisieren, doppelt prüfen und über das Data Sharing Framework senden.</b></p>

<table align="center">
<tr>
<td align="center" width="33%"><b>2 Beiträge</b><br><sub>von EMPAIA übernommen: 5 Korrekturen an WSI-Anon (<a href="https://gitlab.com/empaia/platform/-/merge_requests/17">Plattform 3.10.0</a>) und 1 am Workbench Service (<a href="https://gitlab.com/empaia/platform/-/merge_requests/18">3.10.1</a>)</sub></td>
<td align="center" width="33%"><b>62,4 GB</b><br><sub>über zwei echte DSF-Server, kein Teil doppelt, trotz fünf Störungen (Netzstrecke und Störungen simuliert)</sub></td>
<td align="center" width="33%"><b>6 von 6</b><br><sub>Präparaten in der EMPAIA-Workbench, eine KI-App lief darauf</sub></td>
</tr>
</table>

<p align="center"><a href="https://www.panoherbe.com/projekte/schnittweise#video"><b>▶ Rundgang ansehen (2 Minuten)</b></a> · <a href="#in-zwei-minuten-selbst-prüfen">Selbst prüfen</a></p>

![Rundgang in sechs Szenen: Anmelden über Keycloak, eine Kohorte über 10.000 synthetische Patientinnen und Patienten und dann die sechs Fälle mit offenen Testbildern, einfrieren, die Fälle mit Label, dieselben Fälle in der EMPAIA-Workbench mit Viewer und dem Ergebnis einer KI-App, Freigabe nur mit der Rolle dafür, Pseudonymisieren und Senden in Teilen über zwei DSF-Server, Gegenprobe am Ziel, vorher und nachher](medien/rundgang.gif)

<sub>130 Sekunden, ohne Ton, aufgenommen am 03.12.2026 am laufenden Prototyp; Testbilder offen (CC0), Fälle synthetisch, keine echten Personen. [Video (MP4, 4,4 MB)](https://github.com/panoherbe/schnittweise/raw/main/medien/rundgang.mp4) · [Text des Rundgangs](#text-des-rundgangs)</sub>

**Was es Forschungsverbünden bringt**

- **Fälle finden und festhalten:** mit der Anmeldung des Standorts aus dem FHIR-Server, eingefroren und wiederholbar;
  dieselben Fälle stehen in der EMPAIA-Workbench, KI-Apps laufen darauf.
- **Bilder sicher weitergeben:** pseudonymisiert ohne Kopie vorab, zweimal geprüft, verschlüsselt in Teilen über das
  Data Sharing Framework; Abbrüche stören nicht.
- **Nichts Neues zu betreiben:** EMPAIA und DSF bleiben unverändert; alles ist offen (MIT) und in zwei Minuten selbst
  prüfbar.

**Prototyp:** zeigt den Weg mit den echten Bausteinen und Testdaten, auch für einen Obduktionsfall mit postmortaler CT;
ein Auftrag baut daraus den Einsatz an den Standorten: echtes Datenmodell, Deployment je Standort, echter
Pseudonymdienst, Sicherheit und Übergabe.

---

<p align="center">
  <a href="https://github.com/panoherbe/schnittweise/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/panoherbe/schnittweise/actions/workflows/tests.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="Lizenz: MIT" src="https://img.shields.io/badge/Lizenz-MIT-a8336b"></a>
  <img alt="Echte Bausteine: DSF 2.1.3, EMPAIA 3.9.5 und dcm4chee 5.33.1" src="https://img.shields.io/badge/echt-DSF%202.1.3%20%C2%B7%20EMPAIA%203.9.5%20%C2%B7%20dcm4chee%205.33.1-a8336b">
  <img alt="Läuft mit Docker" src="https://img.shields.io/badge/l%C3%A4uft-mit%20Docker-a8336b">
</p>

<p align="center">
  <a href="#in-zwei-minuten-selbst-prüfen">Selbst prüfen</a> ·
  <a href="#was-sie-brauchen--läuft-hier-schon">Gemessen</a> ·
  <a href="#so-greift-es-ineinander">Aufbau</a> ·
  <a href="#zurück-an-empaia">Beitrag an EMPAIA</a> ·
  <a href="#wörter-kurz-erklärt">Wörter</a> ·
  <a href="https://www.panoherbe.com/projekte/schnittweise">Projektseite mit Video</a>
</p>

## So greift es ineinander

**Kurz:** Was echt ist, trägt die Version; was dieser Prototyp beiträgt, ist farbig; gestrichelt ist simuliert.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="medien/aufbau-dunkel.svg">
  <img src="medien/aufbau-hell.svg" alt="Aufbau: Standort A mit Anmeldung (Keycloak), FHIR-Server, Kohortendienst, EMPAIA-Plattform, Pseudonymisieren und DSF-Server A; eine simulierte Netzstrecke; Standort B mit DSF-Server B, Empfängerin und Zielablage">
</picture>

## So funktioniert es (ohne Technik)

**Kurz:** Das Original bleibt unverändert. Das System schreibt einen Plan, prüft zweimal und sendet in Teilen; jeden Teil
bestätigt die Empfängerin einzeln.

- **Kohorte:** Eine Forscherin wählt nach Diagnose, Färbung und Zeitraum. Das Ergebnis wird eingefroren: Kommen später
  neue Fälle dazu, bleibt die Auswertung wiederholbar.
- **In der Workbench:** Ein Knopf gibt die eingefrorene Kohorte an die EMPAIA-Plattform. Dort sieht die Pathologin
  dieselben Fälle und Bilder, und KI-Apps laufen unverändert darauf. An EMPAIA selbst ändert sich dafür nichts.
- **Änderungsplan statt Kopie:** Statt jede Bilddatei erst zu kopieren und die Kopie zu bereinigen, schreibt das System
  einen Plan: „an dieser Stelle diese neuen Bytes“. Beim Senden entsteht jeder Teil aus dem Original und dem Plan; das
  Original bleibt unverändert, und am sendenden Standort entsteht nie eine bereinigte Vollkopie.
- **Zwei Gegenproben:** Vor dem Versand prüft ein zweites Verfahren mit eigenen Listen und Regeln Kopf- und Metadaten
  genau der Bytes, die gesendet würden. Am Ziel prüft die Empfängerin noch einmal, ohne die Klardaten zu kennen. Findet
  eine Probe etwas, bleibt das Präparat gesperrt.
- **Teile, Quittung, Wiederaufnahme:** Die Daten gehen verschlüsselt in Teilen von höchstens 200 MiB über die
  DSF-Server. Jeder Teil wird quittiert und danach endgültig gelöscht. Nach einem Abbruch geht es beim ersten nicht
  quittierten Teil weiter.

<p align="center">
  <img src="medien/2-vorschau.jpg" width="49%" alt="Kohorte zusammenstellen: Brustkrebs (C50), Färbung HE, Befunddatum 01.01.2024 bis 31.10.2026; die Vorschau zeigt 1.449 Patientinnen und Patienten und 4.346 Objektträger aus 10.000 synthetischen Patientinnen und Patienten (ohne Bilddateien, daher „0 davon mit Bild“) und die Zeit der Suche im FHIR-Server">
  <img src="medien/3-faelle.jpg" width="49%" alt="Fälle in der Kohorte: Karten mit Vorschaubild des Gewebeschnitts, Färbung HE, Befunddatum und Diagnose; rechts je das Label des Objektträgers mit dem Hinweis „bleibt am Standort“">
  <img src="medien/4-workbench-faelle.jpg" width="49%" alt="Die sechs Fälle der eingefrorenen Kohorte in der Fallliste des EMPAIA Workbench Client 3.0: je ein Slide, Gewebe Breast, Beschreibung mit Kohorte und Befund aus FHIR">
  <img src="medien/4-workbench-app.jpg" width="49%" alt="EMPAIA-Workbench: das Präparat CMU-1 im Viewer, links die Beispiel-App TA03, rechts der fertige Job mit Häkchen und die Eingaberechtecke der App (orange im Bild)">
  <img src="medien/5-ziel.jpg" width="49%" alt="Freigabe und Transfer: freigegeben von freigabe.test; drei Stufen „Pseudonymisieren und prüfen“, „In Teilen senden“ mit 37 von 37 bestätigten Teilen und „Zielablage“ mit sechs Pseudonymen, jeweils „freigegeben, Gegenprobe 2 ohne Rest“">
  <img src="medien/6-vorher-nachher.jpg" width="49%" alt="Vorher und nachher: links das Original an Standort A mit seinem Label, rechts dasselbe Bild an Standort B unter einem Pseudonym, ohne Label; Bilanz „Alle 6 Präparate: Label entfernt, Bild unverändert“">
</p>

<sub>Bilder aus dem Rundgang: Testbilder aus den offenen OpenSlide-Testdaten (CC0), Fälle synthetisch.</sub>

## Was Sie brauchen → läuft hier schon

**Kurz:** Zu jedem Bedarf ein Messwert vom 03. oder 04.12.2026, mit Ergebnisdatei in den Messprotokollen
[03.12.](nachweis/2026-12-03/PROTOKOLL.md) und [04.12.](nachweis/2026-12-04/PROTOKOLL.md).

| Was gebraucht wird | Was der Prototyp heute zeigt |
|---|---|
| **Fälle finden, nur mit Anmeldung und passender Rolle** | Anmeldung über Keycloak. Ohne gültige Anmeldung lehnen Kohortendienst und FHIR-Server ab (Fehler 401), ohne die Rolle „transfer-freigabe“ gibt es keine Freigabe (Fehler 403). Der FHIR-Server nimmt nur Anmeldungen an, die für ihn ausgestellt sind. |
| **Kohorten, die gleich bleiben** | 48.670 Objektträger von 10.307 synthetischen Personen, davon 301 Obduktionen: fünf Kohorten ohne jede Abweichung zur bekannten Wahrheit, auch „Obduktion, COVID-19, Lunge“ (30 von 30); die Vorschau dauert im Median höchstens 0,91 s. Eine eingefrorene Kohorte bleibt gleich, auch wenn 50 neue passende Fälle dazukommen (04.12.). |
| **In der Workbench auswerten** | Die eingefrorene Kohorte erscheint in der EMPAIA-Workbench 3.9.5: 6 Fälle mit 6 Präparaten, die Abmessungen aller 6 Bilder gleich, ob die Plattform sie liest oder schnittweise. Die zwei DICOM-Präparate liest die Workbench direkt aus dem Bildarchiv dcm4chee über DICOMweb, ohne Kopie und mit Token durch die Zugriffsschicht des Archivs: ein zusätzliches Datei-Plug-in (`betrieb/empaia/cds_plugin_dicomweb`), EMPAIA unverändert. Ein Bildstück im Median in 0,045 s (04.12.). Eine Beispiel-App der Plattform lief unverändert auf einem Präparat der Kohorte, fertig nach 2,1 s (03.12.). |
| **Anmeldung auch an der Workbench** | Mit einem Integrationsmodul nach der Schnittstelle der Plattform nimmt der Workbench Service nur Tokens des Keycloak an (ohne, gefälschtes oder fremdes Token: 401) und zeigt jeder Person nur die Fälle ihrer Kohorten: forschung.test sieht genau ihre 6 Fälle, fremde Fälle und Slides antworten mit 403. 10 von 11 Prüfungen wie erwartet; die elfte fand einen Fehler im Workbench Service (leere Fallliste ergibt 500 statt einer leeren Liste). Gemeldet mit Korrektur als [Merge Request !18](https://gitlab.com/empaia/platform/-/merge_requests/18), von EMPAIA übernommen am 04.12.2026 (Plattform 3.10.1); mit ihr 11 von 11. |
| **Bildarchiv nur mit Anmeldung** | Vor dem Bildarchiv dcm4chee steht eine Zugriffsschicht wie `dicom-web-filter` in Kaapana: ohne Token oder mit einem Token für einen anderen Dienst 401; das Plug-in der Workbench darf lesen, aber nicht schreiben (403); 5 von 5 wie erwartet. Bildstücke kommen durch die Schicht so schnell wie direkt (Median 0,019 s gegen 0,020 s; 04.12., `zugang.json`). |
| **Große Dateien ohne Kopie vorab** | Für eine Datei mit 42,7 GB (simuliert) las das System 11 MB, um den Änderungsplan zu schreiben; für Hamamatsu-1.ndpi mit 6,9 GB (offen) lasen WSI-Anon, Katalog-Ergänzung und Fingerabdruck zusammen 26,8 MB (04.12., mit der Suche nach verwaisten Kopien von Kennungen; am 03.12. ohne sie 14,7 MB). Gesendet wird direkt aus Original und Plan. |
| **Über echte DSF-Server** | Zwei DSF-Server 2.1.3 aus den offiziellen Images, je Standort mit eigenem Zertifikat: 11 von 11 Prüfungen der Schnittstellen wie erwartet (ein Teil trägt den Sicherheitskontext der Empfängerin, Abruf in Bereichen, Quittung nur mit Prozessberechtigung, fremdes Löschen abgewiesen, endgültiges Löschen). |
| **Abbrüche überstehen** | 62,4 GB in 299 Teilen (davon 55,5 GB synthetische Großdateien) über eine simulierte Netzstrecke mit 250 Mbit/s, trotz fünf eingespielter Störungen je Lauf (Sender zweimal, Empfängerin, Netz 15 s weg, Neustart der FHIR-App des DSF-Servers; simuliert): 0 Teile ein zweites Mal hochgeladen, jeder Teil einmal geladen (wiederholte Meldungen erkennt die Empfängerin und quittiert nur), höchstens 2 Teile gleichzeitig auf dem Server, Speicher höchstens 102 MiB (im kleineren Lauf mit 0,7 GB 236 MiB). |
| **Nichts verfälscht** | Prüfsummen: 41 von 41 Dateien gleich. Bildbereiche der Aperio-, Hamamatsu- und MIRAX-Präparate: 96 von 96 bitgleich zum Original. |
| **Jedes Herstellerformat** | Alle sieben offenen Herstellerdateien, auch Ventana BIF und Philips TIFF, bestehen beide Gegenproben, 84 von 84 Bildbereichen bitgleich (04.12., `formate.json`). Dabei fand die Gegenprobe zwei Stellen, die WSI-Anon nicht bereinigt: alte, verwaiste Kopien der Verzeichnisdaten mit der Aufnahmezeit (Ventana) und den Quelldateinamen mit Fallnummer und Strichcode (Philips). Beide ergänzt der Katalog jetzt. |
| **Keine Kennungen am Ziel** | Gegenprobe 1 ohne Rest an allen 10 Präparaten (Aperio, Hamamatsu, MIRAX, DICOM WSI); Gegenprobe 2 am Ziel: alle freigegeben. Mit WSI-Anon 3.10.0 unverändert aus dem EMPAIA-Repository erneut über die DSF-Server: 7 offene Präparate (Aperio, Hamamatsu, MIRAX, DICOM WSI; auch Hamamatsu-1.ndpi mit 6,9 GB) freigegeben, 38 von 38 Prüfsummen gleich, Bildbereiche 60 von 60 bitgleich (04.12.). |
| **Ende zu Ende in einem Durchgang** | Eine Kohorte ohne Unterbrechung durch alle Schritte: eingefroren, 6 Fälle in der EMPAIA-Workbench, dort eine KI-App der Plattform (COMPLETED), freigegeben, in 37 Teilen über die DSF-Server gesendet, am Ziel 6 von 6 Präparaten nach Gegenprobe 2 freigegeben; DICOM landet im Bildarchiv des Ziels. Derselbe Durchgang ist der Rundgang oben (`durchgang.json`). |
| **Ein Obduktionsfall mit seiner CT** | Ein Obduktionsfall (Sektionsnummer auf dem Label und in fünf Kennungsfeldern, alles simuliert) mit zwei Gewebeschnitten (DICOM WSI im Archiv und Aperio SVS) und postmortaler CT (24 synthetische Schichten) läuft ganz durch: Kohorte nach Todesursache und Organ (32 von 32 Objektträgern), Workbench mit dem Schnitt direkt aus dem Archiv, KI-App fertig nach 2,1 s, Freigabe, 28 Teile über die DSF-Server. Am Zielstandort stehen Gewebeschnitt und CT unter einem Patienten-Pseudonym; Sektionsnummer, Name und Einrichtung stehen in keiner der 28 Dateien und in keinem Attribut der Instanzen im Zielarchiv (04.12., `durchgang-naton.json`). |

## In zwei Minuten selbst prüfen

**Kurz:** Ein Befehl baut, ein zweiter schickt zwei erfundene Präparate durch den ganzen Ablauf, ohne Testdaten aus dem Netz.

```bash
git clone https://github.com/panoherbe/schnittweise.git && cd schnittweise
docker build -t schnittweise .
docker run --rm schnittweise python werkzeuge/schnellprobe.py
```

Das erste Bauen lädt die Bibliotheken und dauert einige Minuten; danach läuft die Probe in Sekunden durch. Zwei
erfundene Präparate (mit Label, Übersichtsbild und erfundenen Kennungen) durchlaufen Planen, Gegenprobe 1, den
Transfer in Teilen mit vier eingespielten Abbrüchen und Gegenprobe 2; am Ende werden Prüfsummen und Bildbereiche mit
dem Original verglichen. Die Tests: `docker run --rm schnittweise python -m pytest -q`. Die ganze Vorführung mit
Anmeldung, Kohorten, EMPAIA-Workbench und echten DSF-Servern steht unten unter „Starten“.

## Zurück an EMPAIA

**Kurz:** Fehler, die die Gegenprobe in WSI-Anon fand, sind an ihren Ursprung zurückgegangen und dort übernommen.

Die Gegenprobe und eine Speicherprüfung (AddressSanitizer) fanden in WSI-Anon, der Anonymisierungs-Bibliothek der
EMPAIA-Plattform, vier Fehler und eine Lücke im Katalog der Kennungsfelder, darunter einen Speicherüberlauf beim
Lesen jeder MIRAX-Datei. Die fünf Korrekturen gingen auf Bitte des EMPAIA-Teams als
[Merge Request !17](https://gitlab.com/empaia/platform/-/merge_requests/17) an die Plattform, ein Commit je Korrektur,
und sind seit dem 03.12.2026 übernommen: Die **EMPAIA-Plattform 3.10.0** enthält sie. Seit 04.12.2026 baut
schnittweise WSI-Anon 3.10.0 unverändert, ohne eigene Patches ([`fremd/wsi-anon/`](fremd/wsi-anon/HERKUNFT.md)).

Ein zweiter Befund kam aus der Messung „Anmeldung an der Workbench“: Lässt der Fall-Filter einer Person keinen Fall
übrig, antwortete der Workbench Service mit einem Fehler statt einer leeren Liste. Die Korrektur ging am 03.12.2026 als
[Merge Request !18](https://gitlab.com/empaia/platform/-/merge_requests/18) an die Plattform und ist seit dem 04.12.2026
übernommen: Die **EMPAIA-Plattform 3.10.1** enthält sie. Mit ihr bestehen alle 11 Prüfungen
(`nachweis/2026-12-03/workbench-anmeldung-mit-korrektur.json`).

## Was der Prototyp noch nicht ist

**Kurz:** Ein Prototyp auf einem Rechner mit Testinstanzen; diese Punkte kommen für den Betrieb dazu.

- **Ohne BPE:** Je Standort läuft der FHIR-Teil des DSF 2.1.3 (Proxy mit mTLS, FHIR-App, Datenbank), kein BPE. Die
  Nachrichten (`Task`) und Teile (`Binary`) legt schnittweise selbst über dessen FHIR-Schnittstelle an, so wie es ein
  Prozess-Plug-in täte, mit Prozessbeschreibung, Task-Profil und Berechtigung je Nachricht. Das Plug-in für den BPE des DSF (Java, Process Plugin API v2) ist der nächste Schritt;
  verschlüsselt wird bis dahin mit AES-256-GCM und einem für die Empfängerin gekapselten Schlüssel, noch nicht über den
  Verschlüsselungsdienst des BPE.
- **Eigene Oberfläche nur für die Vorführung:** Kohorte, Freigabe und Vorher/Nachher zeigt der Prototyp in einer
  eigenen schlichten Oberfläche. Im Betrieb gehört diese Bedienung in die Workbench der Plattform, ohne zweite
  Oberfläche und zweite Benutzerverwaltung; die Fälle stehen schon heute dort.
- **Pseudonymdienst simuliert** (HMAC mit einem Schlüssel des Standorts). Im Betrieb liefert ihn eine Treuhandstelle
  über dieselbe schmale Schnittstelle.
- **Testinstanzen:** Keycloak, FHIR-Server, Bildarchive, EMPAIA-Plattform und DSF-Server laufen lokal. Die
  EMPAIA-Workbench läuft im Rundgang in der lokalen Bereitstellung der Plattform ohne Anmeldung. Mit
  `betrieb/empaia/compose.anmeldung.yaml` prüft der Workbench Service die Tokens des Keycloak und zeigt jeder Person nur
  die Fälle ihrer Kohorten; im Workbench-Client meldet sich die Person an der Maske des Keycloak an und sieht genau
  ihre Fälle (beides gemessen, `workbench-anmeldung.json`, `workbench-client-anmeldung.json`: 5 von 5 im Browser).
  Die Fälle sind **synthetisch**, angelehnt an das
  Kerndatensatz-Modul Pathologie der Medizininformatik-Initiative, aber nicht gegen dessen Profile validiert; die
  Diagnosen der sechs Fälle mit Bild sind ebenfalls erfunden und passen nicht zu den Testbildern.
- **Ein Rechner:** Beide Standorte laufen auf einem Rechner. Die Netzstrecke dazwischen (250 Mbit/s, 20 ms, 0,05 %
  Paketverlust) und die Störungen sind **simuliert**, ebenso die großen Dateien von 2,1, 10,7 und 42,7 GB; echt ist
  Hamamatsu-1.ndpi mit 6,9 GB (CC0).
- DICOM WSI sendet der Prototyp aus einem Spiegel der Instanzen im Dateisystem, nicht direkt aus dem Archiv des
  Standorts; gelesen und angezeigt wird über DICOMweb aus dem Archiv, auch in der EMPAIA-Workbench.
- Obduktionsfall: Sektionsnummer, Label und CT sind **simuliert** (eigener Generator); das Gewebebild ist ein offenes
  Testbild. Die CT geht als Prüfung der Verknüpfung mit, nicht als eigener Teil eines Auftrags.
- Gegenprobe 1 prüft bei MIRAX bisher die Textdateien (Slidedat.ini, Index.dat); dass Label und Übersicht entfernt
  sind, sichern dort der Planer und Gegenprobe 2 am Ziel.
- Formate: geprüft sind Aperio SVS, Hamamatsu NDPI, MIRAX, Ventana BIF, Philips TIFF und DICOM WSI mit offenen
  Testdateien; Philips iSyntax ist noch nicht geprüft.

## Text des Rundgangs

<details><summary>Untertitel und Karten zum Nachlesen (130 Sekunden)</summary>

| Zeit | Text |
|---:|---|
| 0:00 | *Titelkarte:* schnittweise · Prototyp 0.1.0. „Gewebeschnitte für die Forschung weitergeben.“ Fälle aus FHIR wählen, in der EMPAIA-Workbench auswerten, pseudonymisieren, doppelt prüfen und über das Data Sharing Framework in Teilen senden, ohne Kopie vorab. Rundgang ohne Ton, aufgenommen am 03.12.2026; Panagiotis Herbe, panoherbe.com |
| 0:05 | Anmelden über Keycloak des Standorts. (Testkonto mit der Rolle „Forschung“, Testinstanz auf diesem Rechner.) |
| 0:19 | Kohorte wählen: Diagnose, Färbung, Zeitraum. (Die Vorschau fragt den FHIR-Server: 10.000 synthetische Patientinnen und Patienten.) |
| 0:28 | Für den Rundgang: die sechs Fälle mit Bild. (Die synthetischen Fälle haben keine Bilddateien; Bilder haben die sechs Fälle mit offenen Testdateien (CC0).) |
| 0:36 | Einfrieren: Die Kohorte bleibt, wie sie ist. (Gespeichert als FHIR Group und List; neue Fälle ändern sie nicht.) |
| 0:43 | Die Fälle mit ihren Bildern, direkt aus der Ablage. (Das Label auf dem Glas, oft mit Name oder Fallnummer, bleibt am Standort.) |
| 0:50 | Dieselben Fälle in die EMPAIA-Workbench geben. (Der Kohortendienst legt sie als Cases und Slides an, wie der Datenimport der Plattform.) |
| 0:57 | In der Workbench der EMPAIA-Plattform 3.9.5. (Client und Dienste der Plattform unverändert; Gewebe und Beschreibung kommen aus FHIR.) |
| 1:03 | Das Präparat im Viewer der Workbench. (Die Plattform liest das Bild selbst aus der Ablage, nur lesend; Kacheln über den Workbench Service.) |
| 1:10 | Eine KI-App der Plattform hat es ausgewertet. (Beispiel-App TA03, unverändert, gestartet über die Schnittstelle der Workbench.) |
| 1:18 | Freigeben darf nur, wer die Rolle dafür hat. (Die Forscherin hat sie nicht: Der Dienst antwortet mit 403.) |
| 1:25 | Anmelden als freigabe.test. (Testkonto mit der Rolle „Freigabe für den Transfer“; die eingefrorene Kohorte bleibt.) |
| 1:32 | Pseudonymisieren, prüfen, in Teilen senden. (Über zwei echte DSF-Server, verschlüsselt, ohne Kopie vorab; Standort B bestätigt jeden Teil.) |
| 1:38 | Am Ziel: Gegenprobe 2, dann freigegeben. (DICOM geht per STOW-RS ins Archiv des Ziels; die Zeit im Bild stammt aus dieser Aufnahme.) |
| 1:47 | Vorher und nachher: Label entfernt, Bild unverändert. (Links Standort A, rechts das Pseudonym an Standort B.) |
| 1:53 | *Messkarte:* Gemessen am 03.12.2026. 62,4 GB in 299 Teilen über zwei echte DSF-Server (2.1.3), trotz 5 eingespielter Störungen (simuliert); 0 Teile doppelt übertragen. 96 von 96 Bildbereichen bitgleich zum Original; Prüfsummen 41 von 41 Dateien gleich. 6 von 6 Präparaten in der EMPAIA-Workbench 3.9.5, Abmessungen gleich; Beispiel-App fertig nach 2,1 s. 0 Fehler in 4 Kohorten über 10.000 synthetische Patientinnen und Patienten, gegen die bekannte Wahrheit. Ein Rechner, beide Standorte; Netzstrecke und Störungen simuliert; Testbilder CC0, Fälle synthetisch; Messprotokoll im Repository |
| 2:02 | *Schlusskarte:* Selbst ausprobieren: github.com/panoherbe/schnittweise. docker build, dann die Schnellprobe; die ganze Vorführung mit docker compose. Code MIT · EMPAIA 3.9.5 und DSF 2.1.3 unverändert · 5 Korrekturen an WSI-Anon, von EMPAIA übernommen (3.10.0) · Testbilder OpenSlide (CC0) · Fälle und große Dateien synthetisch; Panagiotis Herbe |

</details>

## Wörter kurz erklärt

| Wort | Bedeutung |
|---|---|
| WSI (Whole Slide Image) | der ganze Objektträger als Bild, oft mehrere Gigabyte, in Herstellerformaten oder als DICOM |
| Label | das Etikett auf dem Glas, oft mit Name, Barcode oder Fallnummer; der Scanner fotografiert es mit |
| FHIR | internationaler Standard für Gesundheitsdaten; hier: Befunde, Proben und Objektträger der Fälle |
| Kohorte | eine gespeicherte Auswahl von Fällen; eingefroren bleibt sie gleich, auch wenn neue Fälle dazukommen |
| EMPAIA-Plattform | offene Plattform (MIT) für KI in der Pathologie: Workbench, Clinical Data Service, KI-Apps |
| DSF (Data Sharing Framework) | offene Software (Apache 2.0), mit der Standorte Daten über FHIR austauschen; jeder Standort hat seinen Server |
| Pseudonym | Ersatzkennung; die Zuordnung zur echten Kennung bleibt beim Pseudonymisierungsdienst des Standorts |
| Änderungsplan | „an dieser Stelle diese Bytes“: daraus entstehen die gesendeten Teile, ohne bereinigte Kopie vorab |
| Gegenprobe | eine zweite, unabhängige Suche nach Kennungen in genau dem, was gesendet bzw. empfangen wurde |
| mTLS | beide Seiten weisen sich mit einem Zertifikat aus; so erkennt der DSF-Server die Organisation |

## Kontakt

Panagiotis Herbe · [panoherbe.com](https://www.panoherbe.com) · kontakt@panoherbe.com

## Für Ihre IT: Technik im Detail

**Kurz:** Bausteine, Start mit Docker, Messwege und Lizenzen, damit Ihre IT alles nachbauen kann.

### Aufbau

| Baustein | Aufgabe | hier |
|---|---|---|
| Keycloak 26.8.2 | Anmeldung (OpenID Connect), Rollen „forschung“ und „transfer-freigabe“ | `betrieb/keycloak/` |
| Blaze 1.13.0 | FHIR-Server mit Token-Prüfung (Aussteller, Zielgruppe „fhir“) | `compose.yaml` |
| Kohortendienst | Kohorte anlegen (Diagnose, Färbung, Zeitraum, Obduktion, Organ), Vorschau, einfrieren (`Group` + `List`), Fallliste in der Form der Medical Data API v3, Bild über OpenSlide bzw. DICOMweb, Freigabe, „An die Workbench geben“ | `schnittweise/dienste/kohorten.py`, `schnittweise/empaia.py` |
| Bildarchiv dcm4chee 5.33.1 | je Standort mit LDAP und PostgreSQL, AE-Titel „KAAPANA“ wie in Kaapana 0.7.1; DICOMweb (QIDO, WADO, STOW) | `compose.yaml`, `schnittweise/dicomweb.py` |
| Zugriffsschicht vor dem Archiv | prüft das Token des Keycloak (Aussteller, Zielgruppe „bildarchiv“), Rolle `bildarchiv-lesen` für QIDO und WADO, `bildarchiv-schreiben` für STOW; reicht sonst unverändert durch, wie `dicom-web-filter` in Kaapana | `schnittweise/dienste/bildarchiv_zugang.py` |
| DICOMweb-Plug-in für EMPAIA | Datei-Plug-in des Clinical Data Service für Verweisdateien `*.dcmweb` (Archiv und UIDs), erbt vom wsidicom-Plug-in der Plattform; nur freigegebene Archive, Token per Client Credentials | `betrieb/empaia/cds_plugin_dicomweb/`, `betrieb/empaia/compose.dicomweb.yaml` |
| EMPAIA-Plattform 3.9.5 | Workbench, Medical Data Service, Clinical Data Service mit seinen Datei-Plug-ins, KI-Apps über die App API v3; unverändert aus [gitlab.com/empaia/platform](https://gitlab.com/empaia/platform) | `compose.empaia.yaml`, `betrieb/empaia/` |
| Planer | Änderungsplan je Datei: Herstellerformate über WSI-Anon mit aufzeichnender Dateischicht, DICOM WSI über eigenen Planer (PS3.15 Basisprofil, Auszug) | `schnittweise/formate/`, `wsianon_plan/` |
| Gegenproben | vor dem Versand gegen die Spuren des Originals, am Ziel nach Regeln | `schnittweise/gegenprobe.py` |
| Transfer | Teile ≤ 200 MiB, AES-256-GCM mit für die Empfängerin gekapseltem Schlüssel, Quittung, endgültiges Löschen, Wiederaufnahme, Aufräumen nach 24 h | `schnittweise/transfer.py`, `schnittweise/krypto.py` |
| DSF 2.1.3 | je Standort FHIR-Proxy (mTLS), FHIR-App und PostgreSQL 18 aus den offiziellen Images; Prozessbeschreibung, Task-Profil und Codesystem des Transfers | `compose.dsf.yaml`, `betrieb/dsf-echt/` |
| DSF-Anbindung | DocumentReference mit Lese-Tags als Sicherheitskontext, `Binary` roh mit `X-Security-Context` und `Prefer: return=minimal`, Abruf per HTTP-Range, Task `requested` → `in-progress` → `completed`, `$permanent-delete`; ganze Zahlen über 2^31 − 1 als `decimal` | `schnittweise/dsf.py` |
| Netzstrecke, Störungen | tc netem am WAN-Ausgang beider DSF-Proxys; Netz für einige Sekunden weg, Neustart einer FHIR-App (simuliert) | `betrieb/dsf-echt/netem/`, `betrieb/dsf-echt/stoerer.sh` |
| Zielablage | Gegenprobe 2, DICOM per STOW-RS ins Archiv, Herstellerformate in die Objektablage | `schnittweise/lauf.py` |
| DSF-Stellvertreter | dieselben Wege ohne Server, für Tests und Schnellprobe | `schnittweise/dienste/dsf_stellvertreter.py` |
| Standortwerte | alles, was je Standort anders ist (Keycloak, FHIR, WSI-Ablage, DSF, Schlüssel, EMPAIA), in einer Datei; der Code bleibt gleich. Ein Test prüft, dass die Beispieldatei jede Einstellung nennt | `betrieb/standort-a.beispiel.env` |

### Starten

Grundstapel (Anmeldung, FHIR-Server, Bildarchive, Kohortendienst, Empfängerin):

```bash
python3 werkzeuge/einrichten.py           # Geheimnisse in .env, Realm, Schlüssel (nichts davon im Repo); braucht cryptography
docker compose build
docker compose up -d keycloak fhir archiv-a archiv-b zugang-a dsf-a dsf-b kohorten empfaenger-b
docker compose --profile werkzeug run --rm werkzeug python werkzeuge/testdaten_laden.py /daten/quellen   # ≈ 0,7 GB
docker compose --profile werkzeug run --rm werkzeug python werkzeuge/demo_einrichten.py \
    --quellen /daten/quellen --wsi /daten/wsi --fhir-daten /arbeit/fhir --patienten 2000 --obduktion --obduktionen 300
```

Danach `http://localhost:18090` öffnen. Testkonten: `forschung.test` (Rolle Forschung) und `freigabe.test` (dazu die
Rolle Freigabe für den Transfer); ihre Passwörter stehen in `.env`.

Zwei echte DSF-Server statt der Stellvertreter:

```bash
python3 betrieb/dsf-echt/einrichten.py    # Test-CA, Zertifikate, Init-Bundles in arbeit/dsf-echt (nie im Repo)
docker compose -f compose.dsf.yaml --env-file arbeit/dsf-echt/dsf.env up -d --wait
docker run --rm --network schnittweise-dsf_wan -v "$PWD/arbeit:/arbeit" schnittweise \
    python werkzeuge/dsf_echt_laden.py --arbeit /arbeit/dsf-echt
docker compose -f compose.yaml -f compose.dsf-anbindung.yaml up -d kohorten empfaenger-b
```

Die EMPAIA-Plattform (eigenes Repository, nach ihrer Anleitung; `EMPAIA_WSI_DIR` auf `./daten/wsi` dieses
Repositorys, Port-Präfix 27):

```bash
git clone https://gitlab.com/empaia/platform.git empaia-platform && cd empaia-platform
cp sample.env .env    # EMPAIA_WSI_DIR=<schnittweise>/daten/wsi, EMPAIA_PORT_PREFIX=27
docker compose build && docker compose up -d --wait
python3 scripts/build_sample_apps.py _TA03   # Beispiel-App; Eintragen im Marktplatz wie scripts/import_test_data.py
cd ../schnittweise && docker compose -f compose.yaml -f compose.empaia.yaml -f compose.dsf-anbindung.yaml up -d kohorten
```

DICOM WSI direkt aus dem Archiv statt aus dem Spiegelordner (zusätzliches Plug-in, EMPAIA unverändert):

```bash
cd ../empaia-platform && export BILDARCHIV_GEHEIMNIS=$(grep ^BILDARCHIV_GEHEIMNIS= ../schnittweise/.env | cut -d= -f2)
SCHNITTWEISE=$PWD/../schnittweise docker compose -f compose.yaml \
    -f ../schnittweise/betrieb/empaia/compose.dicomweb.yaml up -d cds-plugin-dicomweb clinical-data-service
```

Die Workbench steht dann unter `http://localhost:27057`. Mit Anmeldung über das Keycloak von schnittweise (Zielgruppe
`workbench-service` im Realm, Fall-Filter je Person):

```bash
cd ../empaia-platform && SCHNITTWEISE=$PWD/../schnittweise docker compose -f compose.yaml \
    -f ../schnittweise/betrieb/empaia/compose.anmeldung.yaml up -d workbench-service
```

### Messen

- Transfer über echte DSF-Server: `werkzeuge/messen_transfer.py --eingang … --abbrueche --dsf-echt arbeit/dsf-echt`
  (Neustart-Störungen führt `betrieb/dsf-echt/stoerer.sh` daneben aus; große Testdateien: `werkzeuge/grosse_testdatei.py`).
  Je Standort genau eine Empfängerin: die Demo-Empfängerin vorher stoppen (`docker compose stop empfaenger-b`), die
  DSF-Server frisch starten (`docker compose -f compose.dsf.yaml … down -v`, dann `up` und `dsf_echt_laden.py`).
- Schnittstellen der DSF-Server einzeln: `werkzeuge/dsf_echt_probe.py`
- Kohorten und Ende zu Ende: `werkzeuge/demo_einrichten.py … --patienten 10000`, dann `werkzeuge/messen_kohorten.py`
- Kohorte in der EMPAIA-Workbench: `werkzeuge/messen_empaia.py`, App-Lauf: `betrieb/empaia/app_lauf.py`, Anmeldung an der
  Workbench: `werkzeuge/messen_workbench_anmeldung.py`, ein ganzer Durchgang: `werkzeuge/durchgang_belegen.py`
- Obduktionsfall Ende zu Ende mit postmortaler CT: `werkzeuge/messen_naton.py --phase workbench`, App-Lauf, dann
  `--phase transfer` (Ablauf wie am 04.12.: `nachweis/2026-12-04/PROTOKOLL.md`)
- Zugriffsschicht vor dem Archiv (wer darf was, Kacheln mit und ohne Schicht): `werkzeuge/messen_zugang.py`
- Protokoll aus den Ergebnisdateien: `werkzeuge/protokoll.py nachweis/<Datum>`
- In zwei Minuten ohne Testdaten aus dem Netz: `werkzeuge/schnellprobe.py` (zwei synthetische Präparate, vier Abbrüche)

### Daten und Lizenzen

- **Code dieses Repositorys: MIT** ([`LICENSE`](LICENSE)), wie WSI-Anon und die EMPAIA-Plattform; die Korrekturen an
  WSI-Anon stehen damit unter derselben Lizenz wie ihr Ursprung.
- Testbilder: OpenSlide-Testdaten, alle **CC0** (Liste mit Prüfsummen: `werkzeuge/testdaten.json`).
- Fälle und große Testdateien: synthetisch, mit festem Startwert erzeugt.
- WSI-Anon (EMPAIA 3.10.0, MIT) liegt unverändert unter `fremd/wsi-anon/`; die früheren Patches bleiben dort als
  Herkunftsnachweis.
- OpenSlide (LGPL 2.1) über `openslide-bin`, unverändert und dynamisch geladen; wsidicom (Apache 2.0), pydicom (MIT),
  tifffile (BSD).
- Schrift der Oberfläche und der Wortmarke: Albert Sans (SIL Open Font License 1.1, `schnittweise/dienste/schrift/OFL.txt`).
- Container-Images unverändert aus ihren Registries, nicht Teil dieses Repositorys: Keycloak, Blaze und DSF (Apache
  2.0), PostgreSQL (PostgreSQL License), dcm4chee-arc-light (Mozilla Public License 1.1). Die EMPAIA-Plattform (MIT) baut
  man aus ihrem eigenen Repository.
