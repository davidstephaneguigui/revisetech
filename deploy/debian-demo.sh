#!/usr/bin/env bash
#
# Test d'installation Revisetech sur Debian, en root, hors AWS.
#
#   sudo bash deploy/debian-demo.sh
#
# Même séquence que deploy/ec2-demo.sh (Podman, PostgreSQL, Django sur :8000,
# compte admin), avec quatre différences :
#   - pas de sudo, le script tourne déjà en root ;
#   - pas de métadonnées EC2 ni de groupe de sécurité : tout est local ;
#   - la construction utilise le réseau hôte, et la pile bascule d'elle-même en
#     réseau hôte si l'environnement refuse les espaces de noms réseau
#     (VM sans /dev/net/tun, message « pasta failed ») ;
#   - une dernière étape vérifie que les URL répondent vraiment.
#
# Forcer un mode réseau : DEMO_NETWORK=host|bridge|auto (défaut auto).
#
# C'est un script de recette, pas le script de démonstration client.
# Les données vivent dans deux volumes nommés et survivent aux relances.

set -Eeuo pipefail

DEMO_PORT="${DEMO_PORT:-8000}"
DEMO_ADMIN_USER="${DEMO_ADMIN_USER:-admin}"

POD=revisetech-demo
WEB=revisetech-web
DB=revisetech-db
IMAGE=localhost/revisetech:demo
DB_NAME=revisetech
DB_USER=revisetech
PGVOL=revisetech-demo-pgdata
MEDIAVOL=revisetech-demo-media
STATE_DIR="${DEMO_STATE_DIR:-${HOME:-/root}/.local/state/revisetech-demo}"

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
    if command -v podman >/dev/null 2>&1 && podman container exists "$WEB" >/dev/null 2>&1; then
        printf '%sDernières lignes du conteneur web :%s\n' "$D" "$N" >&2
        podman logs --tail 30 "$WEB" 2>&1 | sed 's/^/    /' >&2 || true
    fi
    printf '\nNettoyage : podman pod rm -f %s\n' "$POD" >&2
    printf 'Données conservées dans les volumes.\n' >&2
    printf 'Si l’échec vient de l’authentification PostgreSQL, réinitialisez :\n' >&2
    printf '  podman volume rm %s %s && rm -f %s/db_password %s/admin_password\n' \
        "$PGVOL" "$MEDIAVOL" "$STATE_DIR" "$STATE_DIR" >&2
}
trap on_error ERR

# --- Utilitaires -------------------------------------------------------------

random_hex() {
    local bytes=${1:-24}
    if command -v openssl >/dev/null 2>&1; then
        openssl rand -hex "$bytes"
    else
        od -An -tx1 -N "$bytes" /dev/urandom | tr -d ' \n'
    fi
}

# Crée un volume nommé s'il manque : c'est lui qui rend la base persistante
# d'un démarrage à l'autre, y compris quand le pod est recréé par le repli
# réseau ci-dessous.
ensure_volume() {
    if podman volume exists "$1" >/dev/null 2>&1; then
        info "volume $1 déjà présent, données conservées"
    else
        podman volume create "$1" >/dev/null
        info "volume $1 créé"
    fi
}

# Les secrets sont tirés une seule fois et gardés hors du dépôt, en 0600.
# POSTGRES_PASSWORD ne s'applique qu'au premier initdb : sur un volume déjà
# initialisé, un mot de passe régénéré à chaque exécution ne correspondrait
# plus au rôle stocké.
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

# Se connecte réellement avec le compte de démonstration : CSRF, cookie de
# session, mot de passe. C'est le chemin exact que suivra le client.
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
        --data-urlencode "password=$DEMO_ADMIN_PASSWORD" \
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
    die "Ce script de test doit tourner en root : sudo bash deploy/debian-demo.sh"
fi
ok "exécution en root"

command -v apt-get >/dev/null 2>&1 || die "apt-get attendu (Debian ou Ubuntu)."
ok "gestionnaire de paquets : apt-get"

if [ -r /etc/os-release ]; then
    # shellcheck disable=SC1091
    . /etc/os-release
    ok "système : ${PRETTY_NAME:-inconnu}"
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

# --- 2. Paquets --------------------------------------------------------------

step "Installation de Podman et de curl"

export DEBIAN_FRONTEND=noninteractive
missing=''
command -v podman >/dev/null 2>&1 || missing="$missing podman"
command -v curl >/dev/null 2>&1 || missing="$missing curl"
command -v openssl >/dev/null 2>&1 || missing="$missing openssl"

if [ -n "$missing" ]; then
    info "apt-get install${missing}, quelques dizaines de secondes…"
    apt-get update -qq
    # shellcheck disable=SC2086
    apt-get install -y -qq $missing >/dev/null
fi

command -v podman >/dev/null 2>&1 || die "Podman n'a pas pu être installé."
command -v curl >/dev/null 2>&1 || die "curl n'a pas pu être installé."
ok "Podman $(podman --version | awk '{print $3}')"

