#!/usr/bin/env bash
#
# Installation Revisetech sur AlmaLinux — PostgreSQL et Django dans un pod.
#
#   sudo bash deploy/alma-linux.sh
#
# Ce que fait le script :
#   1. vérifie la machine (droits, distribution, disque, RAM) ;
#   2. installe Podman si besoin et ouvre le port dans firewalld ;
#   3. construit l'image de l'application ;
#   4. crée les volumes persistants (base PostgreSQL, médias) ;
#   5. démarre PostgreSQL et Django dans un pod ;
#   6. crée le compte d'administration, mot de passe conservé hors du dépôt ;
#   7. vérifie /healthz, /login/, /admin/ et le CSS, puis fait une vraie
#      connexion avec le compte créé.
#
# Réglages surchargeables par variable d'environnement :
#   DEMO_PORT        port publié sur la machine (80 par défaut, root)
#   DEMO_HOSTS       DJANGO_ALLOWED_HOSTS (* par défaut, à restreindre)
#   DEMO_ADMIN_USER  identifiant du compte créé (admin)
#   DEMO_STATE_DIR   secrets générés (/var/lib/revisetech)
#
# Le pod, les volumes et la base survivent au redémarrage du pod comme de la
# machine ; ce qui les détruit est documenté à la fin du script.
#
# HTTPS, TLS et proxy : hors périmètre, voir deploy/compose.public.yaml.

set -Eeuo pipefail

# --- Réglages ----------------------------------------------------------------

DEMO_PORT="${DEMO_PORT:-80}"
DEMO_HOSTS="${DEMO_HOSTS:-*}"
DEMO_ADMIN_USER="${DEMO_ADMIN_USER:-admin}"
STATE_DIR="${DEMO_STATE_DIR:-/var/lib/revisetech}"

POD=revisetech
WEB=revisetech-web
DB=revisetech-db
IMAGE=localhost/revisetech:local
DB_NAME=revisetech
DB_USER=revisetech
PGVOL=revisetech-pgdata
MEDIAVOL=revisetech-media

TOTAL=7
STEP=0
SMOKE_FAIL=0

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
    if command -v podman >/dev/null 2>&1; then
        local container
        for container in "$WEB" "$DB"; do
            if podman container exists "$container" >/dev/null 2>&1; then
                printf '%sDernières lignes de %s :%s\n' "$D" "$container" "$N" >&2
                podman logs --tail 20 "$container" 2>&1 | sed 's/^/    /' >&2 || true
            fi
        done
    fi
    printf '\nDonnées conservées dans les volumes %s et %s.\n' "$PGVOL" "$MEDIAVOL" >&2
    printf 'Si l’échec vient de l’authentification PostgreSQL, réinitialisez :\n' >&2
    printf '  podman pod rm -f %s\n' "$POD" >&2
    printf '  podman volume rm %s %s && rm -f %s/db_password\n' "$PGVOL" "$MEDIAVOL" "$STATE_DIR" >&2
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

# Crée un volume nommé s'il manque. Les volumes survivent à `podman pod rm` et
# au redémarrage de la machine : c'est ce qui rend la base persistante.
ensure_volume() {
    if podman volume exists "$1" >/dev/null 2>&1; then
        info "volume $1 déjà présent, données conservées"
    else
        podman volume create "$1" >/dev/null
        info "volume $1 créé"
    fi
}

# Tire un secret une seule fois et le garde hors du dépôt, en 0600.
# POSTGRES_PASSWORD ne sert qu'au premier initdb et le mot de passe du compte
# doit rester celui du volume : un secret régénéré à chaque exécution
# n'authentifierait plus l'application contre une base déjà initialisée.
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

check_url() {
    local url=$1 code
    code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "$url" 2>/dev/null || true)
    if [ "${code:-000}" = "200" ]; then
        ok "$url → 200"
    else
        printf '    %s✘%s %s → %s\n' "$R" "$N" "$url" "${code:-000}"
        SMOKE_FAIL=$((SMOKE_FAIL + 1))
    fi
}

