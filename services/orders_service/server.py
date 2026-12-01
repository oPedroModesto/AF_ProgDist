"""Servidor gRPC de Pedidos e Catálogo (OrdersService) com integração ZeroMQ."""

import json
import logging
import os
import socket
import threading
from concurrent import futures
from datetime import datetime, timezone

import grpc
import zmq

import shared.proto_loader  # noqa: F401
import orders_pb2
import orders_pb2_grpc
from services.orders_service import db
from shared.config import (
    ORDERS_GRPC_PORT,
    ZMQ_EVENTS_PUB_ENDPOINT,
    ZMQ_EVENTS_SUB_ENDPOINT,
    ZMQ_TASKS_PUSH_ENDPOINT,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [ORDERS-GRPC] %(levelname)s %(message)s",
)
logger = logging.getLogger("orders_service")

NODE_ID = os.getenv("NODE_ID", f"orders-{socket.gethostname()}-{os.getpid()}")


def _order_to_proto(order: dict) -> orders_pb2.Order:
    return orders_pb2.Order(
        id=order["id"],
        user_id=order["user_id"],
        user_email=order["user_email"],
        status=order["status"],
        total_amount=order["total_amount"],
        payment_method=order["payment_method"],
        processed_by=order["processed_by"],
        notes=order["notes"],
        created_at=order["created_at"],
        updated_at=order["updated_at"],
        items=[
            orders_pb2.OrderItem(
                product_id=i["product_id"],
                product_name=i["product_name"],
                quantity=i["quantity"],
                unit_price=i["unit_price"],
            )
            for i in order["items"]
        ],
    )


class ZMQBridge:
    """Gerencia publicação de eventos (PUB) e envio de tarefas de pagamento (PUSH)."""

    def __init__(self, ctx: zmq.Context) -> None:
        self._lock = threading.Lock()
        self._pub = ctx.socket(zmq.PUB)
        self._pub.connect(ZMQ_EVENTS_PUB_ENDPOINT)
        self._push = ctx.socket(zmq.PUSH)
        self._push.connect(ZMQ_TASKS_PUSH_ENDPOINT)
        logger.info(
            "ZMQ Bridge conectado: PUB=%s | PUSH=%s",
            ZMQ_EVENTS_PUB_ENDPOINT,
            ZMQ_TASKS_PUSH_ENDPOINT,
        )

    def dispatch_order_created(self, order: dict) -> None:
        payload = {
            "event": "order.created",
            "order_id": order["id"],
            "user_id": order["user_id"],
            "user_email": order["user_email"],
            "total_amount": order["total_amount"],
            "payment_method": order["payment_method"],
            "source_node": NODE_ID,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        raw = json.dumps(payload, ensure_ascii=False)
        with self._lock:
            self._pub.send_multipart([b"order.created", raw.encode("utf-8")])
            self._push.send_string(raw)
        logger.info("Pedido #%d enfileirado no ZMQ (PUSH) e publicado em order.created", order["id"])

    def close(self) -> None:
        self._pub.close(linger=0)
        self._push.close(linger=0)


def payment_events_listener(ctx: zmq.Context, stop_event: threading.Event) -> None:
    """Escuta eventos payment.approved e payment.rejected do Event Bus ZMQ."""
    sub = ctx.socket(zmq.SUB)
    sub.connect(ZMQ_EVENTS_SUB_ENDPOINT)
    sub.setsockopt(zmq.SUBSCRIBE, b"payment.approved")
    sub.setsockopt(zmq.SUBSCRIBE, b"payment.rejected")
    sub.setsockopt(zmq.RCVTIMEO, 500)
    logger.info("Inscrito em eventos payment.* via %s", ZMQ_EVENTS_SUB_ENDPOINT)

    try:
        while not stop_event.is_set():
            try:
                topic_b, msg_b = sub.recv_multipart()
            except zmq.Again:
                continue
            topic = topic_b.decode("utf-8")
            data = json.loads(msg_b.decode("utf-8"))
            approved = topic == "payment.approved"
            order_id = int(data["order_id"])
            worker_id = data.get("worker_id", "unknown-worker")
            reason = data.get("reason", "")

            updated = db.apply_payment_result(order_id, approved, worker_id, reason)
            if updated:
                logger.info(
                    "Pedido #%d atualizado para %s via evento %s (worker=%s)",
                    order_id,
                    updated["status"],
                    topic,
                    worker_id,
                )
    finally:
        sub.close(linger=0)


class OrdersServicer(orders_pb2_grpc.OrdersServiceServicer):
    def __init__(self, zmq_bridge: ZMQBridge) -> None:
        self._zmq = zmq_bridge

    def ListProducts(self, request, context):
        products = db.list_products()
        return orders_pb2.ProductListResponse(
            products=[orders_pb2.Product(**p) for p in products]
        )

    def CreateOrder(self, request, context):
        items = [(i.product_id, i.quantity) for i in request.items]
        payment_method = request.payment_method.strip() or "PIX"
        order, err = db.create_order(
            user_id=request.user_id,
            user_email=request.user_email,
            payment_method=payment_method,
            items=items,
        )
        if err:
            return orders_pb2.OrderResponse(success=False, message=err)

        self._zmq.dispatch_order_created(order)
        return orders_pb2.OrderResponse(
            success=True,
            message="Pedido criado e enviado para processamento assíncrono.",
            order=_order_to_proto(order),
        )

    def ListOrders(self, request, context):
        orders = db.list_orders(request.user_id, include_all=request.include_all)
        return orders_pb2.OrderListResponse(
            orders=[_order_to_proto(o) for o in orders]
        )

    def GetOrder(self, request, context):
        order = db.get_order(request.order_id)
        if not order:
            return orders_pb2.OrderResponse(success=False, message="Pedido não encontrado.")
        return orders_pb2.OrderResponse(
            success=True,
            message="OK",
            order=_order_to_proto(order),
        )

    def HealthCheck(self, request, context):
        return orders_pb2.HealthResponse(
            service="orders-service",
            status="UP",
            node_id=NODE_ID,
        )


def serve() -> None:
    db.init_db()
    zmq_ctx = zmq.Context()
    zmq_bridge = ZMQBridge(zmq_ctx)
    stop_event = threading.Event()

    listener_thread = threading.Thread(
        target=payment_events_listener,
        args=(zmq_ctx, stop_event),
        daemon=True,
    )
    listener_thread.start()

    bind_addr = f"[::]:{ORDERS_GRPC_PORT}"
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    orders_pb2_grpc.add_OrdersServiceServicer_to_server(OrdersServicer(zmq_bridge), server)
    server.add_insecure_port(bind_addr)
    server.start()
    logger.info("OrdersService gRPC escutando em %s (node=%s)", bind_addr, NODE_ID)
    try:
        server.wait_for_termination()
    except KeyboardInterrupt:
        logger.info("Encerrando OrdersService gRPC...")
    finally:
        stop_event.set()
        server.stop(grace=2)
        zmq_bridge.close()
        zmq_ctx.term()


if __name__ == "__main__":
    serve()
