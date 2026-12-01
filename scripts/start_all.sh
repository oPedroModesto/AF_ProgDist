#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="${ROOT_DIR}/.venv/bin/python"
if [[ ! -x "$PYTHON" ]]; then
  PYTHON="python3"
fi

mkdir -p "${ROOT_DIR}/logs"
export PYTHONPATH="${ROOT_DIR}"

if [[ ! -f "${ROOT_DIR}/shared/generated/auth_pb2_grpc.py" ]]; then
  bash "${ROOT_DIR}/scripts/build.sh"
fi

PIDS=()
cleanup() {
  echo ""
  echo "Encerrando módulos distribuídos..."
  for pid in "${PIDS[@]}"; do
    kill "$pid" 2>/dev/null || true
  done
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

start_node() {
  local name="$1"
  shift
  "$PYTHON" "$@" > "${ROOT_DIR}/logs/${name}.log" 2>&1 &
  local pid=$!
  PIDS+=("$pid")
  echo "  [+] ${name} (PID=${pid})"
}

echo "Iniciando módulos distribuídos do OrderFlow..."
start_node "zmq-broker" -m services.zmq_broker.main
sleep 0.7
start_node "auth-service" -m services.auth_service.server
start_node "orders-service" -m services.orders_service.server
WORKER_ID="payment-worker-1" start_node "payment-worker-1" -m services.payment_worker.worker
WORKER_ID="payment-worker-2" start_node "payment-worker-2" -m services.payment_worker.worker
start_node "notification-worker" -m services.notification_worker.worker
sleep 0.7
start_node "api-gateway" -m services.gateway.main

echo ""
echo "Todos os 7 processos distribuídos estão rodando!"
echo "  Interface Web / API Gateway: http://127.0.0.1:8000"
echo "  Pressione Ctrl+C para encerrar todos os módulos."
wait
