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
    <a href="https://github.com/bmoneill/venera/actions/workflows/eslint.yml">
    <img alt="ESLint status" src="https://github.com/bmoneill/venera/actions/workflows/eslint.yml/badge.svg?branch=main" />
    </a>
</div>

## Table of contents

- [Overview](#overview)
- [Features](#features)
- [Bugs](#bugs)
- [License](#license)

## Overview

Venera is a web application for tracking and planning stargazing and
astrophotography sessions. It uses real-time astronomical and weather data to
provide users with the best times and locations for observing celestial events.

Venera is written using a FastAPI backend and a React frontend. The backend is
responsible for fetching and processing astronomical and weather data, utilizing
[skyfield](https://rhodesmill.org/skyfield/) (with NASA JPL ephemerides) for
celestial object and event data, and [Open-Meteo](https://open-meteo.com/)
for weather data.

## Features

- [x] Search for celestial objects
- [x] Search for celestial events
- [x] Recommend best times and locations for observing celestial events / objects
- [x] Provide weather forecasts for observing locations
- [x] Provide a calendar of upcoming celestial events
- [ ] Provide a map of observing locations
- [ ] Utilize user location to recommend nearby observing locations

## Building / Deploying

Venera utilizes the following external data sources:

- [NASA JPL Ephemerides](https://ssd.jpl.nasa.gov/tools/ephemeris.html) for
  celestial object and event data (automatically fetched and used by skyfield).
- [GeoNames](https://www.geonames.org/) for location data. allCountries.zip and
  admin1CodesASCII.txt should be downloaded, unzipped, and imported into the
  database using the provided `import_geonames.py` script.

### Local development

```shell
docker compose up --build
```

### Production deployment

On every push to `main`, [`.github/workflows/deploy.yml`](.github/workflows/deploy.yml)
builds and pushes the backend and frontend images to GHCR
(`ghcr.io/bmoneill/venera/backend` and `ghcr.io/bmoneill/venera/frontend`),
then deploys them over SSH to a VPS. TLS for `venera.sh` is terminated by
an nginx + certbot setup running directly on the VPS host, which reverse
proxies to the deployed containers. See [`deploy/README.md`](deploy/README.md)
for the full production Compose configuration, the reference nginx config,
and a one-time VPS setup checklist.

## Bugs

If you find a bug, submit an issue, PR, or email me with a description and/or patch.

## License

Copyright (c) 2026 Ben O'Neill <ben@oneill.sh>. This work is released under
the terms of the MIT License. See [LICENSE](LICENSE) for the license terms.
