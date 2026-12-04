FROM python:3.13-slim-trixie
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app \
    SCHNITTWEISE_WSIANON=/usr/local/lib/libwsianon-plan.so
WORKDIR /app
# Sicherheitsupdates des Basissystems beim Bau (Release-Prüfung mit Trivy, nachweis/2026-12-04/release-pruefung.txt)
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
# Versionen wie im gemessenen Lauf (nachweis/), damit ein Neubau dieselben Zahlen liefert. Liegen Räder in
# wheelhouse/, wird ohne Netz aus ihnen installiert (für Rechner mit eingeschränktem Netz).
COPY wheelhouse/ /wheelhouse/
RUN if ls /wheelhouse/*.whl >/dev/null 2>&1; then set -- --no-index --find-links /wheelhouse; else set --; fi; \
    pip install --no-cache-dir "$@" \
    "numpy==2.5.5" "pydicom==3.0.2" "tifffile==2026.11.16" "cryptography==50.0.2" "httpx==0.28.1" \
    "fastapi==0.165.0" "starlette==1.10.0" "uvicorn==0.54.0" "openslide-python==1.4.7" "openslide-bin==4.0.1.2" \
    "wsidicom==0.36.1" "imagecodecs==2026.11.11" "PyJWT==2.15.1" "pytest==9.2.0" && rm -rf /wheelhouse
# WSI-Anon mit aufzeichnender Dateischicht: vorgebaute Bibliothek übernehmen oder hier bauen
COPY fremd/wsi-anon ./fremd/wsi-anon
COPY wsianon_plan ./wsianon_plan
RUN if [ -f wsianon_plan/libwsianon-plan.so ]; then cp wsianon_plan/libwsianon-plan.so /usr/local/lib/; \
    else apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev \
    && sh wsianon_plan/bauen.sh /usr/local/lib/libwsianon-plan.so \
    && apt-get purge -y gcc libc6-dev && apt-get autoremove -y && rm -rf /var/lib/apt/lists/*; fi
COPY pyproject.toml README.md ./
COPY schnittweise ./schnittweise
COPY betrieb ./betrieb
COPY tests ./tests
COPY werkzeuge ./werkzeuge
# pip wird zur Laufzeit nicht gebraucht; seine mitgelieferten Bibliotheken (msgpack, urllib3, pkg_resources) meldet
# die Schwachstellenprüfung, deshalb kommt pip nach der Installation aus dem Image
RUN python -m pip uninstall -y pip
