# Configuration and location data

- [Environment variables](#environment-variables)
- [Importing GeoNames data](#importing-geonames-data)

## Environment variables

The backend reads these variables when it starts, so restart it after changing
one. It does not read `.env` files. The frontend has no settings of its own.

| Variable | Purpose | Default |
|---|---|---|
| `DATABASE_URL` | SQLAlchemy URL of the SQLite database | `data/venera.db` in the repository root |
| `EPHEMERIS_DIR` | Directory for the ephemeris, downloaded if missing | `data` in the repository root |
| `ALLOWED_ORIGINS` | Comma-separated origins allowed by CORS | `http://localhost:3000,http://localhost:5173` |

### `DATABASE_URL`

The database holds the places that location search looks through. An absolute
SQLite path has four slashes:

```shell
DATABASE_URL=sqlite:////absolute/path/venera.db uvicorn backend.main:app --reload
```

The default `data` directory is created if it is missing. A directory that you
name in `DATABASE_URL` is not, so create it first.

Set the variable for a single command, as above, instead of exporting it.
Otherwise the tests would use your development database.

### `EPHEMERIS_DIR`

The backend uses the NASA JPL ephemeris DE421 (about 17 MB). If it is not in
this directory, it is downloaded on start. If that fails, the backend still
starts and tries again every minute. Until it succeeds, the endpoints that need
the ephemeris answer with status 503, and so does `/api/health`.

### `ALLOWED_ORIGINS`

Only needed when a page on another origin calls the API directly. The frontend
development server and the frontend container forward `/api` to the backend, so
the browser sees a single origin.

```shell
ALLOWED_ORIGINS=https://example.com,https://www.example.com
```

### Docker

In the Docker image, the database is in `/app/data` and the ephemeris is included
in `/opt/ephemeris`, which `EPHEMERIS_DIR` points to. To change a variable, add
it under `environment` for the `backend` service in the Compose file. Variables
set in your shell are not passed into the container.

The production Compose file sets `ALLOWED_ORIGINS` to the `venera.sh` domains.
It also reads `IMAGE_TAG`, which selects the image version to run (`latest` by
default).

## Importing GeoNames data

On first start, the backend fills an empty database with a small sample of
places from `backend/data/municipalities.csv`. To search places worldwide,
import the [GeoNames](https://www.geonames.org/) gazetteer. Its data is licensed
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

The download is about 400 MB and unzips to about 1.8 GB. Allow about 6 GB of
free disk space for the whole import.

### Download

From the repository root:

```shell
mkdir -p data
curl -fo data/allCountries.zip https://download.geonames.org/export/dump/allCountries.zip
curl -fo data/admin1CodesASCII.txt https://download.geonames.org/export/dump/admin1CodesASCII.txt
unzip data/allCountries.zip -d data
```

### Import without Docker

With the virtual environment active:

```shell
python -m backend.scripts.import_geonames \
  --all-countries data/allCountries.txt \
  --admin1-codes data/admin1CodesASCII.txt \
  --replace
```

The import goes into the database named by `DATABASE_URL`.

### Import with Docker Compose

```shell
docker compose build backend
docker compose run --rm \
  -v "$PWD/data":/import:ro \
  backend \
  python -m backend.scripts.import_geonames \
    --all-countries /import/allCountries.txt \
    --admin1-codes /import/admin1CodesASCII.txt \
    --replace
```

### Import into a deployed database

Follow
[the steps in `deploy/README.md`](../deploy/README.md#importing-the-geonames-gazetteer).

### Options

| Option | Purpose |
|---|---|
| `--all-countries` | Path to `allCountries.txt` (required) |
| `--admin1-codes` | Path to `admin1CodesASCII.txt` (required) |
| `--replace` | Replace the places already in the database. Without it, a database that has places, including the sample, is left as it is. |
| `--batch-size` | Rows per `INSERT` statement (default 20000) |

### What to expect

- Only populated places are imported. Sections of places, minor localities, and
  abandoned, historical or destroyed places are left out.
- The application can keep running. It uses the old places until the import
  finishes, and interrupting the import leaves them unchanged.
- The import switches the database to SQLite's WAL mode. If you copy the
  database while the application is running, copy `venera.db-wal` along with
  `venera.db`.
- The downloaded files can be deleted afterwards. To refresh the data, download
  them again and repeat the import.
