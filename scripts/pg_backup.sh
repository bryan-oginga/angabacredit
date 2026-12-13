#!/bin/sh
# No set -e — we handle errors explicitly for better reporting

# -----------------------------
# Config
# -----------------------------
TIMESTAMP=$(date +"%Y-%m-%d_%H-%M-%S")
MONTH=$(date +"%Y-%m")
BACKUP_DIR="/backups"
TMPFILE="/tmp/lendpoint_dump_${TIMESTAMP}.sql"
REMOTE="lendpointbackup:lendpoint-postgres/production"
MIN_SIZE=10000  # Minimum valid backup size in bytes (~10KB)

# Encryption: dumps are encrypted with an age PUBLIC key before they touch the
# disk or leave the server. The private key is kept offline (see
# docs/ops/backups.md) — this server can write backups but never read them.
#   BACKUP_AGE_RECIPIENT        the public key (age1...)
#   BACKUP_REQUIRE_ENCRYPTION=1 refuse to make an unencrypted backup
if [ -n "$BACKUP_AGE_RECIPIENT" ]; then
  FILENAME="lendpoint_${TIMESTAMP}.sql.gz.age"
else
  FILENAME="lendpoint_${TIMESTAMP}.sql.gz"
fi

# Off-site retention: every backup for DAILY_DAYS days, plus the first backup
# of each month for MONTHLY_DAYS days.
DAILY_DAYS="${BACKUP_DAILY_DAYS:-30}"
MONTHLY_DAYS="${BACKUP_MONTHLY_DAYS:-400}"

log() { echo "[$(date)] $1"; }
fail() { log "ERROR: $1"; exit 1; }

log "Starting PostgreSQL backup"
log "Database: $POSTGRES_DB on $POSTGRES_HOST:${POSTGRES_PORT:-5432}"

# -----------------------------
# Auth for pg_dump (pg_dump only reads PGPASSWORD, not POSTGRES_PASSWORD)
# -----------------------------
export PGPASSWORD="$POSTGRES_PASSWORD"

# -----------------------------
# Ensure backup dir exists
# -----------------------------
mkdir -p "$BACKUP_DIR" || fail "Cannot create backup directory $BACKUP_DIR"

# -----------------------------
# Wait for DB to be ready
# -----------------------------
log "Checking database connectivity..."
RETRIES=10
until pg_isready -h db -U "$POSTGRES_USER" -d "$POSTGRES_DB" -q; do
  RETRIES=$((RETRIES - 1))
  if [ "$RETRIES" -eq 0 ]; then
    fail "Database not ready after 10 attempts — aborting backup"
  fi
  log "Database not ready, retrying in 10s... ($RETRIES attempts left)"
  sleep 10
done
log "Database is ready"

# -----------------------------
# Dump to temp file first
# -----------------------------
log "Running pg_dump..."
if ! pg_dump \
  -h db \
  -U "$POSTGRES_USER" \
  -d "$POSTGRES_DB" \
  --no-owner \
  --no-acl \
  > "$TMPFILE"; then
  rm -f "$TMPFILE"
  fail "pg_dump failed — no backup created"
fi

# -----------------------------
# Validate dump is not empty
# -----------------------------
if [ ! -s "$TMPFILE" ]; then
  rm -f "$TMPFILE"
  fail "pg_dump produced an empty file — aborting"
fi

DUMP_SIZE=$(wc -c < "$TMPFILE")
if [ "$DUMP_SIZE" -lt "$MIN_SIZE" ]; then
  rm -f "$TMPFILE"
  fail "pg_dump output too small (${DUMP_SIZE} bytes, minimum ${MIN_SIZE}) — likely corrupted, aborting"
fi

log "Dump size: ${DUMP_SIZE} bytes — looks valid"

# -----------------------------
# Compress (+ encrypt)
# -----------------------------
if [ -n "$BACKUP_AGE_RECIPIENT" ]; then
  log "Compressing and encrypting..."
  if ! gzip < "$TMPFILE" | age -r "$BACKUP_AGE_RECIPIENT" > "$BACKUP_DIR/$FILENAME"; then
    rm -f "$TMPFILE" "$BACKUP_DIR/$FILENAME"
    fail "Compression / encryption failed"
  fi
else
  if [ "$BACKUP_REQUIRE_ENCRYPTION" = "1" ]; then
    rm -f "$TMPFILE"
    fail "BACKUP_AGE_RECIPIENT is not set and encryption is required — no backup made"
  fi
  log "WARNING: BACKUP_AGE_RECIPIENT not set — this backup is NOT encrypted"
  if ! gzip < "$TMPFILE" > "$BACKUP_DIR/$FILENAME"; then
    rm -f "$TMPFILE" "$BACKUP_DIR/$FILENAME"
    fail "Compression failed"
  fi
fi
rm -f "$TMPFILE"

COMPRESSED_SIZE=$(wc -c < "$BACKUP_DIR/$FILENAME")
log "Local backup created: $FILENAME (${COMPRESSED_SIZE} bytes compressed)"

# -----------------------------
# Upload to Backblaze
# -----------------------------
log "Uploading to Backblaze B2..."
if ! rclone copy "$BACKUP_DIR/$FILENAME" "$REMOTE/daily" --progress; then
  fail "rclone upload failed — backup is still saved locally at $BACKUP_DIR/$FILENAME"
fi
log "Cloud upload successful"

# -----------------------------
# Verify it landed on Backblaze (size must match)
# -----------------------------
log "Verifying remote file..."
REMOTE_SIZE=$(rclone size --json "$REMOTE/daily/$FILENAME" 2>/dev/null | sed -n 's/.*"bytes":\([0-9]*\).*/\1/p')
if [ "$REMOTE_SIZE" = "$COMPRESSED_SIZE" ]; then
  log "Remote file verified (${REMOTE_SIZE} bytes)"
else
  log "WARNING: remote size '${REMOTE_SIZE}' doesn't match local ${COMPRESSED_SIZE} — check Backblaze manually"
fi

# -----------------------------
# Monthly copy (first backup of the month)
# -----------------------------
if ! rclone lsf "$REMOTE/monthly" 2>/dev/null | grep -q "^lendpoint_${MONTH}"; then
  if rclone copy "$BACKUP_DIR/$FILENAME" "$REMOTE/monthly"; then
    log "Kept as this month's monthly backup"
  else
    log "WARNING: could not copy the monthly backup"
  fi
fi

# -----------------------------
# Off-site retention
# -----------------------------
rclone delete --min-age "${DAILY_DAYS}d" "$REMOTE/daily" && log "Pruned daily backups older than ${DAILY_DAYS} days"
rclone delete --min-age "${MONTHLY_DAYS}d" "$REMOTE/monthly" && log "Pruned monthly backups older than ${MONTHLY_DAYS} days"

# -----------------------------
# Rotate local backups (14 days)
# -----------------------------
log "Rotating old local backups..."
find "$BACKUP_DIR" -type f -name "lendpoint_*.sql.gz*" -mtime +14 -delete
log "Old backups rotated"

log "Backup completed successfully: $FILENAME"