# Beiwagen für eine simulierte Netzstrecke: teilt das Netz eines DSF-Proxys und setzt tc netem auf dessen
# Schnittstelle zum Netz „wan“. Störungen (Netz für n Sekunden weg) über eine Datei im eingehängten Ordner.
FROM alpine:3.21
RUN apk add --no-cache iproute2-tc iproute2
COPY start.sh /start.sh
ENTRYPOINT ["sh", "/start.sh"]
