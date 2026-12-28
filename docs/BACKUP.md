# MEDIA FORGE — Backup and Recovery Runbook

Status: procedure documented, **not scheduled** in Phase 2 (no infrastructure
was purchased). Targets: RPO 24 h, RTO 4 h; run a restore drill before release.

## What must be backed up

- PostgreSQL metadata (`pg_dump`): projects, assets, jobs, events, workflows,
  users, sessions.
- Object storage: uploaded assets and generated deliverables (content-addressed
  under `assets/<sha[:2]>/<sha>`).
- Configuration: environment template (no secrets in backups) and the Remotion
  project with its Chrome Headless Shell; WhisperX model files.

## Backup procedure (manual, production)

```bash
export MEDIAFORGE_DATABASE_URL="postgresql://..."   # production secret
export MEDIAFORGE_STORAGE_ROOT="/var/lib/mediaforge/storage"
export MEDIAFORGE_BACKUP_DIR="/var/backups/mediaforge"
bash scripts/backup.sh
```

`scripts/backup.sh` writes `postgres.sql`, `objects.tar.gz` and `SHA256SUMS`
into a timestamped directory. Copy that directory to a second location
(object storage/replication or offline media). Keep at least 7 daily and 4
weekly backups, and encrypt them at rest.

## Restore procedure

1. Stop the API and the worker.
2. Create an empty database and restore:
   `psql "$DATABASE_URL" -f backups/<stamp>/postgres.sql`.
3. Restore objects:
   `tar -xzf backups/<stamp>/objects.tar.gz -C "$STORAGE_ROOT"`.
4. Verify checksums with `sha256sum -c SHA256SUMS` (adjust paths).
5. Run `alembic upgrade head` (no-op if the dump already matches the schema),
   start the API, confirm `/api/v1/health`, then start the worker.
6. Spot-check a project, an asset download and a completed workflow; record the
   restore time against the RTO target.

## Retention and deletion

`MEDIAFORGE_RETENTION_DAYS=0` keeps outputs forever. When configured, only
output assets older than N days are eligible; deletion requires an
authenticated `/admin/retention/apply` call after a dry-run. Uploaded source
assets are never deleted automatically.

## Known limitations

- Backups are not automated or monitored in Phase 2; scheduling and monitoring
  belong to the deployment phase.
- Object storage versioning/replication depends on the chosen provider.
- No point-in-time recovery beyond the last dump (RPO 24 h target).
