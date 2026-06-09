from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from backend.app.core.config import get_settings
from backend.app.schemas.system import BackupArtifact, BackupStatusReport


POSTGRES_PATTERNS = ("postgres_*.dump", "postgres_*.sql", "postgres_*.sql.gz", "postgres_*.zip")
STORAGE_PATTERNS = ("storage_*.zip", "storage_*.tar.gz")


def artifact_from_path(path: Path) -> BackupArtifact:
    stat = path.stat()
    return BackupArtifact(
        name=path.name,
        path=str(path),
        size_bytes=stat.st_size,
        modified_at=datetime.fromtimestamp(stat.st_mtime, tz=UTC),
    )


def latest_matching_file(directory: Path, patterns: tuple[str, ...]) -> BackupArtifact | None:
    files: list[Path] = []
    for pattern in patterns:
        files.extend(path for path in directory.glob(pattern) if path.is_file())
    if not files:
        return None
    files.sort(key=lambda item: item.stat().st_mtime, reverse=True)
    return artifact_from_path(files[0])


def build_backup_status() -> BackupStatusReport:
    """Inspect local backup files and return a safe status report."""
    settings = get_settings()
    backup_dir = Path(settings.backup_dir)
    warnings: list[str] = []

    if not backup_dir.exists():
        warnings.append("Backup directory does not exist.")
        postgres_latest = None
        storage_latest = None
    elif not backup_dir.is_dir():
        warnings.append("Backup path exists but is not a directory.")
        postgres_latest = None
        storage_latest = None
    else:
        postgres_latest = latest_matching_file(backup_dir, POSTGRES_PATTERNS)
        storage_latest = latest_matching_file(backup_dir, STORAGE_PATTERNS)
        if postgres_latest is None:
            warnings.append("No PostgreSQL backup artifact found.")
        if storage_latest is None:
            warnings.append("No storage documents backup artifact found.")

    status = "ok" if not warnings else "warn"
    return BackupStatusReport(
        status=status,
        backup_dir=str(backup_dir),
        checked_at=datetime.now(UTC),
        postgres_latest=postgres_latest,
        storage_latest=storage_latest,
        warnings=warnings,
        commands={
            "postgres_backup": "powershell -ExecutionPolicy Bypass -File scripts/backup/postgres_backup.ps1",
            "storage_backup": "powershell -ExecutionPolicy Bypass -File scripts/backup/storage_backup.ps1",
            "postgres_restore": "pg_restore --clean --if-exists --dbname \"$env:SUPERBIZ_DATABASE_URL\" backups/postgres_latest.dump",
            "storage_restore": "Expand-Archive backups/storage_latest.zip storage -Force",
        },
    )
