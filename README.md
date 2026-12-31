<div align="center">
    <h3><b>Venera</b></h3>
    <a href="https://github.com/bmoneill/venera/actions/workflows/bandit.yml">
        <img alt="Bandit Status" src="https://github.com/bmoneill/venera/actions/workflows/bandit.yml/badge.svg?branch=main" />
    </a>
    <a href="https://github.com/bmoneill/venera/actions/workflows/pylint.yml">
    <img alt="Pylint status" src="https://github.com/bmoneill/venera/actions/workflows/pylint.yml/badge.svg?branch=main" />
    </a>
    <a href="https://github.com/bmoneill/venera/actions/workflows/pytest.yml">
    <img alt="Pytest Status" src="https://github.com/bmoneill/venera/actions/workflows/pytest.yml/badge.svg?branch=main" />
    </a>
    <a href="https://github.com/bmoneill/venera/actions/workflows/eslint.yml">
    <img alt="ESLint status" src="https://github.com/bmoneill/venera/actions/workflows/eslint.yml/badge.svg?branch=main" />
    </a>
    <a href="https://coveralls.io/github/bmoneill/venera?branch=main">
    <img alt="Coverage Status" src="https://coveralls.io/repos/github/bmoneill/venera/badge.svg?branch=main" />
    </a>
</div>

## Table of contents

