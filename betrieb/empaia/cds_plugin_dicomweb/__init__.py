"""DICOMweb-Quelle für den Clinical Data Service der EMPAIA-Plattform (zusätzliches Datei-Plug-in, EMPAIA unverändert).

Der CDS liest WSI über Datei-Plug-ins aus einem nur lesbaren Datenverzeichnis. Für DICOM WSI im Bildarchiv des
Knotens (dcm4chee, Kaapana) legt der Kohortendienst dort statt einer Kopie eine **Verweisdatei** `<Serie>.dcmweb` an
(wenige hundert Bytes: DICOMweb-Basis, Study und Series UID aus FHIR `ImagingStudy`). Dieses Plug-in erkennt die
Verweisdatei, öffnet die Serie mit wsidicom über DICOMweb (QIDO-RS, WADO-RS Frames) und beantwortet Info, Kacheln,
Ausschnitte und Vorschau wie das wsidicom-Plug-in der Plattform, von dem es erbt. Pixeldaten bleiben im Archiv.

Eingebunden nur über Konfiguration: ein weiterer Container und sein Name vorn in `CDS_PLUGIN_ADDRESSES`
(`betrieb/empaia/compose.dicomweb.yaml`). Erlaubte Archive stehen in `PLUGIN_DICOMWEB_ARCHIVE` (Komma-Liste der
DICOMweb-Basen); eine Verweisdatei auf ein anderes Ziel wird abgelehnt. Steht das Archiv hinter einer Zugriffsschicht
(Kaapana: dicom-web-filter; am Prototyp `schnittweise/dienste/bildarchiv_zugang.py`), holt das Plug-in ein Token per
Client Credentials: PLUGIN_DICOMWEB_TOKEN_URL, PLUGIN_DICOMWEB_CLIENT, PLUGIN_DICOMWEB_GEHEIMNIS.
"""
