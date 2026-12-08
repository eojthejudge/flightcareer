# Private Linux deployment and recovery

This is a development deployment, not a production or internet-facing configuration.
Registration is open, the API has no login rate limiting, and telemetry is not
tamper-proof. Restrict access to trusted users and hosts. HTTPS alone does not
address these limitations.

## Install and start

On the Linux host, install Docker Engine and the Compose plugin, and obtain a
checkout of this repository. From its root:

```sh
cp .env.example .env
chmod 600 .env
# Generate a signing key with: python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
# Edit .env: set POSTGRES_PASSWORD and AUTH_SECRET_KEY to unique, secret values.
docker compose up --build --wait
docker compose ps
curl --fail http://127.0.0.1:8000/health
curl --fail http://127.0.0.1:3000/api/health
```

`AUTH_SECRET_KEY` must contain at least 32 bytes. Keep `.env` out of source
control and restrict access to the host, Docker daemon, backups, and logs.
Docker daemon access grants control of the host. Compose binds the web and API
ports only to loopback; the telemetry client runs separately on the Windows
simulator PC. A remote telemetry client requires an HTTPS API URL.

The database volume is persistent. Changing `POSTGRES_DB`, `POSTGRES_USER`, or
`POSTGRES_PASSWORD` in `.env` after the volume is initialized does not update
the database itself. Changing `AUTH_SECRET_KEY` invalidates existing tokens.
Keep a secure, separate copy of the configuration and its secrets; the database
backup below does not include them.

## HTTPS through a private SSH tunnel

The following is an example, not a hardened public deployment. It exposes
HTTPS only on the Linux host's loopback interface. Install nginx separately,
replace `flightcareer.example.test` with a name covered by a certificate trusted
on the Windows PC, and replace the certificate paths. Configure nginx to include
this server block, then check with `sudo nginx -t` and reload nginx.

```nginx
server {
    listen 127.0.0.1:8443 ssl;
    listen 127.0.0.1:8444 ssl;
    server_name flightcareer.example.test;

    ssl_certificate /etc/ssl/flightcareer/fullchain.pem;
    ssl_certificate_key /etc/ssl/flightcareer/privkey.pem;

    location / {
        # Port 8443 serves the dashboard; 8444 serves the telemetry API.
        proxy_pass http://127.0.0.1:$flightcareer_upstream_port;
        proxy_set_header Host $http_host;
        proxy_set_header X-Forwarded-Host $http_host;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Forwarded-For $remote_addr;
    }
}
```

The variable used by `proxy_pass` must be defined in nginx's `http` context,
outside the server block:

```nginx
map $server_port $flightcareer_upstream_port {
    8443 3000;
    8444 8000;
}
```

From the Windows PC, establish a tunnel to the host using an authorized SSH
account:

```powershell
ssh -N -L 8443:127.0.0.1:8443 -L 8444:127.0.0.1:8444 user@linux-host
```

While the tunnel is running, the certificate hostname must resolve to
`127.0.0.1` on the Windows PC. Open `https://flightcareer.example.test:8443`
for the dashboard and use `https://flightcareer.example.test:8444/` as the
telemetry client API URL. Use a certificate trusted by Windows; do not disable
TLS verification. The proxy overwrites forwarded headers so the web app receives
the correct HTTPS scheme when setting its session cookie. Do not publish these
proxy ports or the Compose ports to the internet.

## Back up

Run from the repository root on the Linux host. `pg_dump` makes a consistent
database snapshot while the application is running. The backup includes career
data and credentials (password hashes), so encrypt it and store it somewhere
access-controlled, preferably off-host. Back up `.env` separately. The example
uses a private directory outside the checkout and creates a unique backup file.

```sh
umask 077
backup_dir="$HOME/flightcareer-backups"
mkdir -p "$backup_dir"
chmod 700 "$backup_dir"
backup=$(mktemp "$backup_dir/flightcareer-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXX.dump")
if docker compose exec -T db sh -c 'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$backup"; then
    echo "Backup written to $backup"
else
    echo "Backup failed; do not use $backup" >&2
fi
```

Record the application revision, PostgreSQL version, configuration, and backup
time alongside the backup. Periodically test restoration; a successful dump
alone does not prove a backup is usable.

## Restore to a separate project

Restore into a **new, empty** database volume, never over the running database.
Use a checkout at the backed-up revision with the corresponding `.env` and
PostgreSQL major version. The project name below must be unused: check
`docker compose ls -a` and
`docker volume ls --filter label=com.docker.compose.project=flightcareer-restore`
first. Choose another name if either shows existing resources.

```sh
restore_project=flightcareer-restore
backup=/secure/path/to/flightcareer-backup.dump
docker compose -p "$restore_project" up -d --wait db
docker compose -p "$restore_project" exec -T db sh -c \
  'exec pg_restore --exit-on-error --single-transaction --no-owner --no-acl -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < "$backup"
```

If restore fails, stop: do not run the application against the partial result.
Investigate the error and retry against a new empty volume. The original project
and its volume remain untouched. After a successful restore, verify the migration
state and apply any migrations included in the checkout:

```sh
docker compose -p "$restore_project" run --rm --no-deps migrate
```

To inspect the restored application, first stop the original project's web,
API, and mission generator, since both projects bind the same host ports:

```sh
docker compose stop web api mission-generator
docker compose -p "$restore_project" up --build --wait
docker compose -p "$restore_project" ps
curl --fail http://127.0.0.1:8000/health
curl --fail http://127.0.0.1:3000/api/health
```

Sign in and check representative aircraft, assignments, flight records, and
balances. The restored mission generator starts automatically and can create
offers. If the restored project becomes the active deployment, consistently
use `docker compose -p "$restore_project"` for subsequent operations and retain
the old volume until recovery is confirmed. To return to the original instead,
stop the restored web, API, and mission generator before starting the original
services. Do not use `docker compose down -v` unless you intend to delete that
project's database volume.

## Updates

Before updating, take and verify a backup and record the current revision. Pull
the intended revision, then run `docker compose up --build --wait`; the migration
service runs before the API and worker. Review `docker compose ps` and
`docker compose logs migrate` and check both health endpoints. Some migrations
cannot be downgraded after data is written; recover using a tested backup and
matching application revision rather than assuming a rollback is safe.
