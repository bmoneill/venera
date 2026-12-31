# Production deployment

This directory holds the production deployment configuration for Venera:
`docker-compose.prod.yml`. This file is only used for the production VPS
deployment -- it's copied there automatically by the `deploy` GitHub
Actions workflow
([`.github/workflows/deploy.yml`](../.github/workflows/deploy.yml)) on
every push to `main`.

It is **not** used for local development. For local development, keep
using the root [`docker-compose.yml`](../docker-compose.yml) as described
in the main [README](../README.md):

```shell
docker compose up --build
```

TLS termination is **not** handled by the Docker Compose stack. It's
handled by nginx + certbot running directly on the VPS host (outside
Docker); see [`nginx-venera.conf`](nginx-venera.conf) for a reference host
nginx config, and the checklist below for the one-time setup.

The workflow first waits until the Bandit, ESLint, Pylint and Pytest workflows
have passed for the same commit. If one of them fails, nothing is built or
deployed. After re-running a failed check, re-run the failed jobs of the
deploy as well.

After restarting the stack, the workflow removes the backend and frontend
images of other commits from the VPS, so that they do not fill the disk. To go
back to an earlier commit, pull it again with `IMAGE_TAG=<commit SHA>`.

## Running manually

For reference (e.g. to debug or redeploy the production stack directly
from the VPS), you can run the same commands the deploy workflow runs:

```shell
IMAGE_TAG=latest docker compose -f docker-compose.prod.yml pull
docker compose -f docker-compose.prod.yml up -d
```

## Logs

[`PRIVACY.md`](../PRIVACY.md) promises that locations are not logged and that
access logs with IP addresses are kept for no more than 30 days. Only the
host's nginx logs client addresses. The containers log neither addresses nor
query strings; their logs are limited by size in `docker-compose.prod.yml`,
because Docker cannot delete them by age.

nginx quotes whole requests, including locations, in its error messages, so
both nginx configs only log errors of the level `emerg`. Look for the status
in the access log instead. The `frontend` container also logs the status it
got from the backend:

```shell
docker compose -f docker-compose.prod.yml logs frontend
```

To see full nginx errors while debugging, lower the level of `error_log` for a
short time and delete the log afterwards.

The 30 days for the host's logs are up to `logrotate`; see step 6 below.

## Importing the GeoNames gazetteer

By default the deployed backend only has the small bundled
`backend/data/municipalities.csv` seed (a handful of sample locations),
seeded automatically at startup. For production-scale municipality
search/autocomplete, the full GeoNames gazetteer needs to be imported
into the running deployment's database once (and again whenever you
want to refresh it), via `backend/scripts/import_geonames.py`. This is
_not_ run automatically -- `allCountries.txt` is 1.5+ GB, far too large
to bundle into the image or import on every startup.

The application database (a SQLite file at `/app/data/venera.db`) lives
in the `ephemeris_data` named volume, which already persists across
redeploys, so this only needs to be done once per environment, and again
to refresh the data:

1. On the VPS, download and unzip the GeoNames dump into the deploy
   directory:
   ```shell
   cd /opt/venera
   curl -fO https://download.geonames.org/export/dump/allCountries.zip
   curl -fO https://download.geonames.org/export/dump/admin1CodesASCII.txt
   unzip allCountries.zip
   ```
2. From the same directory, run the import inside a throwaway container
   using the latest backend image and the same volume as the deployed
   stack, mounting the downloaded files read-only:
   ```shell
   docker compose -f docker-compose.prod.yml pull backend
   docker compose -f docker-compose.prod.yml run --rm \
     -v "$PWD":/import:ro \
     backend \
     python -m backend.scripts.import_geonames \
       --all-countries /import/allCountries.txt \
       --admin1-codes /import/admin1CodesASCII.txt \
       --replace
   ```
   `--replace` is needed even for the first import, because the sample
   locations are already in the table. Without it, the script does nothing
   if the table has any rows.
3. Delete the downloaded dump files once the import finishes -- they're
   only needed for the import, not by the running application:
   ```shell
   rm allCountries.zip allCountries.txt admin1CodesASCII.txt
   ```

To fill the local development stack instead, download the files into the
repository root and run the import from there:

```shell
docker compose build backend
docker compose run --rm \
  -v "$PWD":/import:ro \
  backend \
  python -m backend.scripts.import_geonames \
    --all-countries /import/allCountries.txt \
    --admin1-codes /import/admin1CodesASCII.txt \
    --replace
```

The application can keep running during the import. It uses the old
locations until the import finishes, and interrupting the import leaves
them unchanged. Allow about 6 GB of free disk space: over 2 GB for the
downloads, and the rest for building the new table next to the old one.

The import switches the database to SQLite's WAL mode. If you copy the
database while the application is running, copy `venera.db-wal` along with
`venera.db`.

