# Encerra todos os processos iniciados pelo scripts/start_all.ps1
$RootDir = Split-Path -Parent $PSScriptRoot
$PidsFile = Join-Path $RootDir ".pids.json"

if (-not (Test-Path $PidsFile)) {
    Write-Host "Nenhum arquivo .pids.json encontrado. Nada para encerrar." -ForegroundColor Yellow
    exit 0
}

$entries = Get-Content -Path $PidsFile -Raw | ConvertFrom-Json
foreach ($entry in $entries) {
    try {
        Stop-Process -Id $entry.pid -Force -ErrorAction Stop
        Write-Host ("  [-] Encerrado {0,-22} PID={1}" -f $entry.name, $entry.pid) -ForegroundColor Cyan
    } catch {
        Write-Host ("  [!] Processo {0,-22} PID={1} já não estava ativo." -f $entry.name, $entry.pid) -ForegroundColor DarkGray
    }
}

Remove-Item -Path $PidsFile -Force
Write-Host "Todos os módulos do OrderFlow foram encerrados." -ForegroundColor Green
