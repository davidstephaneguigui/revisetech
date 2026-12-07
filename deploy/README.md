# Deployment package

`deploy` is the delivery branch: it carries the container package, while `main`
carries the application code and settings. Merge `main` into `deploy` before
each build; do not edit application code here.

## Build

From the repository root:

```bash
./deploy/build.sh
```

or:

```bash
podman build --format docker \
  --build-arg GIT_SHA="$(git rev-parse --short HEAD)" \
  -f deploy/Containerfile \
  -t localhost/revisetech:local .
```

The build has two stages: Node 24 builds the SPA, Python 3.13 installs the
runtime requirements and collects static files. The final image runs as UID
10001 and exposes port 8000.

## Demo on EC2 (POC)

`ec2-demo.sh` installs Podman, builds the image, starts PostgreSQL and Django in
a single pod with **in-memory data only**, creates `admin` /
`revisetechdemo2026`, and prints the security-group rule to open. No Caddy, no
TLS, no volume: restarting the instance or rerunning the script starts from
scratch.

```bash
# on your machine
scp -r revisetech ec2-user@<public-ip>:~/

# on the instance
cd ~/revisetech && bash deploy/ec2-demo.sh
```

Then allow TCP 8000 from `0.0.0.0/0` in the instance's security group and open
`http://<public-ip>:8000`. Amazon Linux 2023, t3.small and a 16 GiB root volume
are comfortable; the script warns below that. Keep `DEBUG` false: the image has
no Vite dev server, so `DEBUG=1` would break the assets.

The demo password and session cookie travel in clear text over HTTP, and the
admin carries every role. Close the port when the demo ends.

To rehearse the whole install away from AWS, `debian-demo.sh` runs the same
sequence on a Debian/Ubuntu machine, as root, with no cloud metadata: it ends
with a smoke test of `/healthz`, `/login/`, the static CSS and a real login
with the demo account. Use it before touching the EC2 instance.

The build uses the host network on purpose, and the stack falls back to host
networking when the machine cannot create network namespaces (no
`/dev/net/tun`, the `pasta failed` error common in VMs and nested containers).
Force a mode with `DEMO_NETWORK=host` or `DEMO_NETWORK=bridge`; in host mode
PostgreSQL also listens on 5432 of the host, so keep that port closed.

## Run with PostgreSQL

```bash
cd deploy
cp .env.example .env
# Replace SECRET_KEY and DB_PASSWORD in .env.
podman compose up --build -d
# or: podman-compose up --build -d
```

Open `http://localhost:8000`. Stop with `podman compose down`; add `-v` to
delete the database and media volumes.

If no compose provider is installed, run the two containers directly:

```bash
set -a; . ./.env; set +a
podman network exists revisetech || podman network create revisetech
podman volume exists revisetech_pgdata || podman volume create revisetech_pgdata
podman volume exists revisetech_media || podman volume create revisetech_media
podman run -d --name revisetech-db --network revisetech \
  -e POSTGRES_DB="$DB_NAME" -e POSTGRES_USER="$DB_USER" \
  -e POSTGRES_PASSWORD="$DB_PASSWORD" \
  -v revisetech_pgdata:/var/lib/postgresql/data \
  docker.io/library/postgres:17-alpine
podman run -d --name revisetech-web --network revisetech \
  --env-file .env -e DB_HOST=revisetech-db -p 8000:8000 \
  -v revisetech_media:/app/backend/media:U \
  localhost/revisetech:local
```

## External PostgreSQL

```bash
podman volume create revisetech_media
podman run -d --name revisetech \
  --env-file deploy/.env \
  -e DB_HOST=db.example.org \
  -p 8000:8000 \
  -v revisetech_media:/app/backend/media:U \
  localhost/revisetech:local
```

The database must already exist. If the media volume is not writable by UID
10001, add `:U` to the volume mount.

## Migrations

The entrypoint waits for PostgreSQL, applies `migrate --noinput`, then starts
Gunicorn. For a separate step:

```bash
podman run --rm --env-file deploy/.env -e RUN_MIGRATIONS=0 \
  localhost/revisetech:local python manage.py migrate --noinput
```

Set `RUN_MIGRATIONS=0` on every replica when several run at once.

## Static files, media, health

Static files are collected into the image and served by WhiteNoise. Media lives
in `/app/backend/media`. `SERVE_MEDIA=1` lets Django serve `/media/` for a
standalone container; behind a proxy, set `0` and serve the volume from the
proxy.

`GET /healthz` returns `200 {"status":"ok"}` when Django can execute `SELECT 1`,
and `503` otherwise.

## Push

```bash
revision="$(git rev-parse --short HEAD)"
podman tag localhost/revisetech:local registry.example.org/revisetech:${revision}
podman push registry.example.org/revisetech:${revision}
```

## Production checklist

- `SECRET_KEY` is long, random, and not the example value.
- `DB_PASSWORD` is strong; PostgreSQL is backed up.
- `DJANGO_ALLOWED_HOSTS` names the public host.
- `DJANGO_CSRF_TRUSTED_ORIGINS` names the public HTTPS origin.
- TLS terminates at the proxy; set `DJANGO_BEHIND_PROXY=1` and
  `DJANGO_SECURE_COOKIES=1`.
- `SERVE_MEDIA=0`; the proxy serves the media volume.
- `RUN_MIGRATIONS=0` if several containers start at once.
- If Gunicorn is behind a proxy container, set `FORWARDED_ALLOW_IPS` to the
  proxy address, or `*` on a trusted network.
- The media volume and PostgreSQL are included in backups.