## One-time VPS setup checklist

Before the `deploy` workflow can be used, the target VPS needs to be
prepared once:

1. **Install Docker.** Install Docker Engine and the Compose plugin
   (`docker compose version` should work).
2. **Create a deploy user.** Create a dedicated non-root user for
   deployments and add it to the `docker` group
   (`sudo usermod -aG docker <user>`) so it can run `docker`/
   `docker compose` without `sudo`.
3. **Create the deploy directory.** Create `/opt/venera` and make sure the
   deploy user owns it:
   ```shell
   sudo mkdir -p /opt/venera
   sudo chown <user>:<user> /opt/venera
   ```
   This is where `docker-compose.prod.yml` is copied by CI.
4. **Point DNS at the VPS.** Create `A` (and `AAAA`, if using IPv6) records
   for `venera.sh` and `www.venera.sh` pointing at the VPS's public IP.
   These must resolve correctly before certbot can issue/renew a
   certificate for the domain.
5. **Set up nginx + certbot on the host** (outside Docker), if not already
   done:
   - Install `nginx` and `certbot` (plus `python3-certbot-nginx` if you
     want certbot to manage the nginx config directly).
   - Obtain/confirm certificates for `venera.sh` and `www.venera.sh`
     (e.g. `sudo certbot --nginx -d venera.sh -d www.venera.sh`, or via
     the webroot method if you prefer to manage the nginx config
     yourself).
   - Install [`nginx-venera.conf`](nginx-venera.conf) as
     `/etc/nginx/sites-available/venera.sh`, symlink it into
     `/etc/nginx/sites-enabled/`, and reload nginx
     (`sudo nginx -t && sudo systemctl reload nginx`). Adjust the
     `ssl_certificate`/`ssl_certificate_key` paths if your certbot setup
     differs from the defaults.
   - Confirm certbot's renewal timer/cron job is active
     (`sudo systemctl list-timers | grep certbot` on most distros) and
     that it reloads nginx after renewing (certbot's nginx plugin does
     this automatically; if you use a different method, add a
     `--deploy-hook "systemctl reload nginx"` to your renewal config).
6. **Limit how long nginx logs are kept.** Debian and Ubuntu install
   `/etc/logrotate.d/nginx` together with nginx. Make sure that its entry for
   `/var/log/nginx/*.log` contains these lines:
   ```
   daily
   rotate 14
   ifempty
   ```
   This keeps logs for about 15 days. Replace `notifempty` if it is there:
   with it, old logs stay as long as there are no new requests. Change the
   existing file instead of adding another one, because `logrotate` rejects a
   log that is listed twice. Then check the result, and that the timer is
   active:
   ```shell
   sudo logrotate --debug /etc/logrotate.d/nginx
   systemctl list-timers logrotate.timer
   ```
7. **Lock down the firewall.** Using `ufw` (or equivalent), allow only:
   - SSH (22 by default -- ideally key-only auth; consider moving it to a
     non-default port and/or installing `fail2ban`)
   - HTTP (80) and HTTPS (443), for nginx/certbot

   Deny all other inbound traffic. In particular, the `frontend` container
   is published only on `127.0.0.1:3000` (loopback), and `backend` is not
   published at all -- neither should ever need a firewall rule, and
   neither is reachable from outside the host. nginx is the only intended
   ingress point (see the network/port layout in `docker-compose.prod.yml`).

8. **Generate a dedicated deploy SSH keypair.** Generate an SSH keypair
   specifically for GitHub Actions deploys (do not reuse a personal key):
   ```shell
   ssh-keygen -t ed25519 -f venera_deploy_key -C "github-actions-deploy"
   ```
   Append the public key to the deploy user's `~/.ssh/authorized_keys` on
   the VPS. Store the private key as the `DEPLOY_SSH_KEY` GitHub Actions
   secret, along with `DEPLOY_HOST`, `DEPLOY_USER`, and `DEPLOY_PORT`.
9. **Pin the VPS host key.** Without this, the deploy workflow connects to
   whatever server answers at `DEPLOY_HOST` without checking its identity.
   Print the host key's fingerprint on the VPS:
   ```shell
   ssh-keygen -lf /etc/ssh/ssh_host_ecdsa_key.pub | cut -d ' ' -f2
   ```
   Store the output (`SHA256:...`) as the `DEPLOY_HOST_FINGERPRINT` GitHub
   Actions secret. Use the ECDSA key if the VPS has one, because the deploy
   actions choose it over Ed25519. If the host key ever changes, deploys fail
   until the secret is updated.
10. **Keep the GHCR packages public.** The VPS pulls the images without
    logging in, so no registry credentials are stored on it. If the packages
    are ever made private, the VPS will need its own `docker login ghcr.io`
    with a token scoped to only `read:packages`.
