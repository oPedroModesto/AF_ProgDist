"""API Gateway (FastAPI) + Interface Web do OrderFlow Distributed.

Recebe requisições HTTP/REST do navegador, autentica via gRPC (AuthService),
orquestra operações de catálogo/pedidos via gRPC (OrdersService) e expõe o
painel de observabilidade dos eventos distribuídos (ZeroMQ -> Notification Worker).
"""

import logging
import socket
from pathlib import Path
from typing import List

import grpc
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import shared.proto_loader  # noqa: F401
import auth_pb2
import auth_pb2_grpc
import orders_pb2
import orders_pb2_grpc
from services.notification_worker import db as audit_db
from shared.config import (
    AUTH_GRPC_TARGET,
    GATEWAY_HOST,
    GATEWAY_PORT,
    ORDERS_GRPC_TARGET,
    ZMQ_BROKER_HOST,
    ZMQ_EVENTS_IN_PORT,
    ZMQ_TASKS_IN_PORT,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [API-GATEWAY] %(levelname)s %(message)s",
)
logger = logging.getLogger("gateway")

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(
    title="OrderFlow Distributed — API Gateway",
    version="1.0.0",
    description="Gateway HTTP/REST conectado via gRPC aos microsserviços Auth e Orders e observabilidade ZeroMQ.",
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _auth_stub() -> tuple[grpc.Channel, auth_pb2_grpc.AuthServiceStub]:
    channel = grpc.insecure_channel(AUTH_GRPC_TARGET)
    return channel, auth_pb2_grpc.AuthServiceStub(channel)


def _orders_stub() -> tuple[grpc.Channel, orders_pb2_grpc.OrdersServiceStub]:
    channel = grpc.insecure_channel(ORDERS_GRPC_TARGET)
    return channel, orders_pb2_grpc.OrdersServiceStub(channel)


def _tcp_open(host: str, port: int, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _serialize_order(o: orders_pb2.Order) -> dict:
    return {
        "id": o.id,
        "user_id": o.user_id,
        "user_email": o.user_email,
        "status": o.status,
        "total_amount": o.total_amount,
        "payment_method": o.payment_method,
        "processed_by": o.processed_by,
        "notes": o.notes,
        "created_at": o.created_at,
        "updated_at": o.updated_at,
        "items": [
            {
                "product_id": i.product_id,
                "product_name": i.product_name,
                "quantity": i.quantity,
                "unit_price": i.unit_price,
            }
            for i in o.items
        ],
    }


# ---------- Modelos Pydantic ----------


class RegisterBody(BaseModel):
    name: str = Field(..., min_length=2)
    email: str = Field(..., min_length=4)
    password: str = Field(..., min_length=4)


class LoginBody(BaseModel):
    email: str
    password: str


class OrderItemBody(BaseModel):
    product_id: int
    quantity: int = Field(..., gt=0)


class CreateOrderBody(BaseModel):
    payment_method: str = Field(default="PIX")
    items: List[OrderItemBody]


# ---------- Dependência de Autenticação via gRPC ----------


def get_current_user(authorization: str = Header(default="")) -> dict:
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Cabeçalho Authorization Bearer ausente.")
    token = authorization.removeprefix("Bearer ").strip()
    channel, stub = _auth_stub()
    try:
        res = stub.ValidateToken(auth_pb2.ValidateTokenRequest(token=token), timeout=3.0)
    except grpc.RpcError as exc:
        logger.error("Falha gRPC ao validar token: %s", exc)
        raise HTTPException(status_code=503, detail="AuthService (gRPC) indisponível.")
    finally:
        channel.close()

    if not res.valid:
        raise HTTPException(status_code=401, detail=res.message or "Token inválido.")
    return {
        "id": res.user.id,
        "name": res.user.name,
        "email": res.user.email,
        "role": res.user.role,
    }


# ---------- Rotas Web & API ----------


@app.get("/")
def serve_index():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.post("/api/auth/register")
def register(body: RegisterBody):
    channel, stub = _auth_stub()
    try:
        res = stub.Register(
            auth_pb2.RegisterRequest(name=body.name, email=body.email, password=body.password),
            timeout=3.0,
        )
    except grpc.RpcError:
        raise HTTPException(status_code=503, detail="AuthService (gRPC) indisponível.")
    finally:
        channel.close()

    if not res.success:
        raise HTTPException(status_code=400, detail=res.message)
    return {
        "message": res.message,
        "token": res.token,
        "user": {
            "id": res.user.id,
            "name": res.user.name,
            "email": res.user.email,
            "role": res.user.role,
        },
    }


@app.post("/api/auth/login")
def login(body: LoginBody):
    channel, stub = _auth_stub()
    try:
        res = stub.Login(
            auth_pb2.LoginRequest(email=body.email, password=body.password),
            timeout=3.0,
        )
    except grpc.RpcError:
        raise HTTPException(status_code=503, detail="AuthService (gRPC) indisponível.")
    finally:
        channel.close()

    if not res.success:
        raise HTTPException(status_code=401, detail=res.message)
    return {
        "message": res.message,
        "token": res.token,
        "user": {
            "id": res.user.id,
            "name": res.user.name,
            "email": res.user.email,
            "role": res.user.role,
        },
    }


@app.get("/api/auth/me")
def me(user: dict = Depends(get_current_user)):
    return {"user": user}


@app.get("/api/products")
def list_products():
    channel, stub = _orders_stub()
    try:
        res = stub.ListProducts(orders_pb2.Empty(), timeout=3.0)
    except grpc.RpcError:
        raise HTTPException(status_code=503, detail="OrdersService (gRPC) indisponível.")
    finally:
        channel.close()

    return {
        "products": [
            {
                "id": p.id,
                "sku": p.sku,
                "name": p.name,
                "description": p.description,
                "price": p.price,
                "stock": p.stock,
            }
            for p in res.products
        ]
    }


@app.post("/api/orders", status_code=201)
def create_order(body: CreateOrderBody, user: dict = Depends(get_current_user)):
    channel, stub = _orders_stub()
    try:
        req = orders_pb2.CreateOrderRequest(
            user_id=user["id"],
            user_email=user["email"],
            payment_method=body.payment_method,
            items=[
                orders_pb2.OrderItemInput(product_id=i.product_id, quantity=i.quantity)
                for i in body.items
            ],
        )
        res = stub.CreateOrder(req, timeout=5.0)
    except grpc.RpcError:
        raise HTTPException(status_code=503, detail="OrdersService (gRPC) indisponível.")
    finally:
        channel.close()

    if not res.success:
        raise HTTPException(status_code=400, detail=res.message)
    return {"message": res.message, "order": _serialize_order(res.order)}


@app.get("/api/orders")
def list_orders(user: dict = Depends(get_current_user)):
    channel, stub = _orders_stub()
    try:
        res = stub.ListOrders(
            orders_pb2.ListOrdersRequest(
                user_id=user["id"],
                include_all=(user.get("role") == "admin"),
            ),
            timeout=3.0,
        )
    except grpc.RpcError:
        raise HTTPException(status_code=503, detail="OrdersService (gRPC) indisponível.")
    finally:
        channel.close()

    return {"orders": [_serialize_order(o) for o in res.orders]}


@app.get("/api/orders/{order_id}")
def get_order(order_id: int, user: dict = Depends(get_current_user)):
    channel, stub = _orders_stub()
    try:
        res = stub.GetOrder(orders_pb2.GetOrderRequest(order_id=order_id), timeout=3.0)
    except grpc.RpcError:
        raise HTTPException(status_code=503, detail="OrdersService (gRPC) indisponível.")
    finally:
        channel.close()

    if not res.success:
        raise HTTPException(status_code=404, detail=res.message)
    if user.get("role") != "admin" and res.order.user_id != user["id"]:
        raise HTTPException(status_code=403, detail="Acesso negado a este pedido.")
    return {"order": _serialize_order(res.order)}


@app.get("/api/events")
def list_events(limit: int = 30):
    return {"events": audit_db.list_recent_events(limit=min(limit, 100))}


@app.get("/api/health")
def health():
    nodes = {}

    # Auth gRPC
    ch_a, stub_a = _auth_stub()
    try:
        r = stub_a.HealthCheck(auth_pb2.Empty(), timeout=1.5)
        nodes["auth_service"] = {"status": r.status, "node_id": r.node_id, "protocol": "gRPC", "target": AUTH_GRPC_TARGET}
    except grpc.RpcError:
        nodes["auth_service"] = {"status": "DOWN", "node_id": "-", "protocol": "gRPC", "target": AUTH_GRPC_TARGET}
    finally:
        ch_a.close()

    # Orders gRPC
    ch_o, stub_o = _orders_stub()
    try:
        r = stub_o.HealthCheck(orders_pb2.Empty(), timeout=1.5)
        nodes["orders_service"] = {"status": r.status, "node_id": r.node_id, "protocol": "gRPC", "target": ORDERS_GRPC_TARGET}
    except grpc.RpcError:
        nodes["orders_service"] = {"status": "DOWN", "node_id": "-", "protocol": "gRPC", "target": ORDERS_GRPC_TARGET}
    finally:
        ch_o.close()

    # ZMQ Broker
    zmq_ok = _tcp_open(ZMQ_BROKER_HOST, ZMQ_EVENTS_IN_PORT) and _tcp_open(ZMQ_BROKER_HOST, ZMQ_TASKS_IN_PORT)
    nodes["zmq_broker"] = {
        "status": "UP" if zmq_ok else "DOWN",
        "protocol": "ZeroMQ (PUB/SUB + PUSH/PULL)",
        "target": f"{ZMQ_BROKER_HOST}:{ZMQ_EVENTS_IN_PORT}/{ZMQ_TASKS_IN_PORT}",
    }

    overall = "UP" if all(n["status"] == "UP" for n in nodes.values()) else "DEGRADED"
    return {"gateway": "UP", "overall": overall, "nodes": nodes}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("services.gateway.main:app", host=GATEWAY_HOST, port=GATEWAY_PORT, reload=False)
