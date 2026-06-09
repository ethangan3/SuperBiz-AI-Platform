# Backup Scripts

These scripts create local backup artifacts for pilot/demo deployments.

## PostgreSQL

```powershell
powershell -ExecutionPolicy Bypass -File scripts/backup/postgres_backup.ps1
```

Output:

```text
backups/postgres_yyyyMMdd_HHmmss.dump
backups/postgres_latest.dump
```

Restore example:

```powershell
pg_restore --clean --if-exists --dbname "$env:SUPERBIZ_DATABASE_URL" backups/postgres_latest.dump
```

## Storage Documents

```powershell
powershell -ExecutionPolicy Bypass -File scripts/backup/storage_backup.ps1
```

Output:

```text
backups/storage_yyyyMMdd_HHmmss.zip
backups/storage_latest.zip
```

Restore example:

```powershell
Expand-Archive backups/storage_latest.zip storage -Force
```

## Milvus / MinIO

For local Docker deployments, Milvus data depends on etcd and MinIO volumes. For pilot use, back up:

- Milvus etcd volume.
- Milvus MinIO bucket data.
- PostgreSQL metadata.
- `storage/` uploaded documents.

Do not restore production data over an active running stack. Stop services, restore volumes/files, then start services and run health checks.
