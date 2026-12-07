#!/usr/bin/env bash
#
# Démonstration Revisetech sur une instance EC2, en une commande.
#
#   cd revisetech && bash deploy/ec2-demo.sh
#
# Ce que fait le script, sans aucune question :
#   1. vérifie la machine (OS, disque, RAM) ;
#   2. installe Podman si besoin ;
#   3. construit l'image de l'application ;
#   4. démarre PostgreSQL et Django dans un pod, sans volume : tout est
#      éphémère, redémarrer l'instance remet la démo à zéro ;
#   5. crée le compte d'administration ;
#   6. affiche l'URL, le mot de passe et la règle de sécurité à ouvrir.
#
# Caddy et TLS sont volontairement absents : Django écoute directement sur
# DEMO_PORT, ce qui suffit pour une démonstration. Ne pas mettre DEBUG=1 :
# les assets passeraient par le serveur Vite, absent de l'image.

set -Eeuo pipefail

# --- Réglages (surchargables par variable d'environnement) -------------------

DEMO_PORT="${DEMO_PORT:-8000}"
DEMO_ADMIN_USER="${DEMO_ADMIN_USER:-admin}"
DEMO_ADMIN_PASSWORD="${DEMO_ADMIN_PASSWORD:-revisetechdemo2026}"

POD=revisetech-demo
WEB=revisetech-web
DB=revisetech-db
IMAGE=localhost/revisetech:demo
DB_NAME=revisetech
DB_USER=revisetech

TOTAL=7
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
    if command -v podman >/dev/null 2>&1 && podman container exists "$WEB" >/dev/null 2>&1; then
        printf '%sDernières lignes du conteneur web :%s\n' "$D" "$N" >&2
        podman logs --tail 30 "$WEB" 2>&1 | sed 's/^/    /' >&2 || true
    fi
    printf '\nNettoyage : podman pod rm -f %s\n' "$POD" >&2
}
trap on_error ERR

# --- Utilitaires -------------------------------------------------------------

