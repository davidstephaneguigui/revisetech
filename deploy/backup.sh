#!/usr/bin/env bash
#
# Sauvegarde Revisetech : PostgreSQL, médias, vérification et copie S3 chiffrée.
#
#   bash deploy/backup.sh
#
# Appelé chaque nuit par le timer systemd utilisateur revisetech-backup.timer.
# Configuration dans ~/.config/revisetech-demo/backup.env (écrite par
# deploy/ec2-demo.sh) :
#   BACKUP_DIR, BACKUP_KEEP, BACKUP_S3_BUCKET, BACKUP_S3_PREFIX,
#   BACKUP_GPG_RECIPIENT
#
# La copie locale reste lisible par le seul compte ubuntu (chmod 600). La copie
# S3 est toujours un bundle tar.gz chiffré avec la clé publique GPG de
# BACKUP_GPG_RECIPIENT ; la clé privée ne réside jamais sur le serveur.

set -Eeuo pipefail
export PATH="$PATH:/snap/bin"

CONFIG="${BACKUP_ENV:-$HOME/.config/revisetech-demo/backup.env}"
if [ -r "$CONFIG" ]; then
    # shellcheck disable=SC1090
    . "$CONFIG"
fi

BACKUP_DIR="${BACKUP_DIR:-$HOME/backups/revisetech}"
BACKUP_KEEP="${BACKUP_KEEP:-7}"
BACKUP_S3_BUCKET="${BACKUP_S3_BUCKET:-}"
BACKUP_S3_PREFIX="${BACKUP_S3_PREFIX:-revisetech}"
BACKUP_GPG_RECIPIENT="${BACKUP_GPG_RECIPIENT:-}"

WEB=revisetech-web
DB=revisetech-db

if [ -t 1 ]; then
    B=$'\033[1m'; G=$'\033[32m'; Y=$'\033[33m'; R=$'\033[31m'; D=$'\033[2m'; N=$'\033[0m'
else
    B=''; G=''; Y=''; R=''; D=''; N=''
fi
ok()   { printf '    %s✔%s %s\n' "$G" "$N" "$1"; }
info() { printf '    %s·%s %s\n' "$D" "$N" "$1"; }
warn() { printf '    %s!%s %s\n' "$Y" "$N" "$1"; }
die()  { printf '\n%s✘ %s%s\n' "$R" "$1" "$N" >&2; exit 1; }

command -v podman >/dev/null 2>&1 || die "podman est requis."
podman container exists "$DB" >/dev/null 2>&1 || die "Le conteneur $DB n'existe pas."
podman container exists "$WEB" >/dev/null 2>&1 || die "Le conteneur $WEB n'existe pas."

if [ -n "$BACKUP_S3_BUCKET" ]; then
    command -v aws >/dev/null 2>&1 || die "aws CLI est requis pour la copie S3."
    command -v gpg >/dev/null 2>&1 || die "gpg est requis pour chiffrer la copie S3."
    [ -n "$BACKUP_GPG_RECIPIENT" ] \
        || die "BACKUP_GPG_RECIPIENT est requis pour chiffrer la sauvegarde S3."
    gpg --batch --list-keys "$BACKUP_GPG_RECIPIENT" >/dev/null 2>&1 \
        || die "Clé publique GPG introuvable pour $BACKUP_GPG_RECIPIENT."
fi

stamp=$(date -u +%Y%m%d-%H%M%S)
dest="$BACKUP_DIR/$stamp"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

mkdir -p "$dest"
chmod 700 "$BACKUP_DIR" "$dest"

info "dump PostgreSQL…"
podman exec "$DB" sh -c \
    'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' \
    >"$dest/postgres.dump"
podman exec -i "$DB" pg_restore --list <"$dest/postgres.dump" >"$tmp/restore-list.txt" \
    || die "Le dump PostgreSQL est illisible."
test -s "$tmp/restore-list.txt" || die "Le dump PostgreSQL est vide."
ok "dump PostgreSQL vérifié ($(wc -l <"$tmp/restore-list.txt") entrées)"

info "archive des médias…"
podman exec "$WEB" tar -C /app/backend/media -czf - . \
    >"$dest/media.tar.gz"
tar -tzf "$dest/media.tar.gz" >/dev/null 2>&1 \
    || die "L'archive des médias est illisible."
ok "archive des médias vérifiée"

(
    cd "$dest"
    sha256sum postgres.dump media.tar.gz >SHA256SUMS
)
ok "empreintes écrites dans $dest/SHA256SUMS"

chmod 600 "$dest/postgres.dump" "$dest/media.tar.gz" "$dest/SHA256SUMS"

printf '%s\n' "$stamp" >"$BACKUP_DIR/latest"
chmod 600 "$BACKUP_DIR/latest"

if [ -n "$BACKUP_S3_BUCKET" ]; then
    info "chiffrement du bundle pour S3 (GPG)…"
    bundle_name="revisetech-backup-$stamp.tar.gz"
    bundle="$tmp/$bundle_name"
    encrypted="$tmp/$bundle_name.gpg"
    tar -C "$dest" -czf "$bundle" postgres.dump media.tar.gz SHA256SUMS \
        || die "La création du bundle a échoué."
    gpg --batch --yes --trust-model always --cipher-algo AES256 \
        --output "$encrypted" --encrypt --recipient "$BACKUP_GPG_RECIPIENT" \
        "$bundle" \
        || die "Le chiffrement GPG de la sauvegarde a échoué."
    test -s "$encrypted" || die "Le fichier chiffré est vide."
    gpg --batch --list-packets "$encrypted" >"$tmp/packets.txt" 2>/dev/null || true
    grep -q "pubkey enc packet" "$tmp/packets.txt" \
        || die "Le fichier chiffré GPG est illisible."
    ok "bundle chiffré : $bundle_name.gpg"

    key="s3://$BACKUP_S3_BUCKET/$BACKUP_S3_PREFIX/$stamp/"
    info "copie chiffrée vers $key…"
    aws s3 cp --only-show-errors "$encrypted" "$key" \
        || die "La copie S3 a échoué."
    ok "sauvegarde chiffrée envoyée vers $key"
else
    warn "BACKUP_S3_BUCKET non défini : sauvegarde locale seulement."
fi

info "rotation locale (conserver $BACKUP_KEEP sauvegardes)…"
mapfile -t backups < <(find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d | sort -r)
if [ "${#backups[@]}" -gt "$BACKUP_KEEP" ]; then
    for old in "${backups[@]:$BACKUP_KEEP}"; do
        rm -rf "$old"
    done
fi
ok "sauvegardes locales : $(find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d | wc -l)"

printf '\n%sSauvegarde terminée : %s%s\n' "$B" "$dest" "$N"
