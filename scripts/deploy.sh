#!/usr/bin/env bash
# Deploys one commit of main on the production server. GitHub Actions runs it over SSH
# (.github/workflows/deploy.yml); by hand, on the server:
#
#   bash scripts/deploy.sh <full commit sha>
#
# Order: back up the database, update the code, build (the site stays up), switch, check.
# Output ends up in the public GitHub Actions log: never print container logs or .env here.
set -euo pipefail
umask 022

main() {
  cd "$(dirname "${BASH_SOURCE[0]}")/.."
  local sha="${1:-${SSH_ORIGINAL_COMMAND:-}}"
  local backups="${DEPLOY_BACKUP_DIR:-$HOME/alhidaya-deploy-backups}"
  local compose=(docker compose -f docker-compose.yml -f docker-compose.tls.yml)
  local old file

  # The commit comes from the SSH client: accept a full sha and nothing else.
  [[ "$sha" =~ ^[0-9a-f]{40}$ ]] || fail "expected a full commit sha"

  exec 9> .git/deploy.lock
  flock -w 900 9 || fail "another deployment is still running"

  git fetch --quiet origin main
  git merge-base --is-ancestor "$sha" origin/main || fail "$sha is not on main"
  [ "$(git symbolic-ref --short -q HEAD)" = main ] || fail "the server checkout is not on main"
  git diff --quiet HEAD || fail "tracked files were edited on the server; run 'git status' there"
  old="$(git rev-parse HEAD)"
  if [ "$old" != "$sha" ] && git merge-base --is-ancestor "$sha" "$old"; then
    echo "The server already has a newer commit ($old). Nothing to do."
    return
  fi

  echo "== Backing up the database"
  mkdir -p "$backups"
  chmod 700 "$backups" # the dumps hold children's and payment records
  file="$backups/$(date -u +%Y%m%d-%H%M%S)-before-${sha:0:7}.sql.gz"
  # pipefail: a failed dump stops the deployment here, before anything has changed.
  (umask 077 && "${compose[@]}" exec -T db \
    sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists' \
    < /dev/null | gzip -9 > "$file.partial") || { rm -f "$file.partial"; fail "backup failed"; }
  mv "$file.partial" "$file"
  # Keep the newest 20.
  find "$backups" -name '*-before-*.sql.gz' | sort -r | tail -n +21 | xargs -r rm -f --

  echo "== Updating $old -> $sha"
  git merge --quiet --ff-only "$sha"

  echo "== Building"
  "${compose[@]}" build --quiet

  echo "== Starting (migrations run first)"
  "${compose[@]}" up -d
  # These read bind-mounted files or cache the API's address, so a plain `up` can miss a change.
  "${compose[@]}" restart web caddy backup

  echo "== Checking"
  for _ in $(seq 30); do
    if "${compose[@]}" exec -T web wget -qO /dev/null http://127.0.0.1/api/v1/health < /dev/null 2> /dev/null; then
      docker image prune -f > /dev/null
      echo "Deployed $sha"
      return
    fi
    sleep 2
  done
  "${compose[@]}" ps
  fail "the site did not become healthy; the backup from before is $file"
}

fail() {
  echo "DEPLOY FAILED: $*" >&2
  exit 1
}

# In a function, so bash has read the whole file before git replaces it.
main "$@"
exit