# Suit le chemin exact du navigateur : page de login, jeton CSRF, cookie de
# session, mot de passe. Un 302 prouve que Django authentifie vraiment.
check_login() {
    local jar token code
    jar=$(mktemp)
    token=$(curl -s -c "$jar" "http://127.0.0.1:${DEMO_PORT}/login/" 2>/dev/null \
        | sed -n 's/.*name="csrfmiddlewaretoken" value="\([^"]*\)".*/\1/p' | head -n 1 || true)
    if [ -z "$token" ]; then
        printf '    %s✘%s connexion → jeton CSRF introuvable\n' "$R" "$N"
        SMOKE_FAIL=$((SMOKE_FAIL + 1))
        rm -f "$jar"
        return
    fi
    code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 \
        -b "$jar" -c "$jar" -X POST \
        -e "http://127.0.0.1:${DEMO_PORT}/login/" \
        --data-urlencode "csrfmiddlewaretoken=$token" \
        --data-urlencode "username=$DEMO_ADMIN_USER" \
        --data-urlencode "password=$admin_password" \
        "http://127.0.0.1:${DEMO_PORT}/login/" 2>/dev/null || true)
    rm -f "$jar"
    if [ "${code:-000}" = "302" ]; then
        ok "connexion de ${DEMO_ADMIN_USER} → 302, redirigé vers son espace"
    else
        printf '    %s✘%s connexion → %s (302 attendu)\n' "$R" "$N" "${code:-000}"
        SMOKE_FAIL=$((SMOKE_FAIL + 1))
    fi
}

# --- 1. Vérifications --------------------------------------------------------

step "Vérification de la machine"

if [ "$(id -u)" -ne 0 ]; then
    die "Ce script installe des paquets et publie le port : sudo bash deploy/alma-linux.sh"
fi
ok "exécution en root"

command -v dnf >/dev/null 2>&1 || die "dnf attendu : AlmaLinux, Rocky ou RHEL."
ok "gestionnaire de paquets : dnf"

if [ -r /etc/os-release ]; then
    # shellcheck disable=SC1091
    . /etc/os-release
    ok "système : ${PRETTY_NAME:-inconnu}"
    case "${ID:-}" in
        almalinux|rocky|rhel|centos|ol|fedora|amzn) ;;
        *) warn "distribution ${ID:-inconnue} : les dépôts doivent rester compatibles AlmaLinux." ;;
    esac
fi

free_mb=$(df -Pk / | awk 'NR==2 {print int($4/1024)}')
if [ "$free_mb" -lt 6000 ]; then
    warn "seulement ${free_mb} Mo libres : la construction demande ~6 Go."
else
    ok "espace disque : ${free_mb} Mo libres"
fi

ram_mb=$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo)
if [ "$ram_mb" -lt 1800 ]; then
    warn "seulement ${ram_mb} Mo de RAM : la construction peut être lente."
else
    ok "mémoire : ${ram_mb} Mo"
fi

# --- 2. Paquets et pare-feu ---------------------------------------------------

step "Installation de Podman et ouverture du port"

missing=''
command -v podman >/dev/null 2>&1 || missing="$missing podman"
command -v curl >/dev/null 2>&1 || missing="$missing curl"
command -v openssl >/dev/null 2>&1 || missing="$missing openssl"

if [ -n "$missing" ]; then
    info "dnf install${missing}, quelques dizaines de secondes…"
    # shellcheck disable=SC2086
    dnf install -y $missing >/dev/null
fi

command -v podman >/dev/null 2>&1 || die "Podman n'a pas pu être installé."
command -v curl >/dev/null 2>&1 || die "curl n'a pas pu être installé."
ok "Podman $(podman --version | awk '{print $3}')"

podman info >/dev/null 2>&1 || die "Podman ne répond pas (stockage non initialisé ?)."
ok "le moteur Podman répond"

