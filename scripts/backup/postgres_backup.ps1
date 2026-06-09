param(
    [string]$OutputDir = $env:SUPERBIZ_BACKUP_DIR,
    [string]$DatabaseUrl = $env:SUPERBIZ_DATABASE_URL
)

if ([string]::IsNullOrWhiteSpace($OutputDir)) {
    $OutputDir = "backups"
}

if ([string]::IsNullOrWhiteSpace($DatabaseUrl)) {
    $DatabaseUrl = "postgresql://superbiz:superbiz_password@127.0.0.1:5432/superbiz"
}

$DatabaseUrl = $DatabaseUrl.Replace("postgresql+asyncpg://", "postgresql://")

New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null

$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$outputPath = Join-Path $OutputDir "postgres_$timestamp.dump"

pg_dump --format=custom --file $outputPath $DatabaseUrl

if ($LASTEXITCODE -ne 0) {
    throw "pg_dump failed with exit code $LASTEXITCODE"
}

Copy-Item -LiteralPath $outputPath -Destination (Join-Path $OutputDir "postgres_latest.dump") -Force
Write-Host "PostgreSQL backup written to $outputPath"
