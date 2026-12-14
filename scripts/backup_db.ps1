<#
.SYNOPSIS
    Sao lưu PostgreSQL (MappingMemory, HistoricalQuote, NormCatalog, Projects/BOQ) từ Docker container me_postgres.

.DESCRIPTION
    Chạy pg_dump định dạng custom (-Fc, có nén) ra thư mục cục bộ hoặc thư mục đồng bộ Google Drive,
    kiểm tra dung lượng file hợp lệ và tự động xoay vòng bản sao lưu cũ.

.EXAMPLE
    .\scripts\backup_db.ps1
    .\scripts\backup_db.ps1 -BackupDir "G:\My Drive\MandE_Backups" -KeepDays 30

    # Đăng ký chạy tự động 18:00 hằng ngày trên Windows Task Scheduler:
    # schtasks /Create /SC DAILY /TN "MandE_DB_Backup" /TR "powershell.exe -NoProfile -ExecutionPolicy Bypass -File C:\Users\admin\Documents\MandE\scripts\backup_db.ps1" /ST 18:00 /F
#>
[CmdletBinding()]
param(
    [string]$BackupDir = (Join-Path (Split-Path -Parent $PSScriptRoot) "backups"),
    [int]$KeepDays = 14,
    [int]$MinKeepCount = 3,
    [string]$EnvFile = (Join-Path (Split-Path -Parent $PSScriptRoot) ".env")
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot

# Load POSTGRES_USER and POSTGRES_DB from .env if present
$PgUser = "me_user"
$PgDb = "me_boq_db"
if (Test-Path $EnvFile) {
    Get-Content $EnvFile | ForEach-Object {
        $line = $_.Trim()
        if (-not $line -or $line.StartsWith("#")) { return }
        $parts = $line -split "=", 2
        if ($parts.Length -eq 2) {
            $k = $parts[0].Trim()
            $v = $parts[1].Trim().Trim('"').Trim("'")
            if ($k -eq "POSTGRES_USER" -and $v) { $PgUser = $v }
            if ($k -eq "POSTGRES_DB" -and $v) { $PgDb = $v }
        }
    }
}

if (-not (Test-Path $BackupDir)) {
    New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null
}

$Timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$OutFile = Join-Path $BackupDir "${PgDb}_${Timestamp}.dump"

Write-Host "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] Bắt đầu sao lưu DB '$PgDb' (user='$PgUser') -> $OutFile"

Push-Location $ProjectRoot
try {
    $proc = Start-Process -FilePath "docker" `
        -ArgumentList @("compose", "exec", "-T", "postgres", "pg_dump", "-U", $PgUser, "-d", $PgDb, "-Fc") `
        -NoNewWindow -Wait -PassThru `
        -RedirectStandardOutput $OutFile `
        -RedirectStandardError "$OutFile.err"

    if ($proc.ExitCode -ne 0) {
        $errMsg = if (Test-Path "$OutFile.err") { Get-Content "$OutFile.err" -Raw } else { "Unknown pg_dump error" }
        Remove-Item -Path $OutFile, "$OutFile.err" -Force -ErrorAction SilentlyContinue
        throw "pg_dump thất bại (exit code $($proc.ExitCode)): $errMsg"
    }
    Remove-Item -Path "$OutFile.err" -Force -ErrorAction SilentlyContinue
}
finally {
    Pop-Location
}

$info = Get-Item $OutFile
if ($info.Length -lt 100) {
    Remove-Item -Path $OutFile -Force -ErrorAction SilentlyContinue
    throw "File sao lưu không hợp lệ (kích thước quá nhỏ: $($info.Length) bytes)."
}

$sizeKb = [Math]::Round($info.Length / 1KB, 2)
Write-Host "[OK] Sao lưu thành công: $OutFile ($sizeKb KB)"

# Xoay vòng bản cũ (giữ tối thiểu $MinKeepCount bản gần nhất)
$allDumps = Get-ChildItem -Path $BackupDir -Filter "${PgDb}_*.dump" | Sort-Object LastWriteTime -Descending
if ($allDumps.Count -gt $MinKeepCount) {
    $cutoff = (Get-Date).AddDays(-$KeepDays)
    $toDelete = $allDumps | Select-Object -Skip $MinKeepCount | Where-Object { $_.LastWriteTime -lt $cutoff }
    foreach ($old in $toDelete) {
        Remove-Item -Path $old.FullName -Force
        Write-Host "[CLEANUP] Đã xóa bản cũ: $($old.Name)"
    }
}

Write-Host "Hướng dẫn khôi phục (restore): docker compose exec -T postgres pg_restore -U $PgUser -d $PgDb --clean --if-exists < `"$OutFile`""
