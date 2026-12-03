#!/bin/sh
# netem auf der WAN-Schnittstelle des Proxys; Störung: Datei /stoerung/netz-<NAME> mit der Dauer in Sekunden.
set -eu
schnittstelle() { ip -o -4 addr show | awk -v p="$WAN_PRAEFIX" 'index($4, p) == 1 {print $2; exit}'; }
IF=""
while [ -z "$IF" ]; do IF=$(schnittstelle); [ -n "$IF" ] || sleep 1; done
# shellcheck disable=SC2086
tc qdisc replace dev "$IF" root netem $NETEM
echo "netem $NAME auf $IF: $NETEM"
while true; do
  f="/stoerung/netz-$NAME"
  if [ -f "$f" ]; then
    s=$(cat "$f" 2>/dev/null || echo 10)
    tc qdisc replace dev "$IF" root netem loss 100%
    echo "$(date -Iseconds) Störung $NAME: Netz $s s weg"
    sleep "$s"
    # shellcheck disable=SC2086
    tc qdisc replace dev "$IF" root netem $NETEM
    rm -f "$f"
    echo "$(date -Iseconds) Störung $NAME vorbei"
  fi
  sleep 0.2
done
