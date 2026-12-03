# WSI-Anon (fremder Code, unverändert aus EMPAIA 3.10.0)

- Quelle: https://gitlab.com/empaia/platform, Ordner `wsi-anon/src`, **seit 04.12.2026 Stand EMPAIA-Plattform 3.10.0**
  (Merge-Commit `0459e713f9e83bbf4174dfd065f045ac85b7a395`, Tag v3.10.0, 03.12.2026), mit den fünf Korrekturen unten,
  die das EMPAIA-Team übernommen hat. Bis zum 03.12.2026 (Messstände 19.11. und 03.12.) war es 3.9.0
  (Commit `227c55393da3c117eaa0fe6fbc2e34d21045f519`, 12.11.2026) mit den Korrekturen als Patches.
- Lizenz: MIT (`LICENSE` in diesem Ordner, aus dem Wurzelverzeichnis des EMPAIA-Repos).
- Unverändert übernommen. schnittweise baut daraus `libwsianon-plan.so`: alle Quellen außer `native-file.c`,
  `js-file.c`, `console-app.c` und `wsi-anonymizer-wasm.c`, dazu `../../wsianon_plan/plan-file.c` als Dateischicht,
  die Änderungen aufzeichnet statt sie zu schreiben.

## Korrekturen (bis 03.12.2026 beim Bau angewandt, seit 3.10.0 im Ursprung)

| Nr | Datei | Was | Gefunden |
|---|---|---|---|
| 0001 | `src/ini-parser.c`, `read_slidedat_ini_file` | Das Feld `groups` wird mit `count_groups` Elementen angelegt, Zeile 69 schreibt und Zeile 75 liest aber den Endmarker `groups[count_groups]`: ein Element hinter dem Ende (Heap-Überlauf bei jeder MIRAX-Datei). Korrektur: ein Element mehr anlegen. | 18.11.2026 mit AddressSanitizer an `CMU-1-Saved-1_16.mrxs` (OpenSlide-Testdaten, CC0); ohne Korrektur scheiterte das Erkennen der MIRAX-Datei je nach Speicherlage |
| 0002 | `src/tiff-based-io.c`, `unlink_directory` | Für das letzte Verzeichnis (bei Aperio meist die Übersicht) liest die Funktion `directories[current_dir + 1]` hinter den belegten Einträgen; nach `realloc` ist der Speicher nicht genullt, bei vollem Feld liegt er außerhalb. Je nach Inhalt nimmt sie den Zweig „hat Nachfolger“ und schreibt einen beliebigen Zeiger in die Datei. Korrektur: Nachfolger nur lesen, wenn es ihn gibt. | 18.11.2026 mit AddressSanitizer an `CMU-1-Small-Region.svs` (OpenSlide-Testdaten, CC0) |
| 0003 | `src/tiff-based-io.c`, `unlink_directory` | Für das letzte Verzeichnis schreibt WSI-Anon acht Nullbytes an `out_pointer_offset`; das liegt bei klassischem TIFF zwei Bytes hinter dem Zeiger dieses Verzeichnisses. Die Übersicht bleibt verkettet, ihr Feld `BitsPerSample` wird zu 0,0,0. Korrektur: den Zeiger des Vorgängers (`in_pointer_offset`, 4 Bytes bei klassischem TIFF, 8 bei BigTIFF) auf 0 setzen. | 18.11.2026 am aufgezeichneten Plan von `CMU-1.svs` und `CMU-1-Small-Region.svs`: Gegenprobe 1 fand die Übersicht noch in der Seitenkette |
| 0004 | `src/aperio-flavor-io.c`, `remove_metadata_in_aperio` | Katalog-Ergänzung: `ImageID`, `Title` und `DSR ID` werden wie `Filename` durch X ersetzt (Kennung der Bilddatenbank, Freitext, Servername). | 18.11.2026: Gegenprobe 1 fand `ImageID` in `CMU-1.svs` |
| 0005 | `src/aperio-flavor-io.c`, `handle_aperio` | Label und Übersicht werden nacheinander gelöst, die Zeigerstellen stammen aber vom Einlesen. Nach dem Lösen des Labels hat die Übersicht einen neuen Vorgänger; Korrektur 0003 allein setzt deshalb den Zeiger des schon gelösten Labels. Korrektur: das spätere Verzeichnis zuerst lösen. | 18.11.2026: Gegenprobe 1 fand nach 0003 die Übersicht weiter in der Seitenkette |

