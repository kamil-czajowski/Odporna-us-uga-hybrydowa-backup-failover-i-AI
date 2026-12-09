# Obraz usługi zamówień (C03/C08). Przed M3 DevOps przypina bazę do digestu (dokument 12).
# Uwaga: ten plik nie był jeszcze budowany — brak demona Dockera w środowisku autora.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
WORKDIR /srv
COPY requirements.txt .
RUN pip install -r requirements.txt && useradd --system --uid 10001 --no-create-home feniks
COPY feniks_app ./feniks_app
USER 10001
LABEL feniks.component="app" \
      org.opencontainers.image.title="feniks/app"
EXPOSE 8443
# Klucz i certyfikat TLS oraz hasło bazy dostarczają Docker secrets (/run/secrets).
CMD ["uvicorn", "--factory", "feniks_app.main:app_factory", "--host", "0.0.0.0", "--port", "8443", "--no-access-log", \
     "--ssl-keyfile", "/run/secrets/app_tls_key", "--ssl-certfile", "/run/secrets/app_tls_cert"]
