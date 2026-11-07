param(
    [switch]$Uninstall,
    [switch]$NoFailover
)

$ErrorActionPreference = "Stop"
$TaskName = "QremHybridWorker"
$RepoRoot = Split-Path -Parent $PSScriptRoot

if ($Uninstall) {
    $existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($existing) {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Host "[OK] Scheduled Task '$TaskName' berhasil dihapus." -ForegroundColor Green
    } else {
        Write-Host "[Info] Scheduled Task '$TaskName' tidak ditemukan." -ForegroundColor Yellow
    }
    exit 0
}

$PythonW = Join-Path $RepoRoot ".venv\Scripts\pythonw.exe"
$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$LauncherScript = Join-Path $RepoRoot "local_launcher.py"

if (Test-Path $PythonW) {
    $ExePath = $PythonW
} elseif (Test-Path $PythonExe) {
    $ExePath = $PythonExe
} else {
    throw "Python di .venv tidak ditemukan pada '$RepoRoot\.venv\Scripts'. Pastikan virtual environment sudah dibuat."
}

$LauncherArgs = "`"$LauncherScript`""
if ($NoFailover) {
    $LauncherArgs = "$LauncherArgs --no-failover"
}

$Action = New-ScheduledTaskAction `
    -Execute $ExePath `
    -Argument $LauncherArgs `
    -WorkingDirectory $RepoRoot

$Trigger = New-ScheduledTaskTrigger -AtLogOn

$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 2) `
    -ExecutionTimeLimit (New-TimeSpan -Days 0)

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Description "Menjalankan Qrem Hybrid Worker (AI Digest + Home Feed Threads + Failover Railway) otomatis saat laptop menyala." `
    -Force | Out-Null

Write-Host "[OK] Scheduled Task '$TaskName' berhasil dipasang!" -ForegroundColor Green
Write-Host "     Executable : $ExePath"
Write-Host "     Arguments  : $LauncherArgs"
Write-Host "     WorkingDir : $RepoRoot"
Write-Host "     Trigger    : Saat login Windows (-AtLogOn)"