if command -v firewall-cmd >/dev/null 2>&1 && firewall-cmd --state >/dev/null 2>&1; then
    if firewall-cmd --query-port="${DEMO_PORT}/tcp" >/dev/null 2>&1; then
        ok "port ${DEMO_PORT}/tcp déjà ouvert dans firewalld"
    else
        firewall-cmd --permanent --add-port="${DEMO_PORT}/tcp" >/dev/null
        firewall-cmd --reload >/dev/null
        ok "port ${DEMO_PORT}/tcp ouvert dans firewalld"
    fi
else
    info "firewalld inactif : port ${DEMO_PORT}/tcp non géré par le script"
fi

# --- 3. Dépôt ----------------------------------------------------------------

step "Localisation du code"

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO_DIR=$(dirname "$SCRIPT_DIR")

if [ ! -f "$REPO_DIR/backend/manage.py" ] || [ ! -f "$REPO_DIR/deploy/Containerfile" ]; then
    die "Code introuvable à côté du script : lancez-le depuis le dépôt
    cd revisetech && sudo bash deploy/alma-linux.sh"
fi
ok "code trouvé dans $REPO_DIR"

# --- 4. Image ----------------------------------------------------------------

step "Construction de l'image (3 à 6 minutes, c'est normal)"

info "Node compile l'interface élève, puis Python installe Django et collecte les fichiers statiques."
info "les images de base sont téléchargées au premier lancement."
revision=$(cd "$REPO_DIR" && git rev-parse --short HEAD 2>/dev/null || echo install)
(cd "$REPO_DIR" && podman build \
    --format docker \
    --build-arg "GIT_SHA=$revision" \
    -f deploy/Containerfile \
    -t "$IMAGE" .) || die "La construction a échoué (voir les lignes ci-dessus)."
podman image exists "$IMAGE" || die "L'image n'est pas présente après la construction."
ok "image prête : $IMAGE ($revision)"

# --- 5. Volumes et pile -------------------------------------------------------

step "Création des volumes et démarrage de la pile"

secret_key=$(random_hex)
db_password=$(secret_file db_password)

if podman pod exists "$POD" >/dev/null 2>&1; then
    info "un pod $POD existait : il est supprimé, les volumes restent en place."
    podman pod rm -f "$POD" >/dev/null 2>&1 || true
fi

ensure_volume "$PGVOL"
ensure_volume "$MEDIAVOL"
ok "volumes prêts : $PGVOL (base), $MEDIAVOL (médias)"

podman pod create --name "$POD" --publish "${DEMO_PORT}:8000" >/dev/null
ok "pod créé, port ${DEMO_PORT} publié sur la machine"

info "téléchargement de l'image PostgreSQL au premier lancement (~80 Mo)…"
podman run -d --pod "$POD" --name "$DB" \
    -e POSTGRES_DB="$DB_NAME" \
    -e POSTGRES_USER="$DB_USER" \
    -e POSTGRES_PASSWORD="$db_password" \
    -v "${PGVOL}:/var/lib/postgresql/data" \
    docker.io/library/postgres:17-alpine >/dev/null
ok "PostgreSQL démarré, données dans le volume $PGVOL"

info "le conteneur attend la base, applique les migrations, puis lance Gunicorn."
podman run -d --pod "$POD" --name "$WEB" \
    -e SECRET_KEY="$secret_key" \
    -e DEBUG=False \
    -e DJANGO_ALLOWED_HOSTS="$DEMO_HOSTS" \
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
    -e GUNICORN_WORKERS="${GUNICORN_WORKERS:-3}" \
    -e FORWARDED_ALLOW_IPS=127.0.0.1 \
    -v "${MEDIAVOL}:/app/backend/media" \
    "$IMAGE" >/dev/null

info "attente de la réponse de /healthz (jusqu'à 3 minutes)…"
ready=0
for i in $(seq 1 90); do
    if curl -fsS --max-time 2 "http://127.0.0.1:${DEMO_PORT}/healthz" >/dev/null 2>&1; then
        ready=1
        break
    fi
    if ! podman container inspect -f '{{.State.Running}}' "$WEB" 2>/dev/null | grep -q true; then
        die "Le conteneur web s'est arrêté. Journaux : podman logs $WEB"
    fi
    if [ -t 1 ]; then
        printf '\r    %s·%s attente %ds…' "$D" "$N" "$((i * 2))"
    fi
    sleep 2
