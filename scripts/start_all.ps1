# Sobe todos os módulos distribuídos do OrderFlow sem necessidade de Docker
$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $RootDir ".venv\Scripts\python.exe"
$Python = if (Test-Path $VenvPython) { $VenvPython } else { "python" }

$LogsDir = Join-Path $RootDir "logs"
$PidsFile = Join-Path $RootDir ".pids.json"
New-Item -ItemType Directory -Force -Path $LogsDir | Out-Null

# Garante que os stubs gRPC existam antes de subir
if (-not (Test-Path (Join-Path $RootDir "shared\generated\auth_pb2_grpc.py"))) {
    & (Join-Path $PSScriptRoot "build.ps1")
}

$env:PYTHONPATH = $RootDir

function Start-Node {
    param(
        [string]$Name,
        [string[]]$ArgsList,
        [hashtable]$ExtraEnv = @{}
    )
    $prev = @{}
    foreach ($k in $ExtraEnv.Keys) {
        $prev[$k] = [System.Environment]::GetEnvironmentVariable($k, "Process")
        [System.Environment]::SetEnvironmentVariable($k, $ExtraEnv[$k], "Process")
    }

    $outLog = Join-Path $LogsDir "$Name.out.log"
    $errLog = Join-Path $LogsDir "$Name.err.log"
    $proc = Start-Process -FilePath $Python `
        -ArgumentList $ArgsList `
        -WorkingDirectory $RootDir `
        -RedirectStandardOutput $outLog `
        -RedirectStandardError $errLog `
        -WindowStyle Hidden `
        -PassThru

    foreach ($k in $ExtraEnv.Keys) {
        [System.Environment]::SetEnvironmentVariable($k, $prev[$k], "Process")
    }

    Write-Host ("  [+] {0,-22} PID={1}" -f $Name, $proc.Id) -ForegroundColor Green
    return [PSCustomObject]@{ name = $Name; pid = $proc.Id }
}

Write-Host "Iniciando módulos distribuídos do OrderFlow..." -ForegroundColor Cyan

$started = @()
$started += Start-Node -Name "zmq-broker"          -ArgsList @("-m", "services.zmq_broker.main")
Start-Sleep -Milliseconds 700
$started += Start-Node -Name "auth-service"        -ArgsList @("-m", "services.auth_service.server")
$started += Start-Node -Name "orders-service"      -ArgsList @("-m", "services.orders_service.server")
$started += Start-Node -Name "payment-worker-1"    -ArgsList @("-m", "services.payment_worker.worker") -ExtraEnv @{ WORKER_ID = "payment-worker-1" }
$started += Start-Node -Name "payment-worker-2"    -ArgsList @("-m", "services.payment_worker.worker") -ExtraEnv @{ WORKER_ID = "payment-worker-2" }
$started += Start-Node -Name "notification-worker" -ArgsList @("-m", "services.notification_worker.worker")
Start-Sleep -Milliseconds 700
$started += Start-Node -Name "api-gateway"         -ArgsList @("-m", "services.gateway.main")

$started | ConvertTo-Json | Set-Content -Path $PidsFile -Encoding UTF8

$GatewayPort = if ($env:GATEWAY_PORT) { $env:GATEWAY_PORT } else { "8000" }
Write-Host ""
Write-Host "Todos os 7 processos distribuídos estão rodando!" -ForegroundColor Green
Write-Host "  Interface Web / API Gateway: http://127.0.0.1:$GatewayPort" -ForegroundColor Yellow
Write-Host "  Documentação OpenAPI:        http://127.0.0.1:$GatewayPort/docs" -ForegroundColor Yellow
Write-Host "  Logs em tempo real:          logs\*.err.log" -ForegroundColor Cyan
Write-Host "  Para encerrar tudo:          .\scripts\stop_all.ps1" -ForegroundColor Cyan
