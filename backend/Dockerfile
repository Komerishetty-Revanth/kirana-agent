FROM python@sha256:c0f2c86bffc717a7b42cb53ff6022ff5f51f25f355ef496fca4b06b316e78fcd

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    KIRANA_DB=/data/kirana.db

WORKDIR /srv/backend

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