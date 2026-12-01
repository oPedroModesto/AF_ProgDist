"""Worker distribuído de Pagamentos (consumidor ZeroMQ PULL -> publicador PUB).

Pode ser executado em múltiplas instâncias simultâneas (ex.: WORKER_ID=payment-worker-1,
payment-worker-2). O ZMQ Broker distribui as tarefas de pagamento em round-robin.
"""

import json
import logging
import os
import signal
import socket
import time
from datetime import datetime, timezone

import zmq

from shared.config import ZMQ_EVENTS_PUB_ENDPOINT, ZMQ_TASKS_PULL_ENDPOINT

WORKER_ID = os.getenv("WORKER_ID", f"payment-worker-{socket.gethostname()}-{os.getpid()}")
PAYMENT_DELAY_SEC = float(os.getenv("PAYMENT_DELAY_SEC", "1.2"))
MAX_AUTO_APPROVE_AMOUNT = float(os.getenv("MAX_AUTO_APPROVE_AMOUNT", "10000.0"))

logging.basicConfig(
    level=logging.INFO,
    format=f"%(asctime)s [{WORKER_ID}] %(levelname)s %(message)s",
)
logger = logging.getLogger("payment_worker")


def evaluate_payment(task: dict) -> tuple[bool, str]:
    method = str(task.get("payment_method", "PIX")).upper()
    amount = float(task.get("total_amount", 0.0))

    if method == "CARD_DECLINED":
        return False, "Cartão recusado pela operadora (simulação de falha/estorno)."
    if amount > MAX_AUTO_APPROVE_AMOUNT:
        return False, f"Valor R$ {amount:.2f} excedeu o limite antifraude de R$ {MAX_AUTO_APPROVE_AMOUNT:.2f}."
    return True, f"Pagamento via {method} aprovado pelo nó {WORKER_ID}."


def main() -> None:
    ctx = zmq.Context()
    pull = ctx.socket(zmq.PULL)
    pull.connect(ZMQ_TASKS_PULL_ENDPOINT)
    pull.setsockopt(zmq.RCVTIMEO, 500)

    pub = ctx.socket(zmq.PUB)
    pub.connect(ZMQ_EVENTS_PUB_ENDPOINT)

    running = True

    def handle_signal(signum, frame):
        nonlocal running
        logger.info("Sinal %s recebido. Encerrando worker...", signum)
        running = False

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    logger.info(
        "Worker pronto: PULL=%s | PUB=%s | delay=%.1fs",
        ZMQ_TASKS_PULL_ENDPOINT,
        ZMQ_EVENTS_PUB_ENDPOINT,
        PAYMENT_DELAY_SEC,
    )

    try:
        while running:
            try:
                raw = pull.recv_string()
            except zmq.Again:
                continue

            task = json.loads(raw)
            order_id = task["order_id"]
            logger.info(
                "Processando pagamento do pedido #%d (R$ %.2f, método=%s)...",
                order_id,
                task["total_amount"],
                task["payment_method"],
            )

            # Simula tempo de comunicação com adquirente/antifraude
            if PAYMENT_DELAY_SEC > 0:
                time.sleep(PAYMENT_DELAY_SEC)

            approved, reason = evaluate_payment(task)
            topic = "payment.approved" if approved else "payment.rejected"
            event = {
                "event": topic,
                "order_id": order_id,
                "user_id": task["user_id"],
                "user_email": task["user_email"],
                "total_amount": task["total_amount"],
                "payment_method": task["payment_method"],
                "approved": approved,
                "reason": reason,
                "worker_id": WORKER_ID,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
            pub.send_multipart([topic.encode("utf-8"), json.dumps(event, ensure_ascii=False).encode("utf-8")])
            logger.info("Resultado publicado: %s para pedido #%d (%s)", topic, order_id, reason)
    finally:
        pull.close(linger=0)
        pub.close(linger=0)
        ctx.term()
        logger.info("Worker %s encerrado.", WORKER_ID)


if __name__ == "__main__":
    main()
