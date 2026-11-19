Befund: Nach dem eingespielten Abbruch des Senders lag ein schon hochgeladener, noch nicht gemeldeter Teil verwaist auf
dem Server; der neu gestartete Sender lud ihn ein zweites Mal hoch (daher drei Teile gleichzeitig). Außerdem hielt der
Sender die Änderungspläne (mit großen DICOM-Köpfen) in seinem Zustand und schrieb diesen bei jedem Teil neu.
Korrektur: Jeder Teil trägt Transfer und Teilnummer (`x-transfer`, `x-teil`), der Sender löscht beim Neustart verwaiste
Teile (Regressionstest `test_verwaister_teil_wird_beim_neustart_geloescht`); die Pläne liegen als eigene Dateien. Die
Wiederholung `transfer-echt.json` oben zeigt das Ergebnis.