podman info >/dev/null 2>&1 || die "Podman ne démarre pas (stockage ou réseau non initialisé)."
ok "le moteur Podman répond"

# Podman rootful route les paquets vers le pont des conteneurs : sans ce
# réglage, le port publié répond en localhost mais pas depuis une autre
# machine du réseau.
if [ "$(cat /proc/sys/net/ipv4/ip_forward)" != "1" ]; then
    sysctl -w net.ipv4.ip_forward=1 >/dev/null
    info "net.ipv4.ip_forward activé pour la durée du test"
fi
ok "routage vers les conteneurs actif"

# --- 3. Dépôt ----------------------------------------------------------------

step "Localisation du code"

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO_DIR=$(dirname "$SCRIPT_DIR")

if [ ! -f "$REPO_DIR/backend/manage.py" ] || [ ! -f "$REPO_DIR/deploy/Containerfile" ]; then
    die "Code introuvable à côté du script : lancez-le depuis le dépôt
    cd revisetech && sudo bash deploy/debian-demo.sh"
fi
ok "code trouvé dans $REPO_DIR"

# --- 4. Image ----------------------------------------------------------------

step "Construction de l'image (3 à 6 minutes, c'est normal)"

info "Node compile l'interface élève, puis Python installe Django et collecte les fichiers statiques."
info "les images de base sont téléchargées au premier lancement."
info "construction en réseau hôte : npm a besoin de sortir, sans espace de noms réseau."
revision=$(cd "$REPO_DIR" && git rev-parse --short HEAD 2>/dev/null || echo demo)
(cd "$REPO_DIR" && podman build \
    --network host \
    --format docker \
    --build-arg "GIT_SHA=$revision" \
    -f deploy/Containerfile \
    -t "$IMAGE" .) || die "La construction a échoué (voir les lignes ci-dessus)."
podman image exists "$IMAGE" || die "L'image n'est pas présente après la construction."
ok "image prête : $IMAGE ($revision)"

# --- 5. Pile applicative -----------------------------------------------------

step "Démarrage de PostgreSQL et de Django"

secret_key=$(random_hex)
db_password=$(secret_file db_password)
if [ -n "${DEMO_ADMIN_PASSWORD:-}" ]; then
    admin_password=$DEMO_ADMIN_PASSWORD
    info "mot de passe administrateur imposé par DEMO_ADMIN_PASSWORD"
else
    admin_password=$(secret_file admin_password 12)
fi

# Les volumes sont créés avant le pod : le repli réseau peut recréer le pod,
# pas les données.
ensure_volume "$PGVOL"
ensure_volume "$MEDIAVOL"

# Démarre la pile dans un mode réseau donné. Retourne 1 si l'environnement
# refuse (pasta sans /dev/net/tun, pont indisponible, port occupé…), pour que
# l'appelant puisse tenter le mode suivant.
start_stack() {
    local mode=$1 internal_port=$DEMO_PORT i container running
    local publish=()
    if [ "$mode" = "bridge" ]; then
        publish=(--publish "${DEMO_PORT}:8000")
        internal_port=8000
    fi

    info "réseau $mode, port ${DEMO_PORT}"
    podman pod create --name "$POD" --network "$mode" "${publish[@]}" >/dev/null || return 1

    podman run -d --pod "$POD" --name "$DB" \
        -e POSTGRES_DB="$DB_NAME" \
        -e POSTGRES_USER="$DB_USER" \
        -e POSTGRES_PASSWORD="$db_password" \
        -v "${PGVOL}:/var/lib/postgresql/data" \
        docker.io/library/postgres:17-alpine >/dev/null || return 1
    info "PostgreSQL lancé, données dans le volume $PGVOL"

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
        -e PORT="$internal_port" \
        -e GUNICORN_WORKERS=3 \
        -e FORWARDED_ALLOW_IPS=127.0.0.1 \
        -v "${MEDIAVOL}:/app/backend/media" \
        "$IMAGE" >/dev/null || return 1

    info "attente de /healthz (jusqu'à 3 minutes)…"
    for i in $(seq 1 90); do
        if curl -fsS --max-time 2 "http://127.0.0.1:${DEMO_PORT}/healthz" >/dev/null 2>&1; then
            if [ -t 1 ]; then printf '\r\033[K'; fi
            return 0
        fi
        # Un conteneur arrêté ne reviendra pas : inutile d'attendre 3 minutes.
        for container in "$DB" "$WEB"; do
            running=$(podman container inspect -f '{{.State.Running}}' "$container" 2>/dev/null || echo false)
            if [ "${running:-false}" != "true" ]; then
                if [ -t 1 ]; then printf '\r\033[K'; fi
                return 1
            fi
        done
        if [ -t 1 ]; then
            printf '\r    %s·%s attente %ds…' "$D" "$N" "$((i * 2))"
        fi
        sleep 2
    done
    if [ -t 1 ]; then printf '\r\033[K'; fi
    return 1
}

