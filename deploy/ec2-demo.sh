#!/usr/bin/env bash
#
# Déploiement Revisetech sur une instance EC2, en une commande.
#
#   cd revisetech && bash deploy/ec2-demo.sh
#
# Ce que fait le script, sans aucune question :
#   1. vérifie la machine (OS, disque, RAM, ports 80/443 en rootless) ;
#   2. installe Podman si besoin et vérifie que Quadlet est disponible ;
#   3. construit l'image de l'application ;
#   4. crée les volumes nommés (base PostgreSQL, médias, Caddy) et écrit les
#      unités Quadlet : ce n'est plus le script qui lance les conteneurs, c'est
#      systemd ;
#   5. active linger puis démarre la pile, qui redémarre donc seule au boot ;
#   6. crée le compte d'administration ;
#   7. configure la sauvegarde quotidienne locale et S3 ;
#   8. affiche l'URL HTTPS, le mot de passe et la règle de sécurité à ouvrir.
#
# Caddy termine TLS avec Let's Encrypt pour DEMO_DOMAIN. Ne pas mettre
# DEBUG=1 : les assets passeraient par le serveur Vite, absent de l'image.

set -Eeuo pipefail

# --- Réglages (surchargables par variable d'environnement) -------------------

DEMO_DOMAIN="${DEMO_DOMAIN:-revisetech.palneo.fr}"
ACME_EMAIL="${ACME_EMAIL:-david.stephane.guigui@gmail.com}"
BACKUP_S3_BUCKET="${BACKUP_S3_BUCKET:-palneo-revisetech-backups}"
BACKUP_S3_PREFIX="${BACKUP_S3_PREFIX:-revisetech}"
BACKUP_DIR="${BACKUP_DIR:-$HOME/backups/revisetech}"
BACKUP_KEEP="${BACKUP_KEEP:-7}"
BACKUP_GPG_RECIPIENT="${BACKUP_GPG_RECIPIENT:-}"
DEMO_ADMIN_USER="${DEMO_ADMIN_USER:-admin}"

POD=revisetech-demo
NETWORK=revisetech.network
WEB=revisetech-web
DB=revisetech-db
CADDY=revisetech-caddy
IMAGE=localhost/revisetech:demo
DB_NAME=revisetech
DB_USER=revisetech
PGVOL=revisetech-demo-pgdata
MEDIAVOL=revisetech-demo-media
CADDY_DATA_VOL=revisetech-demo-caddy-data
CADDY_CONFIG_VOL=revisetech-demo-caddy-config
STATE_DIR="${DEMO_STATE_DIR:-$HOME/.local/state/revisetech-demo}"
# Quadlet lit les unités ici ; les secrets d'exécution vivent à côté.
QUADLET_DIR="$HOME/.config/containers/systemd"
ENV_DIR="$HOME/.config/revisetech-demo"

TOTAL=8
STEP=0

# --- Sortie ------------------------------------------------------------------

if [ -t 1 ]; then
    B=$'\033[1m'; G=$'\033[32m'; Y=$'\033[33m'; R=$'\033[31m'
    D=$'\033[2m'; N=$'\033[0m'
else
    B=''; G=''; Y=''; R=''; D=''; N=''
fi

step() { STEP=$((STEP + 1)); printf '\n%s[%d/%d]%s %s\n' "$B" "$STEP" "$TOTAL" "$N" "$1"; }
ok()   { printf '    %s✔%s %s\n' "$G" "$N" "$1"; }
info() { printf '    %s·%s %s\n' "$D" "$N" "$1"; }
warn() { printf '    %s!%s %s\n' "$Y" "$N" "$1"; }
die()  { printf '\n%s✘ %s%s\n' "$R" "$1" "$N" >&2; exit 1; }

