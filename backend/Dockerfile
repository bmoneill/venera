FROM python:3.14-slim

WORKDIR /app

# Ship the ephemeris, so that the first start needs no network. It is kept out
# of /app/data because a volume that already holds files would hide it there.
# The timescale data that Skyfield also needs is part of its Python package.
RUN mkdir -p /opt/ephemeris
ADD --chmod=644 \
    --checksum=sha256:a20a7139da04cbc462454634918e9a9ca69127044e2cc9d4f9c16e238d2deedc \
    https://ssd.jpl.nasa.gov/ftp/eph/planets/bsp/de421.bsp /opt/ephemeris/
ENV EPHEMERIS_DIR=/opt/ephemeris

# Install dependencies first so this layer is cached independently of source changes
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# The SQLite DB lands in /app/data; mount a named volume there to persist it.
RUN mkdir -p /app/data

# Copy the backend package
COPY *.py ./backend/
COPY data ./backend/data
COPY scripts ./backend/scripts

# Run as a non-root user; the SQLite DB is written under /app/data at runtime,
# so it needs to be writable by appuser.
RUN groupadd -r appuser && useradd -r -g appuser -d /app appuser \
    && chown -R appuser:appuser /app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health', timeout=3)" || exit 1

USER appuser

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
