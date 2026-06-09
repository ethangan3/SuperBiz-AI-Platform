param(
    [string]$OutputDir = $env:SUPERBIZ_BACKUP_DIR,
    [string]$StorageDir = $env:SUPERBIZ_STORAGE_DIR
)

if ([string]::IsNullOrWhiteSpace($OutputDir)) {
    $OutputDir = "backups"
}

if ([string]::IsNullOrWhiteSpace($StorageDir)) {
    $StorageDir = "storage"
}

if (-not (Test-Path -LiteralPath $StorageDir)) {
    throw "Storage directory does not exist: $StorageDir"
}

New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null

$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$outputPath = Join-Path $OutputDir "storage_$timestamp.zip"

Compress-Archive -LiteralPath $StorageDir -DestinationPath $outputPath -Force
Copy-Item -LiteralPath $outputPath -Destination (Join-Path $OutputDir "storage_latest.zip") -Force
Write-Host "Storage backup written to $outputPath"