on_error() {
    local code=$?
    printf '\n%s✘ Arrêt à l’étape %d/%d (code %s).%s\n' "$R" "$STEP" "$TOTAL" "$code" "$N" >&2
    if systemctl --user is-failed --quiet "$WEB.service" 2>/dev/null; then
        printf '%sjournalctl --user -u %s -n 30 :%s\n' "$D" "$WEB" "$N" >&2
        journalctl --user -u "$WEB" -n 30 --no-pager 2>/dev/null | sed 's/^/    /' >&2 || true
    elif systemctl --user is-failed --quiet "$CADDY.service" 2>/dev/null; then
        printf '%sjournalctl --user -u %s -n 30 :%s\n' "$D" "$CADDY" "$N" >&2
        journalctl --user -u "$CADDY" -n 30 --no-pager 2>/dev/null | sed 's/^/    /' >&2 || true
    elif command -v podman >/dev/null 2>&1 && podman container exists "$WEB" >/dev/null 2>&1; then
        printf '%sDernières lignes du conteneur web :%s\n' "$D" "$N" >&2
        podman logs --tail 30 "$WEB" 2>&1 | sed 's/^/    /' >&2 || true
    fi
    printf '\nDonnées conservées dans les volumes %s, %s, %s et %s.\n' \
        "$PGVOL" "$MEDIAVOL" "$CADDY_DATA_VOL" "$CADDY_CONFIG_VOL" >&2
    printf 'Remise à zéro :\n' >&2
    printf '  systemctl --user disable --now %s %s %s revisetech-backup.timer\n' \
        "$WEB" "$DB" "$CADDY" >&2
    printf '  podman volume rm %s %s %s %s && rm -rf %s %s\n' \
        "$PGVOL" "$MEDIAVOL" "$CADDY_DATA_VOL" "$CADDY_CONFIG_VOL" \
        "$STATE_DIR" "$ENV_DIR" >&2
}
trap on_error ERR

# --- Utilitaires -------------------------------------------------------------

random_hex() {
    if command -v openssl >/dev/null 2>&1; then
        openssl rand -hex "${1:-24}"
    else
        od -An -tx1 -N "${1:-24}" /dev/urandom | tr -d ' \n'
    fi
}

# Crée un volume nommé s'il manque. Les volumes survivent à l'arrêt des unités
# et au redémarrage de l'instance : c'est ce qui rend la base persistante.
ensure_volume() {
    if podman volume exists "$1" >/dev/null 2>&1; then
        info "volume $1 déjà présent, données conservées"
    else
        podman volume create "$1" >/dev/null
        info "volume $1 créé"
    fi
}

# Tire un secret une seule fois et le garde hors du dépôt, en 0600.
# POSTGRES_PASSWORD ne sert qu'au premier initdb : un mot de passe régénéré à
# chaque exécution n'authentifierait plus l'application contre le volume.
secret_file() {
    local name=$1 bytes=${2:-24}
    mkdir -p "$STATE_DIR"
    chmod 700 "$STATE_DIR"
    if [ ! -s "$STATE_DIR/$name" ]; then
        random_hex "$bytes" >"$STATE_DIR/$name"
    fi
    chmod 600 "$STATE_DIR/$name"
    cat "$STATE_DIR/$name"
}

# En rootless, le noyau refuse de publier un port sous la limite sysctl.
can_publish_port() {
    local limit
    limit=$(cat /proc/sys/net/ipv4/ip_unprivileged_port_start 2>/dev/null || echo 1024)
    [ "$1" -ge "$limit" ]
}

# Écrit un fichier d'environnement sans fenêtre où il serait lisible par tous :
# les secrets passeraient par l'umask ambiant sinon.
write_env() {
    (umask 077; cat >"$1")
}

