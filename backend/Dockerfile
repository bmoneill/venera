FROM python:3.12-slim

WORKDIR /app

# Install dependencies first so this layer is cached independently of source changes
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Ephemeris files land here; mount a named volume at /app/data to persist them
RUN mkdir -p /app/data

# Copy the backend package
COPY __init__.py astronomy.py calendar.py calendar_events.py compass.py \
     countries.py database.py geodata.py geonames_import.py location.py \
     magnitudes.py main.py models.py moons.py municipalities.py search.py \
     viewrec.py visibility.py weather.py openmeteo.py ./backend/
COPY data ./backend/data
COPY scripts ./backend/scripts

# Run as a non-root user; the SQLite DB and Skyfield ephemeris files are
# written under /app/data at runtime, so it needs to be writable by appuser.
RUN groupadd -r appuser && useradd -r -g appuser -d /app appuser \
    && chown -R appuser:appuser /app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health', timeout=3)" || exit 1

USER appuser

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
