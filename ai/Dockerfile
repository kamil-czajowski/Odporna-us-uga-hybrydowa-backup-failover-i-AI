# Obraz ai-predictor (C20, US-42): pakiet feniks_ai, usługa oceny ryzyka i model z kartą modelu.
# Baza przypięta do wersji i digestu (dokument 12) — ta sama co w usłudze zamówień (app/Dockerfile).
FROM python:3.12.16-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PYTHONPATH=/srv
WORKDIR /srv
COPY requirements.txt .
RUN pip install -r requirements.txt && useradd --system --uid 10001 --no-create-home feniks
COPY feniks_ai ./feniks_ai
COPY predictor ./predictor
# Model i karta modelu (SHA-256 sprawdzane przy starcie — zagrożenie T-19)
COPY model ./model
USER 10001
LABEL feniks.component="ai-predictor" \
      org.opencontainers.image.title="feniks/ai-predictor"
EXPOSE 8000
CMD ["python", "-m", "predictor.app"]