- [Overview](#overview)
- [Features](#features)
- [Comparison with Stellarium Web](#comparison-with-stellarium-web)
- [Roadmap](#roadmap)
- [Building / Deploying](#building--deploying)
- [Development](#development)
- [Bugs](#bugs)
- [License](#license)

## Overview

Venera is a web application for tracking and planning stargazing and
astrophotography sessions. It uses real-time astronomical and weather data to
show when celestial objects can be seen from a chosen location. A live version
runs at [venera.sh](https://venera.sh).

Venera is written using a FastAPI backend and a React frontend. The backend is
responsible for fetching and processing astronomical and weather data, utilizing
[skyfield](https://rhodesmill.org/skyfield/) (with NASA JPL ephemerides) for
celestial object and event data, and [Open-Meteo](https://open-meteo.com/)
for weather data.

## Features

- Search for the Sun, Moon, planets, bright stars, and the major moons of
  Jupiter and Saturn, and see where each one is in the sky from a chosen
  location
- Find out when an object will next be in clear view, taking darkness and the
  cloud forecast into account
- Show the current position and phase of the Moon
- Use the device's location as the observing location
- Show the current weather at an observing location
- Provide a calendar of upcoming Moon phases and the best times to view the
  planets

## Comparison with Stellarium Web

[Stellarium Web](https://stellarium-web.org) is a planetarium for exploring
the sky. Venera focuses on working out when to go out and observe. This
comparison was checked in December 2026.

| Feature | Venera | Stellarium Web |
|---|:---:|:---:|
| Interactive sky map | ❌ | ✅ |
| Search for planets, stars and major moons | ✅ | ✅ |
| Search for deep-sky objects | ❌ | ✅ |
| Search for artificial satellites, such as the ISS | ❌ | ✅ |
| Position of an object as seen from your location | ✅ | ✅ |
| Rise and set times | ❌ | ✅ |
| View the sky at any date and time | ❌ | ✅ |
| Use the device's location or search for a place | ✅ | ✅ |
| Calendar with Moon phases | ✅ | ✅ |
| Conjunctions and meteor showers in the calendar | ❌ | ✅ |
| Best time to view each planet over the next 7 to 90 days | ✅ | ❌ |
| Next clear view of an object, allowing for darkness and cloud | ✅ | ❌ |
| Says whether you need binoculars or a telescope | ✅ | ❌ |
| Current weather and cloud cover | ✅ | ❌ |

## Roadmap

- Search for celestial events
- Recommend observing locations
- Show weather forecasts for observing locations
- Provide a map of observing locations

## Building / Deploying

Venera utilizes the following external data sources:

- [NASA JPL Ephemerides](https://ssd.jpl.nasa.gov/tools/ephemeris.html) for
  celestial object and event data (automatically fetched and used by skyfield).
- [GeoNames](https://www.geonames.org/) for location data. Only a small sample
  of places is included. To get the rest, see
  [Importing GeoNames data](#importing-geonames-data).

### Production deployment

On every push to `main`, [`.github/workflows/deploy.yml`](.github/workflows/deploy.yml)
builds and pushes the backend and frontend images to GHCR
(`ghcr.io/bmoneill/venera/backend` and `ghcr.io/bmoneill/venera/frontend`),
then deploys them over SSH to a VPS. TLS for `venera.sh` is terminated by
an nginx + certbot setup running directly on the VPS host, which reverse
proxies to the deployed containers. See [`deploy/README.md`](deploy/README.md)
for the full production Compose configuration, the reference nginx config,
and a one-time VPS setup checklist.

## Development

### Running with Docker

```shell
docker compose up --build
```

The web app is then at <http://localhost:3000> and the API at
<http://localhost:8000>. The database is kept in the `ephemeris_data` volume.

### Running without Docker

You need Python 3.14 and Node.js 22.13 or later. Run all commands from the
repository root unless noted otherwise.

Install the backend, with the test and lint tools:

```shell
python3.14 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements-dev.txt
```

Start the backend:

```shell
uvicorn backend.main:app --reload
```

The first start downloads the ephemeris (about 17 MB) into `data/`, which Git
ignores. The API listens on <http://localhost:8000>.

In a second terminal, start the frontend:

```shell
cd frontend
npm ci
npm run dev
```

The web app is then at <http://localhost:5173>. The development server sends
requests for `/api` to the backend on port 8000.

### Importing GeoNames data

On first start, the backend fills the database with a small sample of places.
The import script skips a database that already has places in it, so pass
`--replace` to swap the sample for the GeoNames data. Stop the backend first:

```shell
curl -o data/allCountries.zip https://download.geonames.org/export/dump/allCountries.zip
curl -o data/admin1CodesASCII.txt https://download.geonames.org/export/dump/admin1CodesASCII.txt
unzip data/allCountries.zip -d data
python -m backend.scripts.import_geonames \
  --all-countries data/allCountries.txt \
  --admin1-codes data/admin1CodesASCII.txt \
  --replace
```

The download is about 400 MB and unzips to about 1.8 GB. The dump files can be
deleted afterwards. To import into a deployed database, follow
[the steps in `deploy/README.md`](deploy/README.md#importing-the-geonames-gazetteer).

### Configuration

The backend reads these environment variables:

| Variable | Purpose | Default |
|---|---|---|
| `DATABASE_URL` | SQLAlchemy URL of the SQLite database | `data/venera.db` in the repository root |
| `EPHEMERIS_DIR` | Directory for the ephemeris, downloaded if missing | `data` in the repository root |
| `ALLOWED_ORIGINS` | Comma-separated origins allowed by CORS | `http://localhost:3000,http://localhost:5173` |

In the Docker image, the database is in `/app/data` and the ephemeris is included
in `/opt/ephemeris`. If you set `DATABASE_URL`, set it for a single command
instead of exporting it. Otherwise the tests would use your development database.

### API documentation

While the backend is running, interactive API documentation is at
<http://localhost:8000/docs>.

### Tests and linting

With the virtual environment active, test and lint the backend:

```shell
python -m pytest backend/tests
pylint --fail-on=E,F,W --fail-under=9.5 --ignore-patterns=".*test.*" backend
```

Lint, test and build the frontend:

```shell
cd frontend
npm run lint
npm test
npm run build
```

## Bugs

If you find a bug, submit an issue, PR, or email me with a description and/or patch.

## License

Copyright (c) 2026 Ben O'Neill <ben@oneill.sh>. This work is released under
the terms of the MIT License. See [LICENSE](LICENSE) for the license terms.
