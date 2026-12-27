FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    KIRANA_DB=/data/kirana.db

WORKDIR /srv/backend

# Tesseract reads bill photos. English is required; Hindi, Telugu and orientation (OSD) are used when present.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        tesseract-ocr tesseract-ocr-eng tesseract-ocr-hin tesseract-ocr-tel tesseract-ocr-osd \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

RUN groupadd --system --gid 10001 kirana \
    && useradd --system --uid 10001 --gid kirana --no-create-home \
        --shell /usr/sbin/nologin kirana \
    && mkdir -p /data \
    && chown kirana:kirana /data
VOLUME ["/data"]
EXPOSE 8000

USER kirana:kirana

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]