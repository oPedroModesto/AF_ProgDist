import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("ORDERFLOW_DATA_DIR", str(BASE_DIR / "data")))
DATA_DIR.mkdir(parents=True, exist_ok=True)

# Endereços gRPC
AUTH_GRPC_HOST = os.getenv("AUTH_GRPC_HOST", "127.0.0.1")
AUTH_GRPC_PORT = int(os.getenv("AUTH_GRPC_PORT", "50051"))
AUTH_GRPC_TARGET = f"{AUTH_GRPC_HOST}:{AUTH_GRPC_PORT}"

ORDERS_GRPC_HOST = os.getenv("ORDERS_GRPC_HOST", "127.0.0.1")
ORDERS_GRPC_PORT = int(os.getenv("ORDERS_GRPC_PORT", "50052"))
ORDERS_GRPC_TARGET = f"{ORDERS_GRPC_HOST}:{ORDERS_GRPC_PORT}"

# Endereços ZeroMQ (Broker central)
ZMQ_BROKER_HOST = os.getenv("ZMQ_BROKER_HOST", "127.0.0.1")
# Event Bus (XSUB recebe eventos de publishers; XPUB distribui para subscribers)
ZMQ_EVENTS_IN_PORT = int(os.getenv("ZMQ_EVENTS_IN_PORT", "5555"))
ZMQ_EVENTS_OUT_PORT = int(os.getenv("ZMQ_EVENTS_OUT_PORT", "5556"))
# Task Queue (PULL recebe tarefas de pagamento; PUSH distribui em round-robin aos workers)
ZMQ_TASKS_IN_PORT = int(os.getenv("ZMQ_TASKS_IN_PORT", "5557"))
ZMQ_TASKS_OUT_PORT = int(os.getenv("ZMQ_TASKS_OUT_PORT", "5558"))

ZMQ_EVENTS_PUB_ENDPOINT = f"tcp://{ZMQ_BROKER_HOST}:{ZMQ_EVENTS_IN_PORT}"
ZMQ_EVENTS_SUB_ENDPOINT = f"tcp://{ZMQ_BROKER_HOST}:{ZMQ_EVENTS_OUT_PORT}"
ZMQ_TASKS_PUSH_ENDPOINT = f"tcp://{ZMQ_BROKER_HOST}:{ZMQ_TASKS_IN_PORT}"
ZMQ_TASKS_PULL_ENDPOINT = f"tcp://{ZMQ_BROKER_HOST}:{ZMQ_TASKS_OUT_PORT}"

# API Gateway HTTP
GATEWAY_HOST = os.getenv("GATEWAY_HOST", "127.0.0.1")
GATEWAY_PORT = int(os.getenv("GATEWAY_PORT", "8000"))

# Bancos de dados isolados por microsserviço (SQLite)
AUTH_DB_PATH = os.getenv("AUTH_DB_PATH", str(DATA_DIR / "auth.db"))
ORDERS_DB_PATH = os.getenv("ORDERS_DB_PATH", str(DATA_DIR / "orders.db"))
AUDIT_DB_PATH = os.getenv("AUDIT_DB_PATH", str(DATA_DIR / "audit.db"))

# Segurança JWT
JWT_SECRET = os.getenv("JWT_SECRET", "orderflow-distributed-secret-key-2026")
JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_HOURS = int(os.getenv("JWT_EXPIRATION_HOURS", "12"))
