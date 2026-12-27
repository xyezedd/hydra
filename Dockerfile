FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HYDRA_REQUIRE_AUTH=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends chromium chromium-sandbox fonts-liberation gosu tini \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --user-group --create-home hydra
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py schema.sql words.yaml ./
COPY static/ static/
COPY templates/ templates/
ENTRYPOINT ["tini", "--"]
CMD ["sh", "-ec", "mkdir -p /app/data; chown hydra:hydra /app/data; if [ \"${HYDRA_PUBLIC:-0}\" = 1 ]; then gosu hydra python -c 'from fetch import check_public_browser; check_public_browser()'; fi; exec gosu hydra uvicorn app:app --host 0.0.0.0 --port ${PORT:-8080}"]
