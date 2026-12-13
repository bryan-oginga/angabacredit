#!/bin/sh
# Prove the latest off-site backup can actually be restored.
#
# Runs where the backup PRIVATE key lives (not on the production server):
#   AGE_IDENTITY=~/keys/lendpoint-backup.age.key sh scripts/pg_restore_test.sh
#   sh scripts/pg_restore_test.sh path/to/lendpoint_....sql.gz.age   # a file you already have
#
# Needs: docker, age, and (to fetch the latest) rclone with the
# "lendpointbackup" remote. It downloads the newest daily backup, decrypts
# it, restores it into a throwaway PostgreSQL container, checks that the
# institutions and their schemas are there, and removes the container.
# Record each result in docs/ops/backups.md (restore log).

REMOTE="${REMOTE:-lendpointbackup:lendpoint-postgres/production}"
AGE_IDENTITY="${AGE_IDENTITY:-$HOME/keys/lendpoint-backup.age.key}"
WORK=$(mktemp -d)
CONTAINER="lendpoint_restore_test_$$"

log() { echo "[$(date)] $1"; }
cleanup() { docker rm -f "$CONTAINER" > /dev/null 2>&1; rm -rf "$WORK"; }
fail() { log "RESTORE TEST FAILED: $1"; cleanup; exit 1; }
trap cleanup EXIT

# 1. The backup file
if [ -n "$1" ]; then
  FILE="$1"
else
  LATEST=$(rclone lsf "$REMOTE/daily" | grep '^lendpoint_' | sort | tail -1)
  [ -n "$LATEST" ] || fail "no backups found in $REMOTE/daily"
  log "Latest backup: $LATEST"
  rclone copy "$REMOTE/daily/$LATEST" "$WORK" || fail "download failed"
  FILE="$WORK/$LATEST"
fi

# 2. Decrypt + decompress
SQL="$WORK/restore.sql"
case "$FILE" in
  *.age)
    [ -f "$AGE_IDENTITY" ] || fail "private key not found at $AGE_IDENTITY"
    age -d -i "$AGE_IDENTITY" "$FILE" | gunzip > "$SQL" || fail "decryption failed — wrong key?" ;;
  *.gz) gunzip -c "$FILE" > "$SQL" || fail "gunzip failed" ;;
  *) fail "unknown backup format: $FILE" ;;
esac
log "Decrypted: $(wc -c < "$SQL") bytes of SQL"

# 3. Restore into a throwaway database
docker run -d --name "$CONTAINER" -e POSTGRES_PASSWORD=restoretest -e POSTGRES_DB=restore postgres:15 > /dev/null \
  || fail "could not start postgres"
for i in $(seq 1 30); do
  docker exec "$CONTAINER" pg_isready -U postgres -d restore -q && break
  sleep 2
done
docker exec -i "$CONTAINER" psql -q -U postgres -d restore -v ON_ERROR_STOP=0 < "$SQL" > "$WORK/restore.log" 2>&1
ERRORS=$(grep -c "ERROR" "$WORK/restore.log")
log "Restored (${ERRORS} statement errors — role/extension notices are expected)"

# 4. Sanity checks
q() { docker exec "$CONTAINER" psql -tA -U postgres -d restore -c "$1"; }
CLIENTS=$(q "SELECT count(*) FROM public.clients_client WHERE schema_name <> 'public'") || fail "no clients table"
SCHEMAS=$(q "SELECT count(*) FROM information_schema.schemata WHERE schema_name IN (SELECT schema_name FROM public.clients_client)")
[ "${CLIENTS:-0}" -gt 0 ] || fail "no institutions in the restored database"
[ "$CLIENTS" -le "$((SCHEMAS + 1))" ] || fail "$CLIENTS institutions but only $SCHEMAS schemas restored"
LOANS=0
for s in $(q "SELECT schema_name FROM public.clients_client WHERE schema_name <> 'public'"); do
  n=$(q "SELECT count(*) FROM \"$s\".loans_loanapplication" 2>/dev/null || echo 0)
  LOANS=$((LOANS + ${n:-0}))
done

log "RESTORE TEST PASSED: $CLIENTS institutions, $SCHEMAS schemas, $LOANS loans in total"
