# Deployment package

`deploy` is the delivery branch: it carries the container package, while `main`
carries the application code and settings. Do not edit application code here;
see [Branches](#branches) for how the two are kept in sync.

| File | Purpose |
|---|---|
| `Containerfile` | Image: Node 24 builds the SPA, Python 3.13 runs Django as UID 10001 on port 8000 |
| `build.sh` | `podman build` wrapper, run from the repository root |
| `entrypoint.sh` | Waits for PostgreSQL, applies migrations, starts Gunicorn |
| `wait_for_db.py` | psycopg poll used by the entrypoint |
| `ec2-demo.sh` | EC2 deployment: Quadlet, Caddy/TLS, linger, S3 backups, security-group hint |
| `backup.sh` | Daily verified PostgreSQL and media backup, local rotation, S3 upload |
| `debian-demo.sh` | Debian/Ubuntu rehearsal: network fallback, smoke tests |
| `alma-linux.sh` | AlmaLinux/Rocky/RHEL install: dnf, firewalld, smoke tests |
| `compose.public.yaml` | Server deployment: PostgreSQL + web + Caddy/TLS, named volumes |
| `compose.local.yaml` | Overlay for the public stack: loopback port, no TLS |
| `Caddyfile` | TLS termination, media from the shared volume, reverse proxy |
| `.env.example`, `.env.public.example` | Environment templates |
| `compose.yaml_backup` | Legacy pre-Caddy compose, superseded by `compose.public.yaml` |

## Branches

`main` carries the application. `deploy` adds the container package (`deploy/`,
`.containerignore`) and nothing else. A GitHub Action
(`.github/workflows/sync-branches.yml`) keeps them aligned:

- on a push to `main` or `deploy`, it merges `main` into `deploy`;
- it then regenerates `rebuild`, whose tree is `main` with `deploy/` and
  `.containerignore` taken from `deploy`.

Hosts follow `rebuild`: every directory except `deploy/` comes from `main`,
while `deploy/` keeps the container scripts. Refreshing a host is therefore:

```bash
git fetch origin rebuild
git reset --hard origin/rebuild
```

`rebuild` is generated: never commit to it, it is force-updated on every push.
The action pushes with `GITHUB_TOKEN`, which does not re-trigger workflows, so
there is no loop. It also runs on demand (`workflow_dispatch`).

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

## Deploy on EC2

`ec2-demo.sh` installs Podman and AWS CLI when missing, builds the image,
creates named volumes for PostgreSQL, media and Caddy, writes the Quadlet
units, enables `linger`, starts the stack with systemd, creates `admin`,
installs the daily backup timer, and prints the DNS record and security-group
rules to open. Caddy terminates HTTPS with Let's Encrypt for `DEMO_DOMAIN`
(default `revisetech.palneo.fr`).

Before running the script:

- point the `DEMO_DOMAIN` DNS `A` record at the instance's public IPv4;
- allow inbound TCP 80 and 443 in the security group (keep SSH 22 limited to
  your own IP);
- attach an EC2 instance profile allowed to write to
  `s3://$BACKUP_S3_BUCKET/$BACKUP_S3_PREFIX/` (see [Backups](#backups)).

The script persists `net.ipv4.ip_unprivileged_port_start = 80` in
`/etc/sysctl.d/99-revisetech.conf` so rootless Podman can publish 80 and 443
across reboots. Django's port 8000 is published only on `127.0.0.1` for local
health checks. Override `DEMO_DOMAIN`, `ACME_EMAIL`, `BACKUP_S3_BUCKET`,
`BACKUP_S3_PREFIX`, `BACKUP_KEEP`, `BACKUP_DIR`, `BACKUP_GPG_RECIPIENT`,
`DEMO_ADMIN_USER`, `DEMO_ADMIN_PASSWORD` or `DEMO_STATE_DIR` through the
environment.

systemd owns the containers, not the script. It writes:

- `~/.config/containers/systemd/revisetech-demo.pod` — the pod and its
  published ports;
- `~/.config/containers/systemd/revisetech-db.container` — PostgreSQL, with
  `Volume=revisetech-demo-pgdata:/var/lib/postgresql/data`;
- `~/.config/containers/systemd/revisetech-web.container` — Django, with
  `Volume=revisetech-demo-media:/app/backend/media`;
- `~/.config/containers/systemd/revisetech-caddy.container` — Caddy, with the
  TLS volumes and `revisetech-demo-media` mounted read-only at `/srv/media`.

So the management surface is `systemctl --user status revisetech-web`,
`journalctl --user -u revisetech-web`, `journalctl --user -u revisetech-caddy`
and `systemctl --user restart revisetech-web`; `linger` makes the stack come
back by itself after a reboot. Quadlet needs Podman 4.4 or later; this
deployment was validated on Ubuntu 24.04 with Podman 4.9.3. Podman 4.9 does
not accept `Pod=` in Quadlet container units, so the three containers share a
`revisetech.network` unit instead of a `.pod` unit.

The database, media and Caddy certificates survive a restart of the units and
a stop/start of the instance: the volumes live on the root EBS volume.
Terminating the instance, or removing the volumes, is what loses the data.
Take regular EBS snapshots as well. To start over:

```bash
systemctl --user stop revisetech-web revisetech-db revisetech-caddy
systemctl --user disable --now revisetech-backup.timer
podman volume rm revisetech-demo-pgdata revisetech-demo-media \
  revisetech-demo-caddy-data revisetech-demo-caddy-config
rm -rf ~/.local/state/revisetech-demo ~/.config/revisetech-demo ~/backups/revisetech
rm -f ~/.config/containers/systemd/revisetech-demo.pod \
      ~/.config/containers/systemd/revisetech.network \
      ~/.config/containers/systemd/revisetech-db.container \
      ~/.config/containers/systemd/revisetech-web.container \
      ~/.config/containers/systemd/revisetech-caddy.container \
      ~/.config/systemd/user/revisetech-backup.service \
      ~/.config/systemd/user/revisetech-backup.timer
```

Three secrets are drawn once and kept in `~/.local/state/revisetech-demo`
(mode 0600): `secret_key`, `db_password` and `admin_password` (24 hex
characters, printed once at the end). `POSTGRES_PASSWORD` only applies to the
first `initdb`, so a fresh password on every run would not match the role
already stored in the volume; the admin password is kept so that a second run
does not rotate the account. Set `DEMO_ADMIN_PASSWORD` to impose a memorable
password instead. The runtime environment lives in
`~/.config/revisetech-demo/*.env` and is read by the units.

```bash
# on your machine, from the rebuild branch
git fetch origin rebuild
git archive origin/rebuild | ssh ubuntu@<public-ip> \
  'mkdir -p ~/revisetech && tar -x -C ~/revisetech'

# on the instance
cd ~/revisetech && bash deploy/ec2-demo.sh
```

Use `ubuntu` on Ubuntu AMIs (`ec2-user` on Amazon Linux). A fresh install
creates the database schema and the `admin` account only; no course content
is loaded. The instance needs outbound HTTPS access for Let's Encrypt and S3.
A `t3.small` with a 16 GiB root volume is comfortable; `t3.micro` works if
2 GiB of swap is added manually, since the script only warns below 1800 MB. 
Keep `DEBUG` false: the image has no Vite dev server, so `DEBUG=1` 
would break the assets.

### Backups

`backup.sh` runs each night through the user timer `revisetech-backup.timer`
(enabled by the install; `linger` keeps user timers running without a
session). It runs `pg_dump`, verifies the custom archive with
`pg_restore --list`, archives the media volume, writes `SHA256SUMS`, and keeps
the last `BACKUP_KEEP` local copies in `~/backups/revisetech` (mode 600).
Before any upload, it builds a single `tar.gz` bundle of the dump, media and
checksums and encrypts it with GPG for `BACKUP_GPG_RECIPIENT`; only the
`.tar.gz.gpg` file is sent to
`s3://$BACKUP_S3_BUCKET/$BACKUP_S3_PREFIX/<timestamp>/`. The private key must
stay outside the server. Run a backup manually with `bash deploy/backup.sh`;
list the timer with `systemctl --user list-timers revisetech-backup.timer`.

The public key is imported once into the `ubuntu` keyring and its fingerprint
is stored in `~/.config/revisetech-demo/backup.env`:

```bash
gpg --import backup-public.asc
gpg --list-keys backup@revisetech.palneo.fr
# renseigner ensuite BACKUP_GPG_RECIPIENT dans backup.env ou via l'environnement
BACKUP_GPG_RECIPIENT=<empreinte> bash deploy/ec2-demo.sh
```

`backup.sh` refuses to upload if `BACKUP_GPG_RECIPIENT` is missing or if the
public key is not present. Keep `backup-private.asc` offline (password manager
or encrypted external storage), never on the EC2 instance.

On Ubuntu, `ec2-demo.sh` installs AWS CLI with `snap install aws-cli --classic`
and links it to `/usr/local/bin/aws`; systems without snap use the `dnf` or
`apt` package instead.

Create the S3 bucket in an European Union region (for example
`eu-west-3`, Paris), enable Block Public Access, and attach an instance
profile with a least-privilege policy, for example:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["s3:ListBucket"],
      "Resource": "arn:aws:s3:::palneo-revisetech-backups",
      "Condition": {"StringLike": {"s3:prefix": ["revisetech/*"]}}
    },
    {
      "Effect": "Allow",
      "Action": ["s3:GetObject", "s3:PutObject"],
      "Resource": "arn:aws:s3:::palneo-revisetech-backups/revisetech/*"
    }
  ]
}
```

Add a lifecycle rule on the bucket prefix to expire old backups if needed.
To restore, download the `.tar.gz.gpg` bundle, decrypt it with the private key
kept outside the server, verify `SHA256SUMS`, and load the dump into a fresh
database:

```bash
gpg --output revisetech-backup.tar.gz --decrypt revisetech-backup-<stamp>.tar.gz.gpg
tar -xzf revisetech-backup.tar.gz
sha256sum -c SHA256SUMS
podman exec -i revisetech-db pg_restore --clean --if-exists -U revisetech \
  -d revisetech < postgres.dump
