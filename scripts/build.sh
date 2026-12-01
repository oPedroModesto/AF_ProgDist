#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="${ROOT_DIR}/.venv/bin/python"
if [[ ! -x "$PYTHON" ]]; then
  PYTHON="python3"
fi

PROTO_DIR="${ROOT_DIR}/proto"
OUT_DIR="${ROOT_DIR}/shared/generated"
mkdir -p "$OUT_DIR"

echo "[BUILD] Compilando contratos gRPC (.proto) com ${PYTHON} ..."
"$PYTHON" -m grpc_tools.protoc \
  -I "$PROTO_DIR" \
  --python_out="$OUT_DIR" \
  --grpc_python_out="$OUT_DIR" \
  "${PROTO_DIR}/auth.proto" \
  "${PROTO_DIR}/orders.proto"

echo "[BUILD] Stubs gRPC gerados com sucesso em shared/generated/"