# Lit une entrée de l'API de métadonnées EC2 (IMDSv2, avec repli IMDSv1).
meta() {
    local path=$1 token
    token=$(curl -sf --max-time 2 -X PUT \
        -H 'X-aws-ec2-metadata-token-ttl-seconds: 60' \
        http://169.254.169.254/latest/api/token 2>/dev/null || true)
    if [ -n "$token" ]; then
        curl -sf --max-time 2 -H "X-aws-ec2-metadata-token: $token" \
            "http://169.254.169.254/latest/meta-data/$path" 2>/dev/null || true
    else
        curl -sf --max-time 2 \
            "http://169.254.169.254/latest/meta-data/$path" 2>/dev/null || true
    fi
}

detect_pm() {
    if command -v dnf >/dev/null 2>&1; then echo dnf
    elif command -v apt-get >/dev/null 2>&1; then echo apt-get
    elif command -v yum >/dev/null 2>&1; then echo yum
    fi
}

# --- 1. Vérifications --------------------------------------------------------

step "Vérification de la machine"

if [ "$(id -u)" -eq 0 ]; then
    die "Lancez le script sans sudo, avec l'utilisateur de l'AMI (ec2-user)."
fi

PM=$(detect_pm)
[ -n "$PM" ] || die "Gestionnaire de paquets inconnu (dnf, yum ou apt-get attendu)."
ok "gestionnaire de paquets : $PM"

if [ -r /etc/os-release ]; then
    # shellcheck disable=SC1091
    . /etc/os-release
    ok "système : ${PRETTY_NAME:-inconnu}"
    if [ "${ID:-}" = "amzn" ] && [ "${VERSION_ID:-}" = "2" ]; then
        warn "Amazon Linux 2 fournit Podman 1.6, trop ancien : préférez Amazon Linux 2023."
    fi
fi

command -v curl >/dev/null 2>&1 || die "curl est requis (il fait partie des AMI AWS standard)."

free_mb=$(df -Pk / | awk 'NR==2 {print int($4/1024)}')
if [ "$free_mb" -lt 6000 ]; then
    warn "seulement ${free_mb} Mo libres : la construction demande ~6 Go."
    warn "si elle échoue, relancez avec un volume EBS de 16 Go ou plus."
else
    ok "espace disque : ${free_mb} Mo libres"
fi

ram_mb=$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo)
if [ "$ram_mb" -lt 1800 ]; then
    warn "seulement ${ram_mb} Mo de RAM : t3.micro peut suffire, t3.small est plus sûr."
else
    ok "mémoire : ${ram_mb} Mo"
fi

# systemd publie les ports à la place de l'utilisateur : sous 1024, le noyau
# refuse en rootless tant que ip_unprivileged_port_start n'est pas abaissé.
# Le réglage est rendu persistant pour que la pile redémarre au boot.
if ! can_publish_port 80 || ! can_publish_port 443; then
    info "autorisation des ports 80 et 443 en rootless (persistante)…"
    echo 'net.ipv4.ip_unprivileged_port_start = 80' \
        | sudo tee /etc/sysctl.d/99-revisetech.conf >/dev/null \
        || die "Impossible d'écrire /etc/sysctl.d/99-revisetech.conf."
    sudo sysctl -w net.ipv4.ip_unprivileged_port_start=80 >/dev/null \
        || die "Impossible d'abaisser net.ipv4.ip_unprivileged_port_start à 80."
fi
can_publish_port 80 && can_publish_port 443 \
    || die "Les ports 80 et 443 restent interdits en rootless."
ok "ports 80 et 443 publiables en rootless"

# --- 2. Podman ---------------------------------------------------------------

step "Installation de Podman"

if command -v podman >/dev/null 2>&1; then
    ok "Podman déjà présent ($(podman --version))"
else
    info "installation via $PM, quelques dizaines de secondes…"
    info "sudo installe uniquement Podman ; sur ec2-user il ne demande pas de mot de passe."
    case "$PM" in
        dnf) sudo dnf install -y podman >/dev/null ;;
        yum) sudo yum install -y podman >/dev/null ;;
        apt-get) sudo apt-get update -qq && sudo apt-get install -y -qq podman >/dev/null ;;
    esac
    command -v podman >/dev/null 2>&1 || die "Podman n'a pas pu être installé."
    ok "Podman installé ($(podman --version))"
fi

podman info >/dev/null 2>&1 || die "Podman ne démarre pas avec cet utilisateur."
ok "le moteur Podman répond"

# Quadlet (génération d'unités systemd depuis des fichiers .container) exige
# Podman 4.4. Amazon Linux 2023 fournit 4.9 ; Amazon Linux 2 est trop ancien.
podman_version=$(podman --version | awk '{print $3}')
version_major=${podman_version%%.*}
version_minor=$(printf '%s' "$podman_version" | cut -d. -f2)
if [ "$version_major" -lt 4 ] ||
    { [ "$version_major" -eq 4 ] && [ "$version_minor" -lt 4 ]; }; then
    die "Quadlet demande Podman 4.4 ou plus (${podman_version} installé).