random_hex() {
    if command -v openssl >/dev/null 2>&1; then
        openssl rand -hex 24
    else
        od -An -tx1 -N 24 /dev/urandom | tr -d ' \n'
    fi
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

# --- 3. Dépôt ----------------------------------------------------------------

step "Localisation du code"

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO_DIR=$(dirname "$SCRIPT_DIR")

if [ ! -f "$REPO_DIR/backend/manage.py" ] || [ ! -f "$REPO_DIR/deploy/Containerfile" ]; then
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

# --- 5. Pod et PostgreSQL ----------------------------------------------------

step "Démarrage de la base de données (éphémère)"

if podman pod exists "$POD" >/dev/null 2>&1; then
    info "un pod $POD existait : il est supprimé, rien n'est conservé."
    podman pod rm -f "$POD" >/dev/null 2>&1 || true
fi

podman pod create --name "$POD" --publish "${DEMO_PORT}:8000" >/dev/null
ok "pod créé, port ${DEMO_PORT} publié sur la machine"

db_password=$(random_hex)
info "téléchargement de l'image PostgreSQL au premier lancement (~80 Mo)…"
podman run -d --pod "$POD" --name "$DB" \
    -e POSTGRES_DB="$DB_NAME" \
    -e POSTGRES_USER="$DB_USER" \
    -e POSTGRES_PASSWORD="$db_password" \
    --tmpfs /var/lib/postgresql/data:rw,size=1g,mode=1777 \
    docker.io/library/postgres:17-alpine >/dev/null
ok "PostgreSQL démarré, données uniquement en mémoire"

# --- 6. Django ---------------------------------------------------------------

step "Démarrage de Django (migrations comprises)"

info "le conteneur attend la base, applique les migrations, puis lance Gunicorn."

secret_key=$(random_hex)
podman run -d --pod "$POD" --name "$WEB" \
    -e SECRET_KEY="$secret_key" \
    -e DEBUG=False \
    -e DJANGO_ALLOWED_HOSTS='*' \
    -e DJANGO_CSRF_TRUSTED_ORIGINS= \
    -e DJANGO_BEHIND_PROXY=0 \
    -e DJANGO_SECURE_COOKIES=0 \
    -e SERVE_MEDIA=1 \
    -e RUN_MIGRATIONS=1 \
    -e WAIT_FOR_DB=1 \
    -e DB_WAIT_SECONDS=180 \
    -e DB_NAME="$DB_NAME" \
    -e DB_USER="$DB_USER" \
    -e DB_PASSWORD="$db_password" \
    -e DB_HOST=127.0.0.1 \
    -e DB_PORT=5432 \
    -e PORT=8000 \
    -e GUNICORN_WORKERS=3 \
    -e FORWARDED_ALLOW_IPS=127.0.0.1 \
    --tmpfs /app/backend/media:rw,size=256m \
    "$IMAGE" >/dev/null

info "attente de la réponse de /healthz (jusqu'à 3 minutes)…"
ready=0
for i in $(seq 1 90); do
    if curl -fsS --max-time 2 "http://127.0.0.1:${DEMO_PORT}/healthz" >/dev/null 2>&1; then
        ready=1
        break
    fi
    if ! podman container exists "$WEB" >/dev/null 2>&1; then
        die "Le conteneur web s'est arrêté. Journaux : podman logs $WEB"
    fi
    if [ -t 1 ]; then
        printf '\r    %s·%s attente %ds…' "$D" "$N" "$((i * 2))"
    fi
    sleep 2
done
if [ "$ready" -ne 1 ]; then
    die "Django n'a pas répondu. Journaux : podman logs $WEB"
fi
if [ -t 1 ]; then
    printf '\r\033[K'
fi
ok "Django répond sur le port ${DEMO_PORT}"

# --- 7. Compte de démonstration ----------------------------------------------

step "Création du compte ${DEMO_ADMIN_USER}"

podman exec -i \
    -e "DEMO_ADMIN_USER=$DEMO_ADMIN_USER" \
    -e "DEMO_ADMIN_PASSWORD=$DEMO_ADMIN_PASSWORD" \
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

# --- Résultat ----------------------------------------------------------------

public_ip=$(meta public-ipv4)
if [ -z "$public_ip" ]; then
    public_ip=$(curl -sf --max-time 3 https://checkip.amazonaws.com 2>/dev/null | tr -d '\n' || true)
fi
if [ -z "$public_ip" ]; then
    public_ip='<ip-publique>'
    warn "IP publique introuvable : utilisez celle de la console EC2."
fi

printf '\n%s════════════════════════════════════════════════════════════════%s\n' "$B" "$N"
printf '  %sDémonstration prête%s\n' "$B" "$N"
printf '%s════════════════════════════════════════════════════════════════%s\n' "$B" "$N"
printf '  Adresse      : %shttp://%s:%s%s\n' "$G" "$public_ip" "$DEMO_PORT" "$N"
printf '  Identifiant  : %s%s%s\n' "$B" "$DEMO_ADMIN_USER" "$N"
printf '  Mot de passe : %s%s%s\n' "$B" "$DEMO_ADMIN_PASSWORD" "$N"
printf '  Page de login: http://%s:%s/login/\n' "$public_ip" "$DEMO_PORT"
printf '\n  Espaces à montrer :\n'
printf '    /admin/        administration Django\n'
printf '    /teacher/      atelier enseignant\n'
printf '    /designer/     atelier concepteur\n'
printf '    /regulation/   espace régulateur\n'
printf '    /eleve/        arena élève (interface React)\n'

printf '\n%s── À FAIRE : ouvrir le port %s dans le groupe de sécurité ──%s\n' "$Y" "$DEMO_PORT" "$N"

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
    printf '    Edit inbound rules → Add rule → Custom TCP, port %s, source 0.0.0.0/0\n\n' "$DEMO_PORT"
    printf '  Ou en ligne de commande :\n'
    printf '    aws ec2 authorize-security-group-ingress --group-id %s \\\n' "$first_group"
    printf '      --protocol tcp --port %s --cidr 0.0.0.0/0\n' "$DEMO_PORT"
else
    printf '  Console AWS : EC2 → Instances → votre instance → Security → Security groups\n'
    printf '    → Edit inbound rules → Add rule → Custom TCP, port %s, source 0.0.0.0/0\n' "$DEMO_PORT"
    printf '  (Source 0.0.0.0/0 ouvre le port à tout Internet : acceptable pour une démo,\n'
    printf '   à restreindre à votre adresse IP pour la suite.)\n'
fi

printf '\n  Si la page ne charge pas, la règle ci-dessus est la cause dans 9 cas sur 10.\n'
printf '\n%sRappel :%s aucune donnée n’est conservée.\n' "$B" "$N"
printf '  Arrêt     : podman pod rm -f %s\n' "$POD"
printf '  Journaux  : podman logs -f %s\n' "$WEB"
printf '  Redémarrage de l’instance = table rase ; relancer ce script recrée la démo.\n'
