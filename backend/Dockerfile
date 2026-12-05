FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/app/data

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY alembic.ini .

# Run as an unprivileged user; /app/data is the persistent volume (thumbnails + encrypted secrets)
RUN useradd --system --uid 10001 --home /app videoitk \
    && mkdir -p /app/data \
    && chown -R videoitk:videoitk /app/data
USER videoitk

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"

# One worker is plenty for ~10 teachers (login rate limiter is in-memory, so keep it at 1).
# --proxy-headers: trust X-Forwarded-* from the reverse proxy in front of us (nginx in the same
# docker network). The backend port is NOT published, so nobody else can reach it to fake them.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1 --proxy-headers --forwarded-allow-ips=\"${FORWARDED_ALLOW_IPS:-*}\""]