Amazon Linux 2023 convient ; sur Amazon Linux 2, utilisez deploy/alma-linux.sh en root."
fi
ok "Quadlet disponible (Podman ${podman_version})"

# --- 3. Dépôt ----------------------------------------------------------------

step "Localisation du code"

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO_DIR=$(dirname "$SCRIPT_DIR")

if [ ! -f "$REPO_DIR/backend/manage.py" ] \
    || [ ! -f "$REPO_DIR/deploy/Containerfile" ] \
    || [ ! -f "$REPO_DIR/deploy/Caddyfile" ] \
    || [ ! -x "$REPO_DIR/deploy/backup.sh" ]; then
    die "Code introuvable à côté du script. Depuis votre poste :
    scp -r revisetech ec2-user@<ip-publique>:~/
puis sur l'instance :
    cd ~/revisetech && bash deploy/ec2-demo.sh"
fi
ok "code trouvé dans $REPO_DIR"

# --- 4. Image ----------------------------------------------------------------

step "Construction de l'image (3 à 6 minutes, c'est normal)"

info "Node compile l'interface élève, puis Python installe Django et collecte les fichiers statiques."
revision=$(cd "$REPO_DIR" && git rev-parse --short HEAD 2>/dev/null || echo demo)
(cd "$REPO_DIR" && podman build \
    --format docker \
    --build-arg "GIT_SHA=$revision" \
    -f deploy/Containerfile \
    -t "$IMAGE" .) || die "La construction a échoué (voir les lignes ci-dessus)."
podman image exists "$IMAGE" || die "L'image n'est pas présente après la construction."
ok "image prête : $IMAGE ($revision)"

# --- 5. Volumes, unités Quadlet et secrets -----------------------------------

step "Volumes, unités Quadlet et secrets"

# systemd possède désormais les conteneurs : on arrête l'installation
# précédente avant de réécrire les unités. Les volumes ne bougent pas.
systemctl --user stop "$CADDY.service" "$WEB.service" "$DB.service" "$POD-pod.service" >/dev/null 2>&1 || true
rm -f "$QUADLET_DIR/$POD.pod"

# Un pod créé à la main par une version antérieure du script n'est pas connu
# de systemd : `podman pod create` refuserait de le recréer.
if podman pod exists "$POD" >/dev/null 2>&1; then
    info "pod $POD hérité d'une exécution précédente : il est supprimé, les volumes restent"
    podman pod rm -f "$POD" >/dev/null 2>&1 || true
fi

ensure_volume "$PGVOL"
ensure_volume "$MEDIAVOL"
ensure_volume "$CADDY_DATA_VOL"
ensure_volume "$CADDY_CONFIG_VOL"
ok "volumes prêts : $PGVOL (base), $MEDIAVOL (médias), Caddy (TLS)"

mkdir -p "$QUADLET_DIR" "$ENV_DIR"
chmod 700 "$ENV_DIR"

secret_key=$(secret_file secret_key)
db_password=$(secret_file db_password)
if [ -n "${DEMO_ADMIN_PASSWORD:-}" ]; then
    admin_password=$DEMO_ADMIN_PASSWORD
    info "mot de passe administrateur imposé par DEMO_ADMIN_PASSWORD"
else
    admin_password=$(secret_file admin_password 12)
fi

write_env "$ENV_DIR/db.env" <<EOF
POSTGRES_DB=$DB_NAME
POSTGRES_USER=$DB_USER
POSTGRES_PASSWORD=$db_password
EOF

mail_settings=$(
    if [ -f "$ENV_DIR/web.env" ]; then
        grep -E '^(DEFAULT_FROM_EMAIL|EMAIL_BACKEND|EMAIL_HOST|EMAIL_PORT|EMAIL_HOST_USER|EMAIL_HOST_PASSWORD|EMAIL_USE_TLS)=' \
            "$ENV_DIR/web.env" || true
    fi
)