**Beobachtung (nicht geändert):** Beim Lösen eines Verzeichnisses mit Nachfolger kopiert WSI-Anon auch bei klassischem TIFF 8 Bytes, also den Zeiger und die 4 Bytes davor (Wert des letzten Eintrags). In den Testdateien sind diese 4 Bytes bei Vorgänger und Nachfolger gleich (`ImageDepth` = 1), die Datei bleibt richtig; bei anderen Dateien kann der Wert des letzten Eintrags des Vorgängers überschrieben werden. Der Änderungsplan macht das sichtbar (geänderte Bytes je Stelle).

**Außerhalb von WSI-Anon ergänzt** (`schnittweise/formate/wsianon.py`, gleiche Länge, nur wo WSI-Anon nichts
geändert hat): TIFF-Standardfelder `DateTime` (→ `1900:01:01 00:00:00`), `DocumentName`, `PageName`, `Artist`,
`HostComputer`, `ImageUniqueID` (→ X), die WSI-Anon bei Aperio stehen lässt; bei NDPI die Eigenschaftsliste (Tag
65449: Erstell- und Änderungsdatum, Seriennummern) und die Felder 65427/65442.

Bis 03.12.2026 wandte `wsianon_plan/bauen.sh` die Korrekturen an (`korrekturen/anwenden.py`, Patches in
`korrekturen/`); seit 04.12.2026 baut es WSI-Anon 3.10.0 unverändert, die Patches bleiben hier als Herkunftsnachweis.

## Zurück an den Ursprung

Das EMPAIA-Team hat die fünf Korrekturen übernommen: [Merge Request !17](https://gitlab.com/empaia/platform/-/merge_requests/17),
eingereicht auf seine Bitte am 03.12.2026 mit je einem Commit pro Korrektur (Basis: EMPAIA-Plattform 3.9.5), gemergt am
03.12.2026. Seit der **EMPAIA-Plattform 3.10.0** (03.12.2026) sind sie Teil von WSI-Anon, mit Nacharbeiten des
EMPAIA-Teams (Commits `d3545042` und `b6b355c0` auf empaia/platform): Unit-Tests unter AddressSanitizer und
Regressionstests, ein gemeinsamer Zeigerpfad zum Lösen von TIFF-Verzeichnissen für klassisches TIFF, BigTIFF und NDPI,
Lesen und Schreiben der Aperio-Beschreibung an einer Stelle. Der gemeinsame Zeigerpfad behebt laut `b6b355c0` auch
einen Fall, den Korrektur 0003 falsch löste: Beim ersten Verzeichnis einer klassischen TIFF-Datei, wenn es zugleich das
letzte ist (Dateien mit einem einzigen Verzeichnis), nullte sie die falschen 4 Bytes. Außerdem behebt `b6b355c0` die
oben beschriebene 8-Byte-Kopie bei klassischem TIFF und einen NDPI-Fall (Übersicht als letztes Verzeichnis, öffentliche
Datei CMU-1.ndpi). In den Messläufen hier entfernte WSI-Anon nur Label und Übersicht, nie das erste Verzeichnis einer
Datei; die NDPI-Dateien der Messläufe öffnete OpenSlide am Ziel ohne Fehler (Gegenprobe 2 bestanden). Die im Merge Request beschriebene Prüfung: `make tests` ohne Warnung, 32 von 32 Unit-Tests von WSI-Anon
bestanden, wie ohne die Korrekturen. Seit 04.12.2026 baut schnittweise WSI-Anon aus 3.10.0 ohne eigene Patches; der
Messlauf `nachweis/2026-12-04/` prüft damit alle offenen Testbilder erneut (Gegenprobe 1 und 2, Bildbereiche).
