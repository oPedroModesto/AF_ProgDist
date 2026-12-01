"""Worker de Notificações e Auditoria (assinante ZeroMQ SUB).

Consome todos os eventos publicados no Event Bus (order.created, payment.approved,
payment.rejected), persiste a trilha de auditoria no banco isolado (audit.db) e
despacha notificações simuladas para os clientes.
"""

import json
import logging
import os
import signal
import socket
from datetime import datetime, timezone

import zmq

from services.notification_worker import db
from shared.config import ZMQ_EVENTS_SUB_ENDPOINT

NODE_ID = os.getenv("NODE_ID", f"notification-worker-{socket.gethostname()}-{os.getpid()}")

logging.basicConfig(
    level=logging.INFO,
    format=f"%(asctime)s [{NODE_ID}] %(levelname)s %(message)s",
)
logger = logging.getLogger("notification_worker")


def build_summary(topic: str, data: dict) -> str:
    order_id = data.get("order_id")
    amount = float(data.get("total_amount", 0.0))
    if topic == "order.created":
        return f"Pedido #{order_id} criado (R$ {amount:.2f}) — aguardando pagamento."
    if topic == "payment.approved":
        worker = data.get("worker_id", "worker")
        return f"Notificação enviada: Pedido #{order_id} PAGO (processado por {worker})."
    if topic == "payment.rejected":
        reason = data.get("reason", "Pagamento recusado")
        return f"Notificação enviada: Pedido #{order_id} CANCELADO — {reason} Estoque estornado."
    return f"Evento {topic} recebido para pedido #{order_id}."


def main() -> None:
    db.init_db()
    ctx = zmq.Context()
    sub = ctx.socket(zmq.SUB)
    sub.connect(ZMQ_EVENTS_SUB_ENDPOINT)
    sub.setsockopt(zmq.SUBSCRIBE, b"")
    sub.setsockopt(zmq.RCVTIMEO, 500)

    running = True

    def handle_signal(signum, frame):
        nonlocal running
        logger.info("Sinal %s recebido. Encerrando worker de notificações...", signum)
        running = False

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    logger.info("Escutando todos os eventos no Event Bus ZMQ: %s", ZMQ_EVENTS_SUB_ENDPOINT)
    try:
        while running:
            try:
                topic_b, msg_b = sub.recv_multipart()
            except zmq.Again:
                continue

            topic = topic_b.decode("utf-8")
            data = json.loads(msg_b.decode("utf-8"))
            order_id = int(data.get("order_id", 0))
            user_email = str(data.get("user_email", "desconhecido"))
            origin_node = str(data.get("worker_id") or data.get("source_node") or NODE_ID)
            ts = str(data.get("timestamp") or datetime.now(timezone.utc).isoformat())
            summary = build_summary(topic, data)

            db.record_event(
                topic=topic,
                order_id=order_id,
                user_email=user_email,
                summary=summary,
                node_id=origin_node,
                payload=data,
                created_at=ts,
            )
            logger.info("[%s] %s (destinatário: %s)", topic, summary, user_email)
    finally:
        sub.close(linger=0)
        ctx.term()
        logger.info("Worker de notificações encerrado.")


if __name__ == "__main__":
    main()