write_env "$ENV_DIR/web.env" <<EOF
SECRET_KEY=$secret_key
DEBUG=False
DJANGO_ALLOWED_HOSTS=$DEMO_DOMAIN
DJANGO_CSRF_TRUSTED_ORIGINS=https://$DEMO_DOMAIN
DJANGO_BEHIND_PROXY=1
DJANGO_SECURE_COOKIES=1
SERVE_MEDIA=0
RUN_MIGRATIONS=1
WAIT_FOR_DB=1
DB_WAIT_SECONDS=180
DB_NAME=$DB_NAME
DB_USER=$DB_USER
DB_PASSWORD=$db_password
DB_HOST=$DB
DB_PORT=5432
PORT=8000
GUNICORN_WORKERS=3
FORWARDED_ALLOW_IPS=*
EOF

if [ -n "$mail_settings" ]; then
    printf '%s\n' "$mail_settings" >>"$ENV_DIR/web.env"
fi

write_env "$ENV_DIR/caddy.env" <<EOF
DOMAIN=$DEMO_DOMAIN
ACME_EMAIL=$ACME_EMAIL
UPSTREAM=$WEB:8000
EOF
chmod 600 "$ENV_DIR/db.env" "$ENV_DIR/web.env" "$ENV_DIR/caddy.env"
ok "secrets dans $STATE_DIR, environnement dans $ENV_DIR (0600)"

cat >"$QUADLET_DIR/$NETWORK" <<EOF
[Network]
Driver=bridge
EOF

cat >"$QUADLET_DIR/$DB.container" <<EOF
[Unit]
Description=Revisetech PostgreSQL

[Container]
Image=docker.io/library/postgres:17-alpine
ContainerName=$DB
Network=$NETWORK
EnvironmentFile=%h/.config/revisetech-demo/db.env
Volume=$PGVOL:/var/lib/postgresql/data

[Service]
Restart=always

[Install]
WantedBy=default.target
EOF

cat >"$QUADLET_DIR/$WEB.container" <<EOF
[Unit]
Description=Revisetech Django
Wants=$DB.service
After=$DB.service

[Container]
Image=$IMAGE
ContainerName=$WEB
Network=$NETWORK
PublishPort=127.0.0.1:8000:8000
EnvironmentFile=%h/.config/revisetech-demo/web.env
Volume=$MEDIAVOL:/app/backend/media

[Service]
Restart=always

[Install]
WantedBy=default.target
EOF

cat >"$QUADLET_DIR/$CADDY.container" <<EOF
[Unit]
Description=Revisetech Caddy (TLS)
Wants=$WEB.service
After=$WEB.service

[Container]
Image=docker.io/library/caddy:2-alpine
ContainerName=$CADDY
Network=$NETWORK
PublishPort=80:80
PublishPort=443:443
EnvironmentFile=%h/.config/revisetech-demo/caddy.env
Volume=$REPO_DIR/deploy/Caddyfile:/etc/caddy/Caddyfile:ro
Volume=$CADDY_DATA_VOL:/data
Volume=$CADDY_CONFIG_VOL:/config
Volume=$MEDIAVOL:/srv/media:ro

[Service]
Restart=always

[Install]
WantedBy=default.target
EOF
ok "unités écrites dans $QUADLET_DIR"

# --- 6. Démarrage par systemd ------------------------------------------------

step "Démarrage par systemd (migrations comprises)"

if [ "$(loginctl show-user "$(id -un)" -p Linger --value 2>/dev/null || echo no)" = "yes" ]; then
    ok "linger déjà activé : la pile démarre au boot sans session ouverte"
else
    sudo loginctl enable-linger "$(id -un)" \
        || die "loginctl enable-linger a échoué : la pile ne démarrerait pas au boot."
    ok "linger activé : la pile démarre au boot sans session ouverte"
fi

systemctl --user daemon-reload
info "le conteneur attend la base, applique les migrations, puis lance Gunicorn."
systemctl --user start "$DB.service" >/dev/null 2>&1 \
    || die "systemd n'a pas démarré $DB. Journal : journalctl --user -u $DB -n 50"