case "${DEMO_NETWORK:-auto}" in
    host) modes=(host) ;;
    bridge) modes=(bridge) ;;
    *)
        if [ ! -e /dev/net/tun ]; then
            info "/dev/net/tun absent : espaces de noms réseau impossibles, réseau hôte."
            modes=(host)
        else
            modes=(bridge host)
        fi
        ;;
esac

if podman pod exists "$POD" >/dev/null 2>&1; then
    info "un pod $POD existait : il est supprimé, les volumes restent en place."
    podman pod rm -f "$POD" >/dev/null 2>&1 || true
fi

started=0
NET_MODE=''
for mode in "${modes[@]}"; do
    if start_stack "$mode"; then
        started=1
        NET_MODE=$mode
        break
    fi
    warn "échec en réseau $mode, la pile est supprimée puis retentée autrement"
    podman pod rm -f "$POD" >/dev/null 2>&1 || true
done

if [ "$started" -ne 1 ]; then
    die "Aucun mode réseau n'a fonctionné. Journaux : podman logs $WEB
Si l'erreur mentionne pasta ou /dev/net/tun, l'environnement interdit les
espaces de noms réseau : relancez avec DEMO_NETWORK=host."
fi

if [ "$NET_MODE" = "host" ]; then
    ok "Django répond sur le port ${DEMO_PORT} (réseau hôte)"
else
    ok "Django répond sur le port ${DEMO_PORT} (réseau pont, port publié)"
fi

# --- 6. Compte de démonstration ----------------------------------------------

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

if not user.check_password(password):
    raise SystemExit("    échec : le mot de passe n'a pas été enregistré")
attendu = set(default_roles("Administrateur"))
manquants = attendu - set(user.groups.values_list("name", flat=True))
if manquants:
    raise SystemExit(f"    échec : groupes manquants {sorted(manquants)}")
print("    mot de passe et rôles vérifiés")
PY

ok "compte prêt et vérifié"

# --- 7. Tests de fumée -------------------------------------------------------

step "Vérification des pages (sans navigateur)"

check_url "http://127.0.0.1:${DEMO_PORT}/healthz"
check_url "http://127.0.0.1:${DEMO_PORT}/login/"
check_url "http://127.0.0.1:${DEMO_PORT}/static/css/main.css"
check_url "http://127.0.0.1:${DEMO_PORT}/admin/login/"
check_login

# --- Résultat ----------------------------------------------------------------

lan_ip=$(hostname -I 2>/dev/null | awk '{print $1}' || true)

printf '\n%s════════════════════════════════════════════════════════════════%s\n' "$B" "$N"
if [ "$SMOKE_FAIL" -eq 0 ]; then
    printf '  %sInstallation vérifiée : tout répond%s\n' "$G" "$N"
else
    printf '  %sInstallation en place, %d test(s) en échec%s\n' "$Y" "$SMOKE_FAIL" "$N"
fi
printf '%s════════════════════════════════════════════════════════════════%s\n' "$B" "$N"
printf '  Adresse      : %shttp://localhost:%s%s\n' "$G" "$DEMO_PORT" "$N"
if [ -n "${lan_ip:-}" ] && [ "$lan_ip" != "127.0.0.1" ]; then
    printf '                 http://%s:%s\n' "$lan_ip" "$DEMO_PORT"
fi
printf '  Identifiant  : %s%s%s\n' "$B" "$DEMO_ADMIN_USER" "$N"
printf '  Mot de passe : %s%s%s\n' "$B" "$admin_password" "$N"
printf '\n  À essayer : /login/ · /admin/ · /teacher/ · /designer/ · /regulation/ · /eleve/\n'
printf '\n  Journaux : podman logs -f %s\n' "$WEB"
printf '  Arrêt    : podman pod rm -f %s   (relancer le script repart sur les mêmes données)\n' "$POD"
printf '  Données  : volumes %s (base) et %s (médias)\n' "$PGVOL" "$MEDIAVOL"
printf '  Remise à zéro : podman volume rm %s %s && rm -f %s/db_password %s/admin_password\n' \
    "$PGVOL" "$MEDIAVOL" "$STATE_DIR" "$STATE_DIR"
if [ "${NET_MODE:-}" = "host" ]; then
    printf '\n  Réseau hôte (environnement sans /dev/net/tun) : PostgreSQL écoute aussi\n'
    printf '  sur le port 5432 de cette machine. Ne pas exposer ce port au réseau.\n'
fi
if [ -n "${lan_ip:-}" ] && [ "$lan_ip" != "127.0.0.1" ]; then
    printf '\n  Depuis une autre machine, si le port reste fermé : ufw allow %s/tcp\n' "$DEMO_PORT"
fi

if [ "$SMOKE_FAIL" -ne 0 ]; then
    exit 1
fi