```

Test a complete restore on a temporary database once per quarter before
relying on it.

To rehearse the whole install away from AWS, `debian-demo.sh` runs the same
sequence on a Debian/Ubuntu machine, as root, with no cloud metadata, on the
same volumes: it ends with a smoke test of `/healthz`, `/login/`, the static
CSS and a real login with the demo account. Use it before touching the EC2
instance. `debian-demo.sh` builds with the host network on purpose, and the
stack falls back to host networking when the machine cannot create network
namespaces (no `/dev/net/tun`, the `pasta failed` error common in VMs and
nested containers). Force a mode with `DEMO_NETWORK=host` or
`DEMO_NETWORK=bridge`; in host mode PostgreSQL also listens on 5432 of the
host, so keep that port closed.

For a real install on a RHEL clone, use `alma-linux.sh` below rather than this
rehearsal: same sequence, no network fallback, secrets kept in
`/var/lib/revisetech`.

## Install on AlmaLinux / Rocky / RHEL

`alma-linux.sh` is the install path for the `dnf` family, run as root:

```bash
sudo bash deploy/alma-linux.sh
```

It installs Podman when missing, opens `DEMO_PORT` in firewalld when firewalld
runs, builds the image, creates the volumes `revisetech-pgdata` and
`revisetech-media`, starts PostgreSQL and Django in a pod named `revisetech`,
creates the `admin` account, then checks `/healthz`, `/login/`,
`/static/css/main.css`, `/admin/login/` and a real login. It exits non-zero if
any of those checks fails.

Defaults: port 80 (so the URL has no port), `DJANGO_ALLOWED_HOSTS=*`, user
`admin`, state in `/var/lib/revisetech`. Override with `DEMO_PORT`,
`DEMO_HOSTS`, `DEMO_ADMIN_USER`, `DEMO_STATE_DIR`, `GUNICORN_WORKERS`.

Two secrets are generated once and kept in `/var/lib/revisetech` (mode 0600):

- `db_password`, because `POSTGRES_PASSWORD` only applies to the first
  `initdb` — a password drawn on every run would no longer match the role
  stored in the volume;
- `admin_password`, so a second run keeps the account password instead of
  rotating it silently.

Rerunning the script is safe: the pod is recreated, the volumes and the data
stay.

```bash
# restart the stack on the existing data
sudo bash deploy/alma-linux.sh

# wipe everything
podman pod rm -f revisetech
podman volume rm revisetech-pgdata revisetech-media
rm -rf /var/lib/revisetech
```

The script does not create a systemd unit: after a reboot the containers stay
down until it runs again. For a service that restarts by itself, generate the
units with `podman generate systemd --new --name revisetech`, or move to
`compose.public.yaml`, which also terminates TLS.

AlmaLinux ships SELinux in enforcing mode: named volumes are labelled by
Podman, so no `:z` is needed, unlike a bind mount.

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
