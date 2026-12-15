# Pylo Hub per il NAS (Synology Container Manager, QNAP Container Station, Docker…).
# Nessuna dipendenza esterna: solo la libreria standard di Python.
FROM python:3.12-slim
WORKDIR /pylo
COPY app/hub /pylo/hub
ENV PYTHONUNBUFFERED=1 PYLO_HUB_DATA=/data
VOLUME /data
EXPOSE 8810
HEALTHCHECK --interval=60s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8810/hub/api/ping',timeout=4)"
CMD ["python", "-m", "hub.hub", "--host", "0.0.0.0", "--port", "8810"]
