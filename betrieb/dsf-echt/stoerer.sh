#!/bin/sh
# Auf dem Rechner neben compose.dsf.yaml laufen lassen, solange eine Messung mit --dsf-echt Abbrüche einspielt:
# Datei <arbeit>/stoerung/neustart-a (bzw. -b) → die FHIR-App des Standorts wird neu gestartet (simulierter Ausfall).
set -eu
ARBEIT=${1:?Arbeitsordner, etwa arbeit/dsf-echt}
cd "$(dirname "$0")/../.."
while true; do
  for s in a b; do
    f="$ARBEIT/stoerung/neustart-$s"
    if [ -f "$f" ]; then
      echo "$(date -Iseconds) Neustart app-$s"
      docker compose -f compose.dsf.yaml --env-file "$ARBEIT/dsf.env" restart "app-$s" >/dev/null
      rm -f "$f"
      echo "$(date -Iseconds) app-$s wieder gestartet"
    fi
  done
  sleep 0.5
done