systemctl --user start "$WEB.service" >/dev/null 2>&1 \
    || die "systemd n'a pas démarré $WEB. Journal : journalctl --user -u $WEB -n 50"

info "attente de la réponse de /healthz (jusqu'à 3 minutes)…"
ready=0
for i in $(seq 1 90); do
    if curl -fsS --max-time 2 "http://127.0.0.1:8000/healthz" >/dev/null 2>&1; then
        ready=1
        break
    fi
    if ! systemctl --user is-active --quiet "$WEB.service"; then
        die "Le service $WEB s'est arrêté. Journal : journalctl --user -u $WEB -n 50"
    fi
    if [ -t 1 ]; then
        printf '\r    %s·%s attente %ds…' "$D" "$N" "$((i * 2))"
    fi
    sleep 2
done
if [ -t 1 ]; then
    printf '\r\033[K'
fi
[ "$ready" -eq 1 ] || die "Django n'a pas répondu. Journal : journalctl --user -u $WEB -n 50"
ok "Django répond sur 127.0.0.1:8000"

systemctl --user start "$CADDY.service" >/dev/null 2>&1 \
    || die "systemd n'a pas démarré $CADDY. Journal : journalctl --user -u $CADDY -n 50"
info "Caddy démarre ; l'émission du certificat Let's Encrypt peut prendre quelques instants."
if curl -fsS --max-time 5 --resolve "$DEMO_DOMAIN:443:127.0.0.1" \
    "https://$DEMO_DOMAIN/healthz" >/dev/null 2>&1; then
    ok "HTTPS répond pour $DEMO_DOMAIN"
else
    warn "HTTPS pas encore prêt : vérifiez le DNS et les ports 80/443, Caddy réessaie automatiquement."
fi

# --- 7. Compte de démonstration ----------------------------------------------

step "Création du compte ${DEMO_ADMIN_USER}"

podman exec -i \
    -e "DEMO_ADMIN_USER=$DEMO_ADMIN_USER" \
    -e "DEMO_ADMIN_PASSWORD=$admin_password" \
    "$WEB" python - <<'PY'
import os

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from apps.accounts.decorators import default_roles

User = get_user_model()
username = os.environ["DEMO_ADMIN_USER"]
password = os.environ["DEMO_ADMIN_PASSWORD"]

user, created = User.objects.get_or_create(username=username)
user.set_password(password)
user.is_staff = True
user.is_superuser = True
user.is_active = True
user.save()

# Un compte sans groupe ne voit rien : on rejoue ROLE_DEFAULTS comme le
# formulaire d'ajout de /admin/.
for name in default_roles("Administrateur"):
    group, _ = Group.objects.get_or_create(name=name)
    user.groups.add(group)

roles = ", ".join(sorted(user.groups.values_list("name", flat=True)))
print(f"    compte {'créé' if created else 'mis à jour'} : {username}")
print(f"    rôles : {roles}")
PY

ok "compte prêt, tous les rôles attribués (il arrive sur /admin/)"

# --- 8. Sauvegarde quotidienne -----------------------------------------------

step "Sauvegarde quotidienne (locale et S3)"

if ! command -v aws >/dev/null 2>&1 && [ ! -x /snap/bin/aws ]; then
    info "installation d'AWS CLI…"
    if command -v snap >/dev/null 2>&1; then
        sudo snap install aws-cli --classic >/dev/null
    else
        case "$PM" in
            dnf) sudo dnf install -y awscli >/dev/null ;;
            yum) sudo yum install -y awscli >/dev/null ;;
            apt-get) sudo apt-get update -qq && sudo apt-get install -y -qq awscli >/dev/null ;;
        esac
    fi
fi
if ! command -v aws >/dev/null 2>&1 && [ -x /snap/bin/aws ]; then
    sudo ln -sf /snap/bin/aws /usr/local/bin/aws
fi
command -v aws >/dev/null 2>&1 \
    || die "AWS CLI est requis pour la sauvegarde S3 (installez awscli)."
ok "AWS CLI présent ($(aws --version 2>&1 | awk '{print $1}'))"

