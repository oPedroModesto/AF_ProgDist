# Compila os contratos Protocol Buffers (.proto) em stubs Python gRPC
$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $RootDir ".venv\Scripts\python.exe"
$Python = if (Test-Path $VenvPython) { $VenvPython } else { "python" }

$ProtoDir = Join-Path $RootDir "proto"
$OutDir = Join-Path $RootDir "shared\generated"

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

Write-Host "[BUILD] Compilando contratos gRPC (.proto) com $Python ..." -ForegroundColor Cyan

& $Python -m grpc_tools.protoc `
    -I "$ProtoDir" `
    --python_out="$OutDir" `
    --grpc_python_out="$OutDir" `
    "$ProtoDir\auth.proto" `
    "$ProtoDir\orders.proto"

Write-Host "[BUILD] Stubs gRPC gerados com sucesso em shared\generated\" -ForegroundColor Green