done
if [ -t 1 ]; then
    printf '\r\033[K'
fi
[ "$ready" -eq 1 ] || die "Django n'a pas répondu. Journaux : podman logs $WEB"
ok "Django répond sur le port ${DEMO_PORT}"

# --- 6. Compte d'administration -----------------------------------------------

step "Création du compte ${DEMO_ADMIN_USER}"

admin_password=$(secret_file admin_password 12)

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

attendu = set(default_roles("Administrateur"))
manquants = attendu - set(user.groups.values_list("name", flat=True))
if manquants:
    raise SystemExit(f"    échec : groupes manquants {sorted(manquants)}")
if not user.check_password(password):
    raise SystemExit("    échec : le mot de passe n'a pas été enregistré")
PY

ok "compte prêt, tous les rôles attribués (il arrive sur /admin/)"

# --- 7. Vérifications --------------------------------------------------------

step "Vérification des pages (sans navigateur)"

check_url "http://127.0.0.1:${DEMO_PORT}/healthz"
check_url "http://127.0.0.1:${DEMO_PORT}/login/"
check_url "http://127.0.0.1:${DEMO_PORT}/static/css/main.css"
check_url "http://127.0.0.1:${DEMO_PORT}/admin/login/"
check_login

# --- Résultat ----------------------------------------------------------------

lan_ip=$(hostname -I 2>/dev/null | awk '{print $1}' || true)
[ -n "${lan_ip:-}" ] || lan_ip=localhost

printf '\n%s════════════════════════════════════════════════════════════════%s\n' "$B" "$N"
if [ "$SMOKE_FAIL" -eq 0 ]; then
    printf '  %sInstallation vérifiée : tout répond%s\n' "$G" "$N"
else
    printf '  %sInstallation en place, %d test(s) en échec%s\n' "$Y" "$SMOKE_FAIL" "$N"
fi
printf '%s════════════════════════════════════════════════════════════════%s\n' "$B" "$N"
if [ "$DEMO_PORT" = "80" ]; then
    printf '  Adresse      : %shttp://%s/%s\n' "$G" "$lan_ip" "$N"
else
    printf '  Adresse      : %shttp://%s:%s/%s\n' "$G" "$lan_ip" "$DEMO_PORT" "$N"
fi
printf '  Identifiant  : %s%s%s\n' "$B" "$DEMO_ADMIN_USER" "$N"
printf '  Mot de passe : %s%s%s\n' "$B" "$admin_password" "$N"
printf '  Secret       : %s/admin_password (0600)\n' "$STATE_DIR"
printf '\n  À essayer : /login/ · /admin/ · /teacher/ · /designer/ · /regulation/ · /eleve/\n'
printf '\n  Données  : volumes %s (base) et %s (médias)\n' "$PGVOL" "$MEDIAVOL"
printf '  Journaux : podman logs -f %s\n' "$WEB"
printf '  Arrêt    : podman pod rm -f %s   (relancer le script repart sur les mêmes données)\n' "$POD"
printf '  Remise à zéro : podman volume rm %s %s && rm -rf %s\n' "$PGVOL" "$MEDIAVOL" "$STATE_DIR"
printf '\n  %sÀ faire pour un usage durable :%s\n' "$B" "$N"
printf '    - les conteneurs ne redémarrent pas seuls après un reboot :\n'
printf '      créez une unité systemd (podman generate systemd) ou passez\n'
printf '      au déploiement compose (deploy/compose.public.yaml).\n'
printf '    - DEMO_HOSTS vaut %s : restreignez-le au nom public.\n' "$DEMO_HOSTS"
printf '    - HTTPS et TLS : deploy/compose.public.yaml (Caddy + Let'"'"'s Encrypt).\n'

if [ "$SMOKE_FAIL" -ne 0 ]; then
    exit 1
fi
