# Herkunft des gemessenen Codes

> Älterer Messstand vom 19.11.2026, Transfer über den DSF-Stellvertreter. Aktuell gilt `nachweis/2026-12-03/`
> (echte DSF-Server 2.1.3, EMPAIA-Workbench). Den Abgleich unten macht man mit dem Commit `3ed92dd`, dem Stand der
> Veröffentlichung dieses Ordners; seither hat sich der Code weiterentwickelt.

**Kurz:** Die Ergebnisdateien in diesem Ordner nennen den Commit `29efbc1`. So hieß der gemessene Stand während der
Entwicklung; vor der Veröffentlichung wurde die Historie auf einen Commit zusammengefasst. Der gemessene Code ist
derselbe: Jede Datei, die bei den Läufen arbeitete, hat hier denselben Git-Hash wie im gemessenen Stand. `29efbc1`
selbst ist nicht öffentlich; prüfbar ist der Abgleich der beiden Listen unten mit `git ls-tree 3ed92dd`.

Gemessener Stand: `29efbc18c6e8f6cbc3407aa981d54f2a5d46aebe`, Läufe am 19.11.2026 zwischen 01:46 und 01:55 Uhr (deutsche Zeit).

## Was gleich ist und was nicht

| Pfad | gleich mit dem gemessenen Stand |
|---|---|
| `schnittweise/`, `wsianon_plan/`, `fremd/`, `betrieb/`, `tests/`, `wheelhouse/`, `medien/`, `Dockerfile`, `compose.yaml`, `pyproject.toml`, `LICENSE`, `.dockerignore`, `.gitignore` | ja, bitgleich |
| `werkzeuge/` außer `protokoll.py` (Messläufe, Testdaten, Einrichten, Schnellprobe) | ja, bitgleich |
| `werkzeuge/protokoll.py` | nein, nach den Läufen geändert. Es misst nichts, sondern schreibt das Protokoll aus den Ergebnisdateien (Zahlenschreibweise, Zeile zu den Tests, Verweis auf diese Datei). |
| `README.md`, `nachweis/` | nein, nach den Läufen geschrieben |
| `.github/workflows/tests.yml` | nein, nach den Läufen geändert: nur die Versionen der GitHub-Aktionen `checkout` und `setup-python` (die Tests sind dieselben) |
| `.gitattributes` | neu nach den Läufen: zählt `fremd/` für die Sprachanzeige von GitHub als fremden Code |

## Selbst prüfen

`git ls-tree 3ed92dd` und `git ls-tree 3ed92dd werkzeuge/` ausgeben und mit den beiden Listen unten vergleichen. Jede Zeile
muss gleich sein außer `README.md`, `nachweis`, `.github` und `werkzeuge` (die Ordner als Ganzes), `werkzeuge/protokoll.py`;
`.gitattributes` kam neu dazu.

### Oberste Ebene im gemessenen Stand

```text
100644 blob 8ea7ca2ff71a505051ecb1dfee3ea11eab1faed1	.dockerignore
040000 tree 6a3fc8d05225e587d9ad25295ab00c4da2f17e82	.github
100644 blob b0636b896c7b9b988c08cc1e3b45b58442929315	.gitignore
100644 blob 14b7ee27901fbc5f98a1fd5e984568647b6e022b	Dockerfile
100644 blob 9ece6f9ca222f3afc9d265787e0fa508e314a258	LICENSE
100644 blob f45ee28f9de1bdce888fa3be650560f7b9280cd2	README.md
040000 tree 4ca770d6c088a9592492346271ee8d56e2cbc81d	betrieb
100644 blob c88bb967aebb8922ade17b279af1ceffc008ff10	compose.yaml
040000 tree 07fcd904a4b76d663383bb1f206a64ea91988eab	fremd
040000 tree 414e0437dc9c5ed2898a17f1e656d34c50115160	medien
040000 tree 715aa205e5a59ab956210616504650fde8075f99	nachweis
100644 blob 39633ccd129c5cd29c0ae7b7a34c528020db6a22	pyproject.toml
040000 tree 3971c329675675062b7ba4ae7103626cce6ed88f	schnittweise
040000 tree ef0cde743d36754d27f03b5c7bf578c22bb6e8c6	tests
040000 tree a523aadd926a02b2ed4a188d93ed1934c7c20966	werkzeuge
040000 tree d564d0bc3dd917926892c55e3706cc116d5b165e	wheelhouse
040000 tree ec32550b08487391cdd5258853454042a37c69ae	wsianon_plan
```

### `werkzeuge/` im gemessenen Stand

```text
100644 blob 80a3176f748f683020bc5049300f518dcf83e378	werkzeuge/demo_einrichten.py
100644 blob f6423139cd5a3f38f75d307ea19332408e790844	werkzeuge/eingang_vorbereiten.py
100644 blob bd60de74ba9f8816896fcbc0d6cc2fc3f81145d0	werkzeuge/einrichten.py
100644 blob 79000d8940731c6c02984e7dd35df4f1c3e5bd38	werkzeuge/fhir_testdaten.py
100644 blob 6e8a17d86be3ba8d4389e96bbdbaecd063d51738	werkzeuge/grosse_testdatei.py
100644 blob 5d000be87e4b817143fd4ce5549986143b8bd6fa	werkzeuge/messen_kohorten.py
100644 blob 2238c6c5731474cc2b4ff79c7fbaa73b63d25f62	werkzeuge/messen_transfer.py
100644 blob 4e6c92aa10fb6834a8d4fc8848290255f3ba76bc	werkzeuge/protokoll.py
100644 blob f3e3a4be014f003d1a9dbfb9fc89b7f3808c1384	werkzeuge/schnellprobe.py
100644 blob 1fffdd325390a3257e202e8210869efeba01c265	werkzeuge/testdaten.json
100644 blob 4c817f7978507654f3b57eb87f077a35b1fe8851	werkzeuge/testdaten_laden.py
```