mkdir -p "$BACKUP_DIR" "$HOME/.config/systemd/user"
chmod 700 "$BACKUP_DIR"

if [ -z "$BACKUP_GPG_RECIPIENT" ] && [ -r "$ENV_DIR/backup.env" ]; then
    BACKUP_GPG_RECIPIENT="$(sed -n 's/^BACKUP_GPG_RECIPIENT=//p' "$ENV_DIR/backup.env" | tail -n 1)"
fi
if [ -n "$BACKUP_S3_BUCKET" ]; then
    command -v gpg >/dev/null 2>&1 \
        || die "gpg est requis pour chiffrer les sauvegardes S3."
    [ -n "$BACKUP_GPG_RECIPIENT" ] \
        || die "BACKUP_GPG_RECIPIENT est requis pour chiffrer les sauvegardes S3 (importez la clé publique puis indiquez son empreinte)."
    gpg --batch --list-keys "$BACKUP_GPG_RECIPIENT" >/dev/null 2>&1 \
        || die "Clé publique GPG introuvable pour $BACKUP_GPG_RECIPIENT (gpg --import backup-public.asc)."
fi

write_env "$ENV_DIR/backup.env" <<EOF
BACKUP_DIR=$BACKUP_DIR
BACKUP_KEEP=$BACKUP_KEEP
BACKUP_S3_BUCKET=$BACKUP_S3_BUCKET
BACKUP_S3_PREFIX=$BACKUP_S3_PREFIX
BACKUP_GPG_RECIPIENT=$BACKUP_GPG_RECIPIENT
EOF
chmod 600 "$ENV_DIR/backup.env"

cat >"$HOME/.config/systemd/user/revisetech-backup.service" <<EOF
[Unit]
Description=Sauvegarde Revisetech (PostgreSQL, médias, S3 chiffré)

[Service]
Type=oneshot
EnvironmentFile=%h/.config/revisetech-demo/backup.env
ExecStart=$REPO_DIR/deploy/backup.sh
EOF

cat >"$HOME/.config/systemd/user/revisetech-backup.timer" <<EOF
[Unit]
Description=Sauvegarde quotidienne Revisetech

[Timer]
OnCalendar=daily
Persistent=true
RandomizedDelaySec=15min

[Install]
WantedBy=timers.target
EOF

systemctl --user daemon-reload
systemctl --user enable --now revisetech-backup.timer >/dev/null 2>&1 \
    || die "Le timer revisetech-backup.timer n'a pas démarré."
ok "timer revisetech-backup.timer actif (sauvegarde quotidienne)"

if aws sts get-caller-identity >/dev/null 2>&1; then
    if aws s3 ls "s3://$BACKUP_S3_BUCKET/$BACKUP_S3_PREFIX/" >/dev/null 2>&1; then
        ok "accès S3 vérifié : s3://$BACKUP_S3_BUCKET/$BACKUP_S3_PREFIX/"
    else
        warn "bucket S3 inaccessible : vérifiez son nom et le rôle IAM de l'instance."
    fi
else
    warn "identité AWS indisponible : attachez un rôle IAM S3 à l'instance."
fi

# --- Résultat ----------------------------------------------------------------

public_ip=$(meta public-ipv4)
if [ -z "$public_ip" ]; then
    public_ip=$(curl -sf --max-time 3 https://checkip.amazonaws.com 2>/dev/null | tr -d '\n' || true)
fi
if [ -z "$public_ip" ]; then
    public_ip='<ip-publique>'
    warn "IP publique introuvable : utilisez celle de la console EC2."
fi

base_url="https://$DEMO_DOMAIN"

printf '\n%s════════════════════════════════════════════════════════════════%s\n' "$B" "$N"
printf '  %sDéploiement prêt%s\n' "$B" "$N"
printf '%s════════════════════════════════════════════════════════════════%s\n' "$B" "$N"
printf '  Adresse      : %s%s%s\n' "$G" "$base_url" "$N"
printf '  DNS          : %s → %s\n' "$DEMO_DOMAIN" "$public_ip"
printf '  Identifiant  : %s%s%s\n' "$B" "$DEMO_ADMIN_USER" "$N"
printf '  Mot de passe : %s%s%s\n' "$B" "$admin_password" "$N"
printf '  Page de login: %s/login/\n' "$base_url"
printf '\n  Espaces à montrer :\n'
printf '    /admin/        administration Django\n'
printf '    /teacher/      atelier enseignant\n'
printf '    /designer/     atelier concepteur\n'
printf '    /regulation/   espace régulateur\n'
printf '    /eleve/        arena élève (interface React)\n'

printf '\n%s── À FAIRE : DNS et ports 80/443 dans le groupe de sécurité ──%s\n' "$Y" "$N"
printf '  Enregistrement DNS : A %s → %s\n' "$DEMO_DOMAIN" "$public_ip"

group_ids=''
instance_id=$(meta instance-id)
if [ -n "$instance_id" ] && command -v aws >/dev/null 2>&1; then
    group_ids=$(aws ec2 describe-instances --instance-ids "$instance_id" \
        --query 'Reservations[0].Instances[0].SecurityGroups[].GroupId' \
        --output text 2>/dev/null || true)
fi

if [ -n "$group_ids" ]; then
    first_group=$(echo "$group_ids" | awk '{print $1}')
    printf '  Depuis la console (EC2 → Instances → %s → Security → Security groups) :\n' "${instance_id}"
    printf '    Edit inbound rules → Add rule → HTTPS (TCP 443), source 0.0.0.0/0\n'
    printf '    Edit inbound rules → Add rule → HTTP (TCP 80), source 0.0.0.0/0\n\n'
    printf '  Ou en ligne de commande :\n'
    printf '    aws ec2 authorize-security-group-ingress --group-id %s \\\n' "$first_group"
    printf '      --protocol tcp --port 443 --cidr 0.0.0.0/0\n'
    printf '    aws ec2 authorize-security-group-ingress --group-id %s \\\n' "$first_group"
    printf '      --protocol tcp --port 80 --cidr 0.0.0.0/0\n'
else
    printf '  Console AWS : EC2 → Instances → votre instance → Security → Security groups\n'
    printf '    → Edit inbound rules → Add rule → HTTPS (TCP 443), source 0.0.0.0/0\n'
    printf '    → Add rule → HTTP (TCP 80), source 0.0.0.0/0\n'
    printf '  (SSH 22 doit rester restreint à votre adresse IP.)\n'
fi

printf '\n  Si le certificat n’est pas encore émis, vérifiez le DNS %s → %s\n' \
    "$DEMO_DOMAIN" "$public_ip"
printf '  et les ports 80/443 ; Caddy réessaie automatiquement.\n'
printf '\n%sDonnées :%s volumes %s (base), %s (médias), %s et %s (Caddy).\n' \
    "$B" "$N" "$PGVOL" "$MEDIAVOL" "$CADDY_DATA_VOL" "$CADDY_CONFIG_VOL"
printf '  Services : systemctl --user status %s %s %s\n' "$WEB" "$DB" "$CADDY"
printf '  Journaux : journalctl --user -u %s -f\n' "$WEB"
printf '  TLS      : journalctl --user -u %s -f\n' "$CADDY"
printf '  Sauvegarde : bash %s/deploy/backup.sh\n' "$REPO_DIR"
printf '               systemctl --user list-timers revisetech-backup.timer\n'
printf '  Boot     : linger activé, unités Quadlet → la pile redémarre seule\n'
printf '  Arrêt    : systemctl --user disable --now %s %s %s\n' "$WEB" "$DB" "$CADDY"
printf '  Remise à zéro : systemctl --user disable --now %s %s %s revisetech-backup.timer\n' \
    "$WEB" "$DB" "$CADDY"
printf '                  podman volume rm %s %s %s %s && rm -rf %s %s %s\n' \
    "$PGVOL" "$MEDIAVOL" "$CADDY_DATA_VOL" "$CADDY_CONFIG_VOL" \
    "$STATE_DIR" "$ENV_DIR" "$BACKUP_DIR"
printf '  Terminer l’instance perd les volumes : ils vivent sur le volume EBS racine.\n'